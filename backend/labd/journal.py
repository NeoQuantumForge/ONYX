"""Append-only JSONL resource journal for onyx-labd ownership and crash recovery."""

from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

ResourceKind = Literal[
    "ns",
    "bridge",
    "veth",
    "fw_table",
    "fw_partition",
    "fw_selective_drop",
    "fw_isolation",
    "fw_country_dpi",
    "route_bgp_hijack",
    "proc",
    "cap",
]


@dataclass(frozen=True)
class JournalEntry:
    kind: ResourceKind
    resource_id: str
    deployment_id: str
    action: Literal["create", "delete"]
    timestamp: str
    metadata: dict[str, Any]


class ResourceJournal:
    """Thread-safe append-only journal tracking every kernel/process resource owned by labd."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.touch(mode=0o640, exist_ok=True)

    def is_writable(self) -> bool:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8"):
                pass
            return True
        except OSError:
            return False

    def record(
        self,
        *,
        kind: ResourceKind,
        resource_id: str,
        deployment_id: str,
        action: Literal["create", "delete"],
        metadata: dict[str, Any] | None = None,
    ) -> JournalEntry:
        entry = JournalEntry(
            kind=kind,
            resource_id=resource_id,
            deployment_id=deployment_id,
            action=action,
            timestamp=datetime.now(UTC).isoformat(),
            metadata=dict(metadata or {}),
        )
        line = json.dumps(
            {
                "kind": entry.kind,
                "resource_id": entry.resource_id,
                "deployment_id": entry.deployment_id,
                "action": entry.action,
                "timestamp": entry.timestamp,
                "metadata": entry.metadata,
            },
            sort_keys=True,
        )
        with self._lock:
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
                handle.flush()
                os.fsync(handle.fileno())
        return entry

    def read_entries(self) -> list[JournalEntry]:
        if not self.path.exists():
            return []
        entries: list[JournalEntry] = []
        with self._lock:
            raw_lines = self.path.read_text(encoding="utf-8", errors="replace").splitlines()
        for raw in raw_lines:
            s = raw.strip()
            if not s:
                continue
            try:
                obj = json.loads(s)
            except json.JSONDecodeError:
                continue
            kind = obj.get("kind")
            res_id = obj.get("resource_id")
            dep_id = obj.get("deployment_id")
            action = obj.get("action")
            ts = obj.get("timestamp", "")
            meta = obj.get("metadata") or {}
            if (
                kind in ("ns", "bridge", "veth", "fw_table", "fw_partition", "proc", "cap")
                and isinstance(res_id, str)
                and isinstance(dep_id, str)
                and action in ("create", "delete")
                and isinstance(meta, dict)
            ):
                entries.append(
                    JournalEntry(
                        kind=kind,
                        resource_id=res_id,
                        deployment_id=dep_id,
                        action=action,
                        timestamp=str(ts),
                        metadata=meta,
                    )
                )
        return entries

    def reconstruct_active(self) -> dict[tuple[ResourceKind, str], JournalEntry]:
        """Replay journal to compute currently active (un-deleted) owned resources."""
        active: dict[tuple[ResourceKind, str], JournalEntry] = {}
        for entry in self.read_entries():
            key: tuple[ResourceKind, str] = (entry.kind, entry.resource_id)
            if entry.action == "create":
                active[key] = entry
            else:
                active.pop(key, None)
        return active

    def owns(self, kind: ResourceKind, resource_id: str) -> bool:
        return (kind, resource_id) in self.reconstruct_active()

    def active_for_deployment(self, deployment_id: str) -> list[JournalEntry]:
        return [
            entry
            for entry in self.reconstruct_active().values()
            if entry.deployment_id == deployment_id
        ]

    def compact_empty(self) -> None:
        """Truncate journal after a verified full panic cleanup."""
        with self._lock:
            self.path.write_text("", encoding="utf-8")
