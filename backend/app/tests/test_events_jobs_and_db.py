"""Tests for SQLite WAL serialization, transactional outbox atomicity, and background worker jobs."""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from app.core.events import EventBus
from app.core.jobs import JobRunner
from app.core.provenance import Mode
from app.database.engine import DatabaseManager
from app.database.migrate import apply_migrations
from app.database.models import BackgroundJobRecord
from app.database.repositories.events import EventRepository
from app.database.repositories.system import JobRepository, SystemSettingsRepository


def _cpu_worker_probe(params: dict[str, Any]) -> dict[str, Any]:
    values = [int(x) for x in params["values"]]
    return {
        "sum": sum(v * v for v in values),
        "pid": os.getpid(),
        "omp_threads": os.environ.get("OMP_NUM_THREADS"),
    }


@pytest.fixture
async def db_and_bus(tmp_path: Path) -> AsyncIterator[tuple[DatabaseManager, EventBus]]:
    db_path = tmp_path / "test_onyx.db"
    db = DatabaseManager(f"sqlite+aiosqlite:///{db_path}")
    await apply_migrations(db.engine)
    bus = EventBus(db)
    yield db, bus
    await db.dispose()


async def test_concurrent_event_publishing_is_strictly_ordered(
    db_and_bus: tuple[DatabaseManager, EventBus],
) -> None:
    db, bus = db_and_bus

    async def publish_one(idx: int) -> int:
        env = await bus.publish(
            event_type="topology.created",
            payload={"index": idx},
            source="tests.concurrency",
            mode=Mode.REAL,
        )
        return env.seq

    seqs = await asyncio.gather(*(publish_one(i) for i in range(30)))
    assert sorted(seqs) == list(range(1, 31))

    async with db.read_session() as session:
        persisted = await EventRepository.list_events(session, since_seq=0, limit=100)
    assert [e.seq for e in persisted] == list(range(1, 31))
    assert all(e.timestamp.tzinfo == UTC for e in persisted)


async def test_transactional_outbox_rolls_back_event_on_domain_failure(
    db_and_bus: tuple[DatabaseManager, EventBus],
) -> None:
    db, bus = db_and_bus

    with pytest.raises(RuntimeError, match="simulated failure"):
        async with db.write_session() as session:
            await SystemSettingsRepository.set_value(session, "active_profile", {"profile": "research"})
            await bus.stage_in_tx(
                session,
                event_type="system.profile_changed",
                payload={"previous_profile": "lightweight", "new_profile": "research", "actor": "test"},
                source="tests.outbox",
            )
            raise RuntimeError("simulated failure")

    async with db.read_session() as session:
        assert await SystemSettingsRepository.get_value(session, "active_profile") is None
        assert await EventRepository.count(session) == 0


async def test_job_runner_executes_in_worker_process_and_reconciles_orphans(
    db_and_bus: tuple[DatabaseManager, EventBus],
) -> None:
    db, bus = db_and_bus

    # Seed an orphaned 'running' job from a simulated prior crash
    async with db.write_session() as session:
        session.add(
            BackgroundJobRecord(
                id="job_orphan01",
                kind="statistics",
                status="running",
                params={},
                result=None,
                error=None,
                created_at=datetime.now(UTC),
                started_at=datetime.now(UTC),
                ended_at=None,
            )
        )

    runner = JobRunner(db, bus, max_workers=1, threads_per_worker=3)
    await runner.start()
    try:
        assert runner.reconciled_orphans == 1
        async with db.read_session() as session:
            orphan = await JobRepository.get(session, "job_orphan01")
            assert orphan is not None
            assert orphan.status == "failed"
            assert orphan.error is not None and "interrupted" in orphan.error

        job_id = await runner.submit(
            kind="probe_squares",
            fn=_cpu_worker_probe,
            params={"values": [1, 2, 3, 4]},
        )

        # Wait for job completion
        for _ in range(50):
            async with db.read_session() as session:
                rec = await JobRepository.get(session, job_id)
                if rec is not None and rec.status == "completed":
                    assert rec.result is not None
                    assert rec.result["sum"] == 30
                    assert rec.result["omp_threads"] == "3"
                    assert rec.result["pid"] != os.getpid()
                    break
            await asyncio.sleep(0.05)
        else:
            pytest.fail("Worker job did not finish within timeout")
    finally:
        await runner.stop()
