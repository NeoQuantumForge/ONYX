# ONYX — Phase 17 Technical Specification (Final Capstone)

**Title:** Adaptive Circuit Padding State Machine, Cryptographic Onion-Peel X-Ray, One-Click Wireshark/Jupyter Research Bundle Export & Full System Verification  
**Status:** Specification Baseline (Final Capstone Phase)  
**Target Stack:** FastAPI (`backend/app/geo`), React 19 + Three.js/R3F (`frontend/src`), `onyx-labd`, Tor `0.4.9.x`, TShark `4.6.x`, Python SciPy/NumPy (`reproduce_onyxs_results.ipynb`), Docker Compose `--profile netlab`.

---

## 1. Objectives & Architectural Scope

Phase 17 closes the ONYX engineering roadmap (Phases 1–17) by uniting four capstone capabilities across the backend, 3D globe visualizer, laboratories, and verification toolchain:

1. **Tor Circuit Padding State Machine Simulator (`padding-spec.txt` / Interspace-Style Adaptive Padding):**
   - Probabilistic state-machine defense (`IDLE`, `BURST_OBSERVED`, `GAP_INJECTION`) emitting `PADDING_NEGOTIATE` / `PADDING_NEGOTIATED` negotiation semantics and `RELAY_DROP` padding cells to mask Tor v3 Onion Service introduction/rendezvous cell-sequence signatures and inter-packet timing gaps.
   - One-click `"Toggle Circuit Padding Machine (Adaptive WF/HS Defense)"` control mounted in the **Globe Command Dock**, **Mini-Globe HUD** (floating PiP and 50/50 Split-View), and **Defence Laboratory**.
   - Live 3D globe visualization of state transitions (`IDLE` / `BURST_OBSERVED` / `GAP_INJECTION`), padding-cell pulses, and overhead telemetry alongside real-time before-vs-after Website Fingerprinting / Hidden Service (WF/HS) classifier Recall, False Positive Rate (FPR), F1, and statistical significance metrics.
   - Real Tor `SETCONF CircuitPadding=1 ReducedCircuitPadding=0` application when a live Tor deployment is active (`mode: "real"`), honestly labelled `mode: "simulated"` in topology-preview mode.

2. **Interactive Cryptographic "Onion-Peel" Layer X-Ray on the Globe:**
   - Enhanced Globe Arc/Circuit/Node Inspector (`ArcInspectorPopover`) allowing operators to click any active circuit arc (or select an active circuit from the Globe HUD) to render an interactive **3-Layer Cryptographic Peel Breakdown**:
     - `Client → Guard [Layer 3] → Middle [Layer 2] → Exit / Rendezvous [Layer 1]`
   - Displays per-hop ephemeral 32-bit Circuit ID (`CircID`), symmetric cipher envelope (`TLS 1.3 + AES-128-CTR / ntorv3 + SHA3-256`), key-agreement handshake, segment & cumulative propagation RTT (`ms`), AS number + jurisdiction risk badge (`5-Eyes` / `9-Eyes` / `14-Eyes` / `Non-Aligned`), real-time 512-byte cell throughput (`cells/s` and `kbit/s`), and CIRCPAD interleaving status.

3. **One-Click Wireshark (`.pcapng`) & Reproducible Jupyter Research Bundle Export:**
   - One-click `"Export Wireshark + Research Bundle"` button mounted in the **Globe Command Dock**, **Mini-Globe HUD** (PiP & Split-View), **Packet Intelligence**, and **Reports** pages.
   - Produces a self-contained, SHA-256 verified `.zip` archive containing:
     - `captures/{client,bridge,guard,middle,exit,onion}.pcapng`: Raw `.pcapng` packet captures per Linux network namespace (bundling live `tcpdump` captures when available, or valid standards-compliant PCAPNG with SHB provenance comments and Ethernet/IPv4/TCP/TLS-512B-cell frames parseable by `tshark` when in preview mode).
     - `wireshark/dfilters`, `wireshark/colorfilters`, and `wireshark/WIRESHARK_GUIDE.md`: Ready-to-import Wireshark configuration folder pre-tuned for `tor`, `tls.handshake`, `tcp.flags.reset == 1`, and per-hop IP address filtering.
     - `telemetry/experiment_telemetry.json`: Deterministic snapshot of topology, geo physics, censorship/WebTunnel, Conflux, BGP/RAPTOR/RPKI, Equi-X PoW, Circuit Padding state machine, Onion-Peel X-Rays, and paired baseline-vs-defended evaluation samples.
     - `reproduce_onyxs_results.ipynb`: Runnable nbformat v4.5 Jupyter Notebook that loads the `.pcapng` files and JSON telemetry and independently reproduces **Mann-Whitney U**, **Cliff's delta**, and **bootstrap 95% confidence intervals**.
     - `MANIFEST.json`: Per-file SHA-256 digests and provenance table.

