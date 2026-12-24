---
title: "Database Schema (25 Tables)"
cluster: "Control Plane"
tags:
  - onyx/backend
  - onyx/database
---

# Persistence Layer & 25-Table Schema

Managed with **SQLAlchemy 2.x async** (`aiosqlite` in WAL mode, PostgreSQL/`asyncpg`-ready) and **Alembic** migrations (`backend/app/database/models.py`). Large artefacts (`.pcapng`, Parquet, PDFs) live on disk with SHA-256 integrity hashes recorded in the DB.

| Domain | Tables | Owning Modules |
|---|---|---|
| **Core & Ops (4)** | `events`, `audit_log`, `background_jobs`, `system_settings` | [[FastAPI Control Plane]], [[EventBus & WebSocket Replay Hub]] |
| **Topology & Runtime (7)** | `topologies`, `nodes`, `links`, `topology_revisions`, `deployments`, `node_runtime`, `measurements` | [[Network Architect (2D React Flow)]], [[Linux Namespaces & tc netem Emulation]] |
| **Tor & Captures (3)** | `circuits`, `streams`, `captures` | [[Private TestingTorNetwork]], [[Packet Intelligence & TShark Pipeline]] |
| **Attack & Defence (4)** | `adversary_profiles`, `attacks`, `defences`, `defence_comparisons` | [[Attack Laboratory]], [[Defence Laboratory]] |
| **Research & Reports (7)** | `analysis_jobs`, `analysis_results`, `experiments`, `experiment_versions`, `runs`, `experiment_comparisons`, `reports` | [[Research Engine & Statistics]], [[Experiment Engine & S01-S30 Catalogue]], [[18-Section Research Reports & Jupyter Bundle]] |

## Connected Nodes
- [[FastAPI Control Plane]] · [[EventBus & WebSocket Replay Hub]] · [[Architecture Overview]] · [[Experiment Engine & S01-S30 Catalogue]]
