"""Traffic control (`tc` / `netem` / `tbf` / `htb` / `u32`) operations with JSON read-back (`tc.*`)."""

from __future__ import annotations

import json
from typing import Any

from labd.ops.common import LabOpError, LabRuntimeState, run_cmd
from labd.schemas import NetemSpec, TcApplyParams, TcClearParams, TcShowParams, validate_lab_ipv4


def _build_netem_args(spec: NetemSpec) -> list[str]:
    args: list[str] = ["netem"]
    if spec.delay_ms > 0.0:
        args.extend(["delay", f"{spec.delay_ms:.3f}ms"])
        if spec.jitter_ms > 0.0:
            args.append(f"{spec.jitter_ms:.3f}ms")
            if spec.jitter_distribution in ("normal", "pareto", "paretonormal"):
                args.extend(["distribution", spec.jitter_distribution])
    if spec.loss_pct > 0.0:
        args.extend(["loss", "random", f"{spec.loss_pct:.3f}%"])
        if spec.loss_correlation_pct > 0.0:
            args.append(f"{spec.loss_correlation_pct:.3f}%")
    if spec.duplicate_pct > 0.0:
        args.extend(["duplicate", f"{spec.duplicate_pct:.3f}%"])
    if spec.reorder_pct > 0.0:
        args.extend(["reorder", f"{spec.reorder_pct:.3f}%", "50%"])
    if spec.corrupt_pct > 0.0:
        args.extend(["corrupt", f"{spec.corrupt_pct:.3f}%"])
    return args


def _tbf_burst_bytes(rate_kbit: int) -> int:
    # 25ms burst at target rate, clamped to [1600B, 256KiB] so full-MTU Ethernet frames always pass
    burst = int((rate_kbit * 1000 / 8) * 0.025)
    return max(1600, min(burst, 262_144))


def read_qdisc_json(state: LabRuntimeState, ns: str, iface: str) -> list[dict[str, Any]]:
    prefix = state.nsenter_prefix(ns)
    tc_bin = state.binary_path("tc")
    res = run_cmd([*prefix, tc_bin, "-j", "qdisc", "show", "dev", iface])
    raw = res.stdout.strip()
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [item for item in parsed if isinstance(item, dict)]
        return []
    except json.JSONDecodeError as exc:
        raise LabOpError("TC_READBACK_ERROR", f"Invalid JSON from tc -j qdisc show: {exc}") from exc


def _clear_root_qdisc(state: LabRuntimeState, ns: str, iface: str) -> None:
    prefix = state.nsenter_prefix(ns)
    tc_bin = state.binary_path("tc")
    # Ignore "No such file or directory" when no custom root qdisc is installed
    run_cmd([*prefix, tc_bin, "qdisc", "del", "dev", iface, "root"], check=False)


def op_tc_clear(state: LabRuntimeState, params: TcClearParams) -> dict[str, Any]:
    _clear_root_qdisc(state, params.ns, params.iface)
    qdiscs = read_qdisc_json(state, params.ns, params.iface)
    return {
        "ns": params.ns,
        "iface": params.iface,
        "cleared": True,
        "qdiscs": qdiscs,
    }


def op_tc_show(state: LabRuntimeState, params: TcShowParams) -> dict[str, Any]:
    qdiscs = read_qdisc_json(state, params.ns, params.iface)
    return {
        "ns": params.ns,
        "iface": params.iface,
        "qdiscs": qdiscs,
    }


