"""Defence Laboratory catalogue, origin tagging, and mandatory limitations (DEFENCE_LABORATORY.md)."""

from __future__ import annotations

from typing import Any, Literal

DefenceOrigin = Literal["tor_native", "network_level", "onyx_implemented"]
DefenceKind = Literal[
    "node_isolation",
    "tor_padding",
    "cover_traffic",
    "traffic_shaping",
    "dos_defense",
]
IsolationMethod = Literal["network", "process", "authority", "authority_bad_exit"]
ComparisonTemplateKind = Literal[
    "s22_selective_drop_vs_isolation",
    "s23_exhaustion_vs_dos_defense",
    "traffic_analysis_vs_cover_traffic",
    "traffic_analysis_vs_shaping",
]

DEFENCE_CATALOGUE: list[dict[str, Any]] = [
    {
        "id": "S24-network-isolation",
        "scenario_id": "S24",
        "kind": "node_isolation",
        "method": "network",
        "origin": "network_level",
        "name": "Compromised-Node Isolation (Network nftables)",
        "description": (
            "Immediately blocks all non-loopback eth0 ingress/egress traffic in the target node's "
            "namespace via onyx-labd nftables chains (`isolate_in`/`isolate_out`), forcing Tor "
            "clients to rebuild circuits avoiding the isolated relay."
        ),
        "default_hypothesis": (
            "Isolating the designated relay via namespace nftables removes it from all new client "
            "circuits immediately and restores probe reachability within T seconds."
        ),
        "requires_namespaced": True,
        "reversible": True,
        "metrics_measured": [
            "isolation_apply_ms",
            "dropped_packets",
            "dropped_bytes",
            "failed_circuits_during_transition",
            "new_circuits_via_target",
            "recovery_time_ms",
        ],
    },
    {
        "id": "S24-process-isolation",
        "scenario_id": "S24",
        "kind": "node_isolation",
        "method": "process",
        "origin": "network_level",
        "name": "Compromised-Node Isolation (Process Termination)",
        "description": (
            "Terminates the target node's Tor daemon cleanly (`proc.stop` / supervisor stop), "
            "removing it from active path construction until reactivated via clean restart."
        ),
        "default_hypothesis": (
            "Stopping the suspicious Tor relay process removes it from all subsequent circuits "
            "and measures client circuit rebuild latency."
        ),
        "requires_namespaced": False,
        "reversible": True,
        "metrics_measured": [
            "isolation_apply_ms",
            "failed_circuits_during_transition",
            "new_circuits_via_target",
            "recovery_time_ms",
        ],
    },
    {
        "id": "S24-authority-isolation",
        "scenario_id": "S24",
        "kind": "node_isolation",
        "method": "authority",
        "origin": "tor_native",
        "name": "Compromised-Node Isolation (Authority Rejection Vote)",
        "description": (
            "Configures private lab directory authorities to reject the target relay from future "
            "consensus votes (`AuthDirReject` / `approved-routers !reject`) and measures the "
            "consensus-voting exclusion latency and subsequent circuit avoidance."
        ),
        "default_hypothesis": (
            "Rejecting the relay at lab directory authorities excludes it from the next consensus "
            "and eliminates it from all new client circuits after consensus convergence."
        ),
        "requires_namespaced": False,
        "reversible": True,
        "metrics_measured": [
            "consensus_exclusion_ms",
            "in_consensus_after",
            "new_circuits_via_target",
            "recovery_time_ms",
        ],
    },
    {
        "id": "S25-tor-padding",
        "scenario_id": "S25",
        "kind": "tor_padding",
        "method": "tor_control",
        "origin": "tor_native",
        "name": "Tor-Native Connection & Circuit Padding",
        "description": (
            "Configures Tor's native `ConnectionPadding`, `ReducedConnectionPadding`, and "
            "`CircuitPadding` options live via ControlSocket `SETCONF`, measuring real bandwidth "
            "overhead and probe TTFB delta against baseline."
        ),
        "default_hypothesis": (
            "Enabling Tor-native connection and circuit padding increases idle/active wire bytes "
            "by a measurable overhead delta while keeping probe latency within acceptable bounds."
        ),
        "requires_namespaced": False,
        "reversible": True,
        "metrics_measured": [
            "baseline_wire_bytes",
            "active_wire_bytes",
            "overhead_bytes",
            "overhead_pct",
            "ttfb_delta_ms",
        ],
    },
    {
        "id": "S25-onyx-cover-traffic",
        "scenario_id": "S25",
        "kind": "cover_traffic",
        "method": "constant_rate",
        "origin": "onyx_implemented",
        "name": "ONYX Constant-Rate / Burst-Masking Cover Traffic",
        "description": (
            "Runs `onyx-trafficgen` in deterministic cover mode (`constant_rate` or `burst_masking`) "
            "sending fixed-size dummy requests through the same Tor client to a lab sink; measures "
            "wire-byte overhead and client latency cost."
        ),
        "default_hypothesis": (
            "Constant-rate ONYX cover traffic masks idle/burst gaps at a measurable bandwidth and "
            "TTFB overhead cost."
        ),
        "requires_namespaced": False,
        "reversible": True,
        "metrics_measured": [
            "baseline_wire_bytes",
            "active_wire_bytes",
            "overhead_bytes",
            "overhead_pct",
            "cover_requests_sent",
            "ttfb_delta_ms",
        ],
    },
    {
        "id": "S26-traffic-shaping",
        "scenario_id": "S26",
        "kind": "traffic_shaping",
        "method": "tc_tbf_netem",
        "origin": "network_level",
        "name": "Kernel Uplink Traffic Shaping & Timing Jitter",
        "description": (
            "Applies Linux kernel `tbf` rate smoothing and/or `netem` delay+jitter obfuscation on "
            "the target client's uplink interface via onyx-labd, measuring throughput and latency "
            "trade-offs."
        ),
        "default_hypothesis": (
            "Kernel uplink shaping smooths traffic bursts and injects timing jitter at a "
            "quantifiable throughput and latency cost."
        ),
        "requires_namespaced": True,
        "reversible": True,
        "metrics_measured": [
            "rate_kbit",
            "delay_ms",
            "jitter_ms",
            "baseline_ttfb_ms",
            "shaped_ttfb_ms",
            "ttfb_delta_ms",
        ],
    },
    {
        "id": "S23-dos-defense",
        "scenario_id": "S23",
        "kind": "dos_defense",
        "method": "tor_dos_and_rate_limit",
        "origin": "tor_native",
        "name": "Tor DoS Mitigation, Relay Rate Limits & Onion PoW",
        "description": (
            "Enables Tor-native `DoSConnectionEnabled`, `DoSCircuitCreationEnabled`, "
            "`RelayBandwidthRate/Burst`, `HiddenServiceEnableIntroDoSDefense`, or "
            "`HiddenServicePoWDefensesEnabled` (when compiled into Tor), with optional kernel `tc` "
            "rate policing."
        ),
        "default_hypothesis": (
            "Applying Tor DoS mitigation and bandwidth policing bounds relay resource exhaustion "
            "under controlled S23 load while maintaining baseline service availability."
        ),
        "requires_namespaced": False,
        "reversible": True,
        "metrics_measured": [
            "applied_tor_options",
            "pow_supported",
            "tc_rate_kbit",
            "probe_success_rate_pct",
            "ttfb_ms",
        ],
    },
]

