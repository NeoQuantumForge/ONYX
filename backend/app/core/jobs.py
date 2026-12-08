"""Process-isolated background job runner with bounded thread count and crash recovery."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from typing import Any

from app.core.event_types import EventSeverity, SubjectRef
from app.core.events import EventBus, generate_prefixed_id
from app.core.logging import get_logger
from app.core.provenance import Mode
from app.database.engine import DatabaseManager
from app.database.repositories.system import JobRepository

logger = get_logger(__name__)


def _init_worker(max_threads: int) -> None:
    """Bound BLAS/OpenMP thread pools inside worker processes so Tor relays are not starved."""
    limit = str(max_threads)
    for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_MAX_THREADS"):
        os.environ[var] = limit


class JobRunner:
    """Executes CPU-heavy analysis/report callables outside the FastAPI asyncio event loop."""

    def __init__(
        self,
        db: DatabaseManager,
        bus: EventBus,
        *,
        max_workers: int = 1,
        threads_per_worker: int = 4,
    ) -> None:
        self._db = db
        self._bus = bus
        self.max_workers = max_workers
        self.threads_per_worker = threads_per_worker
        self._executor: ProcessPoolExecutor | None = None
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self.reconciled_orphans: int = 0

    async def start(self) -> None:
        async with self._db.write_session() as session:
            self.reconciled_orphans = await JobRepository.reconcile_orphans(session)
        if self.reconciled_orphans:
            logger.warning("reconciled_orphaned_jobs", count=self.reconciled_orphans)
        self._executor = ProcessPoolExecutor(
            max_workers=self.max_workers,
            initializer=_init_worker,
            initargs=(self.threads_per_worker,),
        )

    async def stop(self) -> int:
        cancelled = await self.cancel_all()
        if self._executor is not None:
            self._executor.shutdown(wait=False, cancel_futures=True)
            self._executor = None
        return cancelled

    async def cancel_all(self) -> int:
        count = 0
        for job_id, task in list(self._tasks.items()):
            if not task.done():
                task.cancel()
                count += 1
            self._tasks.pop(job_id, None)
        return count

    @property
    def active_job_count(self) -> int:
        return sum(1 for t in self._tasks.values() if not t.done())

    async def submit(
        self,
        *,
        kind: str,
        fn: Callable[..., dict[str, Any]],
        params: dict[str, Any],
    ) -> str:
        if self._executor is None:
            msg = "JobRunner has not been started"
            raise RuntimeError(msg)
        job_id = generate_prefixed_id("job")
        async with self._db.write_session() as session:
            await JobRepository.create(session, job_id=job_id, kind=kind, params=params)
            queued_env = await self._bus.stage_in_tx(
                session,
                event_type="system.job_updated",
                payload={"job_id": job_id, "kind": kind, "status": "queued"},
                source="core.jobs",
                mode=Mode.REAL,
                subject=SubjectRef(job_id=job_id),
            )
        self._bus.fanout(queued_env)

        task = asyncio.create_task(self._execute(job_id, kind, fn, params))
        self._tasks[job_id] = task
        return job_id

    async def _execute(
        self,
        job_id: str,
        kind: str,
        fn: Callable[..., dict[str, Any]],
        params: dict[str, Any],
    ) -> None:
        assert self._executor is not None
        async with self._db.write_session() as session:
            await JobRepository.mark_running(session, job_id)
        try:
            loop = asyncio.get_running_loop()
            result = await loop.run_in_executor(self._executor, fn, params)
            async with self._db.write_session() as session:
                await JobRepository.mark_finished(session, job_id, status="completed", result=result)
                done_env = await self._bus.stage_in_tx(
                    session,
                    event_type="system.job_updated",
                    payload={"job_id": job_id, "kind": kind, "status": "completed"},
                    source="core.jobs",
                    mode=Mode.REAL,
                    subject=SubjectRef(job_id=job_id),
                )
            self._bus.fanout(done_env)
        except asyncio.CancelledError:
            async with self._db.write_session() as session:
                await JobRepository.mark_finished(
                    session, job_id, status="cancelled", error="cancelled by operator or emergency stop"
                )
                cancel_env = await self._bus.stage_in_tx(
                    session,
                    event_type="system.job_updated",
                    payload={"job_id": job_id, "kind": kind, "status": "cancelled"},
                    source="core.jobs",
                    mode=Mode.REAL,
                    severity=EventSeverity.WARNING,
                    subject=SubjectRef(job_id=job_id),
                )
            self._bus.fanout(cancel_env)
            raise
        except Exception as exc:
            logger.exception("background_job_failed", job_id=job_id, kind=kind)
            async with self._db.write_session() as session:
                await JobRepository.mark_finished(session, job_id, status="failed", error=str(exc))
                fail_env = await self._bus.stage_in_tx(
                    session,
                    event_type="system.job_updated",
                    payload={"job_id": job_id, "kind": kind, "status": "failed", "detail": str(exc)},
                    source="core.jobs",
                    mode=Mode.REAL,
                    severity=EventSeverity.ERROR,
                    subject=SubjectRef(job_id=job_id),
                )
            self._bus.fanout(fail_env)
        finally:
            self._tasks.pop(job_id, None)
