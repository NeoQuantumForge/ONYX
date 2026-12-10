"""Attack Laboratory scenario catalogue (S13-S23) and automatic Limitations assembly."""

from __future__ import annotations

from typing import Any

from app.attacks.adversary import AdversaryProfileModel

MANDATORY_COMPROMISE_LIMITATION = (
    "This is a laboratory designation. No Tor software was modified and no real relay was compromised. "
    "Results reflect this lab's relay count, weights and path-selection mode."
)

MANDATORY_CORRELATION_LIMITATION = (
    "Correlation provides statistical evidence under the lab's assumptions "
    "(few flows, synchronized host clock, controlled traffic) and is not proof "
    "of identity or of real-world deanonymization."
)

MANDATORY_WF_LIMITATION = (
    "Synthetic sites, scripted client, tiny network, and stable lab conditions "
    "overstate real-world feasibility; classifier performance does not imply "
    "identification of Tor users in general."
)

MANDATORY_ETHICAL_LIMITATION = (
    "All operations target isolated private laboratory nodes only; "
    "results do not demonstrate attacks on the public Tor network."
)


ATTACK_CATALOGUE: list[dict[str, Any]] = [
    {
        "scenario_id": "S13",
        "slug": "S13-simulated-malicious-guard",
        "name": "Simulated malicious guard",
        "category": "relay_compromise",
        "kind": "relay_compromise",
        "objective": (
            "Designate a lab guard relay as adversary-controlled, enforce its visibility "
            "boundary, and measure the fraction of client circuits traversing it."
        ),
        "description": (
            "Marks the target guard relay with simulated_compromise=true, optionally "
            "captures at its relay_interfaces vantage, and measures real client circuit "
            "exposure from CIRC events."
        ),
        "default_profile_id": "adv_malicious_guard",
        "prerequisites": ["L", "C"],
        "required_backend": "any",
        "mode": "real",
        "measurements": [
            "% client circuits traversing designated guard (cross-checked against CIRC events)",
            "Metadata volume collected at guard vantage",
            "Client IPs / peer endpoints observed at guard",
        ],
        "limitations": [MANDATORY_COMPROMISE_LIMITATION, MANDATORY_ETHICAL_LIMITATION],
        "default_config": {"role": "guard", "start_captures": False, "path_selection": "natural"},
    },
    {
        "scenario_id": "S14",
        "slug": "S14-simulated-malicious-middle",
        "name": "Simulated malicious middle",
        "category": "relay_compromise",
        "kind": "relay_compromise",
        "objective": (
            "Designate a lab middle relay as adversary-controlled and measure hop exposure "
            "and observable neighbours."
        ),
        "description": (
            "Demonstrates that a middle relay sees adjacent guard and exit identities only, "
            "never client IP or final destination."
        ),
        "default_profile_id": "adv_malicious_middle",
        "prerequisites": ["L", "C"],
        "required_backend": "any",
        "mode": "real",
        "measurements": [
            "% client circuits traversing designated middle relay",
            "Observable adjacent guard/exit relay identities",
        ],
        "limitations": [
            MANDATORY_COMPROMISE_LIMITATION,
            "Middle relay sees neither client IP nor final destination.",
            MANDATORY_ETHICAL_LIMITATION,
        ],
        "default_config": {"role": "middle", "start_captures": False, "path_selection": "natural"},
    },
    {
        "scenario_id": "S15",
        "slug": "S15-simulated-malicious-exit",
        "name": "Simulated malicious exit",
        "category": "relay_compromise",
        "kind": "relay_compromise",
        "objective": (
            "Designate a lab exit relay and measure observed lab destinations and plaintext "
            "HTTP vs TLS stream share."
        ),
        "description": (
            "Records exit egress metadata and classifies observed lab streams into "
            "plaintext HTTP vs encrypted TLS."
        ),
        "default_profile_id": "adv_malicious_exit",
        "prerequisites": ["L", "C"],
        "required_backend": "any",
        "mode": "real",
        "measurements": [
            "% client circuits exiting through designated exit",
            "Plaintext HTTP vs TLS stream share",
            "Lab destinations observed at exit egress",
        ],
        "limitations": [
            MANDATORY_COMPROMISE_LIMITATION,
            "Lab destinations only; HTTPS content is never visible.",
            MANDATORY_ETHICAL_LIMITATION,
        ],
        "default_config": {"role": "exit", "start_captures": False, "path_selection": "natural"},
    },
    {
        "scenario_id": "S16",
        "slug": "S16-multi-relay-adversary",
        "name": "Multiple-relay adversary (Guard + Exit)",
        "category": "relay_compromise",
        "kind": "relay_compromise",
        "objective": (
            "Designate multiple lab relays (e.g. guard + exit) and measure end-to-end "
            "circuit compromise rate and time-to-first exposure."
        ),
        "description": (
            "Tracks both single-hop exposure and simultaneous guard+exit end-to-end "
            "exposure across real client circuits."
        ),
        "default_profile_id": "adv_multi_relay_guard_exit",
        "prerequisites": ["L", "C"],
        "required_backend": "any",
        "mode": "real",
        "measurements": [
            "% circuits with compromised guard AND exit (end-to-end exposure)",
            "Time to first end-to-end compromise",
            "Union of vantage metadata volumes",
        ],
        "limitations": [
            MANDATORY_COMPROMISE_LIMITATION,
            "Lab relay weights and tiny relay count are not representative of the public Tor network.",
            MANDATORY_ETHICAL_LIMITATION,
        ],
        "default_config": {"role": "guard_exit", "start_captures": False, "path_selection": "natural"},
    },
    {
        "scenario_id": "S17",
        "slug": "S17-traffic-correlation-collection",
        "name": "Traffic correlation data collection",
        "category": "traffic_analysis",
        "kind": "traffic_collection",
        "objective": (
            "Collect synchronized entry (client_uplink) and exit "
            "(server_uplink/exit_egress) captures plus separate ground-truth flow manifests "
            "for correlation analysis."
        ),
        "description": (
            "Runs seeded traffic over Tor while capturing at entry and exit vantages under "
            "host-clock sync, storing adversary-visible captures separately from ground "
            "truth."
        ),
        "default_profile_id": "adv_multi_relay_guard_exit",
        "prerequisites": ["N", "C"],
        "required_backend": "namespaced",
        "mode": "real",
        "measurements": [
            "Synchronized entry & exit PCAPNG captures with SHA-256 hashes",
            "Ground-truth client/flow manifest (evaluation-only)",
        ],
        "limitations": [MANDATORY_CORRELATION_LIMITATION, MANDATORY_ETHICAL_LIMITATION],
        "default_config": {"duration_s": 12, "payload_bytes": 65536, "requests": 4, "seed": 424242},
    },
    {
        "scenario_id": "S18",
        "slug": "S18-packet-size-collection",
        "name": "Packet-size analysis data collection",
        "category": "traffic_analysis",
        "kind": "traffic_collection",
        "objective": (
            "Collect vantage-tagged captures separating IP packet sizes, TCP segments, TLS "
            "record lengths, and inferred Tor cells."
        ),
        "description": (
            "Captures live Tor traffic at client_uplink / relay_interfaces and archives "
            "TShark 4-layer size histograms with offload provenance."
        ),
        "default_profile_id": "adv_passive_observer",
        "prerequisites": ["N", "C"],
        "required_backend": "namespaced",
        "mode": "real",
        "measurements": [
            "Separated frame.len, ip.len, tcp.len, tls.record.length histograms",
            "Inferred 514-byte Tor cell count estimate with caveats",
        ],
        "limitations": [
            "Offload settings (GSO/TSO) affect observed TCP segment lengths; recorded in capture metadata.",
            MANDATORY_ETHICAL_LIMITATION,
        ],
        "default_config": {"duration_s": 10, "payload_bytes": 65536, "requests": 4, "seed": 424218},
    },
    {
        "scenario_id": "S19",
        "slug": "S19-timing-analysis-collection",
        "name": "Timing & burst analysis data collection",
        "category": "traffic_analysis",
        "kind": "traffic_collection",
        "objective": (
            "Collect vantage captures to characterize inter-arrival times (IAT) and burst "
            "sequences across network conditions."
        ),
        "description": (
            "Records live Tor traffic at client_uplink and extracts IAT percentiles and "
            "burst profiles for timing-analysis research."
        ),
        "default_profile_id": "adv_passive_observer",
        "prerequisites": ["N", "C"],
        "required_backend": "namespaced",
        "mode": "real",
        "measurements": [
            "Inter-arrival time (IAT) distributions",
            "Burst counts, durations, and byte volumes",
        ],
        "limitations": [
            "Host timer resolution and container scheduling jitter bound sub-millisecond timing accuracy.",
            MANDATORY_ETHICAL_LIMITATION,
        ],
        "default_config": {"duration_s": 10, "payload_bytes": 32768, "requests": 4, "seed": 424219},
    },
    {
        "scenario_id": "S20",
        "slug": "S20-website-fingerprinting-collection",
        "name": "Website fingerprinting dataset collection",
        "category": "traffic_analysis",
        "kind": "traffic_collection",
        "objective": (
            "Visit synthetic seeded lab websites (/site/{id}) over Tor while capturing "
            "strictly at client_uplink, recording session-split ground truth separately."
        ),
        "description": (
            "Executes deterministic multi-site visits over Tor SOCKS (with optional NEWNYM "
            "between visits) and writes a hashed dataset manifest for Phase 11 ML "
            "evaluation."
        ),
        "default_profile_id": "adv_passive_observer",
        "prerequisites": ["N", "C"],
        "required_backend": "namespaced",
        "mode": "real",
        "measurements": [
            "Client-uplink PCAPNG capture with SHA-256 hash",
            "Per-visit session ground-truth manifest (site_id, start/end mono_ns, bytes)",
        ],
        "limitations": [MANDATORY_WF_LIMITATION, MANDATORY_ETHICAL_LIMITATION],
        "default_config": {
            "num_sites": 3,
            "visits_per_site": 2,
            "newnym_between_visits": True,
            "seed": 424220,
        },
    },
    {
        "scenario_id": "S21",
        "slug": "S21-sybil-modelling",
        "name": "Sybil simulation (Deployed + Monte Carlo)",
        "category": "sybil",
        "kind": "sybil",
        "objective": (
            "Quantify circuit compromise probability under Sybil relay injection using two "
            "clearly separated modes: deployed lab relays (REAL) and seeded Monte Carlo "
            "path selection (SIM)."
        ),
        "description": (
            "Measures real circuit compromise rates for k designated lab relays and runs "
            "seeded bandwidth-weighted Monte Carlo simulations compared against analytic "
            "approximations."
        ),
        "default_profile_id": "adv_sybil",
        "prerequisites": ["L", "SIM"],
        "required_backend": "any",
        "mode": "real",
        "measurements": [
            "Deployed (REAL): fraction of circuits with >=1 Sybil hop, Sybil guard, Sybil guard+exit",
            "Model (SIM): P(compromise) over time with 95% CIs vs analytic f_g*f_e and 1-(1-f_g)^r",
        ],
        "limitations": [
            "Deployed real k is tiny and EnforceDistinctSubnets 0 is active inside the lab.",
            "Monte Carlo model is strictly mode=simulated with explicit bandwidth and rotation assumptions.",
            MANDATORY_ETHICAL_LIMITATION,
        ],
        "default_config": {
            "seed": 212121,
            "network_size": 500,
            "malicious_guard_share": 0.15,
            "malicious_exit_share": 0.15,
            "num_guards": 1,
            "guard_lifetime_days": 60.0,
            "observation_days": 360.0,
            "circuits_per_day": 10,
            "trials": 1000,
            "enforce_distinct_subnets": False,
        },
    },
    {
        "scenario_id": "S22",
        "slug": "S22-selective-packet-dropping",
        "name": "Selective packet dropping",
        "category": "availability",
        "kind": "selective_drop",
        "objective": (
            "Drop probability p of packets on an adversary relay namespace (optionally by "
            "peer or IP packet length) and statistically test circuit/stream failure change "
            "vs baseline."
        ),
        "description": (
            "Applies kernel nftables/tc selective packet dropping on the target adversary "
            "relay, measures baseline vs attack failure rates, and runs Fisher's exact test "
            "+ Wilson 95% CIs."
        ),
        "default_profile_id": "adv_availability",
        "prerequisites": ["N"],
        "required_backend": "namespaced",
        "mode": "real",
        "measurements": [
            "Baseline vs attack circuit/stream failure rates with Wilson 95% CIs",
            "Fisher exact p-value and two-proportion z-statistic",
            "Kernel nftables dropped packet and byte counters",
        ],
        "limitations": [
            "Kernel-level packet drop; not a Tor cell-aware selective drop.",
            MANDATORY_ETHICAL_LIMITATION,
        ],
        "default_config": {
            "drop_probability": 0.35,
            "direction": "both",
            "run_evaluation": True,
            "evaluation_trials": 12,
            "probe_timeout_s": 4.0,
        },
    },
    {
        "scenario_id": "S23",
        "slug": "S23-controlled-availability-degradation",
        "name": "Controlled availability degradation",
        "category": "availability",
        "kind": "availability",
        "objective": (
            "Run bounded connection exhaustion, circuit-creation flood, bandwidth "
            "exhaustion, onion degradation, or bridge disruption under active profile "
            "limits and live resource watchdog."
        ),
        "description": (
            "Executes hard-limited load against a lab target node while continuously "
            "monitoring host CPU/RAM watchdog ceilings and target process RSS/FD telemetry."
        ),
        "default_profile_id": "adv_availability",
        "prerequisites": ["L", "N"],
        "required_backend": "any",
        "mode": "real",
        "measurements": [
            "Target process RSS, open FDs, and connection/circuit failure counts",
            "Victim probe latency / reachability delta",
            "Watchdog telemetry and auto-halt status",
        ],
        "limitations": [
            "Hard-limited laboratory intensity is not representative of real-world DoS scale.",
            MANDATORY_ETHICAL_LIMITATION,
        ],
        "default_config": {
            "sub_kind": "connection_exhaustion",
            "max_connections": 60,
            "rate_per_s": 20.0,
            "duration_s": 10,
            "hold_s": 1.0,
        },
    },
]

