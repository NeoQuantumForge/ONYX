# ONYX — Project Overview

## 1. Purpose

ONYX (Onion Network eXperimentation & Analysis) is a research environment for studying the behaviour,
performance, privacy properties and failure modes of onion routing **inside a controlled laboratory**.
It integrates five things that are normally separate:

1. **Topology construction** (Packet Tracer-style editor + 3D globe).
2. **Real private Tor infrastructure** (Tor daemons configured as a private test network).
3. **Kernel network emulation** (Linux namespaces, veth, bridges, `tc`/`netem`, nftables).
4. **Packet capture and metadata analysis** (tcpdump, TShark, Scapy).
5. **Experiment management and statistics** (repeatable runs, attack/defence comparison, reports).

The guiding rule: *a feature exists only if it produces observable, recorded, technically valid results.*
If something is modelled rather than executed, ONYX says so in the UI, the API, the database and reports.

## 2. Users and use cases

| User | Typical use |
|---|---|
| Networking / security student | Watch circuits build in a private Tor network; see how latency and loss change circuit build time and throughput |
| Privacy researcher | Run a traffic-correlation or fingerprinting experiment with properly separated datasets and confidence intervals |
| Instructor | Prepare repeatable demonstration scenarios (malicious guard model, node isolation, padding trade-off) |
| Developer | Extend ONYX with new adversary profiles, defences, analyses or transports |

## 3. Scope boundaries

### 3.1 In scope
- Private Tor networks on the local machine (or inside a Docker lab container).
- Real Tor clients, relays, directory authorities, bridges and v3 onion services in that private network.
- Real Linux network namespaces and traffic control for per-node / per-link conditions.
- Real packet capture at lab interfaces.
- Analytical and Monte-Carlo models where real execution is infeasible (e.g. a 1,000-relay Sybil scenario).

### 3.2 Out of scope (by design)
- Any interaction with the public Tor network or public relays. Lab Tor configs never reference public directory authorities.
- Decryption of Tor traffic or TLS. Only observable metadata is analysed.
- Modified "malicious" Tor binaries. Adversarial relays are *lab relays whose vantage point is observed*
  (captures, logs, control events) and *whose behaviour can be degraded* (drop, delay, shutdown) by kernel
  mechanisms. See [ATTACK_LABORATORY.md](ATTACK_LABORATORY.md).
- Exposure of the platform to untrusted networks or multiple untrusted users.

## 4. The real / simulated / inferred boundary

Each capability in the specification is classified. This table is authoritative and is reproduced in
the UI's "About this data" panels.

| Capability | Classification | Mechanism |
|---|---|---|
| Private Tor network, circuits, streams, onion services | **Real** | Tor daemons + control port (Stem) |
| Circuit build time, stream success, bootstrap progress | **Real** (measured) | Tor control events, client probes |
| Latency/jitter/loss/reorder/duplication/bandwidth | **Real kernel emulation** of **artificial** conditions | `tc netem`, `tbf`/`htb` in namespaces |
| Partitions, node failure | **Real** | nftables drop rules, link down, process stop |
| Packet capture | **Real** | tcpdump/dumpcap in namespaces |
| Malicious relay "compromise" | **Simulated intent, real observations** | Adversary = vantage point; ONYX records what that point could observe (real captures/events) |
| Selective dropping by an adversary relay | **Real effect** | nftables/tc on the relay namespace |
| Traffic correlation, fingerprinting classification | **Inferred** | Statistics/ML over real captured data |
| Large-scale Sybil probability, guard-rotation exposure | **Simulated** (Monte Carlo / analytical) | Seeded model of Tor path selection |
| Small-scale Sybil (k extra relays actually deployed) | **Real** | Real relays; measured fraction of circuits touching them |
| Globe geographic positions of lab nodes | **Illustrative** | User-assigned coordinates; never presented as real location |
| Packet → Tor cell mapping | **Inferred** (estimate) | TLS record lengths ÷ cell size heuristics, explicitly approximate |

## 5. Specification analysis: dependencies, conflicts and resolutions

The specification is internally consistent in intent, but several requirements conflict in practice.
Each conflict below is resolved without removing a feature.

