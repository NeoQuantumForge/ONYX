"""Pluggable transport capability catalogue and feasibility assessment (TOR_INFRASTRUCTURE.md §7)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.infrastructure.capabilities import CapabilityReport

TransportFeasibility = Literal["full", "experimental", "not_planned"]

OBFUSCATION_HONESTY_NOTICE = (
    "Pluggable transports alter observable wire-level handshake and packet-size/timing features; "
    "they do not make traffic invisible, eliminate side-channel correlation, or guarantee anonymity."
)


class PluggableTransportSpec(BaseModel):
    """Canonical description and live host availability of a Tor pluggable transport."""

    id: Literal["none", "obfs4", "webtunnel", "snowflake", "meek"]
    name: str
    feasibility: TransportFeasibility
    deployable_in_lab: bool
    available: bool
    binary_name: str | None = None
    binary_path: str | None = None
    binary_version: str | None = None
    wire_protocol: str
    server_requirements: list[str] = Field(default_factory=list)
    client_requirements: list[str] = Field(default_factory=list)
    external_requirements_public: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    honesty_notice: str = OBFUSCATION_HONESTY_NOTICE


def build_transport_catalogue(capabilities: CapabilityReport) -> list[PluggableTransportSpec]:
    """Assemble live pluggable-transport capability matrix from host tool probes."""
    tor_probe = capabilities.tools.get("tor")
    tor_ok = bool(tor_probe and tor_probe.found and capabilities.runtime_posix_ok)

    lyrebird_probe = capabilities.tools.get("lyrebird")
    obfs4_probe = capabilities.tools.get("obfs4proxy")
    chosen_obfs4 = lyrebird_probe if (lyrebird_probe and lyrebird_probe.found) else obfs4_probe
    obfs4_available = tor_ok and bool(chosen_obfs4 and chosen_obfs4.found)

    webtunnel_probe = (
        capabilities.tools.get("webtunnel_client")
        if (capabilities.tools.get("webtunnel_client") and capabilities.tools["webtunnel_client"].found)
        else capabilities.tools.get("webtunnel")
    )
    webtunnel_srv_probe = (
        capabilities.tools.get("webtunnel_server")
        if (capabilities.tools.get("webtunnel_server") and capabilities.tools["webtunnel_server"].found)
        else capabilities.tools.get("webtunnel")
    )
    openssl_probe = capabilities.tools.get("openssl")
    openssl_ok = bool(openssl_probe and openssl_probe.found)
    webtunnel_bin_ok = bool(
        webtunnel_probe and webtunnel_probe.found and webtunnel_srv_probe and webtunnel_srv_probe.found
    )
    webtunnel_live_ok = tor_ok and openssl_ok and webtunnel_bin_ok

    snowflake_probe = capabilities.tools.get("snowflake_client")
    snowflake_bin_ok = bool(snowflake_probe and snowflake_probe.found)

    return [
        PluggableTransportSpec(
            id="none",
            name="Plain Tor Bridge (TLS / ORPort)",
            feasibility="full",
            deployable_in_lab=tor_ok,
            available=tor_ok,
            binary_name="tor",
            binary_path=tor_probe.path if tor_probe else None,
            binary_version=tor_probe.version if tor_probe else None,
            wire_protocol="Standard Tor TLS 1.3 handshake over Bridge ORPort",
            server_requirements=["Tor bridge daemon with BridgeRelay 1 and PublishServerDescriptor 0"],
            client_requirements=["UseBridges 1 and private Bridge <ip>:<port> <fingerprint>"],
            external_requirements_public=["None beyond an unlisted bridge relay"],
            limitations=[
                "Exposes standard Tor TLS handshake characteristics to a local passive observer.",
                "Serves as the baseline control group when comparing obfs4 transport overhead.",
            ],
        ),
        PluggableTransportSpec(
            id="obfs4",
            name="obfs4 (obfs4proxy / lyrebird)",
            feasibility="full",
            deployable_in_lab=obfs4_available,
            available=obfs4_available,
            binary_name=chosen_obfs4.binary if chosen_obfs4 else "obfs4proxy",
            binary_path=chosen_obfs4.path if chosen_obfs4 else None,
            binary_version=chosen_obfs4.version if chosen_obfs4 else None,
            wire_protocol="Elligator2 / ntor handshake with randomized framing and optional IAT obfuscation",
            server_requirements=[
                "obfs4proxy or lyrebird binary",
                "ServerTransportPlugin obfs4 exec <binary>",
                "ServerTransportListenAddr obfs4 <lab-ip>:<port>",
                "Generated cert= and iat-mode= from pt_state/obfs4_bridgeline.txt",
            ],
            client_requirements=[
                "obfs4proxy or lyrebird binary",
                "ClientTransportPlugin obfs4 exec <binary>",
                "Bridge obfs4 <lab-ip>:<port> <fp> cert=<cert> iat-mode=<0|1|2>",
            ],
            external_requirements_public=["None beyond the bridge relay"],
            limitations=[
                "iat-mode=0 obfuscates bytes and handshake structure but preserves timing bursts.",
                "iat-mode=1/2 adds inter-arrival timing perturbation at the cost of measurable latency.",
                "Does not prevent end-to-end flow correlation when entry and exit are both observed.",
            ],
        ),
        PluggableTransportSpec(
            id="webtunnel",
            name="WebTunnel (HTTPS WebSocket-like Tunnel)",
            feasibility="full" if webtunnel_live_ok else "experimental",
            deployable_in_lab=True,
            available=webtunnel_live_ok,
            binary_name=webtunnel_probe.binary if webtunnel_probe else "webtunnel",
            binary_path=webtunnel_probe.path if webtunnel_probe else None,
            binary_version=webtunnel_probe.version if webtunnel_probe else None,
            wire_protocol="HTTP/1.1 Upgrade over TLS 1.3 fronting a reverse proxy path",
            server_requirements=[
                "ONYX Lab-CA TLS 1.3 fronting reverse proxy (built-in or nginx) "
                + ("(OpenSSL ready)" if openssl_ok else "(install openssl)"),
                "Lab-CA certificate trusted inside client namespace via SSL_CERT_FILE",
                "Bridge line containing lab-scoped url=https://<lab-ip>:<port>/<secret-path>",
            ],
            client_requirements=[
                "webtunnel client/server binaries"
                + (
                    " (present on host)"
                    if webtunnel_bin_ok
                    else " (not installed — `sudo apt install webtunnel`)"
                ),
                "Lab CA trust store (`SSL_CERT_FILE`) configured for client process",
            ],
            external_requirements_public=[
                "Public web server with domain name and valid CA-signed TLS certificate"
            ],
            limitations=[
                "Phase 13 offline Lab-CA PKI and TLS 1.3 fronting proxy are verified.",
                (
                    "Live Tor WebTunnel bridge execution is available on this host."
                    if webtunnel_live_ok
                    else "Interactive ONYX lab simulation, Lab-CA TLS 1.3 fronting plans, and tunnel attack testing are ready immediately; native binary execution activates once `webtunnel` is installed."
                ),
            ],
        ),
        PluggableTransportSpec(
            id="snowflake",
            name="Snowflake (WebRTC Ephemeral Proxy)",
            feasibility="experimental",
            deployable_in_lab=True,
            available=False,
            binary_name="snowflake-client",
            binary_path=snowflake_probe.path if snowflake_probe else None,
            binary_version=snowflake_probe.version if snowflake_probe else None,
            wire_protocol="DTLS/SCTP over WebRTC DataChannel rendezvoused via broker + STUN",
            server_requirements=[
                "Local Snowflake broker service (not packaged in Ubuntu)",
                "Standalone Snowflake proxy and local STUN/ICE server",
                "Snowflake server binary behind bridge ORPort",
            ],
            client_requirements=[
                "snowflake-client binary"
                + (" (present on host)" if snowflake_bin_ok else " (not installed on host)"),
                "Broker URL, front/utls parameters, and ICE server list",
            ],
            external_requirements_public=[
                "Domain-fronted or AMP-cached broker, volunteer WebRTC proxies, public STUN servers"
            ],
            limitations=[
                "Interactive ONYX lab simulation supports broker/STUN configuration, probe telemetry, and starvation/correlation attacks.",
                "External WebRTC broker/proxy binaries are not installed in this container; telemetry is explicitly tagged SIMULATED.",
            ],
        ),
        PluggableTransportSpec(
            id="meek",
            name="meek (CDN Domain Fronting)",
            feasibility="experimental",
            deployable_in_lab=True,
            available=False,
            binary_name=None,
            binary_path=None,
            binary_version=None,
            wire_protocol="HTTPS POST request-response polling through CDN edge fronting",
            server_requirements=["meek-server behind a domain-fronting CDN edge"],
            client_requirements=["meek-client with front= and url= endpoints"],
            external_requirements_public=["Third-party CDN supporting domain fronting"],
            limitations=[
                "Interactive ONYX lab simulation supports CDN domain-fronting parameters, edge throttling DoS, and WF/correlation comparisons.",
                "Requires an external domain-fronting CDN for live public execution; lab runs are explicitly tagged SIMULATED.",
            ],
        ),
    ]
