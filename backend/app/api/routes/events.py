"""Event Timeline query route supporting sequence cursors and multi-field filtering."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request

from app.core.events import EventBus
from app.database.engine import DatabaseManager
from app.database.repositories.events import EventRepository

router = APIRouter(prefix="/events", tags=["events"])


@router.get("")
async def list_events(
    request: Request,
    since_seq: int | None = Query(default=None, ge=0),
    category: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    mode: str | None = Query(default=None),
    experiment_id: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=1000),
) -> dict[str, Any]:
    db: DatabaseManager = request.app.state.db
    bus: EventBus = request.app.state.bus

    async with db.read_session() as session:
        if since_seq is None:
            items = await EventRepository.latest_events(
                session,
                category=category,
                severity=severity,
                mode=mode,
                experiment_id=experiment_id,
                limit=limit,
            )
        else:
            items = await EventRepository.list_events(
                session,
                since_seq=since_seq,
                category=category,
                severity=severity,
                mode=mode,
                experiment_id=experiment_id,
                limit=limit,
            )
    as_of_seq = await bus.latest_seq()
    return {
        "events": [item.model_dump(mode="json") for item in items],
        "count": len(items),
        "as_of_seq": as_of_seq,
    }
