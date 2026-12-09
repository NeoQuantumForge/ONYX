# ONYX — Phase 8 Implementation Status & Verification Report

**Status:** Phase 8 (Packet Intelligence — `onyx-labd` `cap.*` Capture Engine, Ring Buffers & Quotas, PCAPNG Embedded Metadata, Unprivileged TShark Dissection, Apache Parquet Cache, PCAP/PCAPNG Import/Export, Synchronized Timeline Overlay, and Packet Intelligence UI) complete and verified on `2026-12-10`.  
**Host Verified:** Ubuntu 26.04.1 LTS (Linux 7.0.0-44-generic), Python `3.14.4` (native) / `3.12.16` (Docker), Node.js `v22.22.1`, Tor `0.4.9.11` (native) / `0.4.9.15` (Docker), `tshark` / `dumpcap` / `editcap` `4.6.4` (native) / Debian `tshark` (Docker), `tcpdump` `4.99.6`, `pyarrow` `26.0.1`, `scapy` `2.8.0`, Docker Engine `29.1.3`, Docker Compose `v2.40.3`.

---

## 1. Completed & Verified Deliverables

| Deliverable | Implementation | Verification Evidence |
|---|---|---|
| **Least-Privilege `onyx-labd` `cap.*` Capture Engine** | Added closed RPC methods `cap.validate_filter`, `cap.start`, `cap.stop`, and `cap.status` in `backend/labd/ops/cap.py`, strict `extra="forbid"` schemas in `backend/labd/schemas.py`, `"cap"` resource tracking in `backend/labd/journal.py`, cleanup/panic integration in `backend/labd/ops/lab.py`, and `--keep-net-raw` capability reduction in `backend/labd/tools/capdrop_exec.py` (capture children retain ONLY `CAP_NET_RAW`, dropping `CAP_SYS_ADMIN` and `CAP_NET_ADMIN` inside the target namespace before `exec`) | Docker `--profile netlab` verified `labd` retains `CapEff = 0000000000203000`, `privileged_detected = false`; BPF filter compilation validated via zero-cap `tcpdump -y EN10MB -d` (`20` instructions for valid filter, invalid syntax rejected); fuzz tests (`test_phase8_capture.py`) reject path traversal, bad IDs/interfaces/namespaces, out-of-range snaplen, and extra fields; Emergency Stop panic removes `0` active captures/namespaces/interfaces/PIDs |
| **Ring Buffers, Quotas & PCAPNG Embedded Metadata** | `dumpcap` writes native PCAPNG (`-n -g`) with `-b filesize`/`-b files` ring rotation, `-a duration`/`-a filesize` ceilings, profile-based storage quotas (`PROFILE_GUIDANCE`), background ring-rotation & limit watchdog (`capture.started`, `capture.rotated`, `capture.stopped`, `capture.limit_reached`, `capture.analysis_completed`), and JSON provenance metadata (`onyx_capture_id`, `deployment_id`, `run_id`, `vantage`, `or_ports`, `offloads_disabled`, `conditions_emulated`) embedded into the PCAPNG Section Header Block (`--capture-comment`) | Verified PCAPNG SHB comment read-back via pure-Python `read_pcapng_shb_comments`, SHA-256 hashing of all segments, automatic ORPort TLS decode-as recovery from embedded SHB `or_ports` on standalone re-import, and `0.0%` wire-byte agreement with kernel `link.stats` counters (`242,474 B` vs `242,474 B`) |
| **Unprivileged TShark Dissection & Apache Parquet Cache** | Built `backend/app/capture/{pcap,flows,tshark,service}.py`, Alembic migration `0005_phase8_captures.py`, `CaptureRecord` ORM, and `CaptureRepository`. TShark runs exclusively unprivileged on stored files streamed via stdin (`-r -`), producing protocol hierarchy (`io,phs`), TCP conversations (`conv,tcp`), 5-tuple directional flows with address-level `REAL` Tor-channel mapping, separated 4-layer size histograms (`frame.len`, `ip.len`, `tcp.len`, `tls.record.length`), TCP anomalies/ACK RTT, volume/throughput bins, IAT & configurable burst detection, `INFERRED` Tor cell-count heuristic (`Σ TLS AppData / 514` with error discussion), and snappy-compressed Apache Parquet packet cache (`data/derived/captures/{id}.parquet`) | Scapy ground-truth tests + live Tor verification confirm strict separation of `frame.len` (`242,474 B`) > `ip.len` (`239,002 B`) > `tcp.len` (`226,106 B`) > `tls.record.length` (`91` records, `439.01` est. cells); unfiltered packet pagination reads from `parquet_cache`; validated `-Y` display filter runs unprivileged TShark and rejects malformed expressions with `422 INVALID_DISPLAY_FILTER`; committed real Tor fixture (`backend/app/tests/fixtures/real_tor_client_uplink.pcapng`) matches its `.sha256` manifest |
| **REST API, Export (`editcap -F pcap`) & Standalone Import** | Implemented `/api/v1/captures` (`POST`, `GET`, `GET /{id}`, `POST /{id}/stop`, `DELETE /{id}`, `POST /validate-filter`, `POST /import`, `GET /{id}/download?format=pcap|pcapng`, `GET /{id}/summary`, `GET /{id}/flows`, `GET /{id}/packets`, `GET /{id}/timeline`) with `X-ONYX-Artifact-SHA256` headers, magic-byte validation, and `source=imported` isolation (`run_id=None`, `deployment_id=None`) | Exported PCAP (`editcap -F pcap`) opened in TShark with identical packet count (`248 == 248`); standalone import analyzed cleanly without any run/deployment association (`source=imported`, `run_id=None`, all 4 size histograms verified); timeline endpoint aligned capture bins with `300` live Tor/capture events on the shared host clock |
| **Packet Intelligence UI & OpenAPI Parity** | Built `frontend/src/pages/PacketIntelligencePage.tsx` with live capture & BPF validation controls, offline PCAP/PCAPNG import, capture inventory with PCAP/PCAPNG export, explicit observability boundary banner (`Packets ≠ TCP segments ≠ TLS records ≠ Tor cells`), 4 separated Recharts size histogram cards, Tor-channel & 5-tuple flow tables, protocol hierarchy & configurable burst detection, paginated Parquet/TShark `-Y` packet table, and synchronized throughput/event timeline overlay; unlocked `packet-intelligence` in `navigation.ts` (11 implemented / 6 gated) and regenerated `openapi.generated.ts` | `./scripts/gen_types.sh --check` clean; `scripts/check_no_fake_data.py` (`0` violations); `tsc --noEmit`, `eslint`, Vitest (`28/28`), `vite build`, and live browser E2E (`0` console errors, `0` uncaught page errors, `0` failed HTTP responses) |

