# ONYX — User Guide

All **17 workspace sections** are active and bound to live backend telemetry, real private Tor infrastructure, kernel network emulation (`onyx-labd`), packet dissection, statistical/ML analytics, experiment orchestration, and 18-section reporting.

## 1. Core concepts

| Concept | Meaning |
|---|---|
| **Topology** | Your network design: nodes, links, configurations and layouts. It is versioned, and saved revisions never change. |
| **Deployment** | A topology revision turned into running infrastructure (Tor daemons, namespaces, links). |
| **Experiment** | A repeatable definition: topology revision, phases, conditions, traffic, adversary, defences, captures, seed. |
| **Run** | One execution of an experiment, with its events, measurements, captures and results. |
| **Phase** | A time window inside a run (for example `baseline`, `attack`, `defence`, `restore`) with its own settings. |
| **Mode badge** | `REAL` = produced by real software or the kernel; `SIM` = produced by a model; `INFERRED` = produced by analysis. An `EMULATED` marker means artificial kernel `tc`/`nftables` conditions were active. |
| **Tor backend** | *Loopback*: all daemons on `127.0.0.1`, no per-node network conditions. *Namespaced*: each daemon gets its own Linux network namespace; requires `onyx-labd`. |

## 2. Interface layout

- **Header**: ONYX version, active topology and experiment, live WebSocket status (`seq #`), active resource profile, **Data Scope** provenance modal, collapsible **Inspector** toggle, **Operator / Unlock** session control, and the red **Emergency Stop** button (always visible).
- **Left navigation**: all 17 active workspace sections organized into five functional groups.
- **Right inspector**: details of the selected node, link, circuit, event, or capability (selection is shared across sections).
- **Bottom drawer**: expandable live event stream showing ordered, provenance-badged events in real time.

![ONYX Overview Dashboard](screenshots/01_overview.png)

Click **Data Scope** in the top header at any time to inspect the authoritative **About This Data — Provenance & Laboratory Isolation Scope** reference modal:

![ONYX Data Scope & Provenance Modal](screenshots/02_data_scope_provenance.png)

## 3. Sections

### 3.1 Overview
Displays live control-plane & database health, host CPU/RAM telemetry (`monitor:psutil`), dynamic Tor process admission budget, loaded topology summary, live Tor daemon & circuit counts, `onyx-labd` kernel emulation readiness, Packet Intelligence capability status, active experiment/job counters, POSIX runtime filesystem checks, recent ordered events, and live capability & host tool tables. Every tile exposes its data source on hover and never displays fabricated metrics.

### 3.2 Network Architect
1. Create a topology (**New**) or load a preset (`lab-min`, `lab-small`, `lab-min-ns`, `lab-small-ns`).
2. Drag nodes from the palette: clients, relays (guard/middle/exit roles), bridges, directory authorities, onion services, servers, routers, observers, adversary nodes, and simulated infrastructure.
3. Connect nodes by dragging between handles. Select a link to configure kernel `tc netem`/`tbf` conditions (delay, jitter, loss, duplication, reordering, rate, direction).
4. Configure node properties in the inspector: name, kind, execution type (`tor_process`, `lab_host`, `simulated`), role, bandwidth, transport, or target service.
5. Click **Validate** to check L3/Tor/isolation rules; **Save revision** creates an immutable snapshot with `If-Match` optimistic concurrency. **Duplicate**, **Export** (JSON/YAML), and **Import** preserve lossless SHA-256 round-trips.

### 3.3 Globe Mode
Displays the active topology on an offline-textured 3D Earth (React Three Fiber) with instanced node glyphs and synchronized runtime status. Click any node to share selection with Architect Mode. The **ILLUSTRATIVE GEOGRAPHY** disclosure confirms that lab coordinates are user-assigned and never represent real-world relay locations.

### 3.4 Tor Infrastructure
Shows installed Tor/PT versions, per-daemon bootstrap progress (`0–100%`), consensus contents with actual assigned flags (`Guard`, `Exit`, `HSDir`, `Fast`, `Running`), recent Tor log warnings, and audited redacted `torrc` files highlighting lab-only deviations from public Tor defaults. Supports deploying/stopping networks, restarting nodes, and sending `SIGNAL NEWNYM`.

### 3.5 Circuit Explorer
Lists real circuits observed via Tor's ControlSocket (`CIRC`/`STREAM`/`CIRC_BW`), filterable by client, status, purpose, relay, or path selection. Inspect ordered hops mapped to topology nodes, attached streams, build time, and v3 onion-service introduction/rendezvous roles. Controller-directed circuits are explicitly tagged `path_selection = directed`.

### 3.6 Attack Laboratory
Run controlled laboratory scenarios (`S13–S23`) bound to validated adversary profiles: relay vantage compromise (`SIMULATED COMPROMISE` badge everywhere), selective packet dropping (`S22`), resource-bounded availability testing with automatic watchdog shutdown (`S23`), and deployed + Monte Carlo Sybil models (`S21`).

### 3.7 Defence Laboratory
Apply and measure Tor-native, network-level, and ONYX-implemented defences: node isolation (network / process / authority rejection with recovery timing), Tor connection/circuit padding, ONYX cover traffic, shaping, DoS defences, live Tor configuration drift auditing, and phased **Attack vs Defence (`S29`)** comparisons with confidence intervals and effect sizes.

