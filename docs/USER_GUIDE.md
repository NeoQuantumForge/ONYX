# ONYX — User Guide

> This guide describes the **planned** behaviour of each section. Sections become available phase by phase. Until a section
> is implemented, the UI shows "Not implemented in this phase" instead of placeholder data.

## 1. Core concepts

| Concept | Meaning |
|---|---|
| **Topology** | Your network design: nodes, links, configurations and layouts. It is versioned, and saved revisions never change. |
| **Deployment** | A topology revision turned into running infrastructure (Tor daemons, namespaces, links). |
| **Experiment** | A repeatable definition: topology revision, phases, conditions, traffic, adversary, defences, captures, seed. |
| **Run** | One execution of an experiment, with its events, measurements, captures and results. |
| **Phase** | A time window inside a run (for example baseline, attack, attack+defence) with its own settings. |
| **Mode badge** | `REAL` = produced by real software or the kernel; `SIM` = produced by a model; `INFERRED` = produced by analysis. A ⚙ marker means artificial network conditions were active. |
| **Tor backend** | *Loopback*: all daemons on 127.0.0.1, no network conditions. *Namespaced*: each daemon gets its own network namespace; needs the lab daemon. |

## 2. Interface layout

- **Header**: current topology and experiment, connection status, resource profile, and the red **Emergency Stop** button (always visible).
- **Left navigation**: the 17 sections below.
- **Right inspector**: details of the selected node, link, circuit, event or capture. The selection is shared between sections.
- **Bottom drawer**: live event stream (a compact view of the Event Timeline).

## 3. Sections

### 3.1 Overview
Shows totals and active nodes, Tor processes, active circuits, throughput, packet rate, average latency, packet loss, network health,
current experiment, attack/defence status, host CPU/RAM/disk, and recent events. Every tile shows its source when you hover over it.
Tiles show "—" when no data source is active. They never show invented values.

### 3.2 Network Architect
1. Create a topology (**New**) or start from a template (`lab-min`, `lab-small`).
2. Drag nodes from the palette: clients, relays (guard/middle/exit roles), bridges, directory authorities, onion services, servers,
   routers, observers, adversary nodes, simulated infrastructure.
3. Connect nodes by dragging between handles. Select a link to set its conditions (delay, jitter, loss, duplication, reordering, rate, direction).
4. Configure a node in the inspector: name, kind, execution type (`tor_process`, `lab_host`, `simulated`), interfaces/addresses, role,
   bandwidth, conditions, transport (bridges), target service (onion services).
5. Click **Validate**. Errors block deployment, and warnings explain the risks (for example "fewer than 3 directory authorities").
6. **Save revision** creates an immutable snapshot. **Duplicate**, **Export** (JSON/YAML) and **Import** are in the toolbar.
7. **Deploy** starts the infrastructure for the current revision. Node borders show status: grey defined, blue starting, green running,
   amber degraded, purple isolated, red failed.

Introduction and rendezvous points are roles that Tor assigns to relays at runtime. In a deployed network they appear as badges on relays
when Tor reports them. In the palette they exist only as simulated or teaching nodes.

### 3.3 Globe Mode
Shows the same topology on a 3D Earth. Drag to rotate and scroll to zoom. Click a node to select it; the selection carries over to Architect Mode.
Arcs animate only when traffic is measured on that link. Circuits are highlighted using the hops reported by Tor. Compromised (simulated),
isolated, failed and partitioned elements use the same colours as in Architect Mode. The **ILLUSTRATIVE GEOGRAPHY** watermark means that lab nodes'
positions were placed by you and are not real locations. Set positions in the inspector (latitude/longitude) or by dragging on the globe.

### 3.4 Tor Infrastructure
Shows the installation status (Tor/Chutney/PT versions), per-daemon status, bootstrap progress, consensus contents (relays and the flags they actually
received), recent Tor log warnings, and the generated torrc for each node (read-only, secrets removed) with deviations from public-network defaults highlighted.
Actions: start/stop a deployment, restart a node, send NEWNYM to a client.

### 3.5 Circuit Explorer
A table of circuits (filter by client, status, purpose, relay), plus a detail view with the status timeline, ordered hops, attached streams, build time,
per-circuit throughput, and the link conditions on each hop. Onion-service circuits are grouped by purpose (client intro/rend, service intro/rend).
**Directed circuit** lets you build a circuit with a chosen path for lab experiments; such runs are marked "path selection overridden".
Fields that Tor does not provide are shown as unavailable.

### 3.6 Attack Laboratory
Choose a scenario (S13–S23), then an adversary profile. The panel shows the objective, the required infrastructure, capabilities, observation points,
available metadata, assumptions and limitations. **Validate** runs the safety checks; **Start** runs the attack inside the current run's attack phase.
Results show measured impact with mode badges. Compromised nodes carry a "SIMULATED COMPROMISE" label everywhere.