def op_tc_apply(state: LabRuntimeState, params: TcApplyParams) -> dict[str, Any]:
    spec = params.spec
    if spec.peer_ip is not None:
        validate_lab_ipv4(spec.peer_ip, state.lab_cidr)

    _clear_root_qdisc(state, params.ns, params.iface)
    if not spec.has_any_condition():
        qdiscs = read_qdisc_json(state, params.ns, params.iface)
        return {
            "ns": params.ns,
            "iface": params.iface,
            "applied": False,
            "cleared": True,
            "qdiscs": qdiscs,
        }

    prefix = state.nsenter_prefix(params.ns)
    tc_bin = state.binary_path("tc")
    has_netem = spec.has_netem_impairments()
    rate_kbit = spec.rate_kbit

    if spec.peer_ip is not None:
        # Pairwise condition: prio root (default band 1 unshaped; band 2 shaped for peer_ip)
        run_cmd(
            [
                *prefix,
                tc_bin,
                "qdisc",
                "add",
                "dev",
                params.iface,
                "root",
                "handle",
                "1:",
                "prio",
                "bands",
                "3",
                "priomap",
                *(["0"] * 16),
            ]
        )
        if rate_kbit is not None and has_netem:
            burst = _tbf_burst_bytes(rate_kbit)
            run_cmd(
                [
                    *prefix,
                    tc_bin,
                    "qdisc",
                    "add",
                    "dev",
                    params.iface,
                    "parent",
                    "1:2",
                    "handle",
                    "20:",
                    "tbf",
                    "rate",
                    f"{rate_kbit}kbit",
                    "burst",
                    str(burst),
                    "latency",
                    "50ms",
                ]
            )
            run_cmd(
                [
                    *prefix,
                    tc_bin,
                    "qdisc",
                    "add",
                    "dev",
                    params.iface,
                    "parent",
                    "20:1",
                    "handle",
                    "30:",
                    *_build_netem_args(spec),
                ]
            )
        elif rate_kbit is not None:
            burst = _tbf_burst_bytes(rate_kbit)
            run_cmd(
                [
                    *prefix,
                    tc_bin,
                    "qdisc",
                    "add",
                    "dev",
                    params.iface,
                    "parent",
                    "1:2",
                    "handle",
                    "20:",
                    "tbf",
                    "rate",
                    f"{rate_kbit}kbit",
                    "burst",
                    str(burst),
                    "latency",
                    "50ms",
                ]
            )
        else:
            run_cmd(
                [
                    *prefix,
                    tc_bin,
                    "qdisc",
                    "add",
                    "dev",
                    params.iface,
                    "parent",
                    "1:2",
                    "handle",
                    "20:",
                    *_build_netem_args(spec),
                ]
            )
        run_cmd(
            [
                *prefix,
                tc_bin,
                "filter",
                "add",
                "dev",
                params.iface,
                "protocol",
                "ip",
                "parent",
                "1:",
                "prio",
                "1",
                "u32",
                "match",
                "ip",
                "dst",
                f"{spec.peer_ip}/32",
                "flowid",
                "1:2",
            ]
        )
    elif rate_kbit is not None and not has_netem:
        # Pure rate limiting via TBF (matches Phase 7 acceptance: 2 Mbit/s tbf caps goodput <= 2.1 Mbit/s)
        burst = _tbf_burst_bytes(rate_kbit)
        run_cmd(
            [
                *prefix,
                tc_bin,
                "qdisc",
                "add",
                "dev",
                params.iface,
                "root",
                "handle",
                "1:",
                "tbf",
                "rate",
                f"{rate_kbit}kbit",
                "burst",
                str(burst),
                "latency",
                "50ms",
            ]
        )
    elif rate_kbit is not None and has_netem:
        # Combined rate + netem via HTB root + netem child
        run_cmd(
            [
                *prefix,
                tc_bin,
                "qdisc",
                "add",
                "dev",
                params.iface,
                "root",
                "handle",
                "1:",
                "htb",
                "default",
                "10",
            ]
        )
        run_cmd(
            [
                *prefix,
                tc_bin,
                "class",
                "add",
                "dev",
                params.iface,
                "parent",
                "1:",
                "classid",
                "1:10",
                "htb",
                "rate",
                f"{rate_kbit}kbit",
                "ceil",
                f"{rate_kbit}kbit",
            ]
        )
        run_cmd(
            [
                *prefix,
                tc_bin,
                "qdisc",
                "add",
                "dev",
                params.iface,
                "parent",
                "1:10",
                "handle",
                "10:",
                *_build_netem_args(spec),
            ]
        )
    else:
        # Pure netem impairments
        run_cmd(
            [
                *prefix,
                tc_bin,
                "qdisc",
                "add",
                "dev",
                params.iface,
                "root",
                "handle",
                "1:",
                *_build_netem_args(spec),
            ]
        )

    qdiscs = read_qdisc_json(state, params.ns, params.iface)
    return {
        "ns": params.ns,
        "iface": params.iface,
        "applied": True,
        "spec": spec.model_dump(mode="json"),
        "qdiscs": qdiscs,
    }
