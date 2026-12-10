"""Relay compromise & deployed Sybil impact measurement from real Tor CIRC/STREAM telemetry.

Ensures S13-S16 and S21 (deployed) compute exact circuit exposure fractions directly from real
Tor client circuits AND cross-check against raw persisted `tor.circuit_*` CIRC events.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import CircuitRecord, DeploymentRecord, EventRecord, StreamRecord
from app.infrastructure.tor.manager import LiveDeploymentState
from app.protocols.registry import NodeKind


def _is_plaintext_port(target: str) -> LiteralResult:
    host, _, port_s = target.rpartition(":")
    if host.endswith(".onion"):
        return "onion"
    try:
        port = int(port_s)
    except ValueError:
        return "unknown"
    if port in (443, 8443, 9443, 465, 993, 995):
        return "tls"
    if port in (80, 8080, 8081, 8000, 8888, 18080) or port >= 1024:
        return "plaintext"
    return "unknown"


LiteralResult = str


async def compute_compromise_impact(
    session: AsyncSession,
    *,
    live: LiveDeploymentState,
    compromised_node_ids: set[str],
    since_ts: datetime | None = None,
) -> dict[str, Any]:
    """Compute real circuit/stream exposure metrics and cross-check against persisted CIRC events."""
    client_ids = {node.id for node in live.topology.nodes if node.kind == NodeKind.TOR_CLIENT}
    node_name_by_id = {node.id: node.name for node in live.topology.nodes}
    fp_to_node_id = {plan.fingerprint.upper(): nid for nid, plan in live.plans.items() if plan.fingerprint}

    # 1. Query persisted client CircuitRecords for this deployment
    circ_stmt = select(CircuitRecord).where(CircuitRecord.deployment_id == live.deployment_id)
    if client_ids:
        circ_stmt = circ_stmt.where(CircuitRecord.controller_node_id.in_(client_ids))
    if since_ts is not None:
        circ_stmt = circ_stmt.where(CircuitRecord.created_at >= since_ts)
    circ_stmt = circ_stmt.order_by(CircuitRecord.created_at.asc())
    circuits = list((await session.execute(circ_stmt)).scalars().all())

    # Filter to circuits that actually have >=1 mapped hop (built or extended)
    mapped_circuits = [c for c in circuits if isinstance(c.path, list) and len(c.path) > 0]

    total = len(mapped_circuits)
    via_any = 0
    via_guard = 0
    via_middle = 0
    via_exit = 0
    via_e2e = 0
    first_comp_at: datetime | None = None
    first_e2e_at: datetime | None = None
    earliest_at: datetime | None = mapped_circuits[0].created_at if mapped_circuits else None
    observed_neighbours: set[str] = set()
    compromised_circuit_ids: set[str] = set()

    for circ in mapped_circuits:
        hop_ids: list[str] = []
        for hop in circ.path:
            if not isinstance(hop, dict):
                continue
            nid = hop.get("node_id")
            if not nid and isinstance(hop.get("fingerprint"), str):
                nid = fp_to_node_id.get(hop["fingerprint"].upper())
            if isinstance(nid, str) and nid:
                hop_ids.append(nid)
        if not hop_ids:
            continue

        guard_hit = hop_ids[0] in compromised_node_ids
        exit_hit = len(hop_ids) >= 2 and hop_ids[-1] in compromised_node_ids
        middle_hit = any(h in compromised_node_ids for h in hop_ids[1:-1]) if len(hop_ids) >= 3 else False
        any_hit = any(h in compromised_node_ids for h in hop_ids)
        e2e_hit = guard_hit and exit_hit

        if any_hit:
            via_any += 1
            compromised_circuit_ids.add(circ.id)
            if first_comp_at is None:
                first_comp_at = circ.created_at
            for idx, h in enumerate(hop_ids):
                if h in compromised_node_ids:
                    if idx > 0:
                        observed_neighbours.add(node_name_by_id.get(hop_ids[idx - 1], hop_ids[idx - 1]))
                    if idx + 1 < len(hop_ids):
                        observed_neighbours.add(node_name_by_id.get(hop_ids[idx + 1], hop_ids[idx + 1]))
        if guard_hit:
            via_guard += 1
        if middle_hit:
            via_middle += 1
        if exit_hit:
            via_exit += 1
        if e2e_hit:
            via_e2e += 1
            if first_e2e_at is None:
                first_e2e_at = circ.created_at

    # 2. Direct independent cross-check from persisted EventRecord CIRC events
    # Scope to the active deployment's seq window (avoids scanning historical deployments).
    dep_start_seq: int | None = None
    dep_evt_stmt = (
        select(EventRecord)
        .where(
            EventRecord.category == "infra",
            EventRecord.event_type == "infra.deployment_started",
        )
        .order_by(EventRecord.seq.desc())
        .limit(50)
    )
    for dep_ev in (await session.execute(dep_evt_stmt)).scalars().all():
        dp = dep_ev.payload if isinstance(dep_ev.payload, dict) else {}
        ds = dep_ev.subject if isinstance(dep_ev.subject, dict) else {}
        if dp.get("deployment_id") == live.deployment_id or ds.get("deployment_id") == live.deployment_id:
            dep_start_seq = dep_ev.seq
            break

    evt_stmt = select(EventRecord).where(
        EventRecord.category == "tor",
        EventRecord.event_type.in_(["tor.circuit_built", "tor.circuit_extended", "tor.circuit_launched"]),
    )
    if dep_start_seq is not None:
        evt_stmt = evt_stmt.where(EventRecord.seq >= dep_start_seq)
    elif since_ts is not None:
        evt_stmt = evt_stmt.where(EventRecord.timestamp >= since_ts)
    else:
        dep_rec = await session.get(DeploymentRecord, live.deployment_id)
        if dep_rec is not None:
            evt_stmt = evt_stmt.where(EventRecord.timestamp >= dep_rec.started_at - timedelta(seconds=5))
    evt_stmt = evt_stmt.order_by(EventRecord.seq.desc()).limit(5000)
    raw_circ_events = list(reversed((await session.execute(evt_stmt)).scalars().all()))

    # Collapse per unique circuit_id to its latest hop list for this deployment & client controllers
    circ_hops_from_events: dict[str, list[str]] = {}
    for ev in raw_circ_events:
        payload = ev.payload if isinstance(ev.payload, dict) else {}
        if payload.get("deployment_id") != live.deployment_id:
            continue
        ctrl_id = payload.get("controller_node_id") or (
            ev.subject.get("node_id") if isinstance(ev.subject, dict) else None
        )
        if client_ids and ctrl_id not in client_ids:
            continue
        cid = payload.get("circuit_id") or (
            ev.subject.get("circuit_id") if isinstance(ev.subject, dict) else None
        )
        if not isinstance(cid, str) or not cid:
            continue
        hops = payload.get("hop_node_ids")
        if not isinstance(hops, list) or not hops:
            path = payload.get("path")
            if isinstance(path, list):
                hops = [
                    h.get("node_id")
                    for h in path
                    if isinstance(h, dict) and isinstance(h.get("node_id"), str)
                ]
        if isinstance(hops, list) and len(hops) > 0:
            prev = circ_hops_from_events.get(cid, [])
            if len(hops) >= len(prev):
                circ_hops_from_events[cid] = [str(h) for h in hops if h]

    ev_total = len(circ_hops_from_events)
    ev_guard = sum(1 for hops in circ_hops_from_events.values() if hops and hops[0] in compromised_node_ids)
    ev_any = sum(1 for hops in circ_hops_from_events.values() if any(h in compromised_node_ids for h in hops))
    ev_e2e = sum(
        1
        for hops in circ_hops_from_events.values()
        if len(hops) >= 2 and hops[0] in compromised_node_ids and hops[-1] in compromised_node_ids
    )

    # 3. Stream analysis for exit compromise (S15)
    stream_stmt = select(StreamRecord).where(StreamRecord.deployment_id == live.deployment_id)
    if since_ts is not None:
        stream_stmt = stream_stmt.where(StreamRecord.created_at >= since_ts)
    streams = list((await session.execute(stream_stmt)).scalars().all())
    observed_streams = [
        s for s in streams if s.circuit_id is not None and s.circuit_id in compromised_circuit_ids
    ]
    plaintext_streams = 0
    tls_streams = 0
    onion_streams = 0
    observed_destinations: set[str] = set()
    for st in observed_streams:
        observed_destinations.add(st.target)
        kind = _is_plaintext_port(st.target)
        if kind == "plaintext":
            plaintext_streams += 1
        elif kind == "tls":
            tls_streams += 1
        elif kind == "onion":
            onion_streams += 1

    def _frac(num: int, den: int) -> float:
        return round(num / den, 6) if den > 0 else 0.0

    guard_frac = _frac(via_guard, total)
    ev_guard_frac = _frac(ev_guard, ev_total)
    consistent = abs(guard_frac - ev_guard_frac) <= 0.02 if (total > 0 and ev_total > 0) else True

    time_to_first_s = (
        round((first_comp_at - earliest_at).total_seconds(), 3)
        if (first_comp_at is not None and earliest_at is not None)
        else None
    )
    time_to_first_e2e_s = (
        round((first_e2e_at - earliest_at).total_seconds(), 3)
        if (first_e2e_at is not None and earliest_at is not None)
        else None
    )

    return {
        "mode": "real",
        "source": "tor.control:CIRC",
        "compromised_nodes": [
            {"node_id": nid, "node_name": node_name_by_id.get(nid, nid)}
            for nid in sorted(compromised_node_ids)
        ],
        "total_client_circuits": total,
        "circuits_via_compromised_any": via_any,
        "fraction_via_compromised_any": _frac(via_any, total),
        "circuits_via_compromised_guard": via_guard,
        "fraction_via_compromised_guard": guard_frac,
        "circuits_via_compromised_middle": via_middle,
        "fraction_via_compromised_middle": _frac(via_middle, total),
        "circuits_via_compromised_exit": via_exit,
        "fraction_via_compromised_exit": _frac(via_exit, total),
        "circuits_end_to_end_compromised": via_e2e,
        "fraction_end_to_end_compromised": _frac(via_e2e, total),
        "time_to_first_compromise_s": time_to_first_s,
        "time_to_first_e2e_compromise_s": time_to_first_e2e_s,
        "circ_event_crosscheck": {
            "total_circuits_from_events": ev_total,
            "guard_compromised_from_events": ev_guard,
            "fraction_guard_from_events": ev_guard_frac,
            "any_compromised_from_events": ev_any,
            "e2e_compromised_from_events": ev_e2e,
            "consistent_with_circuit_table": consistent,
        },
        "observed_neighbour_relays": sorted(observed_neighbours),
        "exit_streams": {
            "total_observed_streams": len(observed_streams),
            "plaintext_streams": plaintext_streams,
            "tls_streams": tls_streams,
            "onion_streams": onion_streams,
            "plaintext_share": _frac(plaintext_streams, len(observed_streams)),
            "observed_destinations": sorted(observed_destinations),
        },
    }
