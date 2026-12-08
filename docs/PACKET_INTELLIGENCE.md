# ONYX — Packet Intelligence Engine

## 1. Tooling roles

| Tool | Used for | Runs in |
|---|---|---|
| tcpdump (or `dumpcap`) | Live capture to PCAP/PCAPNG with ring-buffer limits | labd, inside the target namespace (needs `CAP_NET_RAW`) |
| TShark | Dissection and field extraction from stored files; protocol hierarchy and conversation stats | Backend (unprivileged; reads files only) |
| Scapy | Light-weight parsing/testing utilities, synthetic PCAP fixtures for tests | Backend / tests |
| Wireshark GUI | Optional manual inspection of exported files (native: "Open in Wireshark") | User desktop |

Live dissection streaming is intentionally done from **rotated capture files** (or a `tshark -r` follower on the
ring buffer), not by running TShark as root on live interfaces. This keeps dissectors — historically a large attack
surface — unprivileged.

## 2. Capture architecture

```mermaid
sequenceDiagram
  participant UI
  participant B as Backend capture service
  participant L as labd
  participant TD as tcpdump (in netns)
  participant FS as ONYX_CAPTURE_DIR
  UI->>B: POST /captures {node, vantage, filter, limits}
  B->>B: validate (node in deployment, limits ≤ profile, filter syntax)
  B->>L: cap.start(ns, iface, filter, snaplen, max_bytes, max_s, rotate)
  L->>TD: spawn (argv built by labd), drop to lab UID after opening socket (-Z)
  L-->>B: started {wall_start, mono_start}
  TD->>FS: write ring files
  L-->>B: cap.rotated / cap.stopped notifications
  B->>B: hash files, update captures table, schedule TShark summary
  B-->>UI: capture.* events
```

- **Capture points** (vantages): `client_uplink` (client namespace `eth0` — sees client↔guard/bridge TLS),
  `relay_interfaces` (relay namespace `eth0` — both its upstream and downstream channels), `server_uplink`
  (server namespace — sees exit↔server or onion-service↔local traffic), `exit_egress` (exit namespace filtered to
  lab servers), `bridge_port` (bridge namespace), `link` (bridge-side veth of a node), and `loopback` (Loopback
  backend; filtered by the node's ports).
- **Limits**: per-capture max bytes/duration/snaplen (`ONYX_CAPTURE_*`), global capture-dir quota; reaching a limit
  emits `capture.limit_reached` and stops cleanly.
- **Formats**: PCAPNG by default (interface descriptions, comments with run/node metadata); PCAP export via
  `editcap -F pcap` on download. Import accepts both; imported files are marked `source=imported` and are never
  presented as lab captures of a specific run unless explicitly associated.
- **Timestamp synchronization**: `(wall, mono)` pair recorded at capture start; events carry both; the timeline
  overlays capture-derived metrics with Tor events and condition changes. All namespaces share the host clock, so
  cross-vantage alignment is exact to the kernel timestamp resolution — a lab advantage that real adversaries lack,
  stated in correlation reports.

## 3. Analysis outputs

| Output | Method |
|---|---|
| Protocol hierarchy | `tshark -qz io,phs` |
| Conversations / flows | `tshark -qz conv,tcp` + ONYX flow table (5-tuple, direction relative to vantage, start/end, bytes, packets) |
| Packet table (paged) | `tshark -T fields -e frame.time_epoch -e ip.src -e ip.dst -e tcp.srcport -e tcp.dstport -e frame.len -e ip.len -e tcp.len -e tls.record.length -e tls.record.content_type …` → Parquet cache |
| Packet size distributions | Histograms of `frame.len`, `ip.len`, `tcp.len`, `tls.record.length` (separately) |
| TCP statistics | Retransmissions (`tcp.analysis.retransmission`), duplicate ACKs, zero windows, RTT estimates (`tcp.analysis.ack_rtt`) |
| Volume & throughput | Bytes per bin per direction |
| Timing | Inter-arrival times, burst detection (gap threshold configurable), burst sizes/durations |
| Tor-channel mapping | Flow endpoints matched to known relay addresses/ORPorts → "channel to relay X" (real, address-level) |
| Cell-count estimate | Σ TLS application-data payload / 514 → `inferred`, shown with error discussion |

Display filters entered by users are passed to TShark as a single `-Y` argument (argv, no shell) after length and
character validation; capture filters (BPF) are validated by compilation in labd.

## 4. What is observable

Tor link connections are TLS (TLS 1.3 between modern Tor nodes). A capture at any lab vantage point shows
**metadata only**:

| Layer | Observable | Not observable |
|---|---|---|
| IP | Source/destination addresses, total length, timing | — |
| TCP | Ports, flags, sequence/ack numbers, segment payload length, retransmissions | — |
| TLS | Record headers: content type (application data for nearly all Tor traffic in 1.3), record length, handshake metadata | Record contents |
| Tor | Nothing directly — cells are inside encrypted TLS records | Cell commands, circuit IDs, stream IDs, relay payloads, destinations |
| Application | At exit egress / server uplink only: the exit-to-destination connection (plaintext if HTTP, TLS metadata if HTTPS) | HTTPS content |

### 4.1 Packets ≠ segments ≠ records ≠ cells

- **IP packet size** (`ip.len`) includes IP and TCP headers.
- **TCP segment payload** (`tcp.len`) depends on MSS, Nagle, GSO/TSO (captured on veth, segments can appear larger than
  MTU due to offloads; ONYX records offload settings and may disable GSO/TSO on lab veths for analysis fidelity —
  a documented experiment parameter).
- **TLS records** can span multiple TCP segments, and one segment may carry several records.
- **Tor cells** are fixed 514 bytes (link protocol ≥ 4) or variable-length; Tor batches multiple cells into one TLS
  record and multiplexes many circuits on one channel.
Consequently, ONYX never labels a packet as "a cell", never attributes packets to a single circuit, and only offers cell
counts as estimates.

## 5. Experiment association

Captures belong to a run, phase and vantage; their files are hashed (SHA-256) at rotation and recorded in reports.
Analysis results list input capture hashes, so a result can be reproduced from stored files. Captures follow
retention rules set per experiment (keep / summarize-and-delete after N days).
