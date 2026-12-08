# ONYX — Attack Laboratory & Adversary Model Engine

## 1. Principles

1. **Lab only.** Attack operations target only nodes in an ONYX deployment. The engine refuses any target outside
   the deployment's node set; there are no free-form host/IP targets.
2. **Simulated intent, real observation.** ONYX does not ship modified Tor binaries. An "adversary relay" is a
   normal lab relay designated as adversary-controlled. ONYX then (a) collects what that vantage point can
   genuinely observe (captures on its interfaces, its own control-port events, its logs) and (b) optionally
   degrades its behaviour using kernel mechanisms (drop, delay, shutdown). Content-level manipulation of Tor cells is
   out of scope.
3. **Visibility is constrained by the adversary profile.** Analyses may only consume data sources that the profile's
   observation points could see. This is enforced in code (§2.3), not merely documented.
4. **Every result is labelled** `real`, `simulated` or `inferred`, with assumptions and limitations attached.
5. **Resource bounds and emergency stop** are always active (see SECURITY_MODEL).

## 2. Adversary Model Engine

### 2.1 Profile schema

```yaml
id: adv_malicious_guard
name: Malicious guard relay
controlled_nodes: [relay-guard-2]          # topology node names; may be empty for passive observers
observation_points:
  - node: relay-guard-2
    vantage: relay_interfaces                # relay_interfaces | link | client_uplink | server_uplink | exit_egress
    data_sources: [pcap_metadata, own_control_events, own_logs]
metadata_available:                          # declarative, checked against data_sources
  - packet_timestamps
  - packet_sizes_ip
  - connection_endpoints                     # which IPs connect to the relay
  - tls_record_lengths
network_knowledge: consensus                 # none | consensus | full_topology (lab-omniscient, labelled unrealistic)
computational_resources: commodity           # informational: commodity | cluster | unbounded (model param only)
observation_duration_s: 1800
capabilities: [observe, drop_selective, delay, shutdown]
assumptions:
  - Client selects this relay as guard (natural selection or directed path — stated per run)
limitations:
  - Sees client IP and middle relay identity, not destination or content
expected_observations:
  - Timing/volume of client↔guard TLS traffic
```

### 2.2 Built-in profiles

| Profile | Controls / observes | Can see | Cannot see |
|---|---|---|---|
| Passive network observer | A link (e.g. client uplink) | Endpoints of TLS connections (client ↔ guard/bridge), timing, IP sizes, TLS record lengths | Circuit path beyond first hop, destination, content, cell commands |
| Malicious guard | Guard relay | Client IP, previous/next hop identity, timing/volume of all circuits from that client through it | Destination, stream content, other hops beyond the middle |
| Malicious middle | Middle relay | Guard and exit identities, timing/volume | Client IP, destination, content |
| Malicious exit | Exit relay | Destination host/port, unencrypted application data **if** the application protocol is plaintext (HTTP); for HTTPS only TLS metadata (SNI, sizes, timing) | Client IP, guard identity |
| Multiple-relay adversary | Set of relays (e.g. guard + exit) | Union of above; enables end-to-end correlation **when** both ends are on the same circuit | Anything outside controlled points |
| Simulated Sybil adversary | k injected relays (real, small k) and/or fraction f (model) | Per-circuit compromise events (measured for real relays, sampled for model) | — |
| Compromised onion-service host | Service host | Its own traffic, intro/rend circuit events from its own Tor | Client IP (client is behind its own circuit) |
| Network availability adversary | Capability to load/drop/partition selected lab nodes | Effect on availability metrics | — (no privacy observations) |

### 2.3 Visibility enforcement

Captures and event streams are tagged with `vantage` and `node_id`. Analysis jobs launched "as adversary X" receive a
`VisibilityContext` that filters inputs to sources in X's `observation_points`. A job requesting a disallowed source
fails with `ADVERSARY_VISIBILITY_VIOLATION`. Ground-truth (lab-omniscient) data — e.g. which client actually made
which request — is available only to the **evaluation** step that scores the adversary, never to the adversary's
inference step.

## 3. Attack experiment structure

Every attack experiment (UI and API) contains: name, objective, description, required infrastructure, adversary
profile, configuration, safety validation result, execution status, observations, measurements, results,
limitations. Execution runs within an experiment phase:

```mermaid
flowchart LR
  B["Baseline phase<br/>no adversary actions"] --> A["Attack phase<br/>profile active"] --> D["(optional) Defence phase"] --> E["Evaluation<br/>vs ground truth"]
```

## 4. Scenario designs

### 4.1 Relay compromise (S13–S16)

- **Mechanism**: mark node(s) `simulated_compromise=true` → event `attack.node_compromise_simulated` (mode
  `simulated`); start captures at the profile's vantage points; subscribe to the node's own control events
  (where its data sources allow).
- **Measured impact**: fraction of client circuits traversing compromised nodes (from client `CIRC` events — real),
  fraction of circuits with compromised guard **and** exit (end-to-end exposure — real in the lab), metadata volume
  collected at each point, and, for exits, the share of observed streams that were plaintext vs TLS.
- **UI**: compromised nodes show a red halo + "SIMULATED COMPROMISE" in both views; a panel lists capabilities,
  observation points, available metadata, assumptions, measured impact, limitations.
- **Limitation statement (auto-included)**: "This is a laboratory designation. No Tor software was modified and no
  real relay was compromised. Results reflect this lab's relay count, weights and path-selection mode."

### 4.2 Traffic correlation (S17)

- **Setup**: N concurrent clients fetch from lab servers via Tor with seeded, distinct traffic patterns. Observation
  points: client uplinks (entry side) and exit egress / server uplinks (exit side). Ground truth = (client, flow)
  mapping from the traffic generator.
