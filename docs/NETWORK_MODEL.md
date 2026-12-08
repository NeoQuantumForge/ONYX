# ONYX — Network Model

Covers the shared topology model, Architect/Globe synchronization, the mapping of topology to Linux
namespaces, network-condition emulation, traffic generation and measurement.

## 1. One topology, two views

```mermaid
flowchart LR
  T["Topology (backend, versioned)"] --> S["Zustand topologyStore"]
  R["Runtime state + events"] --> RS["Zustand runtimeStore"]
  S --> A["Architect Mode (React Flow)"]
  S --> G["Globe Mode (R3F)"]
  RS --> A
  RS --> G
  A -->|"commands (REST)"| T
  G -->|"commands (REST): select, fail node, isolate…"| T
```

- **Topology** = what the user designed (nodes, links, configs, layouts). Versioned; revisions are immutable snapshots.
- **Runtime state** = what is actually happening (status, circuits, conditions, compromise flags). Derived from
  deployments and events, never edited directly.
- Each node has two independent layouts: `layout.architect` (x, y) and `layout.globe` (lat, lon, basis).
  Moving a node in one view never moves it in the other; everything else (existence, config, status,
  links, circuits, compromise, isolation) is shared.
- Selection is shared too (`uiStore.selectedNodeId`), so selecting a relay in the Globe and switching to
  Architect keeps it selected.

### 1.1 Synchronization guarantees

| Guarantee | Mechanism |
|---|---|
| Both views show the same nodes/links | Same store, populated from REST snapshot + event stream |
| No lost updates between tabs/windows | Optimistic concurrency (`If-Match: <version>`); `409 TOPOLOGY_VERSION_CONFLICT` triggers refetch |
| Ordering | Events applied strictly by `seq`; gaps trigger a resync |
| Runtime changes (compromise, isolation, failure) visible everywhere | Emitted as events; both views render from `runtimeStore` |
| Simulated vs real distinction | Node `execution` and event `mode` rendered as badges/visual encodings in both views |

### 1.2 Visual encoding (shared legend)

| Kind | Architect icon | Globe glyph | Notes |
|---|---|---|---|
| Tor client | laptop | small sphere | |
| Guard / middle / exit relay | relay icon with G / M / E badge | octahedron coloured by role | Role badge shows **configured** role; consensus flags shown separately |
| Bridge | relay icon with B and PT label | octahedron with ring | |
| Directory authority | shield | cube | |
| Onion service | `.onion` server | torus | |
| Intro / rendezvous point | dashed badge on a relay | pulsing marker on relay | **Runtime roles**, see §2.3 |
| Adversary | red-outlined node | red halo | Adds "SIMULATED INTENT" label |
| Router / server / observer | standard network icons | small boxes | |
| `execution=simulated` | hatched fill | translucent | Always labelled `SIM` |
| Status | border colour (grey defined, blue starting, green running, amber degraded, purple isolated, red failed) | same palette | |

Globe-specific: arcs for deployable links (height ∝ distance), animated particles only when the backend
reports traffic on that link (throughput measurement > 0); circuits drawn as a highlighted path over arcs
**using the hops reported by Tor**, not geography; partitions render as greyed, dashed severed arcs; an
"ILLUSTRATIVE GEOGRAPHY" watermark is shown when any visible node has `basis = illustrative`.

## 2. Node and link semantics

### 2.1 Execution types

| Execution | Deployed as | Example kinds |
|---|---|---|
| `tor_process` | One `tor` daemon (namespaced or loopback) | client, relays, bridge, authority, onion service |
| `lab_host` | A namespace running ONYX lab services (no Tor) | server, router, observer, adversary vantage host |
| `simulated` | Nothing; participates in models and visualization only | `simulated_infrastructure`, large Sybil populations |

### 2.2 Kind-specific configuration (validated by `protocols/registry`)

- **Relays**: nickname, ORPort, requested role (`guard`/`middle`/`exit`), exit policy (restricted to lab CIDR),
  `RelayBandwidthRate/Burst`, `MyFamily` group label, DoS-mitigation options.
- **Authorities**: voting intervals (testing defaults), `TestingDirAuthVoteGuard/Exit/HSDir` lists generated
  from relay roles.
