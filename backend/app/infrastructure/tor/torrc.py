"""Private TestingTorNetwork torrc generation, key bootstrap, security audit, and redaction."""

from __future__ import annotations

import ipaddress
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from app.core.errors import OnyxError
from app.network.nodes import NodeModel
from app.protocols.registry import NodeKind

MAX_UNIX_SOCKET_PATH = 107  # 108 bytes incl. NUL terminator on Linux


class TorrcAuditIssue(BaseModel):
    rule_id: str
    level: Literal["error", "warning"]
    line_no: int | None = None
    directive: str
    message: str


class TorrcDeviation(BaseModel):
    directive: str
    value: str
    reason: str


class TorrcAuditReport(BaseModel):
    passed: bool
    isolation_level: Literal["process_only", "namespaced"] = "process_only"
    errors: list[TorrcAuditIssue] = Field(default_factory=list)
    warnings: list[TorrcAuditIssue] = Field(default_factory=list)
    deviations: list[TorrcDeviation] = Field(default_factory=list)


@dataclass(frozen=True)
class AuthorityDescriptor:
    node_id: str
    node_name: str
    nickname: str
    address: str
    or_port: int
    dir_port: int
    fingerprint: str
    v3ident: str


@dataclass(frozen=True)
class PlannedTorNode:
    node: NodeModel
    index: int
    nickname: str
    data_dir: Path
    control_socket: Path
    pid_file: Path
    log_file: Path
    torrc_path: Path
    hs_dir: Path | None
    address: str
    or_port: int | None
    dir_port: int | None
    socks_port: int | None
    pt_port: int | None
    fingerprint: str | None = None
    v3ident: str | None = None


_PUBLIC_DEVIATION_REASONS: dict[str, str] = {
    "testingtornetwork": "Enables private testing-network voting, reachability, and consensus defaults.",
    "enforcedistinctsubnets": (
        "Allows circuit path selection across relays sharing loopback or a single lab /16."
    ),
    "exitpolicyrejectprivate": (
        "Permits lab exit relays to reach private RFC 1918 / loopback laboratory servers."
    ),
    "exitpolicyrejectlocalinterfaces": (
        "Permits loopback-backend exit relays to reach 127.0.0.1 lab HTTP servers."
    ),
    "assumereachable": "Skips external ORPort self-reachability probes during fast lab bootstrap.",
    "shutdownwaitlength": "Set to 0s so lab relays terminate promptly on cleanup and emergency stop.",
    "testingv3authinitialvotinginterval": (
        "Accelerates initial authority consensus voting in private lab networks."
    ),
    "v3authvotinginterval": "Shortened consensus voting cadence for laboratory experiments.",
    "testingdirauthvoteguard": "Pre-assigns Guard flags to configured guard relays on initial consensus.",
    "testingdirauthvoteexit": "Pre-assigns Exit flags to configured exit relays on initial consensus.",
    "testingdirauthvotehsdir": "Pre-assigns HSDir flags to configured HSDir relays for v3 onion services.",
    "usemicrodescriptors": (
        "Uses full router descriptors so clients see exact lab-scoped IP/port ExitPolicy rules "
        "(microdescriptor summaries omit /24 and /32 rules)."
    ),
    "clientrejectinternaladdresses": (
        "Permits Tor clients to open SOCKS streams to private/loopback ONYX laboratory servers."
    ),
}


def sanitize_tor_nickname(name: str, fallback: str = "OnyxNode") -> str:
    """Return a Tor-valid alphanumeric nickname (1..19 ASCII chars)."""
    cleaned = re.sub(r"[^A-Za-z0-9]", "", name)
    if not cleaned:
        cleaned = re.sub(r"[^A-Za-z0-9]", "", fallback) or "OnyxNode"
    return cleaned[:19]


def _ensure_private_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path, 0o700)


