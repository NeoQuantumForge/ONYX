# ONYX — Security Model

## 1. Assets and threats

| Asset | Threats |
|---|---|
| Host system and its network | Privilege escalation through labd; lab traffic leaking to LAN/internet; host `tc`/firewall modified |
| Public Tor network | Accidental connection of lab daemons to public authorities/relays; lab exits reaching the internet |
| Experiment data (captures, results) | Tampering, accidental deletion, disclosure of captured traffic |
| The ONYX API | Drive-by requests from malicious web pages (CSRF, DNS rebinding), other local users, injection into subprocess arguments |

Trust assumptions: single trusted researcher on a single machine; the browser may visit untrusted sites concurrently;
other local users are untrusted; untrusted users must not access the API (spec §30).

## 2. Isolation layers

```mermaid
flowchart TD
  A["Layer 1: Configuration — TestingTorNetwork, lab-only DirAuthority, exit policy ⊆ lab CIDR"] --> B
  B["Layer 2: Network — namespaces without default route; core bridge without uplink; nftables egress lockdown"] --> C
  C["Layer 3: Privilege — unprivileged backend; labd closed RPC; children without capabilities"] --> D
  D["Layer 4: Resources — process caps, capture quotas, attack intensity limits, watchdog"] --> E
  E["Layer 5: Procedure — preflight verification, audit log, cleanup journal, emergency stop"]
```

In the Loopback backend, Layer 2 is absent; ONYX compensates by enforcing Layer 1 strictly and labelling the deployment
"process-level isolation". Attack scenarios that generate load (S23) or drop traffic require the Namespaced backend.

## 3. Privileged lab daemon (`onyx-labd`)

