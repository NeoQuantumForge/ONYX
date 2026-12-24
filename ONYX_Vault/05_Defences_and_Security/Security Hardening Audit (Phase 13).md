---
title: "Security Hardening Audit (Phase 13)"
cluster: "Defences & Security"
tags:
  - onyx/security
  - onyx/audit
---

# Security Hardening Audit & Vulnerability Posture

Walk-through against `docs/SECURITY_MODEL.md` plus automated GitHub CodeQL and Dependabot scanning ([[Deployment Docker Native & CI-CD]]).

| Control | Verified Status |
|---|---|
| `pip-audit` & `npm audit` | **`0` vulnerabilities** (`0` critical / `0` high / `0` moderate) |
| Dangerous sinks (`shell=True`, `eval`, `exec`, `pickle`, `innerHTML`) | **`0` occurrences** across backend, `labd`, and frontend |
| API & Browser Hardening | `TrustedHostMiddleware`, strict CORS, `HttpOnly; SameSite=Strict` cookie + `X-ONYX-CSRF`, token rotation (`POST /api/v1/auth/rotate`), native security headers + Nginx CSP |
| Upload DoS Protection | 1 MiB chunked streaming read on `/captures/import` aborting immediately with HTTP `413` |
| `labd` RPC Fuzzing | Hypothesis fuzz suite confirms arbitrary methods/payloads are strictly rejected |
| **Open High / Medium Findings** | **`0`** |

## Connected Nodes
- [[Security Model & 5-Layer Isolation]] · [[FastAPI Control Plane]] · [[onyx-labd Privileged Daemon]] · [[Pluggable Transports & Lab-CA PKI]] · [[Deployment Docker Native & CI-CD]]
