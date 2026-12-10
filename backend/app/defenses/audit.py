"""Configuration audit, live Tor GETCONF drift detection, binary integrity, downgrade heuristics,
and transparent relay health scoring (DEFENCE_LABORATORY.md §2.4 & §2.6)."""

from __future__ import annotations

import hashlib
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.infrastructure.capabilities import detect_tor_pow_support, inspect_capabilities
from app.infrastructure.tor.manager import LiveDeploymentState
from app.infrastructure.tor.torrc import audit_torrc
from app.protocols.registry import NodeKind

# Monitored Tor options checked via ControlSocket GETCONF against generated torrc + active defences.
MONITORED_OPTIONS_COMMON: list[str] = [
    "TestingTorNetwork",
    "SafeLogging",
]

MONITORED_OPTIONS_CLIENT: list[str] = [
    "ConnectionPadding",
    "ReducedConnectionPadding",
    "CircuitPadding",
    "EnforceDistinctSubnets",
    "ClientRejectInternalAddresses",
]

MONITORED_OPTIONS_RELAY: list[str] = [
    "DoSConnectionEnabled",
    "DoSCircuitCreationEnabled",
    "ExitPolicyRejectPrivate",
]

# Tor default values under `TestingTorNetwork 1` when an option is omitted from torrc.
TOR_OPTION_DEFAULTS: dict[str, str] = {
    "TestingTorNetwork": "0",
    "SafeLogging": "1",
    "ConnectionPadding": "auto",
    "ReducedConnectionPadding": "0",
    "CircuitPadding": "1",
    "EnforceDistinctSubnets": "0",
    "ClientRejectInternalAddresses": "1",
    "DoSConnectionEnabled": "auto",
    "DoSCircuitCreationEnabled": "auto",
    "ExitPolicyRejectPrivate": "0",
}


def parse_torrc_directives(torrc_text: str) -> dict[str, list[str]]:
    """Parse non-comment directives from a torrc document into `{lower_key: [values...]}`."""
    parsed: dict[str, list[str]] = {}
    for raw in torrc_text.splitlines():
        cleaned = raw.split("#", 1)[0].strip()
        if not cleaned:
            continue
        parts = cleaned.split(None, 1)
        key = parts[0].lower()
        val = parts[1].strip() if len(parts) > 1 else ""
        parsed.setdefault(key, []).append(val)
    return parsed


def _normalize_option_value(option: str, raw_values: list[str]) -> str:
    """Normalize Tor GETCONF / torrc values so equivalent forms (e.g. unset vs default) compare cleanly."""
    if not raw_values:
        return TOR_OPTION_DEFAULTS.get(option, "")
    val = raw_values[-1].strip()
    if not val:
        return TOR_OPTION_DEFAULTS.get(option, "")
    if option in ("DoSConnectionEnabled", "DoSCircuitCreationEnabled") and val == "-1":
        return "auto"
    if option == "ConnectionPadding" and val == "-1":
        return "auto"
    return val.lower()


def _expected_options_for_node(
    kind: NodeKind,
    torrc_text: str,
    active_overrides: dict[str, str] | None = None,
) -> dict[str, str]:
    """Compute intended live Tor option values from generated torrc plus active defence overrides."""
    directives = parse_torrc_directives(torrc_text)
    keys = list(MONITORED_OPTIONS_COMMON)
    if kind == NodeKind.TOR_CLIENT:
        keys.extend(MONITORED_OPTIONS_CLIENT)
    elif kind in (NodeKind.GUARD, NodeKind.MIDDLE, NodeKind.EXIT, NodeKind.BRIDGE):
        keys.extend(MONITORED_OPTIONS_RELAY)
        if "relaybandwidthrate" in directives or (
            active_overrides and "RelayBandwidthRate" in active_overrides
        ):
            keys.append("RelayBandwidthRate")
        if "relaybandwidthburst" in directives or (
            active_overrides and "RelayBandwidthBurst" in active_overrides
        ):
            keys.append("RelayBandwidthBurst")

    expected: dict[str, str] = {}
    for opt in keys:
        if active_overrides and opt in active_overrides:
            expected[opt] = _normalize_option_value(opt, [str(active_overrides[opt])])
        else:
            raw_vals = directives.get(opt.lower(), [])
            expected[opt] = _normalize_option_value(opt, raw_vals)
    return expected


