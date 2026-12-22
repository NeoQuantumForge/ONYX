"""Centralized Event Bus with transactional outbox persistence and coalesced metric streaming."""

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.event_types import (
    EventEnvelope,
    EventSeverity,
    SubjectRef,
    validate_event_payload,
)
from app.core.provenance import SYSTEM_EVENT_WRITER, Mode, ProvenanceWriter
from app.database.engine import DatabaseManager
from app.database.repositories.events import EventRepository


def generate_prefixed_id(prefix: str) -> str:
    """Generate a time-sortable prefixed identifier (millisecond epoch hex + random suffix)."""
    ms = int(time.time() * 1000)
    rand = uuid.uuid4().hex[:12]
    return f"{prefix}_{ms:012x}{rand}"


@dataclass
class EventSubscriber:
    """Bounded subscriber queue for ordered state events."""

    subscriber_id: str
    queue: asyncio.Queue[EventEnvelope]
    experiment_id: str | None = None
    overflowed: bool = False


@dataclass
class MetricPointSeries:
    metric: str
    subject: dict[str, str | None]
    points: list[tuple[str, float]]
    unit: str
    mode: str


@dataclass
class MetricsSubscriber:
    """Coalescing subscriber buffer for lossy high-rate telemetry (never disconnects events)."""

    subscriber_id: str
    latest_batch: list[dict[str, Any]] = field(default_factory=list)
    wakeup: asyncio.Event = field(default_factory=asyncio.Event)
    dropped_batches: int = 0