---

## 2. Verification Evidence

### 2.1 Automated End-to-End Harness (`scripts/verify_phase8.py`)

Command:
```bash
backend/.venv/bin/python scripts/verify_phase8.py --keep-up
```

Observed results:
1. **Guards, Backend Suites & Static Analysis:**
   - `./scripts/gen_types.sh --check` → `OK`
   - `scripts/check_no_fake_data.py` → `0` violations
   - `ruff check app labd` → `All checks passed!`
   - `mypy` (`40` source files across `app/core`, `labd`, `labd_client`, `capabilities`, `app/capture`, `routes/captures.py`, `repositories/captures.py`) → `Success: no issues found`
   - `pytest -q` → **`71 passed`** in `24.65s` (including Scapy ground-truth TShark/Parquet dissection, PCAPNG SHB metadata reader, `labd` `cap.*` RPC fuzzing, full REST import/export/filter integration, and committed real Tor fixture verification)
2. **Frontend Suites & Production Build:**
   - `npm run typecheck` (`tsc --noEmit`), `npm run lint` (`eslint .`), `npm test` (**`28/28`** Vitest passed, including `packetIntelligence.test.tsx`), and `npm run build` (`vite build`) all succeeded cleanly.
3. **Live Docker Compose `--profile netlab` Acceptance Criteria (All Binding Criteria Passed):**
   - **Least-Privilege & Capabilities:** `backend`, `frontend`, and `labd` all healthy; `CapEff = 0000000000203000`, `privileged_detected = false`; `/api/v1/system/capabilities` reports `live_capture = true`, `offline_pcap_analysis = true`, `editcap = found`.
   - **BPF Filter Validation:** `tcp and port 7001` compiled cleanly (`20` instructions); invalid syntax rejected.
   - **Namespaced `lab-min-ns` Deployment:** `10` Tor daemons + `server-01` across `12` namespaces bootstrapped `100%` (`120` active circuits).
   - **Criterion 1 (Guard ORPort TLS Only):** Unfiltered `client_uplink` capture (`cap_01a25cc58b108ed6b1442e61`, `snaplen=65535`) during 3× 64 KiB Tor HTTP downloads captured **`2` TCP flows exclusively to `guard-01` (`ORPort 9001`)** carrying **`91` TLS records**, with **`0` direct flows** to `server-01` (`10.66.16.15`).
   - **Criterion 2 (Byte Total Agreement ≤ 2%):** Captured wire bytes (`sum(frame.len)`) = **`242,474 B`** vs kernel interface counter delta (`rx_bytes + tx_bytes`) = **`242,474 B`** (**`0.0%` difference**, well within `≤ 2%`).
   - **Criterion 3 (Exported PCAP Parity):** `GET /api/v1/captures/{id}/download?format=pcap` (`editcap -F pcap`) opened in TShark with **`248 == 248`** identical packet count.
   - **Criterion 4 (Standalone Offline Import):** Uploading the exported PCAP via `POST /api/v1/captures/import` produced `source = "imported"`, `deployment_id = None`, `run_id = None`, `packets = 248`, `parquet_cached = True`, with all 4 separated histograms computed.
   - **Criterion 5 (Separated Size Histograms & Inferred Cell Estimate):** `frame.len` = `242,474 B` (`n=248`), `ip.len` = `239,002 B` (`n=248`), `tcp.len` = `226,106 B` (`n=248`), `tls.record.length` = `91` records (`439.01` inferred Tor cells, `mode="inferred"`).
   - **Parquet, TShark `-Y` & Timeline:** `parquet_cache` served `248` total packets; `-Y tls` switched to `tshark_filter` (`129` matching TLS frames); timeline overlay synchronized `4` throughput bins with `300` live Tor/capture events on the shared host clock.
   - **Panic Teardown:** Starting a second live capture and calling `POST /api/v1/system/panic` cleanly removed all resources: **`0` namespaces, `0` processes, `0` active captures, `0` `ox*` interfaces**.

