"""Deterministic recorded timeline playback builder for Phase 12 Experiment Runs."""

from __future__ import annotations

from typing import Any

from app.core.event_types import EventEnvelope
from app.database.models import MeasurementRecord, RunRecord


def build_run_playback(
    *,
    run: RunRecord,
    experiment_name: str,
    topology_document: dict[str, Any] | None,
    events: list[EventEnvelope],
    measurements: list[MeasurementRecord],
) -> dict[str, Any]:
    """Assemble a deterministic playback timeline directly from persisted run events and measurements.

    Playback reproduces the recorded run timeline exactly without touching live infrastructure.
    """
    ordered_events = sorted(events, key=lambda e: (e.seq, e.mono_ns))
    ordered_measurements = sorted(measurements, key=lambda m: (m.mono_ns, m.ts))

    # Determine monotonic origin so every frame has exact relative offset t_ms >= 0
    origin_mono_ns: int | None = None
    if ordered_events:
        origin_mono_ns = ordered_events[0].mono_ns
    if ordered_measurements:
        m0 = ordered_measurements[0].mono_ns
        origin_mono_ns = m0 if origin_mono_ns is None else min(origin_mono_ns, m0)
    if origin_mono_ns is None:
        origin_mono_ns = 0

    def _rel_ms(mono_ns: int) -> float:
        return round(max(0.0, (mono_ns - origin_mono_ns) / 1_000_000.0), 3)

    # Track node states and active link conditions across timeline events for Architect/Globe playback
    node_states: dict[str, str] = {}
    topo_inner = (
        topology_document.get("topology")
        if topology_document and isinstance(topology_document.get("topology"), dict)
        else topology_document
    )
    if topo_inner:
        for n in topo_inner.get("nodes", []):
            nid = str(n.get("id", ""))
            if nid:
                node_states[nid] = "defined"

    active_conditions: dict[str, dict[str, Any]] = {}
    timeline_events: list[dict[str, Any]] = []
    keyframes: list[dict[str, Any]] = []
    max_t_ms = 0.0

    for ev in ordered_events:
        t_ms = _rel_ms(ev.mono_ns)
        if t_ms > max_t_ms:
            max_t_ms = t_ms

        state_changed = False
        payload = ev.payload or {}
        if ev.event_type == "infra.node_status_changed":
            nid = str(payload.get("node_id") or ev.subject.node_id or "")
            st = str(payload.get("status") or "")
            if nid and st:
                node_states[nid] = st
                state_changed = True
        elif ev.event_type == "emulation.conditions_applied":
            lid = str(payload.get("link_id") or ev.subject.link_id or "")
            if lid:
                active_conditions[lid] = dict(payload.get("conditions") or {})
                state_changed = True
        elif ev.event_type == "emulation.conditions_cleared":
            lid = str(payload.get("link_id") or ev.subject.link_id or "")
            if lid in active_conditions:
                active_conditions.pop(lid, None)
                state_changed = True
        elif ev.event_type in (
            "experiment.run_started",
            "experiment.phase_started",
            "experiment.phase_completed",
            "experiment.run_completed",
            "experiment.run_failed",
            "experiment.stopped",
        ):
            state_changed = True

        ev_item = {
            "seq": ev.seq,
            "event_id": ev.event_id,
            "t_ms": t_ms,
            "timestamp": ev.timestamp.isoformat(),
            "mono_ns": ev.mono_ns,
            "event_type": ev.event_type,
            "category": ev.category.value,
            "mode": ev.mode.value,
            "severity": ev.severity.value,
            "phase": ev.phase,
            "source": ev.source,
            "subject": ev.subject.model_dump(mode="json"),
            "payload": payload,
        }
        timeline_events.append(ev_item)

        if state_changed:
            keyframes.append(
                {
                    "seq": ev.seq,
                    "t_ms": t_ms,
                    "phase": ev.phase,
                    "event_type": ev.event_type,
                    "node_states": dict(node_states),
                    "active_conditions": {k: dict(v) for k, v in active_conditions.items()},
                }
            )

    measurement_series: dict[str, list[dict[str, Any]]] = {}
    measurement_rows: list[dict[str, Any]] = []
    for m in ordered_measurements:
        t_ms = _rel_ms(m.mono_ns)
        if t_ms > max_t_ms:
            max_t_ms = t_ms
        pt = {
            "id": m.id,
            "t_ms": t_ms,
            "ts": m.ts.isoformat(),
            "mono_ns": m.mono_ns,
            "phase": m.phase,
            "metric": m.metric,
            "value": float(m.value),
            "unit": m.unit,
            "mode": m.mode,
            "conditions_emulated": bool(m.conditions_emulated),
            "source": m.source,
            "method": m.method,
            "subject": dict(m.subject or {}),
        }
        measurement_rows.append(pt)
        measurement_series.setdefault(m.metric, []).append(pt)

    phase_markers: list[dict[str, Any]] = []
    for pw in run.phase_windows or []:
        ms_start = pw.get("mono_start_ns")
        ms_end = pw.get("mono_end_ns")
        phase_markers.append(
            {
                "name": pw.get("name"),
                "start_t_ms": _rel_ms(int(ms_start)) if isinstance(ms_start, int) else 0.0,
                "end_t_ms": _rel_ms(int(ms_end)) if isinstance(ms_end, int) else max_t_ms,
                "start_seq": pw.get("start_seq"),
                "end_seq": pw.get("end_seq"),
                "started_at": pw.get("started_at"),
                "ended_at": pw.get("ended_at"),
                "conditions_emulated": bool(pw.get("conditions_emulated", False)),
            }
        )

    return {
        "run_id": run.id,
        "experiment_id": run.experiment_id,
        "experiment_name": experiment_name,
        "experiment_version": run.experiment_version,
        "repetition": run.repetition,
        "seed": run.seed,
        "status": run.status,
        "origin_mono_ns": origin_mono_ns,
        "duration_ms": round(max_t_ms, 3),
        "event_count": len(timeline_events),
        "measurement_count": len(measurement_rows),
        "phase_markers": phase_markers,
        "keyframes": keyframes,
        "events": timeline_events,
        "measurements": measurement_rows,
        "series_by_metric": measurement_series,
        "topology_snapshot": topology_document,
    }