### 3.8 Protocol Laboratory
Inspect the curated Tor option allow-list, test bridge lines against private lab-CIDR containment, audit `torrc` files for public-network leakage, compare pluggable transport feasibility (`none`, `obfs4`, `webtunnel`, `snowflake`, `meek`), and use the **WebTunnel Offline Stretch — Lab-CA PKI & TLS 1.3 Fronting Planner** to provision an OpenSSL Lab Root CA (`0600` private keys in `ONYX_RUNTIME_DIR/pki`), issue SAN-verified leaf certificates, and generate lab-contained WebTunnel bridge lines & reverse-proxy snippets:

![ONYX Protocol Laboratory & WebTunnel Lab-CA Planner](screenshots/03_protocol_lab_webtunnel.png)

### 3.9 Tunnel Observatory
Transport-layer view of bridges and pluggable-transport channels: live bridge/PT `ORCONN` connections, live SOCKS5h transport probes, and capture-backed packet-size/timing comparisons between plain TLS bridges and `obfs4` bridges.

### 3.10 Packet Intelligence
Capture live namespace traffic via `onyx-labd` (`dumpcap` PCAPNG with ring buffers, quotas, and `tcpdump -d` BPF validation) or import offline PCAP/PCAPNG files (streaming upload capped at 128 MiB). Inspect protocol hierarchy, flows, paged packet tables with TShark display filters, kernel counter agreement (`≤ 2%`), separated size histograms (`frame.len`, `ip.len`, `tcp.len`, `tls.record.length`), and approximate Tor cell estimates (`INFERRED`).

### 3.11 Traffic Research
Run reproducible statistical and ML analyses on stored captures and measurements: descriptive statistics & bootstrap CIs, multi-method correlation (`Pearson`, `Spearman`, cross-correlation with lag recovery, DTW), website fingerprinting with strict session-disjoint train/test splits and chance/majority/bytes baselines, anomaly detection, and multi-group comparisons. Every result records its input artefact SHA-256 hashes and seed.

### 3.12 Performance Laboratory
Monitor live and historical RTT, Tor TTFB, goodput/wire throughput, packet loss, jitter, circuit build time, and host resource load. Apply or clear live `tc netem`/`tbf` link conditions, `nftables` partitions, and node failure/recovery with Preflight Check #7 containment verification.

### 3.13 Adversary Console
Create, edit, and validate adversary profiles (controlled nodes, observation vantages, observable metadata, assumptions). ONYX enforces strict vantage visibility boundaries (`ADVERSARY_VISIBILITY_VIOLATION` if an analysis attempts to read captures outside the profile's vantages).

### 3.14 Experiment Builder
Instantiate repeatable multi-phase experiments from the **S01–S30** schema-validated YAML scenario catalogue, manage immutable experiment versions with `If-Match` concurrency and YAML/JSON round-trip import/export, schedule seeded repetitions, replay recorded timelines via **Recorded Playback**, trigger **Re-Run**, and compute Holm–Bonferroni multi-run statistical comparisons:

![ONYX Experiment Builder — S01–S30 Catalogue](screenshots/04_experiment_builder_catalogue.png)

![ONYX Experiment Builder — Runs & Scheduler](screenshots/05_experiment_builder_runs.png)

### 3.15 Event Timeline
Inspect the global monotonic `seq`-ordered event stream across all subsystems with category, severity, mode, and search filters, backed by WebSocket gapless replay (`since_seq`).

### 3.16 Reports
Generate **18-section provenance-grouped research reports** in PDF (ReportLab + matplotlib figures), Draft 2020-12 schema-validated JSON, and RFC 4180 schema-validated CSV, plus verified PCAP/PCAPNG + `MANIFEST.json` ZIP bundles with `X-ONYX-Artifact-SHA256` headers:

![ONYX Reports — 18-Section Provenance & Integrity Inspector](screenshots/06_reports_18_sections.png)

### 3.17 Settings
Manage operator authentication (including one-click **Rotate Bootstrap Token** which rotates the `0600` token on disk, invalidates prior sessions, and refreshes the active operator cookie/CSRF), switch operating resource profiles (`lightweight` / `research` / `advanced`), run the live `onyx-labd` self-test (Preflight Check #4), and inspect host reproducibility & internal diagnostics snapshots:

![ONYX Settings — Token Rotation & Lab Daemon Status](screenshots/07_settings_token_rotation.png)

## 4. Scripted End-to-End Demonstrations

Run all four curated end-to-end research demos (S02 Tor circuits + playback, S06 `+100 ms` kernel netem + 18-section PDF/JSON/CSV reports, Sybil Monte Carlo + WebTunnel Lab-CA PKI, and Research lag correlation + Emergency Stop panic) against a running Docker `--profile netlab` stack:

```bash
docker compose --profile netlab up -d --build
backend/.venv/bin/python scripts/demo_scenarios.py --base-url http://127.0.0.1:8080
```

## 5. Emergency Stop

Click **Emergency Stop** in the header (or run `python -m app.cli panic` / `sudo ./scripts/onyx-labd.sh panic`). ONYX immediately halts active experiments, jobs, attacks, defences, generators, captures, and Tor deployments, removes all `onyx-*` namespaces, `ox*` interfaces, and `inet onyx` nftables tables, and verifies clean teardown via `labd` inventory while preserving recorded research data.

## 6. Interpreting Results Responsibly

- All results describe this local isolated laboratory (small private `TestingTorNetwork`, synthetic traffic, shared host clock).
- Correlation, fingerprinting, and anomaly outputs are statistical inferences under stated assumptions — never proof of real-world identity.
- A simulated compromise or lab attack succeeding inside ONYX does not demonstrate an attack against the public Tor network.
- Always review the **Limitations** and **Provenance** sections of every analysis result and exported report.
