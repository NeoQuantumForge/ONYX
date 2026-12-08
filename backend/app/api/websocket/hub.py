"""Single WebSocket hub (`/ws`) with lossless `since_seq` event replay and coalesced metrics."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.events import EventBus, EventSubscriber, MetricsSubscriber
from app.core.logging import get_logger
from app.core.security import TokenManager

logger = get_logger(__name__)
router = APIRouter(tags=["websocket"])


async def _handle_ws(websocket: WebSocket) -> None:
    token_manager: TokenManager = websocket.app.state.token_manager
    bus: EventBus = websocket.app.state.bus

    allowed, subprotocol, actor = token_manager.verify_websocket(websocket)
    if not allowed:
        await websocket.close(code=4403 if actor == "rejected-origin" else 4401)
        return

    await websocket.accept(subprotocol=subprotocol)

    event_sub: EventSubscriber | None = None
    metric_sub: MetricsSubscriber | None = None
    forward_events_task: asyncio.Task[None] | None = None
    forward_metrics_task: asyncio.Task[None] | None = None
    send_lock = asyncio.Lock()

    async def safe_send(message: dict[str, Any]) -> None:
        async with send_lock:
            await websocket.send_json(message)

    async def pump_events(sub: EventSubscriber, min_exclusive_seq: int) -> None:
        last_sent = min_exclusive_seq
        while True:
            if sub.overflowed:
                await websocket.close(code=4008, reason="Event subscriber queue overflow")
                return
            env = await sub.queue.get()
            if env.seq <= last_sent:
                continue
            last_sent = env.seq
            await safe_send({"op": "event", "event": env.model_dump(mode="json")})

    async def pump_metrics(sub: MetricsSubscriber) -> None:
        while True:
            await sub.wakeup.wait()
            sub.wakeup.clear()
            batch = sub.latest_batch
            if batch:
                await safe_send({"op": "metrics", "series": batch})

    async def teardown_subscriptions() -> None:
        nonlocal event_sub, metric_sub, forward_events_task, forward_metrics_task
        for task in (forward_events_task, forward_metrics_task):
            if task is not None and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        forward_events_task = None
        forward_metrics_task = None
        if event_sub is not None:
            bus.unsubscribe_events(event_sub.subscriber_id)
            event_sub = None
        if metric_sub is not None:
            bus.unsubscribe_metrics(metric_sub.subscriber_id)
            metric_sub = None

    try:
        while True:
            msg = await websocket.receive_json()
            if not isinstance(msg, dict):
                await safe_send({"op": "error", "detail": "WebSocket payload must be a JSON object."})
                continue

            op = msg.get("op")
            if op == "ping":
                await safe_send({"op": "pong", "server_time": datetime.now(UTC).isoformat()})
            elif op == "subscribe":
                await teardown_subscriptions()
                topics_raw = msg.get("topics", ["events"])
                topics = set(topics_raw) if isinstance(topics_raw, list) else {"events"}
                since_seq_raw = msg.get("since_seq")
                filter_obj = msg.get("filter") or {}
                exp_id = filter_obj.get("experiment_id") if isinstance(filter_obj, dict) else None

                replay_cutoff = 0
                if "events" in topics:
                    # Subscribe BEFORE querying DB so events committed during replay are buffered, not missed.
                    event_sub = bus.subscribe_events(experiment_id=exp_id)
                    if since_seq_raw is not None:
                        try:
                            since_seq = int(since_seq_raw)
                        except (TypeError, ValueError):
                            await safe_send({"op": "error", "detail": "since_seq must be an integer."})
                            await teardown_subscriptions()
                            continue
                        replayed, max_seq, snap_req = await bus.replay_since(since_seq, experiment_id=exp_id)
                        replay_cutoff = max_seq
                        if snap_req:
                            await safe_send(
                                {
                                    "op": "snapshot_required",
                                    "reason": "since_seq outside retention window or ahead of head",
                                    "as_of_seq": max_seq,
                                }
                            )
                        else:
                            for env in replayed:
                                await safe_send({"op": "event", "event": env.model_dump(mode="json")})
                    else:
                        replay_cutoff = await bus.latest_seq()

                    forward_events_task = asyncio.create_task(pump_events(event_sub, replay_cutoff))

                if "metrics" in topics:
                    metric_sub = bus.subscribe_metrics()
                    forward_metrics_task = asyncio.create_task(pump_metrics(metric_sub))

                await safe_send(
                    {
                        "op": "subscribed",
                        "topics": sorted(topics),
                        "as_of_seq": replay_cutoff if "events" in topics else await bus.latest_seq(),
                    }
                )
            else:
                await safe_send({"op": "error", "detail": f"Unsupported WebSocket op '{op}'."})
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.debug("websocket_connection_closed_with_error", exc_info=True)
    finally:
        await teardown_subscriptions()


@router.websocket("/ws")
async def websocket_root(websocket: WebSocket) -> None:
    await _handle_ws(websocket)


@router.websocket("/api/v1/ws")
async def websocket_v1_alias(websocket: WebSocket) -> None:
    await _handle_ws(websocket)