COMPARISON_TEMPLATES: list[dict[str, Any]] = [
    {
        "template_kind": "s22_selective_drop_vs_isolation",
        "scenario_id": "S29",
        "name": "S22 Selective Packet Dropping vs. S24 Compromised-Node Isolation",
        "description": (
            "Compares Baseline, Attack (S22 kernel selective dropping on a target relay), "
            "Attack+Defence (S24 node isolation removing the dropping relay from new circuits), "
            "and optional Defence-Only across R seeded repetitions."
        ),
        "requires_namespaced": True,
        "primary_metric": "failure_rate_pct",
        "cost_metrics": ["ttfb_mean_ms", "wire_bytes_delta"],
        "default_hypothesis": {
            "metric": "failure_rate_pct",
            "direction": "decrease",
            "min_effect_delta": 15.0,
            "alpha": 0.05,
            "statement": (
                "Isolating the dropping relay reduces Tor probe failure rate by at least 15 "
                "percentage points (p < 0.05) across R >= 5 repetitions."
            ),
        },
    },
    {
        "template_kind": "traffic_analysis_vs_cover_traffic",
        "scenario_id": "S29",
        "name": "Bursty Traffic Exposure vs. S25 ONYX Cover Traffic",
        "description": (
            "Compares Baseline, Attack (bursty unpadded traffic timing/size dispersion), "
            "Attack+Defence (ONYX constant-rate cover traffic + optional Tor padding), "
            "and optional Defence-Only across R seeded repetitions."
        ),
        "requires_namespaced": False,
        "primary_metric": "wire_overhead_pct",
        "cost_metrics": ["ttfb_mean_ms", "wire_bytes_delta"],
        "default_hypothesis": {
            "metric": "wire_bytes_delta",
            "direction": "increase",
            "min_effect_delta": 1024.0,
            "alpha": 0.05,
            "statement": (
                "ONYX cover traffic injects statistically significant (> 1 KiB, p < 0.05) "
                "measurable wire traffic overhead across R >= 5 repetitions."
            ),
        },
    },
    {
        "template_kind": "traffic_analysis_vs_shaping",
        "scenario_id": "S29",
        "name": "Timing Analysis Exposure vs. S26 Kernel Uplink Shaping",
        "description": (
            "Compares Baseline, Attack (unshaped burst timing), Attack+Defence (kernel tbf/netem "
            "uplink shaping & jitter obfuscation), and optional Defence-Only across R repetitions."
        ),
        "requires_namespaced": True,
        "primary_metric": "ttfb_std_ms",
        "cost_metrics": ["ttfb_mean_ms", "failure_rate_pct"],
        "default_hypothesis": {
            "metric": "ttfb_mean_ms",
            "direction": "increase",
            "min_effect_delta": 5.0,
            "alpha": 0.05,
            "statement": (
                "Kernel uplink shaping alters client timing distribution by >= 5 ms (p < 0.05) "
                "while quantifying latency trade-offs across R >= 5 repetitions."
            ),
        },
    },
    {
        "template_kind": "s23_exhaustion_vs_dos_defense",
        "scenario_id": "S29",
        "name": "S23 Controlled Exhaustion vs. Tor DoS Mitigation",
        "description": (
            "Compares Baseline, Attack (bounded S23 connection load against a lab relay), "
            "Attack+Defence (Tor DoS mitigation options + relay bandwidth limits), and optional "
            "Defence-Only across R seeded repetitions."
        ),
        "requires_namespaced": True,
        "primary_metric": "ttfb_mean_ms",
        "cost_metrics": ["failure_rate_pct", "wire_bytes_delta"],
        "default_hypothesis": {
            "metric": "failure_rate_pct",
            "direction": "decrease",
            "min_effect_delta": 5.0,
            "alpha": 0.05,
            "statement": (
                "Tor DoS mitigation reduces probe degradation under bounded S23 load by >= 5 pp "
                "(p < 0.05) across R >= 5 repetitions."
            ),
        },
    },
]


