<div align="center">

<img src="docs/assets/banner.svg" alt="ONYX — Onion Network eXperimentation & Analysis Platform" width="100%" />

<br />

<p>
  <a href="https://github.com/NeoQuantumForge/ONYX/actions/workflows/ci.yml"><img src="https://github.com/NeoQuantumForge/ONYX/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI" /></a>
  <a href="https://github.com/NeoQuantumForge/ONYX/releases"><img src="https://img.shields.io/github/v/release/NeoQuantumForge/ONYX?style=flat-square&color=10b981&labelColor=09090b" alt="Release" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-f4f4f5?style=flat-square&labelColor=09090b" alt="MIT License" /></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.11+-10b981?style=flat-square&logo=python&logoColor=f4f4f5&labelColor=09090b" alt="Python" /></a>
  <a href="https://www.typescriptlang.org/"><img src="https://img.shields.io/badge/TypeScript-5.7-10b981?style=flat-square&logo=typescript&logoColor=f4f4f5&labelColor=09090b" alt="TypeScript" /></a>
  <a href="https://www.docker.com/"><img src="https://img.shields.io/badge/Docker-Compose-f4f4f5?style=flat-square&logo=docker&logoColor=f4f4f5&labelColor=09090b" alt="Docker" /></a>
  <a href="docs/SECURITY_MODEL.md"><img src="https://img.shields.io/badge/Isolation-TestingTorNetwork-10b981?style=flat-square&logo=torproject&logoColor=f4f4f5&labelColor=09090b" alt="TestingTorNetwork" /></a>
</p>

