---
title: "Packet Intelligence & TShark Pipeline"
cluster: "Packet & Research"
tags:
  - onyx/packets
  - onyx/tshark
---

# Packet Intelligence & TShark Dissection Pipeline

![[14_packet_intelligence.png|650]]

Implemented in `backend/app/capture/` (5 modules, 2,703 LOC) with 12 REST endpoints in [[REST API Reference (185 Endpoints)]].

## Architecture
- **Per-Namespace Capture:** [[onyx-labd Privileged Daemon]] spawns `dumpcap`/`tcpdump` (`CAP_NET_RAW` only, `-Z` privilege drop) into quota-capped ring-buffered `.pcapng` files (header-only snaplen by default; BPF filters validated via `tcpdump -d`).
- **TShark + PyArrow Parquet:** Dissects `.pcapng` streams into columnar Parquet caches (`339.39 ms` for 248 packets — see [[Performance Profiling & Benchmarks]]), explicitly separating **IP packets (`ip.len`)**, **TCP segments (`tcp.len`)**, **TLS 1.3 records (`tls.record.length`)**, and **inferred 512/514-byte Tor cell counts**.
- **Feeds:** [[End-to-End Timing Correlation (S16-S17)]], [[Website Fingerprinting (S20)]], and [[18-Section Research Reports & Jupyter Bundle]].

## Connected Nodes
- [[onyx-labd Privileged Daemon]] · [[Research Engine & Statistics]] · [[18-Section Research Reports & Jupyter Bundle]] · [[Provenance Model]] · [[Performance Profiling & Benchmarks]]
