"""Async SQLAlchemy engine, serialized SQLite writer session, and portable column types."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import DateTime, event, text
from sqlalchemy.engine import Dialect
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.types import TypeDecorator


class UTCDateTime(TypeDecorator[datetime]):
    """Portable timezone-aware UTC datetime across SQLite (which strips tzinfo) and PostgreSQL."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


@dataclass
class DatabaseDiagnostics:
    dialect: str
    write_count: int = 0
    total_write_ms: float = 0.0
    max_write_ms: float = 0.0

    @property
    def avg_write_ms(self) -> float:
        if self.write_count == 0:
            return 0.0
        return round(self.total_write_ms / self.write_count, 3)


class DatabaseManager:
    """Manages the async SQLAlchemy engine, session factory, and SQLite write serialization."""

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        self.is_sqlite = database_url.startswith("sqlite")
        connect_args: dict[str, Any] = {"timeout": 30} if self.is_sqlite else {}
        self.engine: AsyncEngine = create_async_engine(
            database_url,
            connect_args=connect_args,
            future=True,
            pool_pre_ping=not self.is_sqlite,
        )
        if self.is_sqlite:
            self._configure_sqlite_pragmas(self.engine)

        self.session_factory = async_sessionmaker(
            self.engine,
            expire_on_commit=False,
            class_=AsyncSession,
        )
        self._write_lock = asyncio.Lock()
        self.diagnostics = DatabaseDiagnostics(dialect="sqlite" if self.is_sqlite else "postgresql")

    @staticmethod
    def _configure_sqlite_pragmas(engine: AsyncEngine) -> None:
        @event.listens_for(engine.sync_engine, "connect")
        def _set_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA synchronous=NORMAL;")
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA busy_timeout=30000;")
            cursor.execute("PRAGMA temp_store=MEMORY;")
            cursor.close()

    @asynccontextmanager
    async def read_session(self) -> AsyncIterator[AsyncSession]:
        async with self.session_factory() as session:
            yield session

    @asynccontextmanager
    async def write_session(self) -> AsyncIterator[AsyncSession]:
        """Execute a mutating DB transaction; serialized on SQLite to eliminate SQLITE_BUSY."""
        start = time.perf_counter()
        if self.is_sqlite:
            async with self._write_lock, self.session_factory() as session:
                try:
                    yield session
                    await session.commit()
                except Exception:
                    await session.rollback()
                    raise
        else:
            async with self.session_factory() as session:
                try:
                    yield session
                    await session.commit()
                except Exception:
                    await session.rollback()
                    raise
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        self.diagnostics.write_count += 1
        self.diagnostics.total_write_ms += elapsed_ms
        if elapsed_ms > self.diagnostics.max_write_ms:
            self.diagnostics.max_write_ms = round(elapsed_ms, 3)

    async def health_check(self) -> dict[str, Any]:
        start = time.perf_counter()
        async with self.read_session() as session:
            await session.execute(text("SELECT 1"))
            journal_mode: str | None = None
            if self.is_sqlite:
                row = await session.execute(text("PRAGMA journal_mode;"))
                journal_mode = str(row.scalar_one_or_none() or "").lower()
        latency_ms = round((time.perf_counter() - start) * 1000.0, 3)
        return {
            "ok": True,
            "dialect": self.diagnostics.dialect,
            "journal_mode": journal_mode,
            "latency_ms": latency_ms,
        }

    async def dispose(self) -> None:
        await self.engine.dispose()
