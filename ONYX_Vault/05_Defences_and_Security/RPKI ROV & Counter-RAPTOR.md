---
title: "RPKI ROV & Counter-RAPTOR Guard Evacuation"
cluster: "Defences & Security"
tags:
  - onyx/defence
  - onyx/routing
---

# RFC 6811 RPKI/ROV & Counter-RAPTOR Deflection (Phase 15)

Direct routing-layer countermeasure (`POST /api/v1/geo/rpki/toggle`) against [[BGP Prefix Hijack & RAPTOR]].

## How It Works
1. Validates incoming BGP announcements against **RFC 6811 Route Origin Authorizations (ROAs)**, marking unauthorized rogue `/25` sub-prefixes **`ROA INVALID / DEFLECTED`**.
2. Applies **Counter-RAPTOR** guard selection weighting to automatically evacuate Tor circuits onto hijack-resilient Entry Guards (Stage 13 of [[14-Stage Master Viva Teleprompter]]).

## Connected Nodes
- [[Defence Laboratory]] · [[BGP Prefix Hijack & RAPTOR]] · [[Geo-Infrastructure Service]] · [[Sybil & Guard Eclipse (S13-S21)]] · [[14-Stage Master Viva Teleprompter]]