def limitations_for_defence(kind: DefenceKind, origin: DefenceOrigin, method: str = "") -> list[str]:
    """Return mandatory scientific validity caveats for each defence mechanism."""
    base = [
        "All measurements describe this private ONYX TestingTorNetwork laboratory only and do not "
        "generalize directly to the public Tor network (tiny relay set, testing voting intervals, "
        "EnforceDistinctSubnets 0).",
        "Defence effectiveness is never asserted from activation alone; evaluate statistical "
        "impact via a phased Attack-vs-Defence comparison (S29) with R >= 5 repetitions.",
    ]
    if kind == "node_isolation":
        if method in ("authority", "authority_bad_exit"):
            base.append(
                "Authority consensus-rejection latency reflects lab TestingTorNetwork voting "
                "intervals (10-20s), not the public Tor network's 1-hour consensus cadence."
            )
        elif method == "network":
            base.append(
                "Network isolation uses kernel nftables drop rules inside the node namespace "
                "(blunt immediate disconnection rather than graceful Tor consensus eviction)."
            )
        else:
            base.append(
                "Process termination simulates abrupt relay disappearance; real-world relay "
                "churn and authority exclusion exhibit different recovery timings."
            )
    elif kind == "cover_traffic" or origin == "onyx_implemented":
        base.append(
            "IMPORTANT: ONYX cover traffic is an application-layer mechanism implemented by ONYX, "
            "NOT a built-in Tor feature; results do not describe Tor's native traffic protection."
        )
    elif kind == "traffic_shaping" or origin == "network_level":
        base.append(
            "Traffic shaping operates in the Linux kernel (`tc` tbf/netem) on namespace veth "
            "interfaces, not inside Tor's cell scheduler; timer granularity and host contention "
            "affect exact pacing."
        )
    elif kind == "tor_padding":
        base.append(
            "Tor's default circuit padding machines primarily target onion-service circuit setup "
            "and do not provide full constant-rate padding against website fingerprinting."
        )
    elif kind == "dos_defense":
        base.append(
            "Lab DoS mitigation tests run under hard-bounded S23 safety ceilings (SECURITY_MODEL "
            "§7) and cannot validate behaviour under internet-scale volumetric floods."
        )
    return base