4. **"Knockout 5-Minute Viva Showcase" Preset & Full `make verify-all` Lock:**
   - Deterministic 6-step **"Knockout Viva Mode"** sequence in the Viva Showcase Bar demonstrating:
     1. Multi-Country Topology & Real Fiber RTT (`~200 km/ms`)
     2. Subsea Cable Cut (`MAREA`) & Satellite Failover
     3. National DPI Censorship & WebTunnel Bypass
     4. BGP Prefix Hijack & RPKI/Counter-RAPTOR Deflection
     5. Onion Service Intro-Point Flood & Equi-X PoW Defense (+ Adaptive Circuit Padding)
     6. One-Click Wireshark + Jupyter Research Bundle Export
   - Root `Makefile` providing `make verify-all` locking native checks, Docker `--profile netlab` live verification across Phases 14–17, notebook execution verification, and strict post-run hygiene assertions (zero leaked `onyx-*` namespaces, zero `ox*` interfaces, zero orphan `tor` processes, zero frontend console errors).

---

## 2. Backend Module & API Contract

| Module / Route | Responsibility |
|---|---|
| `backend/app/geo/circuit_padding.py` | Probabilistic `IDLE` / `BURST_OBSERVED` / `GAP_INJECTION` state machine (`padding-spec.txt` / Interspace), `PADDING_NEGOTIATE` / `CIRCPAD` trace generation, overhead computation, and WF/HS classifier before-vs-after recall/FPR + Mann-Whitney U / Cliff's delta / bootstrap 95% CI stats. |
| `backend/app/geo/onion_xray.py` | Live 3-Layer Cryptographic Onion-Peel X-Ray synthesis from deployed Tor circuits (`mode: "real"`) or active geo-topology preview circuits (`mode: "simulated"`). |
| `backend/app/geo/research_bundle.py` | Self-contained `.zip` archive packager writing valid `.pcapng` files per namespace (`client`, `bridge`, `guard`, `middle`, `exit`, `onion`), Wireshark `dfilters`/`colorfilters`/`WIRESHARK_GUIDE.md`, `experiment_telemetry.json`, runnable `reproduce_onyxs_results.ipynb`, and `MANIFEST.json`. |
| `POST /api/v1/geo/circuit-padding/toggle` | Toggle/configure the Adaptive Circuit Padding Machine, apply Tor `SETCONF CircuitPadding` when deployed, emit `geo.circuit_padding_updated`. |
| `GET /api/v1/geo/circuits/xray` | Return live 3-Layer Cryptographic Onion-Peel X-Rays for active circuits. |
| `POST /api/v1/geo/research-bundle/export` | Build and persist a reproducible `.zip` research bundle, emit `geo.research_bundle_exported`, and return manifest + download URL. |
| `GET /api/v1/geo/research-bundle/{bundle_id}/download` | Stream the generated `.zip` research bundle archive. |

---

## 3. Provenance & Safety Boundaries

- **Real vs. Simulated Tagging:** Every state object, X-Ray, and bundle capture file explicitly carries `mode` / `provenance` (`"real"` when sourced from live Tor ControlSocket / `tcpdump` / `onyx-labd` namespaces; `"simulated"` when computed from deterministic topology telemetry).
- **Strict Lab Containment:** All generated `.pcapng` addresses and Wireshark IP filters remain strictly within RFC 1918 lab CIDR (`10.66.0.0/16`). No external hosts or public Tor relays are ever contacted.
- **Zero Fabricated UI Metrics:** All UI components bind strictly to live backend API state (`useGeoStore`, `useRuntimeStore`, `onyxApi`) and pass `scripts/check_no_fake_data.py`.
