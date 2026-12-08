# ONYX — Experiment Catalogue

Each scenario ships as `experiments/scenarios/SNN-<slug>.yaml` (an experiment definition template). Prerequisite codes:

- **L** – Loopback Tor backend sufficient (no labd)
- **N** – Namespaced backend (labd with `NET_ADMIN` + `SYS_ADMIN`)
- **C** – Live capture (labd with `NET_RAW`)
- **PT** – obfs4 binary installed
- **SIM** – Model-only part (no infrastructure)

Default topology "lab-small": 3 directory authorities, 3 guard-role, 3 middle-role, 3 exit-role relays, 2 clients,
1 HTTP(S) server, 1 onion service (15 Tor processes + 1 lab-host server; fits Research profile; a reduced 3-auth/5-relay/1-client
variant fits Lightweight).

## Normal operation

| ID | Scenario | Methodology | Prereq. | Measurements | Limitations |
|---|---|---|---|---|---|
| S01 | Private Tor network initialization | Deploy lab-small; record bootstrap of authorities, relays, clients | L | Time to first consensus, per-client bootstrap time, flags assigned vs requested | Testing-network voting intervals ≠ public network |
| S02 | Circuit construction | Clients build M circuits (natural selection); record CIRC lifecycle | L | Build-time distribution, failure rate & reasons, hop-role distribution | Small relay set → limited path diversity |
| S03 | Circuit monitoring | Long-running clients with periodic traffic; observe rotation (`MaxCircuitDirtiness`), reuse, guard stability | L | Circuit lifetime, rebuild counts, guard changes | Testing defaults may shorten some intervals |
| S04 | Multiple-client traffic | K clients with mixed traffic profiles through shared relays | L (N for conditions) | Per-client goodput/TTFB, relay BW, fairness (Jain index) | Host CPU contention can dominate at high K |
| S05 | Onion-service availability | Clients connect to lab onion service repeatedly | L | Descriptor publish/fetch times, time-to-connect, intro/rend points, success rate | Vanguards-lite/HSDir behaviour in tiny networks differs from public |

## Network conditions

| ID | Scenario | Methodology | Prereq. | Measurements | Limitations |
|---|---|---|---|---|---|
| S06 | High latency | Baseline → add 50/150/300 ms delay on client or relay links → restore | N | RTT, TTFB, circuit build time, build-timeout adaptation (`BUILDTIMEOUT_SET`) | netem delay is per-egress; RTT increase = sum on both directions |
| S07 | Variable jitter | Delay with jitter 10–100 ms (normal/pareto); compare with/without reorder-avoidance | N | Jitter, TCP retransmissions, throughput, TTFB variance | netem jitter can reorder packets — reported as side effect |
| S08 | Bandwidth restriction | tbf at 0.5/2/10 Mbit/s on selected links | N | Goodput, queueing delay, Tor `BW` | Shaping location affects results; documented per run |
| S09 | Packet loss | Random and Gilbert-Elliott loss 0.5–10 % | N | Throughput collapse curve, retransmissions, circuit failures | TCP congestion control version recorded; affects results |
| S10 | Network partition | Partition {client+guards} from {exits}, or split authorities | N | Circuit failures, consensus effects, heal → recovery time | Partition at core bridge only |
| S11 | Relay failure | Kill a relay in active circuits | L/N | Stream failures, time to rebuild, number of affected circuits | Process kill ≠ all real-world failure modes |
| S12 | Circuit recovery | Combine S11 with conditions; compare recovery under latency/loss | N | Recovery time distribution vs condition | Recovery definition per §RESEARCH_METHODOLOGY 3 |

## Adversarial research

