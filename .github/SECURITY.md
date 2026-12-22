# Security Policy

## Scope & Ethical Use

**ONYX** is designed strictly for isolated, local-first research against private `TestingTorNetwork` topologies running inside RFC 1918 lab namespaces (`10.66.0.0/16`). It must **never** be used to probe, disrupt, measure, or attack the public Tor network or any external host without explicit authorization.

## Supported Versions

Only the latest commit on `main` is actively maintained.

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities.

Instead, use **GitHub Private Vulnerability Reporting** (*Security → Advisories → Report a vulnerability*) and include:

1. A concise description of the vulnerability and affected component (`backend`, `onyx-labd`, `frontend`, Docker config, etc.).
2. Steps to reproduce (ideally against a local/Docker lab instance).
3. Potential impact (e.g., namespace escape, loopback bypass, command injection, token leak).
4. Any suggested remediation.

We aim to acknowledge reports within **72 hours**.

## Security Design Guarantees

- Loopback-only binding by default (`127.0.0.1`)
- Least-privilege separation between the FastAPI control plane and `onyx-labd`
- Allow-listed `nftables` / `tc netem` operations confined to lab interfaces
- Per-installation Lab-CA PKI confined to lab CIDRs
- Header-only packet capture snaplen by default (`ONYX_CAPTURE_SNAPLEN=256`)
- No hardcoded secrets; runtime state and tokens stay outside version control