def generate_relay_fingerprint(tor_binary: str, data_dir: Path) -> str:
    """Generate Tor identity keys in `data_dir` and return its 40-char uppercase hex RSA fingerprint."""
    _ensure_private_dir(data_dir)
    cmd = [
        tor_binary,
        "--list-fingerprint",
        "--orport",
        "1",
        "--datadirectory",
        str(data_dir),
        "--quiet",
    ]
    completed = subprocess.run(cmd, capture_output=True, text=True, timeout=20.0, check=False)
    fp_file = data_dir / "fingerprint"
    if completed.returncode != 0 or not fp_file.is_file():
        raise OnyxError(
            "TOR_KEYGEN_FAILED",
            f"Failed to generate Tor relay fingerprint in '{data_dir}': "
            f"{(completed.stderr or completed.stdout).strip()[:300]}",
            http_status=500,
        )
    parts = fp_file.read_text(encoding="utf-8").strip().split()
    if len(parts) < 2:
        raise OnyxError(
            "TOR_KEYGEN_FAILED",
            f"Unexpected fingerprint file contents in '{fp_file}'.",
            http_status=500,
        )
    fp = "".join(parts[1:]).upper()
    if not re.fullmatch(r"[0-9A-F]{40}", fp):
        raise OnyxError(
            "TOR_KEYGEN_FAILED",
            f"Generated invalid Tor fingerprint '{fp}' in '{fp_file}'.",
            http_status=500,
        )
    return fp


def generate_authority_keys(
    tor_binary: str,
    tor_gencert_binary: str,
    data_dir: Path,
    *,
    address: str,
    dir_port: int,
) -> tuple[str, str]:
    """Generate directory authority v3 identity/signing keys and relay RSA fingerprint.

    Returns `(rsa_fingerprint, v3ident)`.
    """
    _ensure_private_dir(data_dir)
    keys_dir = data_dir / "keys"
    _ensure_private_dir(keys_dir)

    id_key = keys_dir / "authority_identity_key"
    sign_key = keys_dir / "authority_signing_key"
    cert_file = keys_dir / "authority_certificate"

    gencert_cmd = [
        tor_gencert_binary,
        "--create-identity-key",
        "-m",
        "12",
        "-a",
        f"{address}:{dir_port}",
        "-i",
        str(id_key),
        "-s",
        str(sign_key),
        "-c",
        str(cert_file),
        "--passphrase-fd",
        "0",
    ]
    completed = subprocess.run(
        gencert_cmd,
        input="onyx-lab-authority\n",
        capture_output=True,
        text=True,
        timeout=20.0,
        check=False,
    )
    if completed.returncode != 0 or not cert_file.is_file():
        raise OnyxError(
            "TOR_GENCERT_FAILED",
            f"tor-gencert failed for authority in '{data_dir}': "
            f"{(completed.stderr or completed.stdout).strip()[:300]}",
            http_status=500,
        )

    v3ident: str | None = None
    for line in cert_file.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("fingerprint "):
            candidate = line.split()[1].strip().upper()
            if re.fullmatch(r"[0-9A-F]{40}", candidate):
                v3ident = candidate
                break
    if not v3ident:
        raise OnyxError(
            "TOR_GENCERT_FAILED",
            f"Could not extract v3ident fingerprint from '{cert_file}'.",
            http_status=500,
        )

    rsa_fp = generate_relay_fingerprint(tor_binary, data_dir)
    return rsa_fp, v3ident


def verify_torrc_with_tor(tor_binary: str, torrc_path: Path) -> tuple[bool, str]:
    """Run `tor --verify-config -f <torrc_path>` and return `(ok, output)`."""
    completed = subprocess.run(
        [tor_binary, "--verify-config", "-f", str(torrc_path)],
        capture_output=True,
        text=True,
        timeout=15.0,
        check=False,
    )
    out = (completed.stdout + "\n" + completed.stderr).strip()
    return completed.returncode == 0, out