- Closed RPC with typed operations (see [ARCHITECTURE.md §4](ARCHITECTURE.md#4-privilege-separation)); no generic exec.
- Socket permissions `0660`, owned by the ONYX user/group; peer credentials checked with `SO_PEERCRED` (uid must match
  `ONYX_LAB_UID` or the backend uid).
- All names/addresses validated against strict patterns and `ONYX_LAB_CIDR`; refuses to touch interfaces, namespaces or
  nftables tables it did not create (journal-backed ownership).
- Executables resolved from an allow-list of absolute paths at startup and hashed; argument vectors constructed in labd
  from typed parameters.
- Children: run as the lab UID, ambient capabilities cleared (tcpdump: `NET_RAW` only, with `-Z` privilege drop),
  `PR_SET_NO_NEW_PRIVS`, `RLIMIT_NOFILE`/`RLIMIT_AS` set per kind, placed in a cgroup when delegation is available.
- Host-safety invariants checked after every mutating operation in native mode: host default route unchanged, no new
  host interfaces except `ox*` veth peers attached to ONYX bridges, host nftables tables other than `inet onyx` unchanged.

## 4. Isolation verification (preflight)

Executed by `experiments/preflight.py` before any deployment or run; each check produces pass/fail/skip with evidence.

| # | Spec requirement | Checks |
|---|---|---|
| 1 | Verify intended environment | Deployment mode, labd reachable & version-matched, runtime dir on POSIX fs, profile limits loaded |
| 2 | Verify target network | Lab CIDR is RFC 1918, no overlap with host routes (`ip -j route`); all targets are deployment nodes |
| 3 | Verify experiment configuration | Schema validation; torrc audit (no public DirAuthority/FallbackDir/Bridge lines, `TestingTorNetwork 1`, exit policy ⊆ lab, no TCP ControlPort on non-loopback, no `SocksPort` bound outside namespace/loopback) |
| 4 | Verify required permissions | Capability probe via labd `lab.self_test` (create/delete test ns, apply/remove netem on a dummy veth) |
| 5 | Verify resource limits | Requested processes ≤ profile cap; free RAM ≥ estimate (≈ 50 MB per Tor process + margins); disk free ≥ capture quota |
| 6 | Verify cleanup mechanisms | labd journal writable; cleanup handlers registered for every planned resource |
| 7 | (Namespaced) Verify containment | After deployment, an `onyx-probe` in a client namespace attempts to connect to a non-lab address (e.g. the host's LAN gateway, a public IP) — must fail; result recorded |

If any mandatory check fails → `experiment.refused` with details; nothing is started.

## 5. API protection

- Binds to `127.0.0.1` by default; non-loopback bind requires `ONYX_ALLOW_REMOTE=true` and logs a warning (Docker
  binds inside the container only and publishes on host loopback).
- **Local API token**: random 256-bit token generated on first start into `ONYX_API_TOKEN_FILE` (`0600`). Required for all
  mutating endpoints and the WebSocket. The frontend obtains it from a bootstrap endpoint that only answers requests
  whose `Origin` is in `ONYX_CORS_ORIGINS` and `Host` is in `ONYX_ALLOWED_HOSTS` (in Docker, nginx injects it server-side).
  This blocks cross-site requests from other web pages and DNS-rebinding attacks.
- **Host header allow-list** (`TrustedHostMiddleware`) and strict CORS.
- **Input validation** with Pydantic on every request; numeric bounds on all emulation/attack parameters; filenames for
  imports sanitized; uploads size-limited and stored under generated names.
- Subprocesses: argv only, no `shell=True`, timeouts, environment scrubbed.
- No endpoint accepts free-form commands, torrc text, or file paths outside managed directories. Advanced torrc options
  must be in the protocol registry allow-list.

## 6. Data protection

- Captures and reports are written with `0640` permissions where the filesystem supports it (NTFS mount options
  determine actual permissions — documented).
- SHA-256 recorded for every artefact; verification on report generation.
- Lab CA private key and onion service keys live in `ONYX_RUNTIME_DIR` (`0700`), never in the repo or reports.
- `.env` and runtime directories are git-ignored; `.env.example` contains no secrets.

## 7. Resource limits

| Limit | Lightweight | Research | Advanced |
|---|---|---|---|
| Max Tor processes | 12 | 30 | 60 |
| Max concurrent deployments | 1 | 1 | 3 |
| Max capture size (each / total) | 512 MB / 5 GB | 2 GB / 20 GB | 4 GB / 50 GB |
| Attack: max connections / rate | 500 / 50 s⁻¹ | 2,000 / 200 s⁻¹ | 10,000 / 1,000 s⁻¹ |
| Watchdog: stop attack/run when | host CPU > 90 % for 30 s or available RAM < 1 GB | same | same |

Numbers are initial defaults to be calibrated in Phase 7/9 measurements on the development machine (16 cores, 14 GB RAM).

## 8. Cleanup and emergency stop

**Normal cleanup** (end of run, in order): stop traffic generators → stop captures (flush, hash) → deactivate defences/
attacks → clear tc/nftables → stop Tor and services (`SIGTERM`, timeout, `SIGKILL`) → delete veths/bridges/namespaces →
verify via labd inventory → record `cleanup_status` and `infra.cleanup_completed|failed`. Experiment data is preserved.

**Emergency stop** (`POST /system/panic`, UI button always visible in the header, `python -m app.cli panic`, or
`sudo ./scripts/onyx-labd.sh panic`): labd kills all journal-registered processes with `SIGKILL`, deletes all `inet onyx`
nftables tables and `onyx-*` namespaces/`ox*` interfaces, and reports remaining resources. Works even if the backend is
unresponsive (CLI talks to labd directly).

**Crash recovery**: on startup labd reads its journal and removes stale resources from previous sessions before accepting
new work; the backend marks interrupted runs `failed` with reason `interrupted` and `cleanup_status` from labd.

## 9. Audit logging

Audit entries: timestamp, actor (`api-token`, `cli`, `scheduler`), action, target, parameters (redacted), outcome. Stored in
the DB and `logs/audit.log`; included in run artefacts.

## 10. Ethical-use controls

- No feature targets non-lab addresses; Tor configs referencing public infrastructure are rejected.
- Documentation and UI state that results do not demonstrate attacks on the public Tor network.
- Simulated compromises are labelled at every display point.
