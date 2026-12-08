"""Circuit, stream, ORCONN, and onion-service registry with fingerprint->node resolution."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from app.core.events import generate_prefixed_id
from app.infrastructure.tor.controller import (
    ConsensusRouterEntry,
    ParsedCircuit,
    ParsedHsDesc,
    ParsedOrconn,
    ParsedStream,
)
from app.network.links import LinkModel
from app.network.nodes import NodeModel


@dataclass
class TrackedCircuit:
    id: str
    deployment_id: str
    controller_node_id: str
    controller_node_name: str
    tor_circ_id: str
    status: str
    purpose: str | None
    hs_state: str | None
    rend_query: str | None
    path: list[dict[str, Any]]
    build_flags: list[str]
    path_selection: str
    build_time_ms: float | None
    bytes_read: int
    bytes_written: int
    status_history: list[dict[str, Any]]
    created_at: datetime
    built_at: datetime | None
    closed_at: datetime | None
    reason: str | None
    remote_reason: str | None
    hop_link_conditions: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class TrackedStream:
    id: str
    deployment_id: str
    controller_node_id: str
    controller_node_name: str
    circuit_id: str | None
    tor_circ_id: str | None
    tor_stream_id: str
    target: str
    purpose: str | None
    status: str
    reason: str | None
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None


@dataclass
class TrackedOrconn:
    deployment_id: str
    node_id: str
    node_name: str
    target: str
    peer_fingerprint: str | None
    peer_node_id: str | None
    peer_node_name: str | None
    status: str
    reason: str | None
    ncircs: int | None
    conn_id: str | None
    updated_at: datetime


@dataclass
class InferredRendezvousJoin:
    client_circuit_id: str
    service_circuit_id: str
    client_node_id: str
    client_node_name: str
    service_node_id: str
    service_node_name: str
    rendezvous_fingerprint: str
    rendezvous_node_id: str | None
    rendezvous_node_name: str
    timestamp_delta_ms: float
    onion_query: str | None
    mode: str = "inferred"
    method: str = (
        "Matched client HS_CLIENT_REND and service HS_SERVICE_REND terminal relay fingerprint "
        "within 30s window"
    )


class CircuitStreamRegistry:
    """Authoritative in-memory state synced with live Tor controllers and persisted to DB."""

    def __init__(
        self,
        *,
        deployment_id: str,
        nodes_by_id: dict[str, NodeModel],
        links: list[LinkModel],
    ) -> None:
        self.deployment_id = deployment_id
        self.nodes_by_id = nodes_by_id
        self.links = links
        self.fp_to_node_id: dict[str, str] = {}
        self.consensus_by_fp: dict[str, ConsensusRouterEntry] = {}

        # Keyed by (controller_node_id, tor_circ_id) -> TrackedCircuit
        self._active_circ_keys: dict[tuple[str, str], str] = {}
        self.circuits: dict[str, TrackedCircuit] = {}
        self.directed_circ_keys: set[tuple[str, str]] = set()

        # Keyed by (controller_node_id, tor_stream_id) -> TrackedStream
        self._stream_keys: dict[tuple[str, str], str] = {}
        self.streams: dict[str, TrackedStream] = {}

        # Keyed by (node_id, target) -> TrackedOrconn
        self.orconns: dict[tuple[str, str], TrackedOrconn] = {}

        # HS descriptor activity log (most recent 200)
        self.hs_desc_events: list[dict[str, Any]] = []

        # Observed runtime intro / rend relay node IDs
        self.intro_relay_node_ids: set[str] = set()
        self.rend_relay_node_ids: set[str] = set()

        # Per-daemon BW bytes read/written counters
        self.daemon_bw: dict[str, dict[str, int]] = {}

        # Build fast undirected link lookup: frozenset({a, b}) -> LinkModel
        self._links_by_pair: dict[frozenset[str], LinkModel] = {
            frozenset({link.a, link.b}): link for link in links
        }

    def register_fingerprint(self, fingerprint: str, node_id: str) -> None:
        self.fp_to_node_id[fingerprint.upper()] = node_id

    def update_consensus(self, entries: list[ConsensusRouterEntry]) -> None:
        self.consensus_by_fp = {entry.fingerprint.upper(): entry for entry in entries}
        # Refresh flags in existing circuits
        for circ in self.circuits.values():
            for hop in circ.path:
                fp = str(hop.get("fingerprint", "")).upper()
                cons = self.consensus_by_fp.get(fp)
                if cons:
                    hop["flags"] = list(cons.flags)

    def mark_directed(self, controller_node_id: str, tor_circ_id: str) -> None:
        self.directed_circ_keys.add((controller_node_id, tor_circ_id))
        circ_id = self._active_circ_keys.get((controller_node_id, tor_circ_id))
        if circ_id and circ_id in self.circuits:
            self.circuits[circ_id].path_selection = "directed"

    def resolve_hop(self, fingerprint: str, nickname: str | None) -> dict[str, Any]:
        """Resolve a relay fingerprint to its topology node; never guess unknown relays."""
        fp_upper = fingerprint.upper()
        node_id = self.fp_to_node_id.get(fp_upper)
        node = self.nodes_by_id.get(node_id) if node_id else None
        cons = self.consensus_by_fp.get(fp_upper)
        if node is not None:
            role = str(node.config.get("requested_role") or node.kind.value)
            return {
                "fingerprint": fp_upper,
                "node_id": node.id,
                "node_name": node.name,
                "nickname": nickname or cons.nickname if cons else nickname or node.name,
                "kind": node.kind.value,
                "configured_role": role,
                "flags": list(cons.flags) if cons else [],
                "unknown_relay": False,
            }
        return {
            "fingerprint": fp_upper,
            "node_id": None,
            "node_name": "unknown relay",
            "nickname": nickname or (cons.nickname if cons else "unknown relay"),
            "kind": None,
            "configured_role": None,
            "flags": list(cons.flags) if cons else [],
            "unknown_relay": True,
        }

    def _compute_hop_link_conditions(
        self,
        controller_node_id: str,
        resolved_path: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        sequence = [controller_node_id] + [
            str(hop["node_id"]) for hop in resolved_path if hop.get("node_id")
        ]
        result: list[dict[str, Any]] = []
        for idx in range(len(sequence) - 1):
            a_id, b_id = sequence[idx], sequence[idx + 1]
            link = self._links_by_pair.get(frozenset({a_id, b_id}))
            if link is not None:
                result.append(
                    {
                        "link_id": link.id,
                        "from_node_id": a_id,
                        "to_node_id": b_id,
                        "has_active_conditions": link.conditions.has_active_conditions(),
                        "conditions": link.conditions.model_dump(mode="json"),
                    }
                )
        return result

    def upsert_circuit(
        self,
        controller_node_id: str,
        parsed: ParsedCircuit,
        *,
        now: datetime | None = None,
    ) -> tuple[TrackedCircuit, bool, bool]:
        """Update circuit registry from a CIRC event or GETINFO snapshot.

        Returns `(circuit, intro_role_discovered, rend_role_discovered)`.
        """
        ts = now or datetime.now(UTC)
        key = (controller_node_id, parsed.tor_circ_id)
        existing_id = self._active_circ_keys.get(key)
        existing = self.circuits.get(existing_id) if existing_id else None

        # If Tor reused a numeric circuit ID after a previous one closed/failed, mint a new ONYX ID
        if existing is not None and existing.status in ("CLOSED", "FAILED") and parsed.status == "LAUNCHED":
            existing = None

        ctrl_node = self.nodes_by_id.get(controller_node_id)
        ctrl_name = ctrl_node.name if ctrl_node else controller_node_id
        resolved_path = [self.resolve_hop(h.fingerprint, h.nickname) for h in parsed.hops]
        path_sel = "directed" if key in self.directed_circ_keys else "default"

        if existing is None:
            circ_id = generate_prefixed_id("circ")
            created_at = ts
            built_at = ts if parsed.status == "BUILT" else None
            closed_at = ts if parsed.status in ("CLOSED", "FAILED") else None
            history = [{"status": parsed.status, "ts": ts.isoformat(), "reason": parsed.reason}]
            circ = TrackedCircuit(
                id=circ_id,
                deployment_id=self.deployment_id,
                controller_node_id=controller_node_id,
                controller_node_name=ctrl_name,
                tor_circ_id=parsed.tor_circ_id,
                status=parsed.status,
                purpose=parsed.purpose,
                hs_state=parsed.hs_state,
                rend_query=parsed.rend_query,
                path=resolved_path,
                build_flags=list(parsed.build_flags),
                path_selection=path_sel,
                build_time_ms=None,
                bytes_read=0,
                bytes_written=0,
                status_history=history,
                created_at=created_at,
                built_at=built_at,
                closed_at=closed_at,
                reason=parsed.reason,
                remote_reason=parsed.remote_reason,
                hop_link_conditions=self._compute_hop_link_conditions(controller_node_id, resolved_path),
            )
            self.circuits[circ_id] = circ
            self._active_circ_keys[key] = circ_id
        else:
            circ = existing
            prev_status = circ.status
            circ.status = parsed.status
            if parsed.purpose:
                circ.purpose = parsed.purpose
            if parsed.hs_state:
                circ.hs_state = parsed.hs_state
            if parsed.rend_query:
                circ.rend_query = parsed.rend_query
            if resolved_path:
                circ.path = resolved_path
                circ.hop_link_conditions = self._compute_hop_link_conditions(
                    controller_node_id, resolved_path
                )
            if parsed.build_flags:
                circ.build_flags = list(parsed.build_flags)
            if key in self.directed_circ_keys:
                circ.path_selection = "directed"
            if parsed.reason:
                circ.reason = parsed.reason
            if parsed.remote_reason:
                circ.remote_reason = parsed.remote_reason
            if parsed.status == "BUILT" and circ.built_at is None:
                circ.built_at = ts
                circ.build_time_ms = round(max(0.0, (ts - circ.created_at).total_seconds() * 1000.0), 2)
            if parsed.status in ("CLOSED", "FAILED") and circ.closed_at is None:
                circ.closed_at = ts
            if prev_status != parsed.status or (parsed.hs_state and not circ.status_history):
                circ.status_history.append(
                    {"status": parsed.status, "ts": ts.isoformat(), "reason": parsed.reason}
                )

        intro_new = False
        rend_new = False
        if circ.path:
            terminal_node_id = circ.path[-1].get("node_id")
            if isinstance(terminal_node_id, str) and terminal_node_id:
                is_intro = (
                    circ.purpose == "HS_SERVICE_INTRO"
                    or (circ.hs_state or "").startswith("HSSI_")
                    or (circ.hs_state or "").startswith("HSCI_")
                )
                is_rend = (
                    circ.purpose in ("HS_CLIENT_REND", "HS_SERVICE_REND")
                    or (circ.hs_state or "").startswith("HSCR_")
                    or (circ.hs_state or "").startswith("HSSR_")
                )
                if is_intro and circ.status == "BUILT" and terminal_node_id not in self.intro_relay_node_ids:
                    self.intro_relay_node_ids.add(terminal_node_id)
                    intro_new = True
                if is_rend and circ.status == "BUILT" and terminal_node_id not in self.rend_relay_node_ids:
                    self.rend_relay_node_ids.add(terminal_node_id)
                    rend_new = True

        return circ, intro_new, rend_new

    def record_circ_bw(self, controller_node_id: str, tor_circ_id: str, read_b: int, written_b: int) -> None:
        circ_id = self._active_circ_keys.get((controller_node_id, tor_circ_id))
        if circ_id and circ_id in self.circuits:
            self.circuits[circ_id].bytes_read += max(0, read_b)
            self.circuits[circ_id].bytes_written += max(0, written_b)

    def record_daemon_bw(self, node_id: str, read_b: int, written_b: int) -> None:
        entry = self.daemon_bw.setdefault(
            node_id,
            {"bytes_read": 0, "bytes_written": 0, "last_read_bps": 0, "last_written_bps": 0},
        )
        entry["bytes_read"] += max(0, read_b)
        entry["bytes_written"] += max(0, written_b)
        entry["last_read_bps"] = max(0, read_b) * 8
        entry["last_written_bps"] = max(0, written_b) * 8

    def upsert_stream(
        self,
        controller_node_id: str,
        parsed: ParsedStream,
        *,
        now: datetime | None = None,
    ) -> TrackedStream:
        ts = now or datetime.now(UTC)
        key = (controller_node_id, parsed.tor_stream_id)
        existing_id = self._stream_keys.get(key)
        existing = self.streams.get(existing_id) if existing_id else None
        if existing is not None and existing.status in ("CLOSED", "FAILED") and parsed.status == "NEW":
            existing = None

        ctrl_node = self.nodes_by_id.get(controller_node_id)
        ctrl_name = ctrl_node.name if ctrl_node else controller_node_id
        circ_id = (
            self._active_circ_keys.get((controller_node_id, parsed.tor_circ_id))
            if parsed.tor_circ_id
            else None
        )

        if existing is None:
            stream_id = generate_prefixed_id("strm")
            strm = TrackedStream(
                id=stream_id,
                deployment_id=self.deployment_id,
                controller_node_id=controller_node_id,
                controller_node_name=ctrl_name,
                circuit_id=circ_id,
                tor_circ_id=parsed.tor_circ_id,
                tor_stream_id=parsed.tor_stream_id,
                target=parsed.target,
                purpose=parsed.purpose,
                status=parsed.status,
                reason=parsed.reason,
                created_at=ts,
                updated_at=ts,
                closed_at=ts if parsed.status in ("CLOSED", "FAILED") else None,
            )
            self.streams[stream_id] = strm
            self._stream_keys[key] = stream_id
            return strm

        existing.status = parsed.status
        if parsed.tor_circ_id:
            existing.tor_circ_id = parsed.tor_circ_id
            existing.circuit_id = circ_id or existing.circuit_id
        if parsed.target:
            existing.target = parsed.target
        if parsed.purpose:
            existing.purpose = parsed.purpose
        if parsed.reason:
            existing.reason = parsed.reason
        existing.updated_at = ts
        if parsed.status in ("CLOSED", "FAILED") and existing.closed_at is None:
            existing.closed_at = ts
        return existing

    def upsert_orconn(
        self,
        node_id: str,
        parsed: ParsedOrconn,
        *,
        now: datetime | None = None,
    ) -> TrackedOrconn:
        ts = now or datetime.now(UTC)
        node = self.nodes_by_id.get(node_id)
        node_name = node.name if node else node_id
        peer_node_id = self.fp_to_node_id.get(parsed.fingerprint.upper()) if parsed.fingerprint else None
        peer_node = self.nodes_by_id.get(peer_node_id) if peer_node_id else None

        rec = TrackedOrconn(
            deployment_id=self.deployment_id,
            node_id=node_id,
            node_name=node_name,
            target=parsed.target,
            peer_fingerprint=parsed.fingerprint,
            peer_node_id=peer_node_id,
            peer_node_name=peer_node.name if peer_node else parsed.nickname,
            status=parsed.status,
            reason=parsed.reason,
            ncircs=parsed.ncircs,
            conn_id=parsed.conn_id,
            updated_at=ts,
        )
        self.orconns[(node_id, parsed.target)] = rec
        return rec

    def record_hs_desc(self, node_id: str, parsed: ParsedHsDesc, *, now: datetime | None = None) -> None:
        ts = now or datetime.now(UTC)
        node = self.nodes_by_id.get(node_id)
        hsdir_node_id = (
            self.fp_to_node_id.get(parsed.hsdir_fingerprint.upper()) if parsed.hsdir_fingerprint else None
        )
        hsdir_node = self.nodes_by_id.get(hsdir_node_id) if hsdir_node_id else None
        self.hs_desc_events.append(
            {
                "timestamp": ts.isoformat(),
                "node_id": node_id,
                "node_name": node.name if node else node_id,
                "action": parsed.action,
                "address": parsed.address,
                "hsdir_fingerprint": parsed.hsdir_fingerprint,
                "hsdir_node_id": hsdir_node_id,
                "hsdir_node_name": hsdir_node.name if hsdir_node else parsed.hsdir_nickname,
                "reason": parsed.reason,
            }
        )
        if len(self.hs_desc_events) > 200:
            self.hs_desc_events = self.hs_desc_events[-200:]

    def infer_rendezvous_joins(self, *, max_delta_s: float = 30.0) -> list[InferredRendezvousJoin]:
        """Infer client<->service onion-service rendezvous joins (TOR_INFRASTRUCTURE.md §5).

        Matches client `HS_CLIENT_REND` circuits and service `HS_SERVICE_REND` circuits that share
        the exact same rendezvous point relay fingerprint within `max_delta_s`. Always labelled
        `mode='inferred'` because Tor never exposes the peer-side circuit ID to either endpoint.
        """
        client_rends = [
            c
            for c in self.circuits.values()
            if c.path
            and (c.purpose == "HS_CLIENT_REND" or (c.hs_state or "").startswith("HSCR_"))
        ]
        service_rends = [
            c
            for c in self.circuits.values()
            if c.path
            and (c.purpose == "HS_SERVICE_REND" or (c.hs_state or "").startswith("HSSR_"))
        ]

        joins: list[InferredRendezvousJoin] = []
        for c_circ in client_rends:
            c_rp = c_circ.path[-1]
            c_fp = str(c_rp.get("fingerprint", "")).upper()
            if not c_fp:
                continue
            c_ts = c_circ.built_at or c_circ.created_at
            for s_circ in service_rends:
                s_rp = s_circ.path[-1]
                s_fp = str(s_rp.get("fingerprint", "")).upper()
                if s_fp != c_fp:
                    continue
                s_ts = s_circ.built_at or s_circ.created_at
                delta_s = abs((c_ts - s_ts).total_seconds())
                if delta_s <= max_delta_s:
                    joins.append(
                        InferredRendezvousJoin(
                            client_circuit_id=c_circ.id,
                            service_circuit_id=s_circ.id,
                            client_node_id=c_circ.controller_node_id,
                            client_node_name=c_circ.controller_node_name,
                            service_node_id=s_circ.controller_node_id,
                            service_node_name=s_circ.controller_node_name,
                            rendezvous_fingerprint=c_fp,
                            rendezvous_node_id=c_rp.get("node_id"),
                            rendezvous_node_name=str(c_rp.get("node_name", "unknown relay")),
                            timestamp_delta_ms=round(delta_s * 1000.0, 2),
                            onion_query=c_circ.rend_query or s_circ.rend_query,
                        )
                    )
        return joins