def render_torrc(
    plan: PlannedTorNode,
    *,
    authorities: list[AuthorityDescriptor],
    guard_fps: list[str],
    exit_fps: list[str],
    hsdir_fps: list[str],
    lab_server_ports: list[int],
    lab_cidr: str,
    backend: Literal["loopback", "namespaced"] = "loopback",
    lab_server_endpoints: list[tuple[str, int]] | None = None,
    obfs4_binary_path: str | None = None,
    client_bridge_lines: list[str] | None = None,
    onion_target_host: str | None = None,
    onion_target_port: int | None = None,
    is_relay_node: bool = False,
) -> str:
    """Render an isolated private TestingTorNetwork torrc for a single Tor node."""
    node = plan.node
    cfg = node.config

    if len(str(plan.control_socket)) > MAX_UNIX_SOCKET_PATH:
        raise OnyxError(
            "CONTROL_SOCKET_PATH_TOO_LONG",
            f"ControlSocket path '{plan.control_socket}' exceeds {MAX_UNIX_SOCKET_PATH} bytes.",
            http_status=500,
        )

    control_socket_line = (
        f"ControlSocket {plan.control_socket} GroupWritable"
        if backend == "namespaced"
        else f"ControlSocket {plan.control_socket}"
    )
    cookie_path = plan.control_socket.parent / "cookie"

    lines: list[str] = [
        f"# ONYX Generated Private Tor Configuration — node={node.name} ({node.kind.value})",
        f"# Backend: {backend} | Isolation: {'process_only' if backend == 'loopback' else 'namespaced'}",
        "TestingTorNetwork 1",
        f"DataDirectory {plan.data_dir}",
        control_socket_line,
        "CookieAuthentication 1",
    ]
    if backend == "namespaced":
        lines.extend(
            [
                "DataDirectoryGroupReadable 1",
                "ControlSocketsGroupWritable 1",
                f"CookieAuthFile {cookie_path}",
                "CookieAuthFileGroupReadable 1",
            ]
        )
    lines.extend(
        [
            "SafeLogging 1",
            "RunAsDaemon 0",
            f"PidFile {plan.pid_file}",
            f"Log notice file {plan.log_file}",
            "ShutdownWaitLength 0",
            "TestingServerDownloadInitialDelay 0",
            "TestingClientDownloadInitialDelay 0",
            "TestingServerConsensusDownloadInitialDelay 0",
            "TestingClientConsensusDownloadInitialDelay 0",
            "TestingBridgeBootstrapDownloadInitialDelay 0",
            "TestingClientMaxIntervalWithoutRequest 5",
            "TestingDirConnectionMaxStall 30",
            "EnforceDistinctSubnets 0",
            "UseDefaultFallbackDirs 0",
            "",
            "# Private Lab Directory Authorities (ONYX-generated; public authorities forbidden)",
        ]
    )

    for auth in authorities:
        lines.append(
            f"DirAuthority {auth.nickname} orport={auth.or_port} no-v2 "
            f"v3ident={auth.v3ident} {auth.address}:{auth.dir_port} {auth.fingerprint}"
        )
    lines.append("")

    if node.kind == NodeKind.DIR_AUTH:
        voting_interval = int(cfg.get("v3_auth_voting_interval_s", 20))
        vote_delay = int(cfg.get("v3_auth_vote_delay_s", 2))
        dist_delay = int(cfg.get("v3_auth_dist_delay_s", 2))
        lines.extend(
            [
                f"Nickname {plan.nickname}",
                f"Address {plan.address}",
                f"ORPort {plan.address}:{plan.or_port}",
                f"DirPort {plan.address}:{plan.dir_port}",
                "SocksPort 0",
                "AuthoritativeDirectory 1",
                "V3AuthoritativeDirectory 1",
                "ContactInfo onyx-lab@localhost",
                "AssumeReachable 1",
                "DirCache 1",
                "ExitRelay 0",
                "ExitPolicy reject *:*",
                f"V3AuthVotingInterval {voting_interval}",
                f"V3AuthVoteDelay {vote_delay}",
                f"V3AuthDistDelay {dist_delay}",
                "TestingV3AuthInitialVotingInterval 10",
                "TestingV3AuthInitialVoteDelay 2",
                "TestingV3AuthInitialDistDelay 2",
                "TestingAuthDirTimeToLearnReachability 0",
                "TestingMinExitFlagThreshold 0",
                "TestingMinFastFlagThreshold 0",
                "V3AuthNIntervalsValid 2",
            ]
        )
        if guard_fps:
            lines.append(f"TestingDirAuthVoteGuard {','.join(guard_fps)}")
            lines.append("TestingDirAuthVoteGuardIsStrict 0")
        if exit_fps:
            lines.append(f"TestingDirAuthVoteExit {','.join(exit_fps)}")
            lines.append("TestingDirAuthVoteExitIsStrict 0")
        if hsdir_fps:
            lines.append(f"TestingDirAuthVoteHSDir {','.join(hsdir_fps)}")
            lines.append("TestingDirAuthVoteHSDirIsStrict 0")

    elif node.kind in (NodeKind.GUARD, NodeKind.MIDDLE, NodeKind.EXIT):
        requested_role = str(cfg.get("requested_role") or "")
        is_exit = (
            node.kind == NodeKind.EXIT or requested_role == "exit"
        ) and str(cfg.get("exit_policy", "lab_only")) != "reject_all"
        lines.extend(
            [
                f"Nickname {plan.nickname}",
                f"Address {plan.address}",
                f"ORPort {plan.address}:{plan.or_port}",
                "SocksPort 0",
                "AssumeReachable 1",
                "DirCache 1",
            ]
        )
        if plan.dir_port is not None:
            lines.append(f"DirPort {plan.address}:{plan.dir_port}")
        if is_exit:
            lines.append("ExitRelay 1")
            lines.append("ExitPolicyRejectPrivate 0")
            lines.append("ExitPolicyRejectLocalInterfaces 0")
            if backend == "loopback":
                unique_ports = sorted(set(lab_server_ports))
                if unique_ports:
                    for port in unique_ports:
                        lines.append(f"ExitPolicy accept 127.0.0.1:{port}")
                else:
                    lines.append("ExitPolicy accept 127.0.0.1:8080")
            else:
                for srv_host, srv_port in sorted(set(lab_server_endpoints or [])):
                    lines.append(f"ExitPolicy accept {srv_host}/32:{srv_port}")
                lines.append(f"ExitPolicy accept {lab_cidr}:*")
            lines.append("ExitPolicy reject *:*")
        else:
            lines.append("ExitRelay 0")
            lines.append("ExitPolicy reject *:*")

        bw_rate = cfg.get("bandwidth_rate_kbit")
        bw_burst = cfg.get("bandwidth_burst_kbit")
        if isinstance(bw_rate, int) and bw_rate >= 64:
            lines.append(f"RelayBandwidthRate {bw_rate} KBit")
        if isinstance(bw_burst, int) and bw_burst >= 64:
            lines.append(f"RelayBandwidthBurst {bw_burst} KBit")
        if cfg.get("dos_mitigation"):
            lines.append("DoSConnectionEnabled 1")
            lines.append("DoSCircuitCreationEnabled 1")

    elif node.kind == NodeKind.BRIDGE:
        transport = str(cfg.get("transport", "none"))
        lines.extend(
            [
                f"Nickname {plan.nickname}",
                f"Address {plan.address}",
                f"ORPort {plan.address}:{plan.or_port}",
                "SocksPort 0",
                "BridgeRelay 1",
                "PublishServerDescriptor 0",
                "AssumeReachable 1",
                "DirCache 1",
                "ExitRelay 0",
                "ExitPolicy reject *:*",
            ]
        )
        if transport == "obfs4":
            if not obfs4_binary_path:
                raise OnyxError(
                    "CAPABILITY_UNAVAILABLE",
                    "Bridge requests 'obfs4' transport but obfs4proxy/lyrebird binary was not found.",
                    http_status=503,
                )
            lines.append("ExtORPort auto")
            lines.append(f"ServerTransportPlugin obfs4 exec {obfs4_binary_path}")
            lines.append(f"ServerTransportListenAddr obfs4 {plan.address}:{plan.pt_port}")

    elif node.kind == NodeKind.TOR_CLIENT:
        lines.extend(
            [
                "ORPort 0",
                f"SocksPort {plan.address}:{plan.socks_port}",
                "ClientRejectInternalAddresses 0",
                "ClientOnly 1",
            ]
        )
        padding_mode = str(cfg.get("padding_mode", "default"))
        if padding_mode == "reduced":
            lines.append("ReducedConnectionPadding 1")
        elif padding_mode == "disabled":
            lines.append("ConnectionPadding 0")
            lines.append("CircuitPadding 0")

        entry_nodes = cfg.get("entry_nodes") or []
        exit_nodes = cfg.get("exit_nodes") or []
        if entry_nodes:
            lines.append(f"EntryNodes {','.join(str(x) for x in entry_nodes)}")
        if exit_nodes:
            lines.append(f"ExitNodes {','.join(str(x) for x in exit_nodes)}")

        if cfg.get("use_bridges") and client_bridge_lines:
            # Tor 0.4.9 router_can_choose_node() rejects all nodes with node->ri != NULL
            # under direct_bridge=1; bridge clients must use microdescriptors so consensus
            # relays are evaluated via node->md rather than node->ri.
            lines.append("UseMicrodescriptors 1")
            lines.append("UseBridges 1")
            transport = str(cfg.get("bridge_transport", "none"))
            if transport == "obfs4" and obfs4_binary_path:
                lines.append(f"ClientTransportPlugin obfs4 exec {obfs4_binary_path}")
            for bline in client_bridge_lines:
                cleaned = bline.strip()
                if cleaned.lower().startswith("bridge "):
                    lines.append(cleaned)
                else:
                    lines.append(f"Bridge {cleaned}")
        else:
            # Non-bridge lab clients fetch full descriptors so exact lab-scoped /32
            # ExitPolicy accept 127.0.0.1:<port> rules are visible to path selection.
            lines.append("UseMicrodescriptors 0")

    elif node.kind == NodeKind.ONION_SERVICE:
        if plan.hs_dir is None:
            raise OnyxError("TORRC_ERROR", "Onion service plan is missing HiddenServiceDir.", http_status=500)
        virtual_port = int(cfg.get("virtual_port", 80))
        target_host = onion_target_host or plan.address
        target_port = onion_target_port or int(cfg.get("target_port", 8080))
        lines.extend(
            [
                "ORPort 0",
                "SocksPort 0",
                "ClientOnly 1",
                f"HiddenServiceDir {plan.hs_dir}",
                "HiddenServiceVersion 3",
                f"HiddenServicePort {virtual_port} {target_host}:{target_port}",
            ]
        )
        if backend == "namespaced":
            lines.append("HiddenServiceDirGroupReadable 1")
        if cfg.get("pow_defense_enabled"):
            lines.append("HiddenServicePoWDefensesEnabled 1")
            q_rate = max(1, min(50_000, int(cfg.get("pow_queue_rate", 250))))
            q_burst = max(q_rate, min(250_000, int(cfg.get("pow_queue_burst", 2500))))
            lines.append(f"HiddenServicePoWQueueRate {q_rate}")
            lines.append(f"HiddenServicePoWQueueBurst {q_burst}")
        if cfg.get("intro_dos_enabled"):
            lines.append("HiddenServiceEnableIntroDoSDefense 1")
            i_rate = max(1, min(10_000, int(cfg.get("intro_dos_rate_per_sec", 25))))
            i_burst = max(i_rate, min(50_000, int(cfg.get("intro_dos_burst_per_sec", 200))))
            lines.append(f"HiddenServiceEnableIntroDoSRatePerSec {i_rate}")
            lines.append(f"HiddenServiceEnableIntroDoSBurstPerSec {i_burst}")

    else:
        _ = is_relay_node
        raise OnyxError(
            "UNSUPPORTED_TOR_NODE_KIND",
            f"Node kind '{node.kind.value}' cannot be rendered as a Tor daemon.",
            http_status=422,
        )

    return "\n".join(lines) + "\n"