- **Feature series**: per flow, bytes per time bin (bin width Δ configurable: 10–1000 ms), packet counts, burst
  sequences, inter-arrival times; direction-separated.
- **Methods** (in `research/correlation.py`):
  - Pearson r on binned series; 95 % CI via Fisher z-transform (with caveat on autocorrelation — effective sample size
    corrected using lag-1 autocorrelation, or block bootstrap).
  - Spearman ρ with bootstrap CI.
  - Normalized cross-correlation over lags ±L to estimate path delay; peak value and lag reported.
  - Time-series comparison: DTW distance optional.
- **Matching evaluation**: for every entry flow, rank candidate exit flows by score; report top-1/top-k accuracy,
  ROC/AUC over all pairs, TPR at fixed FPR, and **base-rate-adjusted precision** for the given number of concurrent
  flows. Results are `inferred`.
- **Required statement**: correlation provides statistical evidence under the lab's assumptions (few flows,
  synchronized clock, controlled traffic) and is not proof of identity or of real-world deanonymization.

### 4.3 Packet-size and timing analysis (S18–S19)

Distributions of IP packet sizes, TLS record lengths (from TShark), inter-arrival times and burst sizes per vantage
point and condition. Kolmogorov–Smirnov / Mann–Whitney tests between conditions (e.g. with/without padding).
Explicitly distinguishes IP size, TCP payload length, TLS record length, and the (inferred) number of 514-byte cells.

### 4.4 Website fingerprinting (S20)

- **Lab "websites"**: `site_profile` servers serving synthetic pages (seeded HTML + N resources of specified sizes,
  optional third-party-like fetches to other lab servers). Default closed world: 20–50 sites.
- **Collection**: scripted client (`onyx-trafficgen` page-load mode) loads each site over Tor M times (e.g. 40–100)
  with fresh circuits (`NEWNYM` between visits where configured); capture at client uplink only (passive observer
  vantage).
- **Features**: k-FP-style statistical features (Hayes & Danezis, 2016) and CUMUL-style cumulative size features
  (Panchenko et al., 2016): packet counts per direction, total bytes, burst counts and sizes, inter-arrival stats,
  duration, cumulative size curve sampled at fixed points.
- **Pipeline**: scikit-learn; Random Forest and k-NN baselines; stratified **split by visit session** (never by
  packet); training/testing sets frozen and hashed before training; k-fold CV for model selection on training data
  only; final test once.
- **Metrics**: accuracy, macro precision/recall/F1, per-class confusion matrix, false-positive rate; open-world
  variant with unmonitored sites reports TPR/FPR and precision at realistic base rates. Chance baseline always shown.
- **Limitation**: synthetic sites, scripted client, tiny network, stable conditions → results overstate real-world
  feasibility; classifier performance does not imply identification of Tor users in general.

### 4.5 Sybil modelling (S21)

Two complementary modes, never mixed in one figure without labels:

| Mode | Mechanism | Output |
|---|---|---|
| **Deployed (real)** | Add k real adversary relays (shared `MyFamily` optional) to the lab network; run M circuits per client | Measured fraction of circuits with ≥1 adversary hop, with adversary guard, with adversary guard+exit; time-to-first-compromise |
| **Model (simulated)** | Monte Carlo of Tor-like bandwidth-weighted path selection over a synthetic population (network size n, malicious fraction / bandwidth share f_g, f_e, guard lifetime, number of guards, observation duration); seeded | Distribution of P(compromise) over time with CIs; compared with the analytic first-order approximation P(guard∧exit) ≈ f_g · f_e per circuit and 1 − (1 − f_g)^r for r guard rotations |

Model assumptions are stored with the result (weights, rotation policy, no bandwidth-authority measurement, no
family/subnet restrictions unless enabled). Lab caveat: `EnforceDistinctSubnets 0` removes Tor's /16 Sybil
mitigation inside the lab; the model can toggle an equivalent constraint to show its effect.

### 4.6 Availability & resource exhaustion (S22–S23, plus availability parts of S10/S11)

| Scenario | Mechanism | Measurements |
|---|---|---|
| Connection exhaustion | Lab traffic generator opens many TCP/TLS connections to a target relay's ORPort (bounded count, rate, duration) | Target fds/CPU/RSS, client circuit build time & failure rate, `ORCONN` failures |
| Circuit-creation flood | Many lab clients/controllers launching circuits through a target relay (bounded) | Same + relay DoS-mitigation log events |
| Bandwidth exhaustion | Bulk downloads through target relay or saturating its link (tc rate) | Throughput degradation for victim clients |
| Onion-service degradation | Bounded intro-request load from lab clients | Service reachability, time-to-connect, intro circuit failures |
| Selective packet dropping | nftables/tc on adversary relay namespace dropping a subset (e.g. probability p, by peer, by size class) | Circuit failures, retransmissions, recovery behaviour |
| Partition | nftables partition between node sets | Consensus/bootstrap effects, circuit failures, recovery time after heal |
| Bridge availability | Block/delay bridge ORPort or PT port | Client bootstrap success via bridge, fallback behaviour |

Hard limits per profile (max connections, max rate, max duration), watchdog that stops the attack when host CPU/RAM
exceed thresholds, and `POST /system/panic` always available.

## 5. Safety validation (per attack)

Before starting: target nodes belong to the active deployment; deployment isolation verified (§SECURITY_MODEL 4);
parameters within profile limits; required capabilities available; cleanup actions registered in labd journal.
Failure → `experiment.refused` with the failing check.

## 6. Outputs

Each attack produces: event series, measurements (mode-tagged), captures with vantage tags, analysis results with
inputs' hashes, and a generated "Limitations" block assembled from the profile, the Tor backend (loopback/namespaced),
path-selection mode (natural/directed) and network size.