class EventBus:
    """Single source of truth for ordered persisted events and live WebSocket fan-out."""

    def __init__(self, db: DatabaseManager, *, subscriber_queue_size: int = 512) -> None:
        self._db = db
        self._queue_size = subscriber_queue_size
        self._event_subscribers: dict[str, EventSubscriber] = {}
        self._metric_subscribers: dict[str, MetricsSubscriber] = {}
        self.published_count: int = 0
        self.overflow_disconnects: int = 0
        self.metrics_batches_sent: int = 0

    @property
    def active_subscriber_count(self) -> int:
        return len(self._event_subscribers)

    @property
    def active_metric_subscriber_count(self) -> int:
        return len(self._metric_subscribers)

    def subscribe_events(self, *, experiment_id: str | None = None) -> EventSubscriber:
        sub_id = generate_prefixed_id("sub")
        sub = EventSubscriber(
            subscriber_id=sub_id,
            queue=asyncio.Queue(maxsize=self._queue_size),
            experiment_id=experiment_id,
        )
        self._event_subscribers[sub_id] = sub
        return sub

    def unsubscribe_events(self, subscriber_id: str) -> None:
        self._event_subscribers.pop(subscriber_id, None)

    def subscribe_metrics(self) -> MetricsSubscriber:
        sub_id = generate_prefixed_id("msub")
        sub = MetricsSubscriber(subscriber_id=sub_id)
        self._metric_subscribers[sub_id] = sub
        return sub

    def unsubscribe_metrics(self, subscriber_id: str) -> None:
        self._metric_subscribers.pop(subscriber_id, None)

    async def stage_in_tx(
        self,
        session: AsyncSession,
        *,
        event_type: str,
        payload: dict[str, Any],
        source: str,
        mode: Mode = Mode.REAL,
        severity: EventSeverity = EventSeverity.INFO,
        subject: SubjectRef | None = None,
        topology_id: str | None = None,
        topology_version: int | None = None,
        experiment_id: str | None = None,
        run_id: str | None = None,
        phase: str | None = None,
        writer: ProvenanceWriter = SYSTEM_EVENT_WRITER,
    ) -> EventEnvelope:
        """Transactional outbox step 1: persist event row inside caller's DB transaction.

        Call `fanout(envelope)` immediately after the enclosing transaction commits.
        """
        writer.validate(mode, source=source, method=f"event:{event_type}")
        category, validated_payload = validate_event_payload(event_type, payload)
        subj = subject or SubjectRef()
        record = EventRepository.build_record(
            event_id=generate_prefixed_id("evt"),
            event_type=event_type,
            category=category.value,
            mode=mode.value,
            severity=severity.value,
            timestamp=datetime.now(UTC),
            mono_ns=time.monotonic_ns(),
            topology_id=topology_id,
            topology_version=topology_version,
            experiment_id=experiment_id,
            run_id=run_id,
            phase=phase,
            subject=subj.model_dump(mode="json"),
            source=source,
            payload=validated_payload,
        )
        return await EventRepository.insert(session, record)

    def fanout(self, envelope: EventEnvelope) -> None:
        """Transactional outbox step 2: deliver committed event to live subscribers."""
        self.published_count += 1
        for sub in list(self._event_subscribers.values()):
            if sub.experiment_id is not None and envelope.experiment_id != sub.experiment_id:
                continue
            try:
                sub.queue.put_nowait(envelope)
            except asyncio.QueueFull:
                sub.overflowed = True
                self.overflow_disconnects += 1

    async def publish(
        self,
        *,
        event_type: str,
        payload: dict[str, Any],
        source: str,
        mode: Mode = Mode.REAL,
        severity: EventSeverity = EventSeverity.INFO,
        subject: SubjectRef | None = None,
        topology_id: str | None = None,
        topology_version: int | None = None,
        experiment_id: str | None = None,
        run_id: str | None = None,
        phase: str | None = None,
        writer: ProvenanceWriter = SYSTEM_EVENT_WRITER,
    ) -> EventEnvelope:
        """Persist an event in its own serialized transaction, then fan out."""
        async with self._db.write_session() as session:
            envelope = await self.stage_in_tx(
                session,
                event_type=event_type,
                payload=payload,
                source=source,
                mode=mode,
                severity=severity,
                subject=subject,
                topology_id=topology_id,
                topology_version=topology_version,
                experiment_id=experiment_id,
                run_id=run_id,
                phase=phase,
                writer=writer,
            )
        self.fanout(envelope)
        return envelope

    def broadcast_metrics(self, series: list[MetricPointSeries]) -> None:
        """Push downsampled metric frames to subscribers; merges queued batches by (metric, subject)."""
        if not self._metric_subscribers or not series:
            return
        wire = [
            {
                "metric": item.metric,
                "subject": item.subject,
                "points": [[ts, val] for ts, val in item.points],
                "unit": item.unit,
                "mode": item.mode,
            }
            for item in series
        ]
        self.metrics_batches_sent += 1
        for sub in list(self._metric_subscribers.values()):
            if sub.wakeup.is_set() and sub.latest_batch:
                sub.dropped_batches += 1
                merged: dict[tuple[str, tuple[tuple[str, Any], ...]], dict[str, Any]] = {}
                for existing in sub.latest_batch:
                    subj_key = tuple(sorted((existing.get("subject") or {}).items()))
                    merged[(str(existing.get("metric", "")), subj_key)] = existing
                for incoming in wire:
                    inc_subj = incoming.get("subject")
                    subj_key = tuple(sorted(inc_subj.items())) if isinstance(inc_subj, dict) else ()
                    key = (str(incoming.get("metric", "")), subj_key)
                    if key in merged:
                        prev_pts = list(merged[key].get("points") or [])
                        prev_pts.extend(incoming.get("points") or [])
                        merged[key] = {**incoming, "points": prev_pts[-60:]}
                    else:
                        merged[key] = incoming
                sub.latest_batch = list(merged.values())
            else:
                sub.latest_batch = wire
            sub.wakeup.set()

    async def latest_seq(self) -> int:
        async with self._db.read_session() as session:
            _, max_seq = await EventRepository.bounds(session)
            return max_seq

    async def replay_since(
        self,
        since_seq: int,
        *,
        experiment_id: str | None = None,
        limit: int = 1000,
    ) -> tuple[list[EventEnvelope], int, bool]:
        """Return `(events, max_seq, snapshot_required)` for WebSocket reconnection."""
        async with self._db.read_session() as session:
            min_seq, max_seq = await EventRepository.bounds(session)
            if since_seq < 0:
                return [], max_seq, True
            if min_seq is None:
                # Empty database: valid only if client starts from 0.
                return [], 0, since_seq > 0
            if since_seq > max_seq or since_seq < (min_seq - 1):
                return [], max_seq, True
            events = await EventRepository.list_events(
                session,
                since_seq=since_seq,
                experiment_id=experiment_id,
                limit=limit,
            )
            if len(events) == limit and events[-1].seq < max_seq:
                # Gap exceeds single replay batch; instruct client to refetch REST snapshot.
                return [], max_seq, True
            return events, max_seq, False
