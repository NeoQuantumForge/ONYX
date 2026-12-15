# ONYX — Docker Deployment

## 1. Topology of the Compose stack

```mermaid
flowchart LR
  U["Browser<br/>127.0.0.1:8080"] --> FE["frontend<br/>nginx-unprivileged :8080<br/>static SPA + reverse proxy"]
  FE -->|"/api, /ws"| BE["backend<br/>uvicorn :8000<br/>uid 10001, cap_drop ALL"]
  BE <-->|"Unix sockets on volume onyx-run"| LD["labd (profile: netlab)<br/>uid 0 → drops to 10001 for children<br/>cap_add NET_ADMIN, NET_RAW, SYS_ADMIN"]
  BE --- V1[("onyx-db volume")]
  BE --- V2[("./captures ./reports ./logs<br/>bind mounts")]
  LD --- V2
```

| Service | Image | Privileges | Ports (host) | Volumes |
|---|---|---|---|---|
| `backend` | `Dockerfile.backend` (`python:3.12-slim` + `tor`, `obfs4proxy`, `tshark`, `tcpdump`, `iproute2`, `ethtool`) | Non-root uid `${ONYX_UID:-1000}`, `cap_drop: [ALL]`, `no-new-privileges`, `read_only: true` + tmpfs `/tmp` | `127.0.0.1:8000:8000` | `onyx-db:/data`, `onyx-run:/run/onyx`, `./captures`, `./reports`, `./logs` |
| `frontend` | `Dockerfile.frontend` (`node:22-alpine` build → `nginxinc/nginx-unprivileged:1.27-alpine`) | Non-root, `cap_drop: [ALL]`, `no-new-privileges`, `read_only: true` + tmpfs `/tmp`, `/var/cache/nginx` | `127.0.0.1:8080:8080` | — |
| `labd` (profile `netlab`) | `deployment/docker/labd.Dockerfile` (`python:3.12-slim` + `iproute2`, `nftables`, `tcpdump`, `tshark`, `ethtool`, `tor`, `obfs4proxy`, `backend/labd`) | `cap_drop: [ALL]`, `cap_add: [NET_ADMIN, NET_RAW, SYS_ADMIN]`, `privileged: false`, `read_only: true` + tmpfs `/tmp` | none (`network_mode: none`) | `onyx-run:/run/onyx`, `./captures`, `./logs` |

Ports are bound to `127.0.0.1` explicitly so the stack is not reachable from the LAN.

## 2. Profiles