def _hash_file_sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


async def run_deployment_config_audit(
    state: LiveDeploymentState,
    *,
    settings: Settings,
    active_defence_overrides: dict[str, dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Audit torrc rules, disk SHA-256, live GETCONF drift, binary hashes, and downgrade heuristics."""
    overrides_by_node = active_defence_overrides or {}
    node_audits: list[dict[str, Any]] = []
    drift_findings: list[dict[str, Any]] = []
    security_errors: list[dict[str, Any]] = []

    for node_id, plan in state.plans.items():
        node = plan.node
        expected_text = state.torrc_texts.get(node_id, "")
        expected_sha = state.torrc_sha256.get(node_id)
        disk_sha = _hash_file_sha256(plan.torrc_path)
        torrc_hash_ok = bool(expected_sha and disk_sha and expected_sha == disk_sha)

        if expected_sha and disk_sha and expected_sha != disk_sha:
            drift_findings.append(
                {
                    "node_id": node_id,
                    "node_name": node.name,
                    "kind": node.kind.value,
                    "source": "torrc:sha256",
                    "option": "torrc_file",
                    "expected": expected_sha,
                    "actual": disk_sha,
                    "severity": "error",
                    "message": (
                        f"On-disk torrc SHA-256 for '{node.name}' diverged from deployment snapshot."
                    ),
                }
            )

        audit_text = (
            plan.torrc_path.read_text(encoding="utf-8", errors="replace")
            if plan.torrc_path.is_file()
            else expected_text
        )
        sec_report = audit_torrc(
            audit_text,
            allowed_authority_fps=state.authority_fps or None,
            lab_cidr=state.topology.lab_cidr,
            isolation_level=state.isolation_level,
        )
        for err in sec_report.errors:
            security_errors.append(
                {
                    "node_id": node_id,
                    "node_name": node.name,
                    "rule_id": err.rule_id,
                    "directive": err.directive,
                    "message": err.message,
                }
            )

        # Live GETCONF drift check on connected Tor controllers
        expected_opts = _expected_options_for_node(
            node.kind,
            expected_text,
            active_overrides=overrides_by_node.get(node_id),
        )
        checked_options: list[dict[str, Any]] = []
        controller_checked = False
        ctrl = state.controllers.get(node_id)
        if ctrl is not None and ctrl.connected and expected_opts:
            try:
                live_conf = await ctrl.get_conf(list(expected_opts.keys()), timeout_s=5.0)
                controller_checked = True
                for opt, exp_val in expected_opts.items():
                    actual_raw = live_conf.get(opt, [])
                    actual_val = _normalize_option_value(opt, actual_raw)
                    # RelayBandwidthRate/Burst in Tor GETCONF return bytes/s integer
                    # (e.g., "1000 KBit" -> 125000)
                    drifted = False
                    if opt in ("RelayBandwidthRate", "RelayBandwidthBurst"):
                        drifted = _compare_bandwidth_drifted(exp_val, actual_val)
                    else:
                        drifted = actual_val != exp_val
                    checked_options.append(
                        {
                            "option": opt,
                            "expected": exp_val,
                            "actual": actual_val,
                            "drifted": drifted,
                        }
                    )
                    if drifted:
                        drift_findings.append(
                            {
                                "node_id": node_id,
                                "node_name": node.name,
                                "kind": node.kind.value,
                                "source": "tor.control:GETCONF",
                                "option": opt,
                                "expected": exp_val,
                                "actual": actual_val,
                                "severity": "warning",
                                "message": (
                                    f"Live Tor option '{opt}' on '{node.name}' drifted from "
                                    f"intended '{exp_val}' to '{actual_val}'."
                                ),
                            }
                        )
            except Exception as exc:
                checked_options.append(
                    {
                        "option": "_control_query",
                        "expected": "reachable",
                        "actual": f"error: {exc}",
                        "drifted": False,
                    }
                )

        node_audits.append(
            {
                "node_id": node_id,
                "node_name": node.name,
                "kind": node.kind.value,
                "torrc_sha256_expected": expected_sha,
                "torrc_sha256_actual": disk_sha,
                "torrc_hash_ok": torrc_hash_ok,
                "torrc_security_passed": sec_report.passed,
                "deviation_count": len(sec_report.deviations),
                "controller_checked": controller_checked,
                "checked_options": checked_options,
                "drift_count": sum(1 for item in checked_options if item.get("drifted")),
            }
        )

    # Binary integrity check (recorded at deploy vs current on-disk SHA-256)
    binary_integrity: list[dict[str, Any]] = []
    binary_mismatch_count = 0
    for bin_name, recorded in state.binary_hashes.items():
        path_str = recorded.get("path", "")
        expected_hash = recorded.get("sha256", "")
        actual_hash = _hash_file_sha256(Path(path_str)) if path_str else None
        matched = bool(expected_hash and actual_hash and expected_hash == actual_hash)
        if not matched:
            binary_mismatch_count += 1
        binary_integrity.append(
            {
                "binary": bin_name,
                "path": path_str,
                "version": recorded.get("version", ""),
                "expected_sha256": expected_hash,
                "actual_sha256": actual_hash,
                "integrity_ok": matched,
            }
        )

    # Downgrade indicator heuristics (explicitly labelled heuristic / inferred)
    caps = inspect_capabilities(settings)
    pow_supported, pow_reason = detect_tor_pow_support(settings.tor_binary)
    downgrade_indicators: list[dict[str, Any]] = []
    for node_id, plan in state.plans.items():
        cfg = plan.node.config
        if plan.node.kind == NodeKind.TOR_CLIENT and cfg.get("use_bridges"):
            req_transport = str(cfg.get("bridge_transport", "none"))
            if req_transport == "obfs4":
                pt_ok = caps.tools["obfs4proxy"].found or caps.tools["lyrebird"].found
                if not pt_ok:
                    downgrade_indicators.append(
                        {
                            "indicator": "pt_binary_missing_for_obfs4_client",
                            "node_id": node_id,
                            "node_name": plan.node.name,
                            "heuristic": True,
                            "mode": "inferred",
                            "severity": "warning",
                            "detail": (
                                f"Client '{plan.node.name}' requests obfs4 bridges but neither "
                                "obfs4proxy nor lyrebird is available."
                            ),
                        }
                    )
                torrc_txt = state.torrc_texts.get(node_id, "")
                if "ClientTransportPlugin obfs4" not in torrc_txt:
                    downgrade_indicators.append(
                        {
                            "indicator": "missing_obfs4_transport_plugin_directive",
                            "node_id": node_id,
                            "node_name": plan.node.name,
                            "heuristic": True,
                            "mode": "inferred",
                            "severity": "warning",
                            "detail": (
                                f"Client '{plan.node.name}' configured bridge_transport='obfs4' "
                                "without ClientTransportPlugin obfs4 in active torrc."
                            ),
                        }
                    )

    passed = (
        len(security_errors) == 0
        and len(drift_findings) == 0
        and binary_mismatch_count == 0
    )
    return {
        "deployment_id": state.deployment_id,
        "audited_at": datetime.now(UTC).isoformat(),
        "passed": passed,
        "drift_detected": len(drift_findings) > 0,
        "drift_count": len(drift_findings),
        "security_error_count": len(security_errors),
        "binary_mismatch_count": binary_mismatch_count,
        "tor_pow_supported": pow_supported,
        "tor_pow_reason": pow_reason,
        "node_audits": node_audits,
        "drift_findings": drift_findings,
        "security_errors": security_errors,
        "binary_integrity": binary_integrity,
        "downgrade_indicators": downgrade_indicators,
        "mode": "real",
    }


def _compare_bandwidth_drifted(expected_str: str, actual_str: str) -> bool:
    """Compare Tor bandwidth expressions (e.g. '1000 kbit' vs Tor's integer bytes/sec)."""
    if expected_str == actual_str:
        return False
    exp_bytes = _parse_tor_bw_bytes(expected_str)
    act_bytes = _parse_tor_bw_bytes(actual_str)
    if exp_bytes is not None and act_bytes is not None:
        return abs(exp_bytes - act_bytes) > 64
    return True


def _parse_tor_bw_bytes(raw: str) -> int | None:
    parts = raw.strip().lower().split()
    if not parts:
        return None
    try:
        val = float(parts[0])
    except ValueError:
        return None
    unit = parts[1] if len(parts) > 1 else "bytes"
    if unit in ("kbit", "kbits", "kilobits"):
        return round(val * 1000.0 / 8.0)
    if unit in ("mbit", "mbits", "megabits"):
        return round(val * 1_000_000.0 / 8.0)
    if unit in ("kb", "kbytes", "kilobytes"):
        return round(val * 1024.0)
    if unit in ("mb", "mbytes", "megabytes"):
        return round(val * 1024.0 * 1024.0)
    return round(val)


async def compute_relay_health_scores(state: LiveDeploymentState) -> dict[str, Any]:
    """Compute transparent, formula-documented relay/node health scores (DEFENCE_LABORATORY.md §2.4).

    Formula (0..100):
      score = 40 * process_alive
            + 30 * control_responsive
            + 20 * (bootstrap_pct / 100)
            + 10 * max(0.0, 1.0 - min(warning_count, 10) / 10.0)
    Every input and weight is returned alongside the score (never opaque).
    """
    formula_doc = {
        "expression": (
            "40 * alive + 30 * control_responsive + 20 * (bootstrap_pct / 100) "
            "+ 10 * max(0, 1 - min(log_warnings, 10) / 10)"
        ),
        "weights": {
            "process_alive": 40,
            "control_responsive": 30,
            "bootstrap_progress": 20,
            "log_warning_penalty": 10,
        },
        "note": (
            "Transparent operational health indicator derived strictly from process liveness, "
            "live Tor ControlSocket GETINFO version responsiveness, bootstrap progress, and "
            "observed notice/warn log count. Not an anonymity or security score."
        ),
    }

    warning_counts: dict[str, int] = {}
    for w in state.recent_warnings:
        nid = str(w.get("node_id") or "")
        if nid:
            warning_counts[nid] = warning_counts.get(nid, 0) + 1

    nodes_out: list[dict[str, Any]] = []
    for node_id, plan in state.plans.items():
        status = state.node_status.get(node_id, "defined")
        alive = bool(state.node_alive.get(node_id, False))
        if state.tor_backend == "loopback":
            alive, _, _ = state.supervisor.get_process_metrics(node_id)
        bootstrap_pct = int(state.node_bootstrap_pct.get(node_id, 0))
        warn_count = warning_counts.get(node_id, 0)

        ctrl = state.controllers.get(node_id)
        control_ok = False
        control_rtt_ms: float | None = None
        if ctrl is not None and ctrl.connected:
            t0 = time.monotonic()
            try:
                await ctrl.get_info("version", timeout_s=2.0)
                control_ok = True
                control_rtt_ms = round((time.monotonic() - t0) * 1000.0, 2)
            except Exception:
                control_ok = False

        score = (
            (40.0 if alive else 0.0)
            + (30.0 if control_ok else 0.0)
            + 20.0 * (max(0, min(100, bootstrap_pct)) / 100.0)
            + 10.0 * max(0.0, 1.0 - min(warn_count, 10) / 10.0)
        )
        if status == "isolated":
            # Isolated nodes remain documented cleanly with their actual liveness & status
            pass

        nodes_out.append(
            {
                "node_id": node_id,
                "node_name": plan.node.name,
                "kind": plan.node.kind.value,
                "status": status,
                "isolated": node_id in state.isolated_nodes,
                "health_score": round(score, 2),
                "inputs": {
                    "process_alive": alive,
                    "control_responsive": control_ok,
                    "control_rtt_ms": control_rtt_ms,
                    "bootstrap_pct": bootstrap_pct,
                    "log_warnings": warn_count,
                },
                "mode": "real",
                "source": "tor.control:health",
            }
        )

    return {
        "deployment_id": state.deployment_id,
        "measured_at": datetime.now(UTC).isoformat(),
        "formula": formula_doc,
        "nodes": nodes_out,
        "count": len(nodes_out),
        "mode": "real",
    }