### 2.2 Live Browser E2E Verification (`http://127.0.0.1:8080/#packet-intelligence`)

Verified interactively in a real browser against Docker Compose `--profile netlab` with **`0` console errors**, **`0` uncaught page errors**, and **`0` failed HTTP responses**:
1. Authenticated via local operator token modal (`Operator`, `CONNECTED`).
2. Verified capability badges (`TSHARK READY`, `PCAP EXPORT READY`), storage quota display, and the `Observable Boundary` notice.
3. Selected live `client_uplink` capture (`cap_01a25cc58b108ed6b1442e61`, `248` packets, `236.8 KiB`): verified `0.00% diff` / `PASS (<= 2% vs kernel)`, `Est. Tor Cells` (`439.0`, `INFERRED` badge), and all 4 separated Recharts size histograms (`frame.len`, `ip.len`, `tcp.len`, `tls.record.length`).
4. Verified **Flows & Tor Channels** (`Tor OR channel (guard-01, guard_relay, ORPort 9001)` + 2 directional 5-tuple flows + `conv,tcp`), **Protocol Hierarchy & Bursts** (`io,phs` + 4 bursts), **Packet Table** (`parquet_cache` → applied `-Y tls` → `tshark_filter` showing `129` TLS frames), **Timeline Overlay** (`HOST CLOCK SYNCED` + aligned events), and live UI **Import & Analyze Capture** (`source=imported`).

### 2.3 Committed Real Tor Capture Fixture (`TESTING_STRATEGY.md §3`)

- **File:** `backend/app/tests/fixtures/real_tor_client_uplink.pcapng` (`254,704 B`, `248` packets, `242,474` wire bytes, `91` TLS records, embedded PCAPNG SHB JSON comment including `or_ports`).
- **SHA-256 (`real_tor_client_uplink.pcapng.sha256`):** `4928d649dc51925ad20eb2e323177854cf6af04f6e3743cbfbdbe8cdb35a3d30`.

### 2.4 Key Engineering Findings Resolved During Phase 8

1. **Ubuntu 26.04 AppArmor TShark Path Restriction on `/mnt/Data`:** Native `/usr/bin/tshark` denies direct `-r /mnt/Data/...` file opens under AppArmor. Streaming stored capture files over stdin (`tshark -n -r -`) removes all mount-path restrictions across both native NTFS/ext4 and Docker without temp file copies.
2. **Wireshark Default Port Collision on Tor ORPort 5000 (`gsm_ipa`):** Wireshark maps TCP port `5000` to `gsm_ipa` by default unless given a TLS decode-as hint (`-d tcp.port==5000,tls`). Recording deployment `or_ports` in the PCAPNG SHB JSON comment allows both live and standalone re-imported ONYX PCAPNG captures to automatically recover accurate TLS record dissection without requiring an active deployment.
3. **Least-Privilege Capture Child Isolation:** Extending `labd.tools.capdrop_exec` with `--keep-net-raw` ensures `dumpcap`/`tcpdump` inside `nsenter` drops `CAP_SYS_ADMIN` and `CAP_NET_ADMIN` before `exec`, retaining ONLY `CAP_NET_RAW` (`PR_SET_NO_NEW_PRIVS=1`) while writing group-readable (`-g`, `0640`) PCAPNG files accessible to the unprivileged `backend`.

---

## 3. What Works vs. Remaining Work

- **Works (Verified):** Complete Phase 8 Packet Intelligence stack — least-privilege `onyx-labd` `cap.*` capture engine (`dumpcap` PCAPNG / `tcpdump` fallback, BPF validation, ring buffers, quotas, SHB metadata comments, panic teardown), unprivileged TShark dissection (`io,phs`, `conv,tcp`, 5-tuple flows, address-level Tor-channel mapping, 4-layer size histograms, TCP stats, IAT/burst detection, inferred Tor cell-count heuristic), snappy Apache Parquet packet cache, PCAP/PCAPNG export (`editcap -F pcap`) & standalone offline import, host-clock-synchronized timeline overlay, committed real Tor capture fixture with SHA-256, and the live Packet Intelligence UI.
- **Remaining / Next Phase:** Proceed to **Phase 9 (Attack Laboratory — Adversary Model Engine with visibility enforcement, compromise designation, selective drop, availability scenarios with watchdog, Sybil deployed + Monte Carlo, S17–S20 data collection, and Attack Lab / Adversary Console UI)**.