ATTACK_CATALOGUE_BY_ID: dict[str, dict[str, Any]] = {item["scenario_id"]: item for item in ATTACK_CATALOGUE}


def assemble_limitations(
    *,
    scenario_id: str,
    profile: AdversaryProfileModel | None,
    tor_backend: str | None,
    relay_count: int | None,
    path_selection: str = "natural",
    extra: list[str] | None = None,
) -> list[str]:
    """Assemble the mandatory Limitations block from profile, backend, path mode, and network size."""
    lines: list[str] = []
    entry = ATTACK_CATALOGUE_BY_ID.get(scenario_id)
    if entry:
        lines.extend(entry.get("limitations", []))
    if profile is not None:
        lines.extend(profile.limitations)
        if profile.network_knowledge == "full_topology":
            lines.append(
                "Profile uses 'full_topology' (lab-omniscient knowledge), which is unrealistic "
                "for real-world adversaries."
            )
    if tor_backend:
        lines.append(
            f"Tor backend: {tor_backend} (path selection: {path_selection}, "
            f"lab relay count: {relay_count if relay_count is not None else 'N/A'})."
        )
    if extra:
        lines.extend(extra)

    # Deduplicate preserving order
    seen: set[str] = set()
    unique: list[str] = []
    for line in lines:
        text = line.strip()
        if text and text not in seen:
            seen.add(text)
            unique.append(text)
    return unique
