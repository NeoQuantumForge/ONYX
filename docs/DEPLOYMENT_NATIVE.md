# ONYX — Native Deployment (Linux, VS Code)

Native mode runs the same code, API, configuration variables, database schema and experiment definitions as Docker.

## 1. Supported environment

| Item | Requirement | Development machine (verified 2026-12-08) |
|---|---|---|
| OS | Linux with cgroup v2; Ubuntu 24.04+/Debian 12+ tested targets | Ubuntu 26.04.1 LTS, kernel 7.0, cgroup v2 ✔ |
| Python | 3.12–3.14 | 3.14.4 ✔ (core + scientific stack verified in Phase 1) |
| Node.js | ≥ 20 LTS | 22.22.1 ✔ |
| Tor | ≥ 0.4.8 | 0.4.9.11 ✔ |
| TShark / dumpcap | ≥ 4.0 | TShark 4.6.4 ✔ (`/usr/bin/dumpcap` present, restricted to `wireshark`/labd) |
| tcpdump, iproute2 (`ip`, `tc`), ethtool | any recent | `tcpdump` 4.99.6, `iproute2` 6.19.0, `ethtool` 6.19 ✔ |
| nftables | ≥ 1.0 | `nftables` 1.1.6 ✔ |
| obfs4proxy / lyrebird | optional | `obfs4proxy` 0.0.14 ✔ |
| Chutney | optional (Loopback backend) | not yet cloned (Phase 6) |
| Docker | only for Docker mode | Docker 29.1.3 + Compose v2.40.3 ✔ |

### 1.1 Filesystem note (important for this machine)

The project lives on an **NTFS (`ntfs3`) volume**. Tor validates that its `DataDirectory` is private (`0700`, owned by the
user) and Unix sockets on NTFS are unreliable. Therefore:

- `ONYX_RUNTIME_DIR` **must** be on a POSIX filesystem. Default: `~/.local/state/onyx/runtime` (home is ext4 here).
  Keep the path short (Unix socket paths are limited to 107 bytes).
- The backend validates this at startup (`statfs` type check + permission round-trip test) and refuses to start Tor features
  otherwise, with a clear error.
- The Python virtual environment works on NTFS but is slower; optionally create it outside the tree
  (`ONYX_VENV=~/.venvs/onyx`) — the setup script supports both.
- SQLite WAL mode requires reliable POSIX byte-range file locking, so native `ONYX_DATA_DIR` also defaults to POSIX `~/.local/state/onyx/data` (ext4), and backend startup refuses non-POSIX filesystems for SQLite storage.

## 2. Installation

```bash
# System packages (Ubuntu/Debian)
sudo apt install python3-venv python3-dev nodejs npm git \
                 tor tshark tcpdump iproute2 nftables obfs4proxy
# When the tshark installer asks whether non-superusers may capture: answer "No" — ONYX captures via labd.
sudo systemctl disable --now tor        # ONYX launches its own private-network daemons; the system Tor client is not used

# Optional: Chutney (Loopback backend)
git clone https://gitlab.torproject.org/tpo/core/chutney.git ~/src/chutney
git -C ~/src/chutney checkout <pinned-commit>   # pinned in docs/TOR_INFRASTRUCTURE.md after Phase 6 verification

# Project setup (creates venv, installs deps, creates .env, runtime dir, API token)
./scripts/setup_native.sh
python scripts/check_env.py             # prints the capability matrix for this host
```

Disabling the system `tor` service is optional but avoids confusion with a daemon connected to the public network;
ONYX never uses it.

## 3. Running

```bash
# Terminal 1 — backend: http://127.0.0.1:8000  (OpenAPI UI: /docs)
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# Terminal 2 — frontend: http://127.0.0.1:5173
cd frontend
npm install
npm run dev
```

The Vite dev server proxies `/api` and `/ws` to `127.0.0.1:8000`, so the browser talks to a single origin.

### 3.1 Lab daemon (optional; enables namespaces, emulation, live capture, Namespaced Tor)

Option A — on demand with sudo (simplest for development):
```bash
sudo ./scripts/onyx-labd.sh start      # labd starts as root, immediately drops to $SUDO_USER retaining only
                                       # CAP_NET_ADMIN, CAP_NET_RAW, CAP_SYS_ADMIN; children get no caps except tcpdump (NET_RAW)
./scripts/onyx-labd.sh status
sudo ./scripts/onyx-labd.sh stop       # full cleanup
```

