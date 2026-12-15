"""Tor option allow-list, bridge-line parser, and protocol configuration validator."""

from __future__ import annotations

import ipaddress
import re
from typing import Literal

from pydantic import BaseModel, Field

from app.infrastructure.capabilities import CapabilityReport
from app.protocols.webtunnel import validate_webtunnel_url

OptionScope = Literal["all", "authority", "relay", "exit", "bridge", "client", "onion_service"]
OptionValueType = Literal["bool", "int", "string", "duration_s", "rate_kbit", "enum"]


class TorOptionSpec(BaseModel):
    """Curated allow-listed Tor configuration option (SECURITY_MODEL.md §5)."""

    option: str
    scope: OptionScope
    value_type: OptionValueType
    default_value: str
    allowed_values: list[str] = Field(default_factory=list)
    min_value: int | None = None
    max_value: int | None = None
    public_network_deviation: bool = False
    description: str
    safety_note: str | None = None


TOR_OPTION_ALLOWLIST: list[TorOptionSpec] = [
    TorOptionSpec(
        option="TestingTorNetwork",
        scope="all",
        value_type="bool",
        default_value="1",
        allowed_values=["1"],
        public_network_deviation=True,
        description="Enables private testing-network timing and reachability defaults.",
        safety_note="Mandatory '1' in all ONYX lab daemons to isolate from the public Tor network.",
    ),
    TorOptionSpec(
        option="EnforceDistinctSubnets",
        scope="client",
        value_type="bool",
        default_value="0",
        allowed_values=["0", "1"],
        public_network_deviation=True,
        description="Allows circuit hops sharing the same /16 subnet inside the private lab.",
        safety_note="Required as '0' in loopback and single-/16 lab deployments; recorded in reports.",
    ),
    TorOptionSpec(
        option="ExitPolicyRejectPrivate",
        scope="exit",
        value_type="bool",
        default_value="0",
        allowed_values=["0", "1"],
        public_network_deviation=True,
        description="Allows lab exit relays to reach private RFC 1918 / loopback lab servers.",
        safety_note="Must always be paired with strict lab-only ExitPolicy accept + reject *:*.",
    ),
    TorOptionSpec(
        option="ExitPolicyRejectLocalInterfaces",
        scope="exit",
        value_type="bool",
        default_value="0",
        allowed_values=["0", "1"],
        public_network_deviation=True,
        description="Permits loopback-backend exit relays to reach 127.0.0.1 lab HTTP servers.",
        safety_note="Loopback backend only; restricted strictly to declared lab server ports.",
    ),
    TorOptionSpec(
        option="UseMicrodescriptors",
        scope="client",
        value_type="bool",
        default_value="1",
        allowed_values=["0", "1"],
        public_network_deviation=True,
        description=(
            "Controls microdescriptor vs full router descriptor fetching. "
            "Set to 0 on direct loopback clients to expose lab-scoped /32 exit policies; "
            "kept at 1 on bridge clients."
        ),
        safety_note="Setting 0 is a lab-only deviation; bridge clients require 1 in Tor 0.4.9.",
    ),
    TorOptionSpec(
        option="ClientRejectInternalAddresses",
        scope="client",
        value_type="bool",
        default_value="0",
        allowed_values=["0", "1"],
        public_network_deviation=True,
        description="Permits Tor clients to open SOCKS streams to private/loopback lab servers.",
        safety_note="Lab-only deviation required to probe local ONYX HTTP servers through exits.",
    ),
    TorOptionSpec(
        option="SafeLogging",
        scope="all",
        value_type="enum",
        default_value="1",
        allowed_values=["1", "relay", "0"],
        public_network_deviation=False,
        description="Scrubs sensitive addresses in Tor notice/info logs by default.",
    ),
    TorOptionSpec(
        option="ShutdownWaitLength",
        scope="relay",
        value_type="duration_s",
        default_value="0",
        min_value=0,
        max_value=30,
        public_network_deviation=True,
        description="Grace period before relay exits after SIGTERM; set to 0 for rapid lab cleanup.",
    ),
    TorOptionSpec(
        option="AssumeReachable",
        scope="relay",
        value_type="bool",
        default_value="1",
        allowed_values=["0", "1"],
        public_network_deviation=True,
        description="Skips external ORPort self-reachability wait during private network bootstrap.",
    ),
    TorOptionSpec(
        option="ConnectionPadding",
        scope="client",
        value_type="enum",
        default_value="auto",
        allowed_values=["auto", "0", "1"],
        public_network_deviation=False,
        description="Controls Tor link-level connection padding cells (Phase 10 defence tuning).",
    ),
    TorOptionSpec(
        option="ReducedConnectionPadding",
        scope="client",
        value_type="bool",
        default_value="0",
        allowed_values=["0", "1"],
        public_network_deviation=False,
        description="Reduces connection padding overhead on constrained or mobile-like clients.",
    ),
    TorOptionSpec(
        option="CircuitPadding",
        scope="client",
        value_type="bool",
        default_value="1",
        allowed_values=["0", "1"],
        public_network_deviation=False,
        description="Enables Tor circuit-level adaptive padding state machines.",
    ),
    TorOptionSpec(
        option="RelayBandwidthRate",
        scope="relay",
        value_type="rate_kbit",
        default_value="10000",
        min_value=64,
        max_value=10_000_000,
        public_network_deviation=False,
        description="Sustained token-bucket bandwidth rate limit for a relay (kbit/s).",
    ),
    TorOptionSpec(
        option="RelayBandwidthBurst",
        scope="relay",
        value_type="rate_kbit",
        default_value="20000",
        min_value=64,
        max_value=10_000_000,
        public_network_deviation=False,
        description="Maximum burst bandwidth allowance for a relay (kbit/s).",
    ),
    TorOptionSpec(
        option="DoSConnectionEnabled",
        scope="relay",
        value_type="bool",
        default_value="0",
        allowed_values=["0", "1"],
        public_network_deviation=False,
        description="Enables Tor relay connection-flood DoS mitigation.",
    ),
    TorOptionSpec(
        option="DoSCircuitCreationEnabled",
        scope="relay",
        value_type="bool",
        default_value="0",
        allowed_values=["0", "1"],
        public_network_deviation=False,
        description="Enables Tor relay circuit-creation rate limiting.",
    ),
    TorOptionSpec(
        option="HiddenServicePoWDefensesEnabled",
        scope="onion_service",
        value_type="bool",
        default_value="0",
        allowed_values=["0", "1"],
        public_network_deviation=False,
        description="Enables Equi-X proof-of-work DoS defense for v3 onion services (when compiled in).",
    ),
    TorOptionSpec(
        option="V3AuthVotingInterval",
        scope="authority",
        value_type="duration_s",
        default_value="20",
        min_value=10,
        max_value=300,
        public_network_deviation=True,
        description="Consensus voting cadence on lab directory authorities (seconds).",
    ),
]