[Architecture](#architecture) &middot;
[Capabilities](#capabilities) &middot;
[Screenshots](#screenshots) &middot;
[Quick Start](#quick-start) &middot;
[Safety Model](#safety--ethics) &middot;
[Documentation](#documentation-map)

</div>

---

## Overview

**ONYX** enables researchers, students, and security engineers to launch **private, isolated Tor networks** (`TestingTorNetwork 1`), enforce **kernel-level network conditions** (`tc netem`, `tbf`, `nftables`, Linux policy routing), capture **real per-namespace `.pcapng` traces** dissected via TShark, execute **controlled adversary & defence evaluations**, and export **reproducible 18-section research reports** — all visualized live on an interactive **3D Obsidian Monochrome Globe** and **Telemetry Wall SOC view**.

<div align="center">
  <img src="docs/screenshots/09_globe_zen_jurisdictions_satellites.png" alt="ONYX 3D Globe — Submarine cables, orbital satellites, multi-country Tor arcs & Five/Nine/Fourteen-Eyes overlays" width="100%" />
  <p><sub><b>3D Globe Mode (Zen View)</b> — Synchronized multi-country private Tor topology, subsea fiber cables, LEO/MEO/GEO orbital constellations, and Five/Nine/Fourteen-Eyes jurisdiction overlays</sub></p>
</div>

Every node, event, measurement, and chart carries an explicit **provenance label**:

| Provenance | Meaning |
|---|---|
| `REAL` | Measured directly from live isolated Tor processes, kernel interfaces, or TShark packet dissections |
| `SIMULATED` | Emulated network physics (subsea fiber propagation, LEO/MEO/GEO orbital links, DPI rules) |
| `INFERRED` | Statistical inference results (correlation, fingerprinting, anomaly detection, Holm-Bonferroni) |

---

## What ONYX Is (and Is Not)

| ONYX **is** | ONYX **is not** |
|---|---|
| A controller for **private** Tor networks (`TestingTorNetwork`) inside RFC 1918 `10.66.0.0/16` namespaces | A tool for interacting with, measuring, or attacking the **public** Tor network |
| A kernel-level emulator using Linux network namespaces, `veth`, bridges, `tc netem`, and `nftables` | A full discrete-event simulator (ns-3, Shadow) |
| A packet-capture & metadata workbench built on `dumpcap`/`tcpdump`/`TShark` | A decryptor of Tor traffic — Tor payloads remain encrypted |
| A reproducible statistical engine for attack-vs-defence comparison under declared assumptions | A deanonymization tool; results are statistical evidence under lab assumptions, not identity proof |

---

## Capabilities

| Subsystem | Highlights |
|---|---|
| **Control Plane & Event Bus** | FastAPI + SQLite/Alembic persistence, transactional outbox Event Bus, WebSocket replay hub, host capability & `psutil` resource monitor, operator token rotation |
| **Least-Privilege `onyx-labd`** | Dedicated Unix-socket daemon managing isolated Linux namespaces, `veth` pairs, `tc netem/tbf` shaping, policy routing table `166`, and allow-listed `nftables` rules |
| **Private Tor Infrastructure** | Automated `TestingTorNetwork` deployment (directory authorities, guards, middles, exits, bridges, onion services) with Stem control-port circuit & stream telemetry |
| **Geo-Infrastructure & 3D Globe** | Offline-first Natural Earth polygons & submarine cables, 5 globe themes (default: **Obsidian Monochrome**), subsea fiber + LEO/MEO/GEO satellite links, mid-run cable/satellite cuts, failover, and persistent PiP Mini-Globe |
| **Pluggable Transports & Lab-CA** | Per-installation **Lab-CA PKI** and TLS 1.3 fronting reverse proxy strictly confined to lab CIDRs for offline WebTunnel & obfs4 censorship-circumvention experiments |
| **Packet Intelligence** | Per-namespace `.pcapng` capture (header-only snaplen by default), streaming `tshark` dissection, cell/record/segment distinction, and downloadable PCAP bundles |
| **Attack & Defence Labs** | Controlled adversary scenarios (traffic correlation, website fingerprinting, Sybil, availability, National DPI/blackout, Five/Nine/Fourteen-Eyes risk warnings) paired with padding, Conflux multipath (Prop. 329), and isolation defences |
| **Research Engine & Reports** | Session-split fingerprinting (no leakage), Mann-Whitney U, Cliff's delta, bootstrap 95% CIs, Holm-Bonferroni corrections, S01–S30 YAML experiment templates, and 18-section **PDF / JSON / CSV / PCAP** reports |
| **Telemetry Wall SOC View** | Unified live command view synchronizing Attack, Defence, Geo, Protocol Lab, and Performance Laboratory telemetry in real time |

---

## Architecture

```mermaid
flowchart LR
    UI["React + TypeScript + Three.js\n3D Globe & SOC Workspace"]
    API["FastAPI Control Plane\nREST + WebSocket Replay Hub"]
    DB["SQLite / Alembic\nTransactional Outbox"]
    ENG["Research & Experiment Engine\nStats · Correlation · Reports"]
    LABD["onyx-labd Daemon\nUnix Socket (Least Privilege)"]
    NS["Isolated Linux Namespaces (10.66.0.0/16)\nTestingTorNetwork · tc netem · nftables · dumpcap"]

    UI <-->|"HTTPS / WS (Loopback)"| API
    API <--> DB
    API <--> ENG
    API <-->|"RPC (AF_UNIX)"| LABD
    LABD --> NS
```

- **Strict Loopback Binding:** All listeners bind to `127.0.0.1` by default (`5173` Native / `8080` Docker frontend, `8000` backend API/WS).
- **Offline-First by Design:** Zero external runtime calls in default mode; public Tor Onionoo aggregation (**Live World Mode**) is strictly **OFF** unless explicitly toggled on.
- **Zero Fake Data:** Enforced automatically by [`scripts/check_no_fake_data.py`](scripts/check_no_fake_data.py).

---

## Screenshots

<table>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/08_globe_mode_obsidian.png" alt="ONYX 3D Globe — Obsidian Monochrome & Live Attack/Defence Command Dock" />
      <p align="center"><sub><b>3D Globe Mode (Obsidian Monochrome)</b> — Subsea cables, orbital rings, Node Inspector &amp; live Attack/Defence Command Dock</sub></p>
    </td>
    <td width="50%">
      <img src="docs/screenshots/10_telemetry_wall_soc.png" alt="ONYX Telemetry Wall SOC View" />
      <p align="center"><sub><b>Telemetry Wall (SOC View)</b> — Live KPIs, country/ASN/protocol mix, top circuits &amp; submarine cable/satellite status</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/11_network_architect.png" alt="ONYX Network Architect 2D Topology Editor" />
      <p align="center"><sub><b>Network Architect</b> — Interactive 2D topology canvas with Tor role palette, subsea cable physics &amp; node inspector</sub></p>
    </td>
    <td width="50%">
      <img src="docs/screenshots/14_packet_intelligence.png" alt="ONYX Packet Intelligence & TShark Dissection" />
      <p align="center"><sub><b>Packet Intelligence</b> — Live <code>.pcapng</code> TShark dissection, inferred Tor cell estimates &amp; clock-synced event timeline</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/12_attack_laboratory.png" alt="ONYX Attack Laboratory & Infrastructure Failure Modeling" />
      <p align="center"><sub><b>Attack Laboratory</b> — Cross-transport DPI/WF resilience analysis, wire diagnostics &amp; multi-country outage impact modeling</sub></p>
    </td>
    <td width="50%">
      <img src="docs/screenshots/13_defence_laboratory.png" alt="ONYX Defence Laboratory Statistical Comparison" />
      <p align="center"><sub><b>Defence Laboratory</b> — S29 Attack-vs-Defence evaluation with bootstrap 95% CIs, Cliff's delta &amp; Mann-Whitney U tests</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/03_protocol_lab_webtunnel.png" alt="Protocol Lab & WebTunnel" />
      <p align="center"><sub><b>Protocol Lab</b> — Offline Lab-CA PKI &amp; WebTunnel research</sub></p>
    </td>
    <td width="50%">
      <img src="docs/screenshots/06_reports_18_sections.png" alt="18-Section Research Reports" />
      <p align="center"><sub><b>Reports</b> — Provenance-grouped 18-section PDF/JSON/CSV exports</sub></p>
    </td>
  </tr>
</table>

<details>
<summary><b>More Screenshots</b> — System Overview, Data Scope &amp; Provenance, Experiment Builder (S01–S30) &amp; Security Settings</summary>
<br />
<table>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/01_overview.png" alt="ONYX Overview" />
      <p align="center"><sub><b>Overview</b> — System status, capabilities &amp; live host telemetry</sub></p>
    </td>
    <td width="50%">
      <img src="docs/screenshots/02_data_scope_provenance.png" alt="Provenance & Data Scope" />
      <p align="center"><sub><b>Data Scope &amp; Provenance</b> — Explicit REAL / SIM / INFERRED tagging</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/04_experiment_builder_catalogue.png" alt="Experiment Catalogue" />
      <p align="center"><sub><b>Experiment Builder</b> — S01–S30 YAML scenario catalogue</sub></p>
    </td>
    <td width="50%">
      <img src="docs/screenshots/05_experiment_builder_runs.png" alt="Experiment Runs" />
      <p align="center"><sub><b>Experiment Runs</b> — Seeded repetitions &amp; run comparisons</sub></p>
    </td>
  </tr>
</table>
<div align="center">
  <img src="docs/screenshots/07_settings_token_rotation.png" alt="Settings & Operator Token Rotation" width="60%" />
  <p><sub><b>Security Settings</b> — Operator token rotation &amp; defensive controls</sub></p>
</div>
</details>

---

## Quick Start

### Option A — Native (Linux)

```bash
# 1. One-command setup (.env, backend/.venv, frontend deps, environment check)
./scripts/setup_native.sh

# 2. Terminal 1 — Backend (http://127.0.0.1:8000, OpenAPI at /docs)
cd backend && source .venv/bin/activate
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# 3. Terminal 2 — Frontend (http://127.0.0.1:5173)
cd frontend && npm run dev
```

### Option B — Docker Compose

```bash
cp .env.example .env

# Default control plane + UI (frontend :8080, backend :8000)
docker compose up -d --build

# Include least-privilege onyx-labd container for namespace/tc/nftables labs
docker compose --profile netlab up -d --build

# Inspect environment & operator token
docker compose exec backend python -m app.cli check-env
docker compose exec backend python -m app.cli token

# Clean teardown
docker compose --profile netlab down
```

### Verification

```bash
make verify-native   # OpenAPI check, ruff, mypy, pytest, tsc, eslint, no-fake-data, vitest, vite build
make verify-docker   # Boot Docker --profile netlab and run live Phase 14–18 verifiers
make verify-clean    # Assert zero leaked namespaces, interfaces, or orphan Tor PIDs
make verify-all      # Full end-to-end verification lock
```

### Default Ports

| Component | Native | Docker (Host) |
|---|---|---|
| Frontend | `127.0.0.1:5173` (Vite) | `127.0.0.1:8080` (nginx) |
| Backend API + WebSocket | `127.0.0.1:8000` | `127.0.0.1:8000` |
| Lab Daemon (`onyx-labd`) | `$ONYX_RUNTIME_DIR/labd.sock` | Shared volume `onyx-run` |

---

## Safety & Ethics

ONYX must **only** be used against infrastructure it creates itself. Tor processes launched by ONYX run strictly with:

- `TestingTorNetwork 1` and private directory authorities only
- Exit policies restricted to the private RFC 1918 lab CIDR (`10.66.0.0/16`)
- Pre-flight isolation verification — experiments refuse to start if isolation cannot be confirmed
- Emergency stop & clean-state hygiene verification (`make verify-clean`)

See [`.github/SECURITY.md`](.github/SECURITY.md) and [`docs/SECURITY_MODEL.md`](docs/SECURITY_MODEL.md).

---

## Documentation Map

| Document | Purpose |
|---|---|
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Subsystems, process model, privilege separation, data flow, ADRs |
| [`docs/TECHNICAL_DESIGN.md`](docs/TECHNICAL_DESIGN.md) | Data models, event bus, API/WS contracts, DB schema, provenance model |
| [`docs/NETWORK_MODEL.md`](docs/NETWORK_MODEL.md) | Shared topology, Architect/Globe sync, namespaces, `tc netem` emulation |
| [`docs/TOR_INFRASTRUCTURE.md`](docs/TOR_INFRASTRUCTURE.md) | Tor, Chutney, Stem, circuit monitoring, onion services, pluggable transports |
| [`docs/ATTACK_LABORATORY.md`](docs/ATTACK_LABORATORY.md) | Adversary engine, correlation, fingerprinting, Sybil, availability |
| [`docs/DEFENCE_LABORATORY.md`](docs/DEFENCE_LABORATORY.md) | Isolation, padding/shaping, Conflux multipath, attack-vs-defence workflow |
| [`docs/PACKET_INTELLIGENCE.md`](docs/PACKET_INTELLIGENCE.md) | Capture architecture, TShark dissection, packet/segment/record/cell model |
| [`docs/RESEARCH_METHODOLOGY.md`](docs/RESEARCH_METHODOLOGY.md) | Statistics, reproducibility, ML leakage prevention |
| [`docs/EXPERIMENT_CATALOGUE.md`](docs/EXPERIMENT_CATALOGUE.md) | S01–S30 scenarios: methodology, prerequisites, limitations |
| [`docs/SECURITY_MODEL.md`](docs/SECURITY_MODEL.md) | Threat model, isolation verification, cleanup, emergency stop |
| [`docs/SECURITY_REVIEW.md`](docs/SECURITY_REVIEW.md) | Hardening audit, CSP headers, upload caps, dependency remediation |
| [`docs/PERFORMANCE_PROFILING.md`](docs/PERFORMANCE_PROFILING.md) | Pipeline profiling and optimization notes |
| [`docs/DEPLOYMENT_DOCKER.md`](docs/DEPLOYMENT_DOCKER.md) | Docker Compose deployment, profiles, capability matrix |
| [`docs/DEPLOYMENT_NATIVE.md`](docs/DEPLOYMENT_NATIVE.md) | Native Linux / VS Code setup |
| [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md) | Researcher guide across every laboratory module |
| [`docs/DEVELOPMENT_ROADMAP.md`](docs/DEVELOPMENT_ROADMAP.md) | Complete Phase 1–18 roadmap and acceptance history |

---

## Contributing & License

Contributions are welcome — see [`.github/CONTRIBUTING.md`](.github/CONTRIBUTING.md).
Released under the [MIT License](LICENSE).
