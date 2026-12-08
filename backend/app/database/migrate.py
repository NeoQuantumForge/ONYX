"""Programmatic Alembic migration runner safe inside an active asyncio event loop."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine


def _build_alembic_config() -> Config:
    backend_root = Path(__file__).resolve().parents[2]
    cfg = Config(str(backend_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_root / "app" / "database" / "migrations"))
    cfg.attributes["skip_logging_config"] = True
    return cfg


def _upgrade_sync(connection: Connection) -> None:
    cfg = _build_alembic_config()
    cfg.attributes["connection"] = connection
    command.upgrade(cfg, "head")


async def apply_migrations(engine: AsyncEngine) -> None:
    """Upgrade the target database schema to Alembic head."""
    async with engine.begin() as connection:
        await connection.run_sync(_upgrade_sync)