TOR_OPTION_ALLOWLIST_MAP: dict[str, TorOptionSpec] = {
    spec.option.lower(): spec for spec in TOR_OPTION_ALLOWLIST
}

FORBIDDEN_OPTIONS: frozenset[str] = frozenset(
    {
        "dirauthority",
        "alternateauthority",
        "fallbackdir",
        "useDefaultFallbackDirs".lower(),
        "controlport",
        "controlsocket",
        "datadirectory",
        "hiddenservicedir",
        "servertransportplugin",
        "clienttransportplugin",
        "user",
        "runasdaemon",
    }
)


class OptionValidationFinding(BaseModel):
    option: str
    value: str
    status: Literal["valid", "warning", "rejected"]
    public_network_deviation: bool = False
    message: str


class TorOptionsValidationReport(BaseModel):
    valid: bool
    findings: list[OptionValidationFinding] = Field(default_factory=list)
    deviations: list[str] = Field(default_factory=list)


def validate_tor_options(options: dict[str, str]) -> TorOptionsValidationReport:
    """Validate proposed Tor options strictly against the ONYX protocol allow-list."""
    findings: list[OptionValidationFinding] = []
    deviations: list[str] = []

    for raw_key, raw_val in options.items():
        key = raw_key.strip()
        val = str(raw_val).strip()
        key_lower = key.lower()

        if key_lower in FORBIDDEN_OPTIONS:
            findings.append(
                OptionValidationFinding(
                    option=key,
                    value=val,
                    status="rejected",
                    message=(
                        f"Option '{key}' is managed exclusively by ONYX isolation/process builders "
                        "and cannot be overridden directly (SECURITY_MODEL.md §5)."
                    ),
                )
            )
            continue

        spec = TOR_OPTION_ALLOWLIST_MAP.get(key_lower)
        if spec is None:
            findings.append(
                OptionValidationFinding(
                    option=key,
                    value=val,
                    status="rejected",
                    message=f"Option '{key}' is not in the ONYX protocol registry allow-list.",
                )
            )
            continue

        if spec.allowed_values and val not in spec.allowed_values:
            findings.append(
                OptionValidationFinding(
                    option=spec.option,
                    value=val,
                    status="rejected",
                    message=(
                        f"Value '{val}' for '{spec.option}' is not allowed "
                        f"(expected one of: {', '.join(spec.allowed_values)})."
                    ),
                )
            )
            continue

        if spec.value_type in ("int", "duration_s", "rate_kbit"):
            try:
                num = int(val)
            except ValueError:
                findings.append(
                    OptionValidationFinding(
                        option=spec.option,
                        value=val,
                        status="rejected",
                        message=f"Option '{spec.option}' requires an integer value.",
                    )
                )
                continue
            if spec.min_value is not None and num < spec.min_value:
                findings.append(
                    OptionValidationFinding(
                        option=spec.option,
                        value=val,
                        status="rejected",
                        message=f"Option '{spec.option}' must be >= {spec.min_value}.",
                    )
                )
                continue
            if spec.max_value is not None and num > spec.max_value:
                findings.append(
                    OptionValidationFinding(
                        option=spec.option,
                        value=val,
                        status="rejected",
                        message=f"Option '{spec.option}' must be <= {spec.max_value}.",
                    )
                )
                continue

        if spec.public_network_deviation:
            deviations.append(f"{spec.option} {val}")
            findings.append(
                OptionValidationFinding(
                    option=spec.option,
                    value=val,
                    status="warning",
                    public_network_deviation=True,
                    message=spec.safety_note or "Deviation from public Tor defaults (lab-only).",
                )
            )
        else:
            findings.append(
                OptionValidationFinding(
                    option=spec.option,
                    value=val,
                    status="valid",
                    message=spec.description,
                )
            )

    has_rejected = any(item.status == "rejected" for item in findings)
    return TorOptionsValidationReport(valid=not has_rejected, findings=findings, deviations=deviations)