### 3.7 Defence Laboratory
Choose a defence: isolation (network / process / authority rejection), Tor padding options, ONYX cover traffic, shaping, rate limiting, DoS defences,
configuration audit. Each defence shows where it comes from (Tor-native, network-level, ONYX-implemented). The **Attack vs Defence** wizard builds a
phased comparison experiment with repetitions and lets you set decision thresholds in advance.

### 3.8 Protocol Laboratory
Inspect and validate Tor and transport configurations: option allow-list, bridge lines, transport availability (obfs4 supported; WebTunnel and
Snowflake marked experimental with their requirements), and comparisons of transport configurations under the same network conditions.

### 3.9 Tunnel Observatory
*(Interpretation pending owner confirmation.)* A transport-level view of bridges and pluggable-transport connections: live connections to bridge and PT ports,
handshake and traffic signatures from captures (packet size and timing distributions), and side-by-side plain vs obfs4 signatures. Obfuscation changes
observable features; it does not make traffic invisible.

### 3.10 Packet Intelligence
Start a capture by choosing a node and a vantage point (client uplink, relay interfaces, server uplink, exit egress, bridge port, link, loopback), with an
optional BPF filter and limits. Browse summaries (protocol hierarchy, conversations, flows), a paged packet table with display filters, size histograms
(IP / TCP payload / TLS record shown separately), TCP statistics, throughput and burst analysis. Import and export PCAP/PCAPNG. Captures are linked to
runs and appear on the timeline. Tor content is encrypted and is never shown; cell counts are labelled as estimates.

### 3.11 Traffic Research
Run analyses on stored data: correlation (Pearson, Spearman, cross-correlation with confidence intervals), packet-size and timing analysis, website
fingerprinting (dataset builder, train/test split, metrics, confusion matrix), and anomaly detection. Each result lists its input artefacts (with hashes),
parameters, seed and limitations.

### 3.12 Performance Laboratory
Live and historical charts for RTT, TTFB through Tor, throughput (goodput and wire), loss, jitter, packet rate, circuit build time, recovery time and
resource use. Apply or clear link conditions during a run; every change is marked on the charts.

### 3.13 Adversary Console
Create and edit adversary profiles: controlled nodes, observation points, available metadata, observation duration, network knowledge, resources,
capabilities, assumptions, expected observations. Profiles are validated so that an adversary cannot be given data its observation points could not see.

### 3.14 Experiment Builder
Build an experiment step by step: objective → topology revision → infrastructure (backend, profile) → phases (duration, conditions, traffic, attack,
defence, captures) → analyses → repetitions and seed. Start from catalogue templates S01–S30. Actions: save (new version), duplicate, validate, run,
stop, re-run, compare runs.

### 3.15 Event Timeline
All events in order, with filters (category, severity, mode, node, experiment, run). Zoom into a time range to line up conditions, Tor events and capture
metrics. **Playback** replays a recorded run's timeline in Architect and Globe Modes.

### 3.16 Reports
Generate PDF, CSV or JSON reports for one or more runs, and download the associated PCAP/PCAPNG files. Reports group content by mode and always include
methodology, limitations and environment details.

### 3.17 Settings
Resource profile (Lightweight / Research / Advanced), paths, capture quotas, Tor and transport binary paths, lab daemon status and self-test, API token
rotation, data retention.

## 4. Worked example: does packet loss slow circuit construction?

1. Architect: load `lab-small`, set the backend to *Namespaced*, then **Validate** and **Save revision**.
2. Experiment Builder: start from template **S09 Packet loss**. Phases: `baseline` (300 s, no loss) → `loss-2` (2 % loss on client links) →
   `loss-5` (5 %) → `restore`. Repetitions: 5.
3. Run. Watch circuits in the Circuit Explorer and link conditions highlighted in Globe Mode.
4. Traffic Research → Comparison: circuit build time and goodput per phase, with confidence intervals and effect sizes.
5. Reports → PDF. The report states that the conditions were emulated with netem in a private lab network.

## 5. Emergency stop

Press **Emergency Stop** in the header (or run `python -m app.cli panic` in a terminal). ONYX stops all lab processes, removes emulated conditions,
firewall rules and namespaces, and shows a list of anything it could not remove. Experiment data already recorded is kept.

## 6. Interpreting results responsibly

- Results describe this laboratory: a small private network with synthetic traffic and synchronised clocks.
- Correlation and classification results are statistical evidence under stated assumptions. They are not proof of identity.
- A simulated attack succeeding in the lab does not show that it would succeed against the public Tor network.
- Read the **Limitations** section of every result and report.