| Command | What runs | Tor | Emulation | Live capture |
|---|---|---|---|---|
| `docker compose up --build` | backend + frontend | Loopback backend, daemons supervised by the backend container | No | No (PCAP import + analysis only) |
| `docker compose --profile netlab up --build` | + labd | Namespaced and Loopback backends, daemons supervised by labd | Yes (inside labd's network namespace) | Yes |

## 3. Why labd needs these capabilities (and nothing more)

| Capability | Needed for |
|---|---|
| `NET_ADMIN` | veth/bridge creation, addresses, routes, `tc`, nftables inside lab namespaces |
| `NET_RAW` | Packet capture (granted only to tcpdump children; Tor/services run without it) |
| `SYS_ADMIN` | `unshare(CLONE_NEWNET)` / `setns()` to create and enter nested network namespaces |

Namespace handling inside containers: labd creates namespaces with **PID-anchored holder processes**
(`unshare --net` sleeper; namespaces referenced via `/proc/<pid>/ns/net`) rather than `ip netns add`, because the latter
bind-mounts under `/run/netns`, which Docker's default AppArmor profile denies. This keeps Docker's default seccomp and
AppArmor profiles in force (Docker's default seccomp profile permits `unshare`/`setns` when `SYS_ADMIN` is granted).
If a host's security policy still blocks this, labd's `lab.self_test` reports exactly which operation failed; the
documented fallback is a custom AppArmor profile shipped in `deployment/docker/apparmor/`, **not** `privileged: true`.

All lab namespaces are nested inside the labd container's own network namespace, so even a misconfiguration cannot
reach host interfaces; the labd container itself runs with `network_mode: none` (it needs no network: the backend talks to
it over the Unix socket on the shared volume), so it has only a loopback interface and no route anywhere.

## 4. Host prerequisites for `netlab`

- Linux host (Docker Desktop on macOS/Windows runs a VM; netlab may work there but is untested and unsupported initially).
- Kernel modules available on the host (containers cannot load modules): `sch_netem`, `sch_tbf`, `sch_htb`, `veth`,
  `bridge`, `nf_tables`. Check/load: `lsmod | grep -E 'netem|nf_tables'`, `sudo modprobe sch_netem`.
- cgroup v2 (for resource reporting).
- Docker Engine ≥ 24 with Compose v2. (Verified on development machine with `docker` 29.1.3 and Compose `v2.40.3`.)

## 5. Shared runtime volume and UIDs

Tor control sockets and cookies are created by daemons running as uid/gid `${ONYX_UID:-1000}` in the labd container and consumed by
the backend (matching `${ONYX_UID:-1000}`) through the shared `onyx-run` named volume (a Docker-managed POSIX ext4 filesystem, which avoids
the NTFS limitation of the project directory). `ControlSocketsGroupWritable 1` and `CookieAuthFileGroupReadable 1` are set
so a common gid suffices.

> **Phase 2 kernel finding for Phase 7:** Because `labd` drops `ALL` capabilities (including `CAP_DAC_OVERRIDE`) and retains
> only `NET_ADMIN`, `NET_RAW`, and `SYS_ADMIN` (`CapEff = 0000000000203000`), uid 0 inside `labd` is subject to standard DAC
> checks on `0700` directories owned by `ONYX_UID`. In Phase 2, the `labd` container stub writes its healthcheck sentinel to
> `/tmp/onyx-labd-stub.json` (on tmpfs) and intentionally does **not** bind `/run/onyx/labd.sock` so Phase 7 capabilities remain
> honestly gated until the typed RPC server and dedicated socket subdirectory permissions are implemented in Phase 7.

## 6. Configuration

`cp .env.example .env`, then adjust. Compose passes the same `ONYX_*` variables as native mode with container paths:

```dotenv
ONYX_DEPLOYMENT=docker
ONYX_HOST=0.0.0.0                  # inside the container only; host exposure is 127.0.0.1 via ports mapping
ONYX_ALLOW_REMOTE=true             # required because of the in-container bind; Host-header allow-list still applies
ONYX_DATA_DIR=/data
ONYX_RUNTIME_DIR=/run/onyx
ONYX_CAPTURE_DIR=/captures
ONYX_REPORT_DIR=/reports
ONYX_LOG_DIR=/logs
ONYX_LABD_SOCKET=/run/onyx/labd.sock
ONYX_ALLOWED_HOSTS=127.0.0.1,localhost,backend
ONYX_PROFILE=lightweight
```

The frontend image is built with relative API paths (`/api/v1`, `/ws`); nginx proxies them to `backend:8000` with
WebSocket upgrade headers.

## 7. Health checks and restart policies

| Service | Health check | Restart |
|---|---|---|
| backend | `GET /api/v1/system/health` (python urllib, no curl dependency) every 15 s | `unless-stopped` |
| frontend | `wget -qO- http://127.0.0.1:8080/healthz` | `unless-stopped` |
| labd | `python -m labd.healthcheck` (socket ping) | `unless-stopped`; on start, labd replays its journal and cleans stale resources |

`backend` uses `depends_on: labd: condition: service_healthy` only in the `netlab` profile (implemented via a
compose override file `docker-compose.netlab.yml` if conditional dependencies prove awkward).

## 8. Commands

```bash
docker compose up --build                       # build and start (foreground)
docker compose up -d --build                    # build and start (background)
docker compose --profile netlab up -d --build   # include least-privilege labd container (full Phase 7 RPC & emulation)
docker compose logs -f [service]
docker compose exec backend python -m app.cli check-env
docker compose exec backend python -m app.cli token
python scripts/verify_phase2.py                 # end-to-end Docker + netlab + persistence + Native parity verification
python scripts/verify_phase7.py                 # full Phase 7 verification (labd RPC, Namespaced Tor, tc/netem, nftables, panic)
docker compose --profile netlab down            # stop (volumes kept)
docker compose --profile netlab down -v         # stop and DELETE volumes (database, runtime)
```

On `docker compose down`, labd receives `SIGTERM` and runs full cleanup (stop processes, delete namespaces) before exit;
the stop grace period is set to 30 s.

## 9. Capability matrix (Docker vs Native)

Updated with full Phases 1–13 automated verification evidence (`scripts/verify_phase2.py` through `scripts/verify_phase13.py`, `scripts/demo_scenarios.py`, `scripts/profile_performance.py`, `backend/app/tests/` [`100/100` passing], and `frontend/src/test/` [`42/42` passing]). Runtime availability is probed dynamically by `GET /api/v1/system/capabilities`; unavailable features are honestly gated with reason and remedy text.

| Capability | Docker (default) | Docker (`netlab`) | Native (no labd) | Native (with labd) |
|---|---|---|---|---|
| Frontend / Backend / Database (WAL) / WS Replay | **Verified (P1–P13)** | **Verified (P2–P13)** | **Verified (P1–P13)** | **Verified (P1–P13)** |
| Security (`0600` token + rotation, `SameSite=Strict`, CSRF, CSP, `pip-audit`/`npm audit` 0 vulns) | **Verified (P13)** | **Verified (P13)** | **Verified (P13)** | **Verified (P13)** |
| `/system/capabilities` schema parity | **Verified (P2–P13)** | **Verified (P2–P13)** | **Verified (P2–P13)** | **Verified (P2–P13)** |
| Least-privilege `labd` (`CapEff=0x203000`, `net=none`, RPC v1 + fuzz-tested) | N/A | **Verified (P7–P13)** | N/A | Supported via `scripts/onyx-labd.sh` (P7–P13) |
| Network Architect & 3D Globe Mode (shared selection & <1 s sync) | **Verified (P4–P5)** | **Verified (P4–P13)** | **Verified (P4–P5)** | **Verified (P4–P13)** |
| Tor — Loopback backend (`tor` detected, circuits, exit stream, v3 onion service) | **Verified (P6)** | **Verified (P6–P13)** | **Verified (P6–P13)** | **Verified (P6–P13)** |
| Tor — Namespaced backend (routed namespaces, `lab-min-ns` / `lab-small-ns`) | No | **Verified (P7–P13)** | No | Supported via `scripts/onyx-labd.sh` (P7–P13) |
| Kernel emulation (`tc/netem/tbf`, `nftables` partitions, Preflight #7 containment) | No | **Verified (P7–P13, +100.08 ms)** | No | Supported via `scripts/onyx-labd.sh` (P7–P13) |
| Performance Laboratory UI & active probes/generators | Direct/Tor loopback (P7) | **Verified (P7–P13)** | Direct/Tor loopback (P7) | Supported via `scripts/onyx-labd.sh` (P7–P13) |
| obfs4 bridges (`obfs4proxy` detected) | **Verified (P6)** | **Verified (P6–P13)** | **Verified (P6–P13)** | **Verified (P6–P13)** |
| WebTunnel offline stretch (Lab-CA PKI + TLS 1.3 fronting proxy + URL containment) | **PKI & Proxy Verified (P13)**; live daemon gated on `webtunnel` pkg | **PKI & Proxy Verified (P13)**; live daemon gated on `webtunnel` pkg | **PKI & Proxy Verified (P13)**; live daemon gated on `webtunnel` pkg | **PKI & Proxy Verified (P13)**; live daemon gated on `webtunnel` pkg |
| Live packet capture (`dumpcap` PCAPNG, `≤ 2%` counter agreement) | No | **Verified (P8–P13)** | No | Supported via `scripts/onyx-labd.sh` (P8–P13) |
| Offline PCAP/PCAPNG import & TShark/Parquet analysis (`tshark` detected) | **Verified (P8–P13)** | **Verified (P8–P13)** | **Verified (P8–P13)** | **Verified (P8–P13)** |
| "Open in Wireshark" desktop launch | No (PCAP download instead) | No (PCAP download instead) | Supported when Wireshark installed | Supported when Wireshark installed |
| Attack Laboratory & Adversary Console (S13–S23, visibility boundaries, watchdog) | Models + Loopback S13 (P9) | **Verified (P9–P13)** | Models + Loopback S13 (P9) | Supported via `scripts/onyx-labd.sh` (P9–P13) |
| Defence Laboratory (isolation, padding/cover, drift audit, S29 comparisons) | Drift/Padding/Audit (P10) | **Verified (P10–P13)** | Drift/Padding/Audit (P10) | Supported via `scripts/onyx-labd.sh` (P10–P13) |
| Research Engine (SciPy stats, correlation lag recovery, leakage-free WF, anomaly) | **Verified (P11–P13)** | **Verified (P11–P13)** | **Verified (P11–P13)** | **Verified (P11–P13)** |
| Experiment Management (S01–S30 YAML catalogue, versioning, scheduler, playback/re-run) | Loopback templates (P12–P13) | **Verified (P12–P13, 30/30 ready)** | Loopback templates (P12–P13) | Supported via `scripts/onyx-labd.sh` (P12–P13) |
| 18-Section Reporting Engine (PDF, JSON Schema, CSV Schema, PCAP ZIP bundle) | **Verified (P12–P13)** | **Verified (P12–P13)** | **Verified (P12–P13)** | **Verified (P12–P13)** |
| Emergency Stop Panic (`ns=0, procs=0, caps=0, ox=0`) | **Verified (P3–P13)** | **Verified (P7–P13)** | **Verified (P3–P13)** | **Verified (P7–P13)** |

Feature availability is computed at runtime by `GET /api/v1/system/capabilities`; the UI disables unavailable features
with the reason and remedy text.