| # | Conflict / impracticality | Resolution |
|---|---|---|
| C1 | "Modular monolith" vs. least privilege: namespaces, `tc` and capture need `CAP_NET_ADMIN`/`CAP_NET_RAW`/`CAP_SYS_ADMIN`; running the web backend as root is unsafe. | Backend stays a modular monolith and **unprivileged**. A small **lab daemon (`onyx-labd`)** executes an allow-listed set of typed operations over a Unix socket. It is a privilege boundary, not a microservice. See [ARCHITECTURE.md](ARCHITECTURE.md#4-privilege-separation). |
| C2 | Chutney launches all Tor daemons on loopback (`127.0.0.1`) — per-node netem/capture on loopback would affect the whole host. | Two Tor deployment backends: **Loopback** (Chutney as-is; no per-node conditions; Lightweight profile) and **Namespaced** (Chutney-style generated torrcs, each daemon launched in its own namespace with its own address). Netem on host `lo` is forbidden. |
| C3 | "All features real" vs. 100-node topologies / Sybil at scale on a 16-core, 14 GB laptop. | Topology nodes have an `execution` attribute: `tor_process`, `lab_host`, or `simulated`. Rendered node count ≠ process count. Large-scale results come from seeded models and are labelled `simulated`. |
| C4 | Malicious relays without modified Tor. | Adversary = observation point + kernel-level behaviour manipulation. Content-level manipulation (e.g. altering cells) is out of scope and documented. |
| C5 | Docker parity vs. namespace creation requiring `CAP_SYS_ADMIN`. | Default Compose stack is unprivileged (Loopback Tor, offline PCAP analysis). Opt-in `netlab` profile adds a lab container with only `NET_ADMIN`, `NET_RAW`, `SYS_ADMIN`. Capability matrix documents differences; features degrade with explicit availability checks. |
| C6 | Snowflake and WebTunnel normally depend on external infrastructure (broker, STUN, CDN/web server). | obfs4 is fully supported offline. WebTunnel is feasible offline with a local reverse proxy and self-signed certs (Phase 13 stretch). Snowflake requires a local broker + proxy + STUN; documented as **experimental**, initially config-inspection-only. |
| C7 | Globe "geographical placement" of private relays. | Coordinates carry `geo_basis: illustrative | declared`. Lab nodes default to `illustrative` and are visibly labelled. |
| C8 | Spec navigation lists "Tunnel Observatory" without defining it. | Interpreted as the **transport-layer observation view**: bridges, PT connections, tunnel endpoints and their traffic signatures, complementing the Protocol Laboratory (configuration) — **requires owner confirmation**. |
| C9 | "Replay" of Tor experiments: Tor path selection and timing are non-deterministic. | Two meanings, both supported: **Playback** (re-render recorded events/measurements on a timeline) and **Re-run** (re-execute stored configuration with stored seeds; results compared statistically, not expected bit-identical). |
| C10 | Website fingerprinting normally uses Tor Browser on real websites. | Lab "websites" are locally served synthetic page profiles fetched by scripted clients over SOCKS. Results describe the lab, not the real web. |
| C11 | HTTPS traffic generation in an offline lab. | A per-installation lab CA issues certificates to lab servers; clients trust only that CA. |
| C12 | Wireshark integration in a web app. | TShark provides dissection server-side; PCAP/PCAPNG export plus (native only) "Open in Wireshark" desktop launch. |
| C13 | The project directory is on an **NTFS (ntfs3)** volume; Tor rejects data directories whose permissions it cannot verify as `0700`, and Unix sockets on NTFS are unreliable. | All runtime state (Tor data dirs, control sockets, labd socket) lives in `ONYX_RUNTIME_DIR` on a POSIX filesystem (default `~/.local/state/onyx/runtime`). Persistent artefacts (DB, captures, reports) may stay in the project tree. |
| C14 | Host Python is 3.14; some scientific/Tor libraries may lag. | Supported range 3.12–3.14; Docker pins 3.12. Stem compatibility is verified in Phase 1; a minimal control-protocol client is the fallback (see risks). |
| C15 | Spec lists Recharts **or** Plotly; PDF needs static charts. | Recharts for live UI charts (lighter); matplotlib server-side for PDF figures (no headless browser dependency). Plotly retained optionally for interactive research notebooks. |
| C16 | Ubuntu 26.04 restricts unprivileged user namespaces via AppArmor (`apparmor_restrict_unprivileged_userns = 1`). | A rootless lab mode is not the default; labd runs with explicit capabilities via sudo or a systemd unit. A rootless mode is documented as an admin opt-in only. |

## 6. Success definition

ONYX succeeds when the 20 acceptance criteria of the specification (§36) are demonstrated by automated
or scripted tests (see [TESTING_STRATEGY.md](TESTING_STRATEGY.md)) and each documented limitation is
visible to the user where it applies.
