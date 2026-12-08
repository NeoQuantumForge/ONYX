# ONYX — Defence Laboratory

## 1. Principles

- A defence is an **action with a measurable hypothesis** ("isolating relay X restores circuit success rate to
  baseline within T seconds"; "padding reduces fingerprinting F1 by Δ at bandwidth cost C").
- Effectiveness is never asserted; it is the output of a comparison between runs/phases with statistics and CIs.
- Each defence is tagged by origin: **Tor-native** (a Tor configuration option), **network-level** (kernel
  mechanisms applied by labd), or **ONYX-implemented** (application-layer mechanism provided by ONYX, not part of Tor).

## 2. Defence catalogue

### 2.1 Node isolation (S24)

| Step | Mechanism | Observable |
|---|---|---|
| Identify suspicious node | Anomaly detector output, or user designation from the Attack Lab | `defence.anomaly_detected` (inferred) |
| Isolate | labd: nftables drop all traffic to/from node's namespace (network isolation) **or** stop the Tor process **or** remove relay from authorities' votes (`AuthDirReject`/`AuthDirBadExit` style options on lab authorities) and wait for next consensus | `defence.node_isolated`; node status `isolated` in both views |
| Recovery monitoring | Client `CIRC` events, probe success | Time until all active probes succeed on circuits avoiding the node; number of failed circuits during transition |

Isolation via authorities demonstrates the consensus-based response path and its latency (one or more voting
intervals); network isolation demonstrates immediate but blunt removal. Both are measurable and comparable.

### 2.2 Traffic protection (S25, S26)

| Defence | Origin | Mechanism | Expected trade-off measured |
|---|---|---|---|
| Tor connection padding | Tor-native | `ConnectionPadding 1` / `ReducedConnectionPadding` on clients; relay behaviour via consensus params set on lab authorities | Overhead bytes vs. change in idle-channel observability |
| Tor circuit padding machines | Tor-native | `CircuitPadding` (default machines mainly target onion-service circuit setup) | Effect on HS circuit-setup fingerprintability; overhead |
| Constant-rate / burst-masking cover traffic | ONYX-implemented | `onyx-trafficgen` cover mode on client: fixed-rate dummy requests through the same Tor client to a lab sink | Bandwidth & latency overhead vs. fingerprinting/correlation degradation |
| Traffic shaping | Network-level | `tbf`/`htb` at client uplink to smooth bursts; `netem` delay jitter as timing obfuscation | Throughput/latency cost vs. timing-feature degradation |
| Rate limiting | Tor-native + network-level | `RelayBandwidthRate/Burst`, `tc` policing | Victim throughput vs. exhaustion resilience |
| Connection monitoring | ONYX-implemented | Sampling of relay fds/connection counts, `ORCONN` rates | Detection latency |
| Anomaly detection | ONYX-implemented | §2.5 | TP/FP rates |

Important caveat recorded in reports: ONYX-implemented padding/shaping are **not** Tor features and their results do not
describe Tor's built-in protection.

### 2.3 Availability defences

| Defence | Origin | Options |
|---|---|---|
| Relay DoS mitigation | Tor-native | `DoSCircuitCreationEnabled`, `DoSConnectionEnabled` and related thresholds (relay/authority consensus params) |
| Onion-service intro DoS defence | Tor-native | `HiddenServiceEnableIntroDoSDefense` + rate/burst |
| Onion-service proof-of-work | Tor-native | `HiddenServicePoWDefensesEnabled` — available only if the installed Tor was built with PoW support; detected at runtime, otherwise marked unavailable |
| Resource limits | Network-level / OS | cgroup CPU/memory limits on relay processes (if available), `tc` rate caps |

### 2.4 Network resilience (S11, S12, S27, S30)

- **Node recovery**: restart policy, measured time-to-healthy.
- **Alternative circuit construction**: observe Tor's automatic rebuilds after failures (`CIRC FAILED/CLOSED` →
  new `LAUNCHED`); measure recovery time and number of attempts.
- **Bridge alternatives**: clients configured with multiple bridges (plain/obfs4); block one, measure fallback time.
- **Partition recovery**: heal partition, measure time to consensus convergence and client recovery.
- **Relay health monitoring**: liveness, control responsiveness, log warnings → health score (documented formula,
  inputs listed; not an opaque score).
- **Service availability**: onion service and exit-path reachability probes during faults.

### 2.5 Anomaly detection (S28)

- Inputs: per-node time series (connection count, new-connection rate, bytes in/out, circuit failures seen by clients
  through that relay, CPU/RSS).
- Baseline detectors: rolling z-score / EWMA control charts with documented thresholds.
- Optional ML: Isolation Forest (scikit-learn) trained **only** on baseline-phase windows of the same or earlier runs.
- Evaluation: attack windows and targets are known ground truth in the lab → TP, FP, TN, FN per window, precision,
  recall, F1, detection latency; results `inferred`.

### 2.6 Protocol and configuration protection

| Check | Method |
|---|---|
| Invalid / unsupported settings | `protocols/registry` validates torrc options against an allow-list per node kind and the installed Tor version (`tor --verify-config -f`) |
| Unsafe experimental configurations | Preflight rules: public DirAuthority/FallbackDir present, exit policy wider than lab CIDR, non-loopback control port, missing `TestingTorNetwork` |
| Configuration drift | SHA-256 of generated torrc stored at deploy; periodic `GETCONF` of key options via Stem compared with intended values → `defence.config_drift_detected` |
| Integrity failures | Hashes of Tor/PT binaries recorded per run; mismatches between runs flagged; PCAP/report files hashed on write and verified on read |
| Downgrade indicators | Heuristic, labelled as such: bridge configured with obfs4 but client capture shows Tor-TLS handshakes to that bridge's ORPort; TLS versions below expected in TShark output; PT process absent while bridge configured |

## 3. Attack-versus-defence comparison (S29) — core workflow

```mermaid
flowchart LR
  A["1 Baseline"] --> B["2 Record measurements"] --> C["3 Attack scenario"] --> D["4 Record impact"]
  D --> E["5 Apply defence"] --> F["6 Repeat attack with defence"] --> G["7 Compare"] --> H["8 Report"]
```

Implementation:
- A **comparison experiment** is an experiment definition with phases `baseline`, `attack`, `attack+defence`
  (and optional `defence-only` to isolate the defence's own cost), repeated R times with seeds `seed + i`.
- Comparison metrics per phase: primary attack-success metric (e.g. fingerprinting F1, correlation AUC, circuit
  failure rate, service reachability) and cost metrics (bandwidth overhead, latency, throughput, CPU).
- Statistics: per-metric mean, median, CI (bootstrap, 95 %), effect size (Cliff's delta or Cohen's d as appropriate),
  Mann–Whitney U or Welch's t for differences; R ≥ 5 recommended, UI warns when R is too small to support a claim.
- Output: a trade-off table and chart ("security metric vs. cost"), with conclusion text generated only from
  thresholds the user set in advance (e.g. "Δ F1 < −0.1 with p < 0.05") — otherwise "inconclusive".

## 4. Defence lifecycle events

`defence.activated` → (effects: `defence.node_isolated`, `.padding_enabled`, `.shaping_applied`) → `defence.deactivated`.
All defences are reversible and are reverted during cleanup; reversal success is recorded.