Option B — systemd unit (`deployment/systemd/onyx-labd.service`):
```ini
[Service]
User=%i
AmbientCapabilities=CAP_NET_ADMIN CAP_NET_RAW CAP_SYS_ADMIN
CapabilityBoundingSet=CAP_NET_ADMIN CAP_NET_RAW CAP_SYS_ADMIN
NoNewPrivileges=yes
ProtectSystem=strict
ReadWritePaths=%h/.local/state/onyx <project>/captures <project>/logs
ExecStart=<venv>/bin/python -m labd --socket %h/.local/state/onyx/runtime/labd.sock
```
labd clears the ambient capability set before `exec`ing Tor and lab services.

Option C — rootless (user namespaces): **not available by default on this machine** because Ubuntu sets
`kernel.apparmor_restrict_unprivileged_userns=1`. It requires an administrator-installed AppArmor profile; ONYX will not
attempt to circumvent the restriction. Documented as future work.

Native labd uses named namespaces (`ip netns`-visible, prefix `onyx-`) so researchers can inspect them with standard tools
(`ip netns exec onyx-… ss -tn`), in addition to PID anchoring.

## 4. Environment variables

See [TECHNICAL_DESIGN.md §8](TECHNICAL_DESIGN.md#8-configuration). Minimal native `.env`:

```dotenv
ONYX_ENV=development
ONYX_DEPLOYMENT=native
ONYX_HOST=127.0.0.1
ONYX_PORT=8000
ONYX_DATA_DIR=~/.local/state/onyx/data
ONYX_RUNTIME_DIR=~/.local/state/onyx/runtime
ONYX_PROFILE=lightweight
VITE_API_BASE_URL=/api/v1
VITE_WS_URL=/ws
```

## 5. VS Code integration

Files committed under `.vscode/`:

- `extensions.json` (recommendations): `ms-python.python`, `ms-python.vscode-pylance`, `ms-python.debugpy`,
  `charliermarsh.ruff`, `dbaeumer.vscode-eslint`, `esbenp.prettier-vscode`, `bradlc.vscode-tailwindcss`,
  `redhat.vscode-yaml`, `tamasfe.even-better-toml`, `ms-azuretools.vscode-docker`, `humao.rest-client`.
- `settings.json`: interpreter `backend/.venv/bin/python`, pytest discovery in `backend/app/tests`, ruff format-on-save,
  ESLint/Prettier for `frontend/`, `files.watcherExclude` for `captures/`, `data/`, `logs/`, `node_modules/`.
- `launch.json`:
  - **Backend: FastAPI (Uvicorn)** — `debugpy` launching `uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`,
    cwd `backend`, `envFile: ${workspaceFolder}/.env`.
  - **Backend: Pytest (Current File)** and **Backend: Pytest (All)**.
  - **Frontend: Chrome against Vite** — `type: chrome`, url `http://127.0.0.1:5173`, webRoot `frontend/src`,
    `preLaunchTask: frontend: dev`.
  - **Compound: Full Stack: Backend + Frontend** — launches `Backend: FastAPI (Uvicorn)` and
    `Frontend: Chrome against Vite` together with `stopAll: true`.
- `tasks.json`: `frontend: dev` (`npm run dev`, background, problem matcher on `"ready in"`), `backend: test`,
  `backend: lint` (`ruff` + strict `mypy`), `frontend: test`, `frontend: typecheck`, `env: check`,
  `docker: up`, and `docker: down`.

## 6. Useful commands

```bash
pytest -q backend/app/tests                     # unit + integration (lab tests skipped without labd)
pytest -m lab backend/app/tests                 # lab tests (require labd)
npm --prefix frontend run test                  # Vitest
npm --prefix frontend run lint
python -m app.cli check-env                     # capabilities
python -m app.cli panic                         # emergency stop from the terminal
ip netns list | grep onyx-                      # inspect lab namespaces (native named mode)
```

## 7. Troubleshooting (anticipated)

| Symptom | Cause | Fix |
|---|---|---|
| Tor: "Permissions on directory … are too permissive" | Runtime dir on NTFS/FAT | Move `ONYX_RUNTIME_DIR` to ext4 |
| `CAPABILITY_UNAVAILABLE: labd not running` | labd not started | Start labd (§3.1) or use Loopback features |
| `tc` errors "Specified qdisc kind is unknown" | `sch_netem` module missing | `sudo modprobe sch_netem` |
| Circuits never build | Bootstrap incomplete / missing exit flags | Check Tor Infrastructure page diagnostics |
| WebSocket reconnect loop | Host header blocked | Add host to `ONYX_ALLOWED_HOSTS` |