def _is_lab_ip(raw_host: str, lab_net: ipaddress.IPv4Network) -> bool:
    cleaned = raw_host.strip().strip("[]")
    try:
        ip_obj = ipaddress.ip_address(cleaned)
    except ValueError:
        return False
    if ip_obj.is_loopback:
        return True
    return isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in lab_net


def _extract_ip_port_tokens(tokens: list[str]) -> list[tuple[str, int]]:
    found: list[tuple[str, int]] = []
    for tok in tokens:
        if "=" in tok or ":" not in tok:
            continue
        host, port_str = tok.rsplit(":", 1)
        try:
            port_val = int(port_str)
            ipaddress.ip_address(host.strip("[]"))
            found.append((host.strip("[]"), port_val))
        except ValueError:
            continue
    return found


def audit_torrc(
    torrc_text: str,
    *,
    allowed_authority_fps: set[str] | None = None,
    lab_cidr: str = "10.66.0.0/16",
    isolation_level: Literal["process_only", "namespaced"] = "process_only",
) -> TorrcAuditReport:
    """Strictly audit a Tor configuration to guarantee private lab isolation (TOR_INFRASTRUCTURE.md §2).

    Rejects any public DirAuthority, FallbackDir, public Bridge, non-lab ExitPolicy accept,
    missing TestingTorNetwork 1, overly long ControlSocket paths, or non-loopback ControlPort.
    """
    lab_net = ipaddress.IPv4Network(lab_cidr, strict=False)
    errors: list[TorrcAuditIssue] = []
    warnings: list[TorrcAuditIssue] = []
    deviations: list[TorrcDeviation] = []

    has_testing_tor_network = False
    has_dir_authority = False
    has_exit_policy_reject_all = False
    has_any_exit_policy_accept = False
    has_control_socket = False
    seen_deviations: set[str] = set()

    for line_no, raw_line in enumerate(torrc_text.splitlines(), start=1):
        stripped = raw_line.split("#", 1)[0].strip()
        if not stripped:
            continue
        parts = stripped.split()
        directive = parts[0]
        directive_l = directive.lower()
        rest = " ".join(parts[1:])

        if directive_l in _PUBLIC_DEVIATION_REASONS and directive_l not in seen_deviations:
            if directive_l == "usemicrodescriptors" and rest.strip() != "0":
                pass
            else:
                seen_deviations.add(directive_l)
                deviations.append(
                    TorrcDeviation(
                        directive=directive,
                        value=rest,
                        reason=_PUBLIC_DEVIATION_REASONS[directive_l],
                    )
                )

        if directive_l == "testingtornetwork":
            if rest.strip() == "1":
                has_testing_tor_network = True
            else:
                errors.append(
                    TorrcAuditIssue(
                        rule_id="TESTING_TOR_NETWORK_REQUIRED",
                        level="error",
                        line_no=line_no,
                        directive=directive,
                        message="TestingTorNetwork must be set to '1' in all ONYX lab daemons.",
                    )
                )

        elif directive_l in ("dirauthority", "alternatedirauthority"):
            has_dir_authority = True
            endpoints = _extract_ip_port_tokens(parts[1:])
            if not endpoints:
                errors.append(
                    TorrcAuditIssue(
                        rule_id="PUBLIC_DIR_AUTHORITY_FORBIDDEN",
                        level="error",
                        line_no=line_no,
                        directive=directive,
                        message="DirAuthority line has no verifiable lab IPv4 endpoint.",
                    )
                )
            for host, _ in endpoints:
                if not _is_lab_ip(host, lab_net):
                    errors.append(
                        TorrcAuditIssue(
                            rule_id="PUBLIC_DIR_AUTHORITY_FORBIDDEN",
                            level="error",
                            line_no=line_no,
                            directive=directive,
                            message=(
                                f"Refusing DirAuthority pointing to non-lab address '{host}' "
                                f"(must be 127.0.0.1 or inside {lab_cidr})."
                            ),
                        )
                    )
            # Extract trailing 40-hex fingerprint (may be space-separated in Tor syntax)
            hex_tail = "".join(
                tok for tok in parts[1:] if re.fullmatch(r"[0-9A-Fa-f]{4,40}", tok)
            ).upper()
            if allowed_authority_fps is not None:
                if not hex_tail or hex_tail not in allowed_authority_fps:
                    errors.append(
                        TorrcAuditIssue(
                            rule_id="UNRECOGNIZED_DIR_AUTHORITY",
                            level="error",
                            line_no=line_no,
                            directive=directive,
                            message=(
                                f"DirAuthority fingerprint '{hex_tail or '<missing>'}' is not a "
                                "recognized ONYX lab authority for this deployment."
                            ),
                        )
                    )

        elif directive_l == "fallbackdir":
            errors.append(
                TorrcAuditIssue(
                    rule_id="FALLBACK_DIR_FORBIDDEN",
                    level="error",
                    line_no=line_no,
                    directive=directive,
                    message="FallbackDir directives are forbidden in private ONYX lab configurations.",
                )
            )

        elif directive_l == "usedefaultfallbackdirs" and rest.strip() != "0":
            errors.append(
                TorrcAuditIssue(
                    rule_id="FALLBACK_DIR_FORBIDDEN",
                    level="error",
                    line_no=line_no,
                    directive=directive,
                    message="UseDefaultFallbackDirs must be '0' in private ONYX lab configurations.",
                )
            )

        elif directive_l == "bridge":
            endpoints = _extract_ip_port_tokens(parts[1:])
            if not endpoints:
                errors.append(
                    TorrcAuditIssue(
                        rule_id="PUBLIC_BRIDGE_FORBIDDEN",
                        level="error",
                        line_no=line_no,
                        directive=directive,
                        message="Bridge line does not specify a verifiable lab IP:port endpoint.",
                    )
                )
            for host, _ in endpoints:
                if not _is_lab_ip(host, lab_net):
                    errors.append(
                        TorrcAuditIssue(
                            rule_id="PUBLIC_BRIDGE_FORBIDDEN",
                            level="error",
                            line_no=line_no,
                            directive=directive,
                            message=(
                                f"Bridge line references non-lab address '{host}'; "
                                "only private lab bridges are allowed."
                            ),
                        )
                    )

        elif directive_l == "exitpolicy":
            policy_tokens = rest.split(",")
            for rule in policy_tokens:
                rule_s = rule.strip().lower()
                if rule_s in ("reject *:*", "reject *"):
                    has_exit_policy_reject_all = True
                elif rule_s.startswith("accept"):
                    has_any_exit_policy_accept = True
                    target = rule_s[len("accept") :].strip()
                    host_part = target.split(":", 1)[0].strip()
                    if host_part in ("*", "0.0.0.0/0", "::/0"):
                        errors.append(
                            TorrcAuditIssue(
                                rule_id="OPEN_EXIT_POLICY_FORBIDDEN",
                                level="error",
                                line_no=line_no,
                                directive=directive,
                                message=(
                                    f"Open ExitPolicy '{rule.strip()}' is forbidden; "
                                    "restrict strictly to lab addresses."
                                ),
                            )
                        )
                    else:
                        try:
                            net = ipaddress.ip_network(host_part, strict=False)
                            is_safe = (
                                isinstance(net, ipaddress.IPv4Network)
                                and (net.is_loopback or net.subnet_of(lab_net))
                            )
                        except ValueError:
                            is_safe = False
                        if not is_safe:
                            errors.append(
                                TorrcAuditIssue(
                                    rule_id="EXIT_POLICY_OUTSIDE_LAB",
                                    level="error",
                                    line_no=line_no,
                                    directive=directive,
                                    message=(
                                        f"ExitPolicy '{rule.strip()}' permits destinations outside "
                                        f"127.0.0.1 and {lab_cidr}."
                                    ),
                                )
                            )

        elif directive_l == "controlport":
            if rest.strip() != "0":
                host_part = rest.rsplit(":", 1)[0].strip() if ":" in rest else "127.0.0.1"
                if host_part not in ("127.0.0.1", "localhost", "[::1]"):
                    errors.append(
                        TorrcAuditIssue(
                            rule_id="NON_LOOPBACK_CONTROL_PORT",
                            level="error",
                            line_no=line_no,
                            directive=directive,
                            message=f"ControlPort bound to non-loopback address '{host_part}' is forbidden.",
                        )
                    )

        elif directive_l == "controlsocket":
            has_control_socket = True
            sock_path = parts[1].strip('"') if len(parts) > 1 else ""
            if len(sock_path.encode("utf-8")) > MAX_UNIX_SOCKET_PATH:
                errors.append(
                    TorrcAuditIssue(
                        rule_id="CONTROL_SOCKET_TOO_LONG",
                        level="error",
                        line_no=line_no,
                        directive=directive,
                        message=(
                            f"ControlSocket path exceeds {MAX_UNIX_SOCKET_PATH} bytes "
                            f"({len(sock_path.encode('utf-8'))} bytes)."
                        ),
                    )
                )

        elif directive_l == "socksport":
            if rest.strip() != "0" and ":" in rest:
                host_part = rest.rsplit(":", 1)[0].strip()
                if not _is_lab_ip(host_part, lab_net):
                    errors.append(
                        TorrcAuditIssue(
                            rule_id="NON_LAB_SOCKS_PORT",
                            level="error",
                            line_no=line_no,
                            directive=directive,
                            message=f"SocksPort '{rest}' binds outside loopback / lab CIDR.",
                        )
                    )

    if not has_testing_tor_network:
        errors.append(
            TorrcAuditIssue(
                rule_id="TESTING_TOR_NETWORK_REQUIRED",
                level="error",
                directive="TestingTorNetwork",
                message="Missing mandatory 'TestingTorNetwork 1' directive.",
            )
        )
    if not has_dir_authority:
        errors.append(
            TorrcAuditIssue(
                rule_id="LAB_DIR_AUTHORITY_REQUIRED",
                level="error",
                directive="DirAuthority",
                message="Private Tor configuration must explicitly declare lab-only DirAuthority lines.",
            )
        )
    if has_any_exit_policy_accept and not has_exit_policy_reject_all:
        errors.append(
            TorrcAuditIssue(
                rule_id="EXIT_POLICY_REJECT_ALL_REQUIRED",
                level="error",
                directive="ExitPolicy",
                message="ExitPolicy with accept rules must terminate with 'ExitPolicy reject *:*'.",
            )
        )
    if not has_control_socket:
        warnings.append(
            TorrcAuditIssue(
                rule_id="MISSING_CONTROL_SOCKET",
                level="warning",
                directive="ControlSocket",
                message="No ControlSocket configured; ONYX control monitoring will be unavailable.",
            )
        )
    if isolation_level == "process_only":
        warnings.append(
            TorrcAuditIssue(
                rule_id="LOOPBACK_PROCESS_ISOLATION_ONLY",
                level="warning",
                directive="Backend",
                message=(
                    "Loopback backend provides process-level isolation only (exit-policy + "
                    "lab DirAuthority); network-namespace isolation requires Phase 7 onyx-labd."
                ),
            )
        )

    return TorrcAuditReport(
        passed=len(errors) == 0,
        isolation_level=isolation_level,
        errors=errors,
        warnings=warnings,
        deviations=deviations,
    )


def redact_torrc(torrc_text: str) -> str:
    """Redact sensitive secrets (e.g., HashedControlPassword, obfs4 cert) for UI display."""
    redacted_lines: list[str] = []
    for line in torrc_text.splitlines():
        stripped = line.strip()
        lower = stripped.lower()
        if lower.startswith("hashedcontrolpassword "):
            redacted_lines.append("HashedControlPassword <REDACTED>")
        elif lower.startswith("bridge ") and "cert=" in line:
            redacted_lines.append(re.sub(r"cert=[^\s]+", "cert=<REDACTED_LAB_CERT>", line))
        else:
            redacted_lines.append(line)
    return "\n".join(redacted_lines) + "\n"