- **Clients**: SocksPort, path constraints (`EntryNodes`/`ExitNodes` optional, flagged as non-default),
  padding options, bridge usage + transport.
- **Onion services**: target lab server + port, DoS/PoW defence options.
- **Bridges**: transport (`none`, `obfs4`, `webtunnel`, `snowflake`[experimental]).
- **Servers**: service type (`http`, `https`, `tcp_echo`, `udp_echo`, `tcp_sink`, `site_profile`).
- **Common**: name, interfaces (auto-assigned addresses; user may pin within the topology's lab slice),
  default link conditions for attached links, tags.

### 2.3 Introduction and rendezvous points

In Tor these are **roles that ordinary relays take dynamically**: an onion service picks introduction points;
a client picks a rendezvous point per connection. Users cannot "deploy an introduction point" as a separate
daemon. ONYX therefore:
- offers `introduction_point` / `rendezvous_point` in the palette only as **annotations or simulated nodes**
  (for teaching diagrams), labelled accordingly;
- in deployed networks, marks relays with intro/rend badges **when Tor control events report them**
  (service-side `HS_SERVICE_INTRO` circuits, client-side `HS_CLIENT_REND` circuits, see TOR_INFRASTRUCTURE §5).

### 2.4 Validation rules (`POST /topologies/{id}/validate`)

Errors block deployment; warnings are displayed.

| Rule | Level |
|---|---|
| Unique node names; links reference existing nodes; no self-links | error |
| Real Tor network requires ≥ 1 directory authority | error |
| < 3 directory authorities | warning (fragile consensus) |
| Exit-requiring traffic but no exit-role relay | error |
| < 3 relays able to form distinct guard/middle/exit | error for circuit experiments |
| Onion service requires ≥ 1 relay with HSDir flag requested and enough relays for intro (3) + rend | warning/error |
| Number of `tor_process` nodes exceeds profile cap | error |
| Namespaced backend: every `tor_process`/`lab_host` node must be attached to the L2/L3 fabric | error |
| Loopback backend: link conditions set on any link | error (conditions not supported on loopback) |
| Custom addresses outside the topology's lab slice | error |
| Bridge with transport requiring unavailable binary | error (capability check) |
| `simulated` node linked to a real node with a deployable link | warning (link will be logical only) |

## 3. Mapping topology to the Linux lab (Namespaced backend)

### 3.1 Fabric

Default deployment uses a routed star of L2 segments to keep it understandable and capture-friendly:

```mermaid
flowchart TD
  subgraph core["onyx-<dep>-core (namespace, IP forwarding on)"]
    BR["bridge oxbr<dep>"]
  end
  C1["client ns<br/>10.66.D.11"] -- "veth (netem here)" --> BR
  G1["guard ns<br/>10.66.D.21"] -- veth --> BR
  M1["middle ns<br/>10.66.D.31"] -- veth --> BR
  E1["exit ns<br/>10.66.D.41"] -- veth --> BR
  DA["auth ns ×3"] -- veth --> BR
  S1["server ns<br/>10.66.D.101"] -- veth --> BR
```

- Each deployed node gets a namespace `onyx-<dep4>-<node>` and one veth pair: node end `eth0` inside
  the node namespace; peer end `ox<dep4><idx>` (≤ 15 chars) enslaved to the core bridge.
- **Per-node link conditions** are applied on both veth ends (egress shaping on each end gives
  direction-specific control: node-end egress = node→network, bridge-end egress = network→node).
- **Per-link (pairwise) conditions** between two specific nodes (e.g. client↔guard only) use `tc` with
  `prio`/`u32` or flower filters matching the peer address on the node-end qdisc. Topologies with explicit
  router nodes are deployed as routed segments (one bridge per segment, router namespace forwards).
- No namespace has a default route to the host; the core namespace has no uplink. `fw.egress_lockdown`
  installs a drop-all for non-lab destinations in every namespace as defence in depth.
- Address plan: `ONYX_LAB_CIDR` (default `10.66.0.0/16`) is sliced into `/24` per deployment (up to 250
  hosts), allowing concurrent deployments in Advanced profile.

### 3.2 Loopback backend

All Tor daemons bind to `127.0.0.1` on distinct ports (Chutney's model). Supported: real Tor circuits,
streams, onion services, captures on `lo` filtered by port, Tor-level defences. Not supported: link
conditions, partitions, per-node failure isolation at network level (process stop is still possible).
The UI greys out emulation controls with the reason.

## 4. Network-condition emulation

| Condition | Kernel mechanism | Notes / limits |
|---|---|---|
| Latency, jitter | `netem delay D J [distribution]` | Jitter with netem may reorder packets unless `rate`/`slot` used; ONYX documents this side effect |
| Bandwidth | `tbf` (single rate) or `htb` + `netem` child | netem `rate` used only for simple cases |
| Loss | `netem loss random P [corr]` or `loss gemodel` (Gilbert-Elliott for bursty loss) | |
| Duplication / reordering / corruption | `netem duplicate / reorder / corrupt` | Reorder requires delay > 0 |
| Congestion | Rate limit + background traffic generator saturating the link; optional `fq_codel`/`pfifo` queue choice | "Congestion" is produced by real competing traffic, not a flag |
| Temporary interruption | Link `down`/`up` or 100 % loss window with schedule | |
| Partition | nftables drop between address sets in the core namespace | Healing removes the rule; event emitted both ways |
| Asymmetry | Different netem specs on the two veth ends | |
| Node failure | `SIGKILL`/`SIGTERM` process, or link down | Recovery = restart / link up; recovery time measured |

Conditions can change during a run via phases or live API calls; every change emits
`emulation.conditions_applied` with the full effective spec and is recorded so measurements can be joined to
the conditions active at their timestamp.

Verification: after applying, labd reads back `tc -j qdisc show dev <if>` and the backend stores the
read-back, not just the requested values. An integration test measures the effect (e.g. 100 ms added delay
must raise ICMP/TCP RTT by 100 ± 10 ms on an idle link).

## 5. Traffic generation

Generators run as lab processes (`onyx-trafficgen`, a small Python/asyncio program shipped with ONYX) inside
client namespaces; servers run `onyx-httpd` (HTTP/HTTPS via the lab CA), TCP/UDP echo and sink services.

| Profile parameter | Values |
|---|---|
| Transport | `tcp`, `udp`, `http`, `https` |
| Path | `direct` (lab IP, no Tor), `tor_socks` (via the client's SocksPort), `onion` (to a `.onion` address) |
| Pattern | `continuous` (constant rate), `bursty` (on/off with configurable distributions), `poisson`, `trace_replay` (inter-arrival/size trace from a dataset) |
| Rate | requests/s or target bit-rate |
| Payload | fixed / uniform / lognormal sizes |
| Concurrency | number of clients / parallel streams |
| Seed | from the run seed (deterministic schedule) |

UDP over Tor is not supported by Tor's SOCKS interface for general traffic; UDP profiles therefore run on the
`direct` path only (for emulation/background-load experiments). This is enforced by validation.

## 6. Measurement methods

| Metric | Method | Source tag |
|---|---|---|
| RTT (direct) | TCP connect time and application-level echo RTT from `onyx-probe`; ICMP ping optional | `probe:tcp_rtt`, `probe:icmp` |
| RTT (through Tor) | Time-to-first-byte of small HTTP request over SOCKS on an existing circuit | `probe:tor_ttfb` |
| Throughput | Bytes transferred / duration at the application; plus Tor `BW`/`CIRC_BW` events; plus interface counters | `probe:http_download`, `tor.control:BW`, `labd.iface:counters` |
| Packet loss | Probe sequence gaps (UDP direct) ; TCP retransmissions from captures | `probe:udp_seq`, `pcap:tshark` |
| Jitter | RFC 3550-style interarrival jitter from probe timestamps | `probe:udp_seq` |
| Packet rate | Interface counters / capture | `labd.iface:counters` |
| Circuit build time | `CIRC LAUNCHED` → `CIRC BUILT` timestamps; also `BUILDTIMEOUT_SET` | `tor.control:CIRC` |
| Connection stability | Stream/circuit failure counts and reasons per window | `tor.control:STREAM/CIRC` |
| Recovery time | Fault-clear event → first successful probe through Tor | `experiment:derived` (`inferred` only if estimated) |
| Resource consumption | psutil per process/namespace (CPU, RSS, fds), cgroup stats where available | `monitor:psutil` |

All probes timestamp with both wall and monotonic clocks.
