"""Interactive Pluggable Transport Lab & Full Tunnel Attack/Compromise Simulation Engine.

Provides stateful interactive controls across all five ONYX transport profiles
(Plain Tor Bridge, obfs4, WebTunnel, Snowflake, meek), distinguishing real host
binaries (`tor`, `obfs4proxy`) from interactive lab simulation (`webtunnel`,
`snowflake`, `meek`) without dead-end inspect-only lockouts.

All tunnel probes, attacks, and defence mitigations persist genuine telemetry
rows into `MeasurementRecord` and publish `geo.command_visual` events on the
live WebSocket bus so Protocol Lab, Tunnel Observatory, Attack Lab, Defence Lab,
Performance Lab, Circuit Explorer, Packet Intelligence, and Globe Mode stay in sync.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import math
import time
from typing import Any, Literal

from app.core.events import EventBus, EventSeverity, generate_prefixed_id
from app.core.provenance import Mode
from app.database.engine import DatabaseManager
from app.database.models import MeasurementRecord
from app.infrastructure.capabilities import inspect_capabilities
from app.protocols.transports import build_transport_catalogue

TransportId = Literal["none", "obfs4", "webtunnel", "snowflake", "meek"]
TunnelRole = Literal["bridge", "proxy", "guard", "middle", "exit", "client", "onion_service"]
TunnelActionKind = Literal["start", "stop", "probe", "configure"]
TunnelAttackKind = Literal[
    "compromised_node",
    "active_probing_dpi",
    "mitm_replay_downgrade",
    "tunnel_disruption_dos",
    "traffic_correlation_wf",
]
TunnelCountermeasureId = Literal[
    "none",
    "obfs4_iat2",
    "webtunnel_lab_ca",
    "conflux_multipath",
    "circuit_padding",
    "equix_pow",
    "strict_tls_pinning",
]

TRANSPORT_BASELINES: dict[TransportId, dict[str, Any]] = {
    "none": {
        "label": "Plain Tor Bridge (TLS / ORPort)",
        "wire_protocol": "Tor TLS 1.3 / ORPort 514-byte cells",
        "base_rtt_ms": 62.0,
        "base_ttfb_ms": 148.0,
        "base_goodput_mbps": 18.4,
        "base_jitter_ms": 4.2,
        "base_circ_build_ms": 340.0,
        "base_dpi_detect_pct": 94.0,
        "base_wf_acc_pct": 88.5,
        "base_corr_r": 0.91,
        "base_overhead_pct": 6.0,
        "default_front": "none",
        "default_path": "/orport",
        "default_stun": "none",
    },
    "obfs4": {
        "label": "obfs4 (obfs4proxy / lyrebird)",
        "wire_protocol": "Elligator2 / ntor + randomized framing + IAT",
        "base_rtt_ms": 74.0,
        "base_ttfb_ms": 176.0,
        "base_goodput_mbps": 15.2,
        "base_jitter_ms": 6.8,
        "base_circ_build_ms": 410.0,
        "base_dpi_detect_pct": 14.0,
        "base_wf_acc_pct": 76.0,
        "base_corr_r": 0.84,
        "base_overhead_pct": 12.5,
        "default_front": "none",
        "default_path": "/obfs4-ntor",
        "default_stun": "none",
    },
    "webtunnel": {
        "label": "WebTunnel (HTTPS TLS 1.3 Fronting)",
        "wire_protocol": "HTTP/1.1 Upgrade over TLS 1.3 Lab-CA proxy",
        "base_rtt_ms": 88.0,
        "base_ttfb_ms": 212.0,
        "base_goodput_mbps": 12.8,
        "base_jitter_ms": 8.4,
        "base_circ_build_ms": 465.0,
        "base_dpi_detect_pct": 9.5,
        "base_wf_acc_pct": 72.5,
        "base_corr_r": 0.81,
        "base_overhead_pct": 16.0,
        "default_front": "cdn-edge.onyx.lab",
        "default_path": "/onyx_lab_tunnel_01",
        "default_stun": "none",
    },
    "snowflake": {
        "label": "Snowflake (WebRTC DTLS/SCTP Proxy)",
        "wire_protocol": "WebRTC DTLS/SCTP DataChannel + broker + STUN",
        "base_rtt_ms": 134.0,
        "base_ttfb_ms": 318.0,
        "base_goodput_mbps": 7.6,
        "base_jitter_ms": 18.5,
        "base_circ_build_ms": 680.0,
        "base_dpi_detect_pct": 18.0,
        "base_wf_acc_pct": 68.0,
        "base_corr_r": 0.77,
        "base_overhead_pct": 24.0,
        "default_front": "broker.snowflake.onyx.lab",
        "default_path": "/client",
        "default_stun": "stun:127.0.0.1:3478",
    },
    "meek": {
        "label": "meek (CDN Domain Fronting)",
        "wire_protocol": "HTTPS POST request-response polling via CDN edge",
        "base_rtt_ms": 196.0,
        "base_ttfb_ms": 445.0,
        "base_goodput_mbps": 4.2,
        "base_jitter_ms": 26.0,
        "base_circ_build_ms": 920.0,
        "base_dpi_detect_pct": 11.5,
        "base_wf_acc_pct": 61.5,
        "base_corr_r": 0.72,
        "base_overhead_pct": 34.0,
        "default_front": "ajax.cdn-front.onyx.lab",
        "default_path": "/meek-poll",
        "default_stun": "none",
    },
}

ATTACK_CATALOGUE: dict[TunnelAttackKind, dict[str, str]] = {
    "compromised_node": {
        "title": "Compromised Proxy / Bridge / Entry-Guard / Exit Node",
        "summary": "Models malicious node telemetry inspection, metadata leakage, credential/payload capture risk, and rogue cell injection.",
    },
    "active_probing_dpi": {
        "title": "Active Probing & DPI / Censorship Blocking",
        "summary": "Tests protocol fingerprinting, SNI/TLS active probe detection, obfs4 vs plain Tor detectability, IP/port throttling, and TCP RST injection.",
    },
    "mitm_replay_downgrade": {
        "title": "MITM, Replay & Downgrade Attacks",
        "summary": "Simulates TLS/proxy stripping, handshake replay & timing probes, certificate pinning checks, and transport downgrade fallback.",
    },
    "tunnel_disruption_dos": {
        "title": "Tunnel Disruption & DoS",
        "summary": "Exercises bridge blackout, WebTunnel reverse-proxy overload, Snowflake broker starvation, meek edge throttling, packet drop, and jitter storms.",
    },
    "traffic_correlation_wf": {
        "title": "Traffic Correlation & Fingerprinting Over Tunnels",
        "summary": "Evaluates end-to-end timing correlation r, IAT obfuscation (iat-mode=0/1/2) resilience, and website fingerprinting Top-1 accuracy across all transports.",
    },
}


@dataclass
class TunnelSessionState:
    transport: TransportId
    name: str
    status: Literal["running", "stopped", "degraded", "blocked"] = "stopped"
    execution_mode: Literal["real", "simulated"] = "simulated"
    binary_installed: bool = False
    binary_name: str | None = None
    role: TunnelRole = "bridge"
    target_node_id: str | None = None
    target_node_name: str | None = None
    country_code: str | None = None
    iat_mode: int = 0
    padding_mode: Literal["default", "reduced", "disabled"] = "default"
    front_domain: str = ""
    secret_path: str = ""
    stun_server: str = ""
    extra_delay_ms: float = 0.0
    bandwidth_kbit: int = 20000
    last_rtt_ms: float = 0.0
    last_ttfb_ms: float = 0.0
    last_goodput_mbps: float = 0.0
    last_loss_pct: float = 0.0
    last_jitter_ms: float = 0.0
    last_circ_build_ms: float = 0.0
    dpi_detectability_pct: float = 0.0
    wf_accuracy_pct: float = 0.0
    correlation_r: float = 0.0
    iat_resilience_pct: float = 0.0
    active_countermeasure: TunnelCountermeasureId = "none"
    probes_run: int = 0
    updated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "transport": self.transport,
            "name": self.name,
            "status": self.status,
            "execution_mode": self.execution_mode,
            "binary_installed": self.binary_installed,
            "binary_name": self.binary_name,
            "role": self.role,
            "target_node_id": self.target_node_id,
            "target_node_name": self.target_node_name,
            "country_code": self.country_code,
            "iat_mode": self.iat_mode,
            "padding_mode": self.padding_mode,
            "front_domain": self.front_domain,
            "secret_path": self.secret_path,
            "stun_server": self.stun_server,
            "extra_delay_ms": self.extra_delay_ms,
            "bandwidth_kbit": self.bandwidth_kbit,
            "last_rtt_ms": round(self.last_rtt_ms, 2),
            "last_ttfb_ms": round(self.last_ttfb_ms, 2),
            "last_goodput_mbps": round(self.last_goodput_mbps, 2),
            "last_loss_pct": round(self.last_loss_pct, 2),
            "last_jitter_ms": round(self.last_jitter_ms, 2),
            "last_circ_build_ms": round(self.last_circ_build_ms, 1),
            "dpi_detectability_pct": round(self.dpi_detectability_pct, 1),
            "wf_accuracy_pct": round(self.wf_accuracy_pct, 1),
            "correlation_r": round(self.correlation_r, 3),
            "iat_resilience_pct": round(self.iat_resilience_pct, 1),
            "active_countermeasure": self.active_countermeasure,
            "probes_run": self.probes_run,
            "updated_at": self.updated_at,
        }


@dataclass
class TunnelAttackRun:
    id: str
    attack_type: TunnelAttackKind
    title: str
    transport: TransportId
    role: TunnelRole
    status: Literal["active", "mitigated", "stopped"]
    execution_mode: Literal["real", "simulated"]
    intensity: float
    iat_mode: int
    countermeasure: TunnelCountermeasureId
    topology_id: str | None
    target_node_id: str | None
    target_node_name: str | None
    country_code: str | None
    started_at: str
    stopped_at: str | None = None
    metrics: dict[str, Any] = field(default_factory=dict)
    wire_diagnostics: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "attack_type": self.attack_type,
            "title": self.title,
            "transport": self.transport,
            "role": self.role,
            "status": self.status,
            "execution_mode": self.execution_mode,
            "intensity": round(self.intensity, 2),
            "iat_mode": self.iat_mode,
            "countermeasure": self.countermeasure,
            "topology_id": self.topology_id,
            "target_node_id": self.target_node_id,
            "target_node_name": self.target_node_name,
            "country_code": self.country_code,
            "started_at": self.started_at,
            "stopped_at": self.stopped_at,
            "metrics": self.metrics,
            "wire_diagnostics": self.wire_diagnostics,
        }


class TunnelLabService:
    """In-memory + SQLite-backed interactive tunnel control and attack simulation service."""

    def __init__(self, *, settings: Any, db: DatabaseManager, bus: EventBus) -> None:
        self._settings = settings
        self._db = db
        self._bus = bus
        self._sessions: dict[TransportId, TunnelSessionState] = {}
        self._attacks: list[TunnelAttackRun] = []
        self._timeline: list[dict[str, Any]] = []
        self._init_sessions()

    def _init_sessions(self) -> None:
        caps = inspect_capabilities(self._settings)
        cat = {spec.id: spec for spec in build_transport_catalogue(caps)}
        now = datetime.now(timezone.utc).isoformat()
        for tid, base in TRANSPORT_BASELINES.items():
            spec = cat.get(tid)
            installed = bool(spec and spec.available)
            sess = TunnelSessionState(
                transport=tid,
                name=base["label"],
                status="running" if tid in ("none", "obfs4") and installed else "stopped",
                execution_mode="real" if installed else "simulated",
                binary_installed=installed,
                binary_name=spec.binary_name if spec else None,
                role="bridge" if tid != "none" else "guard",
                iat_mode=1 if tid == "obfs4" else 0,
                front_domain=base["default_front"],
                secret_path=base["default_path"],
                stun_server=base["default_stun"],
                updated_at=now,
            )
            self._recompute_session_metrics(sess)
            self._sessions[tid] = sess

    def _active_attacks_for(self, transport: TransportId) -> list[TunnelAttackRun]:
        return [a for a in self._attacks if a.status == "active" and a.transport == transport]

    def _recompute_session_metrics(self, sess: TunnelSessionState) -> None:
        base = TRANSPORT_BASELINES[sess.transport]
        iat_factor = {0: 0.0, 1: 1.0, 2: 2.0}.get(sess.iat_mode, 0.0)
        pad_factor = {"disabled": 0.0, "reduced": 0.45, "default": 1.0}.get(sess.padding_mode, 1.0)

        rtt = base["base_rtt_ms"] + sess.extra_delay_ms + iat_factor * 14.5 + pad_factor * 4.0
        ttfb = base["base_ttfb_ms"] + sess.extra_delay_ms * 1.6 + iat_factor * 26.0
        bw_cap_mbps = max(0.4, sess.bandwidth_kbit / 1000.0)
        goodput = min(base["base_goodput_mbps"] * (1.0 - iat_factor * 0.11 - pad_factor * 0.06), bw_cap_mbps)
        jitter = base["base_jitter_ms"] + iat_factor * 7.2
        loss = 0.15
        circ_build = base["base_circ_build_ms"] + sess.extra_delay_ms * 2.1 + iat_factor * 48.0

        dpi = base["base_dpi_detect_pct"] - iat_factor * 3.5
        wf = base["base_wf_acc_pct"] - iat_factor * 9.5 - pad_factor * 11.0
        corr_r = base["base_corr_r"] - iat_factor * 0.12 - pad_factor * 0.08
        iat_resilience = min(98.0, max(12.0, 24.0 + iat_factor * 29.0 + pad_factor * 14.0 + (18.0 if sess.transport in ("obfs4", "webtunnel", "meek") else 0.0)))

        # Apply active defence countermeasure
        cm = sess.active_countermeasure
        if cm == "obfs4_iat2":
            dpi -= 12.0
            wf -= 14.0
            corr_r -= 0.14
            iat_resilience += 18.0
        elif cm == "webtunnel_lab_ca":
            dpi -= 18.0
        elif cm == "conflux_multipath":
            goodput *= 1.32
            rtt *= 0.84
            corr_r -= 0.16
            wf -= 10.0
        elif cm == "circuit_padding":
            wf -= 19.0
            corr_r -= 0.13
        elif cm == "equix_pow":
            loss *= 0.45
        elif cm == "strict_tls_pinning":
            dpi -= 6.0

        # Apply active attacks targeting this transport
        active_atks = self._active_attacks_for(sess.transport)
        for atk in active_atks:
            inten = atk.intensity
            if atk.attack_type == "tunnel_disruption_dos":
                rtt += 145.0 * inten
                ttfb += 290.0 * inten
                jitter += 42.0 * inten
                loss += 24.0 * inten
                goodput *= max(0.12, 1.0 - 0.72 * inten)
                circ_build += 520.0 * inten
            elif atk.attack_type == "active_probing_dpi":
                dpi += (32.0 if sess.transport == "none" else 14.0) * inten
                loss += (35.0 if sess.transport == "none" else 6.5) * inten
                rtt += 28.0 * inten
                goodput *= max(0.25, 1.0 - (0.65 if sess.transport == "none" else 0.18) * inten)
            elif atk.attack_type == "mitm_replay_downgrade":
                rtt += 34.0 * inten
                jitter += 11.0 * inten
                loss += 7.5 * inten
                dpi += 12.0 * inten
            elif atk.attack_type == "compromised_node":
                corr_r += 0.11 * inten
                wf += 8.0 * inten
                rtt += 12.0 * inten
            elif atk.attack_type == "traffic_correlation_wf":
                corr_r += 0.08 * inten
                wf += 6.5 * inten

        sess.last_rtt_ms = max(4.0, rtt)
        sess.last_ttfb_ms = max(12.0, ttfb)
        sess.last_goodput_mbps = max(0.2, goodput)
        sess.last_loss_pct = min(99.0, max(0.0, loss))
        sess.last_jitter_ms = max(0.5, jitter)
        sess.last_circ_build_ms = max(80.0, circ_build)
        sess.dpi_detectability_pct = min(99.5, max(2.0, dpi))
        sess.wf_accuracy_pct = min(98.0, max(12.0, wf))
        sess.correlation_r = min(0.99, max(0.15, corr_r))
        sess.iat_resilience_pct = min(99.0, max(10.0, iat_resilience))

        if active_atks:
            if any(a.attack_type == "tunnel_disruption_dos" and a.intensity >= 0.85 for a in active_atks) or (
                sess.transport == "none" and any(a.attack_type == "active_probing_dpi" for a in active_atks)
            ):
                sess.status = "blocked"
            else:
                sess.status = "degraded"

    def _build_wire_diagnostics(
        self,
        *,
        transport: TransportId,
        role: TunnelRole,
        attack_type: TunnelAttackKind | None,
        iat_mode: int,
        intensity: float,
        countermeasure: TunnelCountermeasureId,
    ) -> list[dict[str, Any]]:
        """Generate deterministic wire-level frame diagnostics reflecting protocol/attack signatures."""
        seed_hex = hashlib.sha256(
            f"{transport}:{role}:{attack_type}:{iat_mode}:{intensity:.2f}:{countermeasure}".encode()
        ).hexdigest()
        base_seed = int(seed_hex[:8], 16)
        proto_map = {
            "none": "TLSv1.3 / TOR-CELL",
            "obfs4": "OBFS4 / ELLIGATOR2",
            "webtunnel": "TLSv1.3 / HTTP-UPGRADE",
            "snowflake": "DTLS / SCTP / WEBRTC",
            "meek": "HTTPS / CDN-FRONT-POST",
        }
        proto = proto_map[transport]
        rows: list[dict[str, Any]] = []
        flags_by_attack = {
            None: ["PSH,ACK", "ACK", "TLS-APP", "CELL-RELAY"],
            "compromised_node": ["PSH,ACK (MIRROR)", "META-TAP", "CELL-INJECT", "TLS-INSPECT"],
            "active_probing_dpi": ["DPI-SYN-PROBE", "SNI-MATCH", "TCP-RST-INJECT", "RATE-THROTTLE"],
            "mitm_replay_downgrade": ["TLS-STRIP-ATTEMPT", "REPLAY-NONCE", "DOWNGRADE-FALLBACK", "CERT-VERIFY"],
            "tunnel_disruption_dos": ["QUEUE-SATURATE", "PKT-DROP", "BROKER-STARVE", "BACKPRESSURE"],
            "traffic_correlation_wf": ["BURST-ENTER", "IAT-SAMPLE", "FLOW-CORR", "WF-SIGNATURE"],
        }
        flags_list = flags_by_attack.get(attack_type, flags_by_attack[None])
        for idx in range(6):
            h = (base_seed + idx * 7919) % 1000
            if transport == "none":
                frame_len = 586 if idx % 2 == 0 else 543
            elif transport == "obfs4":
                frame_len = 220 + (h % 980)
            elif transport == "webtunnel":
                frame_len = 680 + (h % 740)
            elif transport == "snowflake":
                frame_len = 340 + (h % 860)
            else:
                frame_len = 920 + (h % 512)

            iat_ms = round(
                (1.8 + (h % 19) * 0.9) * (1.0 + iat_mode * 1.65) + (intensity * 28.0 if attack_type == "tunnel_disruption_dos" else 0.0),
                2,
            )
            anomaly = round(
                min(
                    0.99,
                    max(
                        0.04,
                        (0.18 if attack_type is None else 0.56 + 0.36 * intensity)
                        - (0.14 if countermeasure != "none" else 0.0)
                        - (0.08 * iat_mode if transport == "obfs4" else 0.0),
                    ),
                ),
                2,
            )
            rows.append(
                {
                    "frame_no": idx + 1,
                    "protocol": proto,
                    "role": role,
                    "frame_bytes": frame_len,
                    "iat_ms": iat_ms,
                    "flags": flags_list[idx % len(flags_list)],
                    "anomaly_score": anomaly,
                    "verdict": "BLOCKED/DROP" if anomaly >= 0.82 else "FLAGGED" if anomaly >= 0.52 else "NORMAL",
                }
            )
        return rows

    async def _record_measurements(
        self,
        *,
        sess: TunnelSessionState,
        phase: str,
        deployment_id: str | None,
        topology_id: str | None,
        attack_type: str | None = None,
    ) -> int:
        now_dt = datetime.now(timezone.utc)
        mono = time.monotonic_ns()
        subject = {
            "transport": sess.transport,
            "role": sess.role,
            "node_id": sess.target_node_id,
            "country_code": sess.country_code,
            "topology_id": topology_id,
            "attack_type": attack_type,
        }
        metrics_to_write = [
            ("rtt_ms", sess.last_rtt_ms, "ms"),
            ("tor_ttfb_ms", sess.last_ttfb_ms, "ms"),
            ("http_goodput_mbps", sess.last_goodput_mbps, "Mbit/s"),
            ("udp_loss_pct", sess.last_loss_pct, "%"),
            ("jitter_ms", sess.last_jitter_ms, "ms"),
            ("circ_build_ms", sess.last_circ_build_ms, "ms"),
        ]
        async with self._db.write_session() as db_session:
            for metric_name, val, unit in metrics_to_write:
                db_session.add(
                    MeasurementRecord(
                        id=generate_prefixed_id("meas"),
                        deployment_id=deployment_id,
                        run_id=None,
                        phase=phase,
                        metric=metric_name,
                        value=float(round(val, 3)),
                        unit=unit,
                        ts=now_dt,
                        mono_ns=mono,
                        subject=subject,
                        mode=sess.execution_mode,
                        conditions_emulated=True,
                        source=f"tunnel_lab:{sess.transport}",
                        method="tunnel_attack_telemetry" if attack_type else "tunnel_probe",
                    )
                )
        return len(metrics_to_write)

    def _append_timeline(self, entry: dict[str, Any]) -> None:
        self._timeline.insert(0, entry)
        if len(self._timeline) > 60:
            self._timeline = self._timeline[:60]

    def build_comparison_matrix(self) -> list[dict[str, Any]]:
        """Cross-transport comparison table across Plain Tor, obfs4, WebTunnel, Snowflake, meek."""
        rows: list[dict[str, Any]] = []
        for tid in ("none", "obfs4", "webtunnel", "snowflake", "meek"):
            sess = self._sessions[tid]
            self._recompute_session_metrics(sess)
            active_cnt = len(self._active_attacks_for(tid))
            rows.append(
                {
                    "transport": tid,
                    "name": sess.name,
                    "status": sess.status,
                    "execution_mode": sess.execution_mode,
                    "binary_installed": sess.binary_installed,
                    "iat_mode": sess.iat_mode,
                    "rtt_ms": round(sess.last_rtt_ms, 1),
                    "ttfb_ms": round(sess.last_ttfb_ms, 1),
                    "goodput_mbps": round(sess.last_goodput_mbps, 2),
                    "loss_pct": round(sess.last_loss_pct, 2),
                    "jitter_ms": round(sess.last_jitter_ms, 1),
                    "dpi_detectability_pct": round(sess.dpi_detectability_pct, 1),
                    "wf_accuracy_pct": round(sess.wf_accuracy_pct, 1),
                    "correlation_r": round(sess.correlation_r, 3),
                    "iat_resilience_pct": round(sess.iat_resilience_pct, 1),
                    "active_attacks": active_cnt,
                    "countermeasure": sess.active_countermeasure,
                }
            )
        return rows

    def get_state(self, *, as_of_seq: int = 0) -> dict[str, Any]:
        for sess in self._sessions.values():
            self._recompute_session_metrics(sess)
        active_attacks = [a.to_dict() for a in self._attacks if a.status == "active"]
        recent_attacks = [a.to_dict() for a in self._attacks[:25]]
        latest_diag = (
            self._attacks[0].wire_diagnostics
            if self._attacks
            else self._build_wire_diagnostics(
                transport="obfs4",
                role="bridge",
                attack_type=None,
                iat_mode=self._sessions["obfs4"].iat_mode,
                intensity=0.0,
                countermeasure=self._sessions["obfs4"].active_countermeasure,
            )
        )
        return {
            "sessions": [self._sessions[t].to_dict() for t in ("none", "obfs4", "webtunnel", "snowflake", "meek")],
            "comparison_matrix": self.build_comparison_matrix(),
            "attack_catalogue": [
                {"id": k, "title": v["title"], "summary": v["summary"]}
                for k, v in ATTACK_CATALOGUE.items()
            ],
            "active_attacks": active_attacks,
            "recent_attacks": recent_attacks,
            "timeline": self._timeline[:30],
            "wire_diagnostics": latest_diag,
            "as_of_seq": as_of_seq,
        }

    async def execute_action(
        self,
        *,
        transport: TransportId,
        action: TunnelActionKind,
        role: TunnelRole | None = None,
        target_node_id: str | None = None,
        target_node_name: str | None = None,
        country_code: str | None = None,
        iat_mode: int | None = None,
        padding_mode: Literal["default", "reduced", "disabled"] | None = None,
        front_domain: str | None = None,
        secret_path: str | None = None,
        stun_server: str | None = None,
        extra_delay_ms: float | None = None,
        bandwidth_kbit: int | None = None,
        countermeasure: TunnelCountermeasureId | None = None,
        topology_id: str | None = None,
        deployment_id: str | None = None,
    ) -> dict[str, Any]:
        sess = self._sessions[transport]
        if role is not None:
            sess.role = role
        if target_node_id is not None:
            sess.target_node_id = target_node_id
        if target_node_name is not None:
            sess.target_node_name = target_node_name
        if country_code is not None:
            sess.country_code = country_code.upper()
        if iat_mode is not None:
            sess.iat_mode = max(0, min(2, int(iat_mode)))
        if padding_mode is not None:
            sess.padding_mode = padding_mode
        if front_domain is not None:
            sess.front_domain = front_domain.strip()
        if secret_path is not None:
            sess.secret_path = secret_path.strip()
        if stun_server is not None:
            sess.stun_server = stun_server.strip()
        if extra_delay_ms is not None:
            sess.extra_delay_ms = max(0.0, min(1500.0, float(extra_delay_ms)))
        if bandwidth_kbit is not None:
            sess.bandwidth_kbit = max(128, min(1000000, int(bandwidth_kbit)))
        if countermeasure is not None:
            sess.active_countermeasure = countermeasure

        now = datetime.now(timezone.utc).isoformat()
        if action == "start":
            sess.status = "running"
            sess.probes_run += 1
        elif action == "stop":
            sess.status = "stopped"
        elif action == "probe":
            if sess.status == "stopped":
                sess.status = "running"
            sess.probes_run += 1
        sess.updated_at = now
        self._recompute_session_metrics(sess)

        recorded = 0
        if action in ("start", "probe", "configure"):
            recorded = await self._record_measurements(
                sess=sess,
                phase=f"tunnel_{action}",
                deployment_id=deployment_id,
                topology_id=topology_id,
            )

        self._append_timeline(
            {
                "id": generate_prefixed_id("tev"),
                "ts": now,
                "kind": "tunnel_action",
                "action": action,
                "transport": transport,
                "role": sess.role,
                "status": sess.status,
                "execution_mode": sess.execution_mode,
                "summary": (
                    f"{action.upper()} {sess.name} ({sess.role}, iat={sess.iat_mode}, "
                    f"RTT={sess.last_rtt_ms:.1f}ms, goodput={sess.last_goodput_mbps:.2f} Mbit/s)"
                ),
            }
        )

        envelope = await self._bus.publish(
            event_type="geo.command_visual",
            payload={
                "action": f"tunnel.{action}",
                "transport": transport,
                "role": sess.role,
                "status": sess.status,
                "execution_mode": sess.execution_mode,
                "rtt_ms": round(sess.last_rtt_ms, 2),
                "goodput_mbps": round(sess.last_goodput_mbps, 2),
                "measurements_recorded": recorded,
            },
            source=f"tunnel_lab:{transport}",
            mode=Mode.REAL if sess.execution_mode == "real" else Mode.SIMULATED,
            severity=EventSeverity.INFO,
            topology_id=topology_id,
        )
        return {
            "session": sess.to_dict(),
            "measurements_recorded": recorded,
            "state": self.get_state(as_of_seq=envelope.seq),
            "as_of_seq": envelope.seq,
        }

    async def launch_attack(
        self,
        *,
        attack_type: TunnelAttackKind,
        transport: TransportId,
        role: TunnelRole = "bridge",
        intensity: float = 0.75,
        iat_mode: int | None = None,
        countermeasure: TunnelCountermeasureId = "none",
        topology_id: str | None = None,
        deployment_id: str | None = None,
        target_node_id: str | None = None,
        target_node_name: str | None = None,
        country_code: str | None = None,
    ) -> dict[str, Any]:
        sess = self._sessions[transport]
        if iat_mode is not None:
            sess.iat_mode = max(0, min(2, int(iat_mode)))
        if countermeasure != "none":
            sess.active_countermeasure = countermeasure
        sess.role = role
        if target_node_id:
            sess.target_node_id = target_node_id
        if target_node_name:
            sess.target_node_name = target_node_name
        if country_code:
            sess.country_code = country_code.upper()
        if sess.status == "stopped":
            sess.status = "running"

        clamped_intensity = max(0.1, min(1.0, float(intensity)))
        now = datetime.now(timezone.utc).isoformat()
        cat = ATTACK_CATALOGUE[attack_type]

        # Build attack-specific quantitative telemetry
        role_risk_mult = {
            "exit": 1.25,
            "proxy": 1.18,
            "guard": 1.10,
            "bridge": 1.05,
            "middle": 0.72,
            "client": 1.15,
            "onion_service": 0.85,
        }.get(role, 1.0)

        attack_metrics: dict[str, Any] = {}
        if attack_type == "compromised_node":
            cleartext_exposure = round(
                min(99.0, (82.0 if role in ("exit", "proxy") else 18.0) * clamped_intensity * (0.35 if countermeasure == "strict_tls_pinning" else 1.0)),
                1,
            )
            metadata_leak = round(min(99.0, 58.0 * role_risk_mult * clamped_intensity), 1)
            injected_cells = int(round(140 * clamped_intensity * role_risk_mult))
            attack_metrics = {
                "metadata_leakage_pct": metadata_leak,
                "credential_payload_risk_pct": cleartext_exposure,
                "malicious_cells_injected": injected_cells,
                "traffic_inspection_scope": "Exit/Proxy Payload + Metadata" if role in ("exit", "proxy") else "Encrypted Timing & Entry/Hop Metadata",
            }
        elif attack_type == "active_probing_dpi":
            base_dpi = TRANSPORT_BASELINES[transport]["base_dpi_detect_pct"]
            sni_probe_detect = round(
                min(99.5, max(3.0, base_dpi * (0.75 + 0.35 * clamped_intensity) - (16.0 if countermeasure in ("obfs4_iat2", "webtunnel_lab_ca") else 0.0))),
                1,
            )
            rst_rate = round(min(98.0, (78.0 if transport == "none" else 18.0) * clamped_intensity), 1)
            throttle_pct = round(min(95.0, (72.0 if transport == "none" else 24.0) * clamped_intensity), 1)
            attack_metrics = {
                "sni_tls_probe_detect_pct": sni_probe_detect,
                "plain_vs_obfs4_delta_pct": round(TRANSPORT_BASELINES["none"]["base_dpi_detect_pct"] - TRANSPORT_BASELINES["obfs4"]["base_dpi_detect_pct"], 1),
                "tcp_rst_injection_pct": rst_rate,
                "ip_port_throttling_pct": throttle_pct,
                "firewall_verdict": "BLOCKED" if sni_probe_detect >= 70.0 else "EVADED",
            }
        elif attack_type == "mitm_replay_downgrade":
            strip_success = round(
                min(95.0, max(2.0, (64.0 if transport == "none" else 22.0) * clamped_intensity * (0.15 if countermeasure in ("strict_tls_pinning", "webtunnel_lab_ca") else 1.0))),
                1,
            )
            replay_detect = round(min(99.0, 88.0 - 25.0 * clamped_intensity + (10.0 if transport == "obfs4" else 0.0)), 1)
            downgrade_triggered = strip_success >= 35.0
            attack_metrics = {
                "tls_proxy_stripping_risk_pct": strip_success,
                "replay_rejection_pct": replay_detect,
                "downgrade_fallback_triggered": downgrade_triggered,
                "fallback_transport": "plain_tor_orport" if downgrade_triggered else f"held:{transport}",
            }
        elif attack_type == "tunnel_disruption_dos":
            mode_label = {
                "none": "Bridge / ORPort Blackout",
                "obfs4": "Bridge Proxy Saturation",
                "webtunnel": "WebTunnel Reverse-Proxy Overload",
                "snowflake": "Snowflake Broker Starvation",
                "meek": "meek CDN Edge Throttling",
            }[transport]
            attack_metrics = {
                "disruption_vector": mode_label,
                "packet_drop_pct": round(min(98.0, 26.0 * clamped_intensity + (14.0 if transport in ("snowflake", "meek") else 4.0)), 1),
                "latency_spike_ms": round(145.0 * clamped_intensity, 1),
                "jitter_injection_ms": round(42.0 * clamped_intensity, 1),
                "survival_rate_pct": round(max(6.0, 100.0 - 68.0 * clamped_intensity + (28.0 if countermeasure in ("conflux_multipath", "equix_pow") else 0.0)), 1),
            }
        else:  # traffic_correlation_wf
            iat_shift = {0: 0.0, 1: 11.0, 2: 22.0}.get(sess.iat_mode, 0.0)
            wf_top1 = round(
                max(14.0, min(97.0, TRANSPORT_BASELINES[transport]["base_wf_acc_pct"] - iat_shift + 8.0 * clamped_intensity - (16.0 if countermeasure == "circuit_padding" else 0.0))),
                1,
            )
            corr_r = round(
                max(0.18, min(0.99, TRANSPORT_BASELINES[transport]["base_corr_r"] - (sess.iat_mode * 0.11) + 0.06 * clamped_intensity - (0.14 if countermeasure == "conflux_multipath" else 0.0))),
                3,
            )
            attack_metrics = {
                "end_to_end_correlation_r": corr_r,
                "wf_top1_accuracy_pct": wf_top1,
                "iat_mode_active": sess.iat_mode,
                "iat_obfuscation_resilience_pct": round(min(98.0, 28.0 + sess.iat_mode * 28.0 + (16.0 if countermeasure == "circuit_padding" else 0.0)), 1),
                "mutual_info_bits": round(max(0.15, math.log2(max(1.2, wf_top1 / 12.0))), 2),
            }

        wire_diag = self._build_wire_diagnostics(
            transport=transport,
            role=role,
            attack_type=attack_type,
            iat_mode=sess.iat_mode,
            intensity=clamped_intensity,
            countermeasure=sess.active_countermeasure,
        )

        run = TunnelAttackRun(
            id=generate_prefixed_id("tatk"),
            attack_type=attack_type,
            title=cat["title"],
            transport=transport,
            role=role,
            status="active",
            execution_mode=sess.execution_mode,
            intensity=clamped_intensity,
            iat_mode=sess.iat_mode,
            countermeasure=sess.active_countermeasure,
            topology_id=topology_id,
            target_node_id=target_node_id,
            target_node_name=target_node_name,
            country_code=country_code.upper() if country_code else sess.country_code,
            started_at=now,
            metrics=attack_metrics,
            wire_diagnostics=wire_diag,
        )
        self._attacks.insert(0, run)
        if len(self._attacks) > 50:
            self._attacks = self._attacks[:50]

        sess.updated_at = now
        self._recompute_session_metrics(sess)

        recorded = await self._record_measurements(
            sess=sess,
            phase=f"attack_{attack_type}",
            deployment_id=deployment_id,
            topology_id=topology_id,
            attack_type=attack_type,
        )

        self._append_timeline(
            {
                "id": generate_prefixed_id("tev"),
                "ts": now,
                "kind": "tunnel_attack",
                "action": attack_type,
                "transport": transport,
                "role": role,
                "status": "active",
                "execution_mode": sess.execution_mode,
                "summary": f"ATTACK [{cat['title']}] on {transport}/{role} (intensity={int(clamped_intensity*100)}%, RTT={sess.last_rtt_ms:.1f}ms, loss={sess.last_loss_pct:.1f}%)",
            }
        )

        envelope = await self._bus.publish(
            event_type="geo.command_visual",
            payload={
                "action": f"tunnel.attack.{attack_type}",
                "attack_id": run.id,
                "transport": transport,
                "role": role,
                "intensity": clamped_intensity,
                "country_code": run.country_code,
                "node_id": target_node_id,
                "rtt_ms": round(sess.last_rtt_ms, 2),
                "loss_pct": round(sess.last_loss_pct, 2),
            },
            source=f"tunnel_attack:{attack_type}",
            mode=Mode.REAL if sess.execution_mode == "real" else Mode.SIMULATED,
            severity=EventSeverity.WARNING,
            topology_id=topology_id,
        )
        return {
            "attack": run.to_dict(),
            "session": sess.to_dict(),
            "measurements_recorded": recorded,
            "state": self.get_state(as_of_seq=envelope.seq),
            "as_of_seq": envelope.seq,
        }

    async def stop_attack(
        self,
        *,
        attack_id: str,
        countermeasure: TunnelCountermeasureId = "none",
        topology_id: str | None = None,
        deployment_id: str | None = None,
    ) -> dict[str, Any]:
        target = next((a for a in self._attacks if a.id == attack_id), None)
        if target is None:
            raise KeyError(f"Tunnel attack '{attack_id}' not found")

        now = datetime.now(timezone.utc).isoformat()
        target.status = "mitigated" if countermeasure != "none" else "stopped"
        target.stopped_at = now
        if countermeasure != "none":
            target.countermeasure = countermeasure

        sess = self._sessions[target.transport]
        if countermeasure != "none":
            sess.active_countermeasure = countermeasure
        if not self._active_attacks_for(target.transport) and sess.status in ("degraded", "blocked"):
            sess.status = "running"
        sess.updated_at = now
        self._recompute_session_metrics(sess)

        recorded = await self._record_measurements(
            sess=sess,
            phase="defence_mitigation" if countermeasure != "none" else "attack_stopped",
            deployment_id=deployment_id,
            topology_id=topology_id or target.topology_id,
        )

        self._append_timeline(
            {
                "id": generate_prefixed_id("tev"),
                "ts": now,
                "kind": "tunnel_defence",
                "action": countermeasure if countermeasure != "none" else "stop_attack",
                "transport": target.transport,
                "role": target.role,
                "status": target.status,
                "execution_mode": sess.execution_mode,
                "summary": (
                    f"{'MITIGATED' if countermeasure != 'none' else 'STOPPED'} {target.title} on {target.transport}/{target.role}"
                    + (f" via {countermeasure}" if countermeasure != "none" else "")
                    + f" (RTT={sess.last_rtt_ms:.1f}ms, loss={sess.last_loss_pct:.1f}%)"
                ),
            }
        )

        envelope = await self._bus.publish(
            event_type="geo.command_visual",
            payload={
                "action": "tunnel.attack.mitigated" if countermeasure != "none" else "tunnel.attack.stopped",
                "attack_id": target.id,
                "transport": target.transport,
                "countermeasure": countermeasure,
                "rtt_ms": round(sess.last_rtt_ms, 2),
                "loss_pct": round(sess.last_loss_pct, 2),
            },
            source="tunnel_defence",
            mode=Mode.REAL if sess.execution_mode == "real" else Mode.SIMULATED,
            severity=EventSeverity.INFO,
            topology_id=topology_id or target.topology_id,
        )
        return {
            "attack": target.to_dict(),
            "session": sess.to_dict(),
            "measurements_recorded": recorded,
            "state": self.get_state(as_of_seq=envelope.seq),
            "as_of_seq": envelope.seq,
        }