| ID | Scenario | Methodology | Prereq. | Measurements | Limitations |
|---|---|---|---|---|---|
| S13 | Simulated malicious guard | Designate guard; capture at its interfaces; natural vs directed selection | L+C (N recommended) | % client circuits through it, metadata collected, client IPs observed | Simulated designation; no Tor modification |
| S14 | Simulated malicious middle | As S13 for middle | L+C | Hop exposure, observable neighbours | Middle sees neither client nor destination |
| S15 | Simulated malicious exit | Exit egress capture; HTTP vs HTTPS traffic mix | L+C | Plaintext vs TLS share, destinations observed | Lab destinations only; HTTPS content never visible |
| S16 | Multiple-relay adversary | Guard+exit (or k relays) designated | L+C | % circuits with both ends controlled; time-to-first end-to-end exposure | Lab weights not representative |
| S17 | Traffic correlation | N clients, entry & exit captures, correlation suite | N+C | Pearson/Spearman/xcorr with CIs, top-k accuracy, ROC/AUC, base-rate precision | Synchronized clocks, few flows, controlled patterns |
| S18 | Packet-size analysis | Size distributions at vantages, IP vs TCP vs TLS | C | Histograms, KS tests across conditions | Offload settings affect sizes |
| S19 | Timing analysis | IAT/burst analysis; effect of netem jitter on timing features | N+C | IAT distributions, burst stats | Host timer resolution |
| S20 | Website fingerprinting | Closed (and optional open) world over synthetic sites | L+C (N preferred) | Accuracy, macro P/R/F1, FPR, confusion matrix, chance baseline | Synthetic sites; overstates feasibility |
| S21 | Sybil simulation | Deployed k relays + Monte-Carlo model | L (real part), SIM | Measured circuit compromise fractions; modelled P(compromise) over time with CIs | Model assumptions explicit; tiny real k |
| S22 | Selective packet dropping | Adversary relay drops p % of packets (by peer/size) | N | Circuit/stream failures, retransmissions, client behaviour | Kernel-level drop; not a cell-aware attack |
| S23 | Controlled availability degradation | Bounded connection/circuit flood vs relay or onion service | L (N for isolation) | Victim build time/failures, target CPU/RSS/fds | Hard-limited intensity; not representative of real DoS scale |

## Defensive research

| ID | Scenario | Methodology | Prereq. | Measurements | Limitations |
|---|---|---|---|---|---|
| S24 | Compromised-node isolation | S13/S23 then isolate via network vs authority rejection | N (authority variant: L) | Time to exclusion, failed circuits during transition | Consensus latency depends on testing intervals |
| S25 | Traffic padding comparison | S20/S17 with Tor padding options and ONYX cover traffic | L+C | Δ attack metric, bandwidth overhead, latency cost | ONYX cover traffic ≠ Tor feature |
| S26 | Traffic shaping comparison | Uplink smoothing (tbf/htb) vs none | N+C | Δ timing-feature utility, throughput cost | Shaping in kernel, not in Tor |
| S27 | Bridge configuration comparison | Plain bridge vs obfs4 bridge (WebTunnel when available) under identical conditions | N+C+PT | Bootstrap time, throughput, overhead, packet-size/timing signature differences | Offline lab; obfuscation ≠ invisibility |
| S28 | Anomaly detection | Baseline training, injected attacks, detector evaluation | L/N | TP/FP/TN/FN, precision/recall/F1, detection latency | Ground truth only exists in lab |
| S29 | Attack-versus-defence comparison | Phased baseline/attack/attack+defence/defence-only × R repetitions | depends on chosen pair | Effect sizes, CIs, trade-off table | Conclusions only against pre-set thresholds |
| S30 | Network recovery comparison | Compare restart policies / multiple bridges / isolation methods after faults | N | Recovery-time distributions, availability % | Same as S12 |

## Scenario file format (abridged)

```yaml
catalogue_ref: S17-traffic-correlation
name: Traffic correlation — entry vs exit observation
objective: Quantify how well binned volume series at entry and exit vantages match ground-truth flows
topology: { template: lab-small, clients: 6 }
infrastructure: { tor_backend: namespaced, resource_profile: research }
adversary_profile: adv_multi_relay_guard_exit
seed: 424242
repetitions: 5
phases:
  - name: baseline
    duration_s: 300
    traffic: [{ path: tor_socks, transport: http, pattern: bursty, clients: 6 }]
    captures:
      - { vantage: client_uplink, nodes: all_clients }
      - { vantage: server_uplink, nodes: [web-1] }
analysis:
  - { kind: correlation, bin_ms: [50, 100, 500], lag_window_ms: 2000, methods: [pearson, spearman, xcorr] }
```
