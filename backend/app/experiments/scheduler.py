"""Concurrency-bounded Experiment Run Scheduler with cancellation and delayed start support."""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.core.config import ResourceProfile
from app.core.logging import get_logger

logger = get_logger(__name__)

MAX_CONCURRENT_RUNS_BY_PROFILE: dict[ResourceProfile, int] = {
    ResourceProfile.LIGHTWEIGHT: 1,
    ResourceProfile.RESEARCH: 1,
    ResourceProfile.ADVANCED: 3,
}


@dataclass
class ScheduledRunItem:
    run_id: str
    experiment_id: str
    scheduled_for: datetime | None
    enqueued_at: datetime
    executor: Callable[[str, asyncio.Event], Awaitable[None]]


class ExperimentScheduler:
    """FIFO & time-aware asyncio scheduler respecting profile concurrency caps."""

    def __init__(self, get_profile: Callable[[], ResourceProfile]) -> None:
        self._get_profile = get_profile
        self._queue: deque[ScheduledRunItem] = deque()
        self._running: dict[str, asyncio.Task[None]] = {}
        self._cancel_events: dict[str, asyncio.Event] = {}
        self._wakeup = asyncio.Event()
        self._loop_task: asyncio.Task[None] | None = None
        self._stopped = False

    def start(self) -> None:
        if self._loop_task is not None and not self._loop_task.done():
            return
        self._stopped = False
        self._loop_task = asyncio.create_task(self._dispatch_loop(), name="onyx-experiment-scheduler")

    async def stop(self) -> int:
        """Cancel all queued and active runs cleanly on shutdown or panic."""
        self._stopped = True
        cancelled = len(self._queue)
        self._queue.clear()
        for ev in self._cancel_events.values():
            ev.set()
        tasks = list(self._running.values())
        for task in tasks:
            if not task.done():
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
            cancelled += len(tasks)
        self._running.clear()
        self._cancel_events.clear()
        self._wakeup.set()
        if self._loop_task is not None and not self._loop_task.done():
            self._loop_task.cancel()
            try:
                await self._loop_task
            except asyncio.CancelledError:
                pass
        self._loop_task = None
        return cancelled

    def enqueue(self, item: ScheduledRunItem) -> None:
        self._queue.append(item)
        self._cancel_events[item.run_id] = asyncio.Event()
        self._wakeup.set()

    def request_stop(self, run_id: str) -> bool:
        """Request stop for either a queued or currently executing run."""
        removed_from_queue = False
        remaining: deque[ScheduledRunItem] = deque()
        while self._queue:
            entry = self._queue.popleft()
            if entry.run_id == run_id:
                removed_from_queue = True
            else:
                remaining.append(entry)
        self._queue = remaining

        ev = self._cancel_events.get(run_id)
        if ev is not None:
            ev.set()
        task = self._running.get(run_id)
        if task is not None and not task.done():
            return True
        return removed_from_queue

    def is_active_or_queued(self, run_id: str) -> bool:
        if run_id in self._running and not self._running[run_id].done():
            return True
        return any(item.run_id == run_id for item in self._queue)

    def status_snapshot(self) -> dict[str, Any]:
        profile = self._get_profile()
        cap = MAX_CONCURRENT_RUNS_BY_PROFILE.get(profile, 1)
        return {
            "running_run_ids": [rid for rid, t in self._running.items() if not t.done()],
            "queued_run_ids": [item.run_id for item in self._queue],
            "active_count": sum(1 for t in self._running.values() if not t.done()),
            "queued_count": len(self._queue),
            "max_concurrent": cap,
            "profile": profile.value,
        }

    async def _dispatch_loop(self) -> None:
        while not self._stopped:
            self._wakeup.clear()
            # Prune finished tasks
            done_ids = [rid for rid, t in self._running.items() if t.done()]
            for rid in done_ids:
                self._running.pop(rid, None)
                self._cancel_events.pop(rid, None)

            cap = MAX_CONCURRENT_RUNS_BY_PROFILE.get(self._get_profile(), 1)
            now = datetime.now(UTC)
            next_wake_s: float | None = None

            if self._queue and len(self._running) < cap:
                deferred: deque[ScheduledRunItem] = deque()
                while self._queue and len(self._running) < cap:
                    item = self._queue.popleft()
                    if item.scheduled_for is not None and item.scheduled_for > now:
                        wait_s = (item.scheduled_for - now).total_seconds()
                        next_wake_s = wait_s if next_wake_s is None else min(next_wake_s, wait_s)
                        deferred.append(item)
                        continue
                    cancel_ev = self._cancel_events.setdefault(item.run_id, asyncio.Event())
                    task = asyncio.create_task(
                        self._run_wrapper(item, cancel_ev),
                        name=f"onyx-exp-run-{item.run_id}",
                    )
                    self._running[item.run_id] = task
                while deferred:
                    self._queue.appendleft(deferred.pop())

            try:
                timeout = min(next_wake_s, 1.0) if next_wake_s is not None else 1.0
                await asyncio.wait_for(self._wakeup.wait(), timeout=max(0.05, timeout))
            except TimeoutError:
                continue
            except asyncio.CancelledError:
                break

    async def _run_wrapper(self, item: ScheduledRunItem, cancel_ev: asyncio.Event) -> None:
        try:
            await item.executor(item.run_id, cancel_ev)
        except asyncio.CancelledError:
            logger.info("experiment_run_cancelled", run_id=item.run_id)
            raise
        except Exception as exc:
            logger.exception("experiment_run_unhandled_error", run_id=item.run_id, error=str(exc))
        finally:
            self._wakeup.set()