_HEX40_RE = re.compile(r"^[0-9A-Fa-f]{40}$")
_CERT_RE = re.compile(r"^[A-Za-z0-9+/=_-]{32,128}$")


class BridgeLineValidationReport(BaseModel):
    valid: bool
    normalized_line: str | None = None
    transport: str = "none"
    address: str | None = None
    port: int | None = None
    fingerprint: str | None = None
    params: dict[str, str] = Field(default_factory=dict)
    transport_available: bool = False
    lab_address_safe: bool = False
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


def validate_bridge_line(
    raw_line: str,
    *,
    capabilities: CapabilityReport,
    lab_cidr: str = "10.66.0.0/16",
) -> BridgeLineValidationReport:
    """Parse and validate a Tor bridge line against lab address containment & PT availability."""
    cleaned = raw_line.strip()
    if cleaned.lower().startswith("bridge "):
        cleaned = cleaned[7:].strip()

    tokens = cleaned.split()
    errors: list[str] = []
    warnings: list[str] = []

    if len(tokens) < 1:
        return BridgeLineValidationReport(
            valid=False,
            errors=["Bridge line is empty."],
        )

    known_transports = {"obfs4", "webtunnel", "snowflake", "meek", "meek_lite"}
    idx = 0
    transport = "none"
    if tokens[0].lower() in known_transports:
        transport = tokens[0].lower()
        idx = 1

    if idx >= len(tokens):
        return BridgeLineValidationReport(
            valid=False,
            transport=transport,
            errors=["Bridge line missing <ip>:<port> endpoint."],
        )

    endpoint = tokens[idx]
    idx += 1
    addr_str: str | None = None
    port: int | None = None
    if ":" not in endpoint:
        errors.append(f"Endpoint '{endpoint}' must use '<ip>:<port>' format.")
    else:
        host_part, port_part = endpoint.rsplit(":", 1)
        host_part = host_part.strip("[]")
        try:
            ip_obj = ipaddress.ip_address(host_part)
            addr_str = str(ip_obj)
        except ValueError:
            errors.append(f"Invalid IP address '{host_part}' in bridge endpoint.")
        try:
            port_val = int(port_part)
            if not (1 <= port_val <= 65535):
                raise ValueError
            port = port_val
        except ValueError:
            errors.append(f"Invalid TCP port '{port_part}' in bridge endpoint.")

    fingerprint: str | None = None
    params: dict[str, str] = {}
    if idx < len(tokens) and "=" not in tokens[idx]:
        candidate_fp = tokens[idx].lstrip("$")
        if _HEX40_RE.match(candidate_fp):
            fingerprint = candidate_fp.upper()
        else:
            errors.append(
                f"Bridge fingerprint '{tokens[idx]}' must be a 40-character hexadecimal SHA-1 digest."
            )
        idx += 1

    for tok in tokens[idx:]:
        if "=" not in tok:
            errors.append(f"Unexpected bridge parameter '{tok}' (expected key=value).")
            continue
        k, v = tok.split("=", 1)
        params[k.strip()] = v.strip()

    # Lab address safety check: only 127.0.0.1 or RFC1918 inside lab_cidr allowed
    lab_safe = False
    if addr_str is not None:
        ip_obj = ipaddress.ip_address(addr_str)
        lab_net = ipaddress.ip_network(lab_cidr, strict=False)
        if ip_obj.is_loopback or (isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in lab_net):
            lab_safe = True
        else:
            errors.append(
                f"Bridge address '{addr_str}' is outside loopback/lab CIDR ({lab_cidr}); "
                "public Tor bridges are forbidden in ONYX laboratory deployments."
            )

    # Transport-specific validation
    transport_available = False
    if transport == "none":
        transport_available = capabilities.tools["tor"].found
    elif transport == "obfs4":
        transport_available = (
            capabilities.tools["tor"].found
            and (capabilities.tools["obfs4proxy"].found or capabilities.tools["lyrebird"].found)
        )
        cert = params.get("cert")
        if not cert:
            errors.append("obfs4 bridge line requires 'cert=<base64-cert>' parameter.")
        elif not _CERT_RE.match(cert):
            errors.append("obfs4 'cert=' parameter format is invalid.")
        iat_mode = params.get("iat-mode")
        if iat_mode is None:
            warnings.append("Missing 'iat-mode='; obfs4 defaults to iat-mode=0.")
        elif iat_mode not in ("0", "1", "2"):
            errors.append("obfs4 'iat-mode' must be 0, 1, or 2.")
    elif transport == "webtunnel":
        wt_feat = capabilities.features.get("webtunnel_bridges")
        transport_available = bool(wt_feat and wt_feat.available)
        url_val = params.get("url")
        if not url_val or not url_val.startswith("https://"):
            errors.append("WebTunnel bridge line requires 'url=https://...' parameter.")
        else:
            url_ok, url_err = validate_webtunnel_url(url_val, lab_cidr)
            if not url_ok and url_err:
                errors.append(url_err)
        if not transport_available:
            warnings.append(
                "Offline Lab-CA PKI and TLS 1.3 fronting proxy are ready, but host lacks "
                "`webtunnel` binaries (`sudo apt install webtunnel`) for live daemon execution."
            )
    elif transport == "snowflake":
        transport_available = False
        warnings.append(
            "Snowflake is marked experimental (requires local broker/STUN/proxy; config inspection only)."
        )
    else:
        transport_available = False
        warnings.append(f"Transport '{transport}' is not supported for offline ONYX lab deployment.")

    if not transport_available and transport in ("none", "obfs4"):
        errors.append(f"Required binary for transport '{transport}' is unavailable on this host.")

    normalized_parts: list[str] = []
    if addr_str is not None and port is not None:
        if transport != "none":
            normalized_parts.append(transport)
        normalized_parts.append(f"{addr_str}:{port}")
        if fingerprint:
            normalized_parts.append(fingerprint)
        for k, v in sorted(params.items()):
            normalized_parts.append(f"{k}={v}")

    return BridgeLineValidationReport(
        valid=len(errors) == 0,
        normalized_line=" ".join(normalized_parts) if normalized_parts else None,
        transport=transport,
        address=addr_str,
        port=port,
        fingerprint=fingerprint,
        params=params,
        transport_available=transport_available,
        lab_address_safe=lab_safe,
        errors=errors,
        warnings=warnings,
    )
