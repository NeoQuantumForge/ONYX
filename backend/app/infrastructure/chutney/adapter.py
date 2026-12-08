"""Chutney checkout detection, pinned upstream commit tracking, and loopback adapter."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from app.core.config import Settings
from app.infrastructure.tor.torrc import TorrcAuditReport, audit_torrc
from app.network.topology import TopologyModel
from app.protocols.registry import Execution, NodeKind

# Upstream Tor Project Chutney reference commit pinned for ONYX Phase 6 documentation & adapter parity.
PINNED_CHUTNEY_REPO = "https://gitlab.torproject.org/tpo/core/chutney.git"
PINNED_CHUTNEY_COMMIT = "e5a16a9f08643a9d63f1cf557f7f7d3a685b3a66"


class ChutneyStatus(BaseModel):
    configured: bool
    valid: bool
    path: str | None = None
    commit: str | None = None
    pinned_commit: str = PINNED_CHUTNEY_COMMIT
    commit_matches_pinned: bool | None = None
    mode: Literal["chutney_cli", "onyx_native_generator"] = "onyx_native_generator"
    note: str


def detect_chutney_installation(settings: Settings) -> ChutneyStatus:
    """Inspect `ONYX_CHUTNEY_PATH` and determine whether Chutney CLI or ONYX native generator is used."""
    raw_path = settings.chutney_path
    if raw_path is None:
        return ChutneyStatus(
            configured=False,
            valid=False,
            path=None,
            commit=None,
            commit_matches_pinned=None,
            mode="onyx_native_generator",
            note=(
                "ONYX_CHUTNEY_PATH not set (Chutney is not packaged in Ubuntu). "
                "Using ONYX's native TestingTorNetwork generator replicating Chutney's "
                "tor-gencert + fingerprint + private-torrc workflow."
            ),
        )

    expanded = raw_path.expanduser().resolve()
    cli_script = expanded / "chutney"
    if not expanded.is_dir() or not cli_script.is_file():
        return ChutneyStatus(
            configured=True,
            valid=False,
            path=str(expanded),
            commit=None,
            commit_matches_pinned=False,
            mode="onyx_native_generator",
            note=(
                f"Configured ONYX_CHUTNEY_PATH '{expanded}' does not contain a valid Chutney checkout; "
                "falling back to ONYX native TestingTorNetwork generator."
            ),
        )

    commit: str | None = None
    git_bin = shutil.which("git")
    if git_bin:
        try:
            completed = subprocess.run(
                [git_bin, "-C", str(expanded), "rev-parse", "HEAD"],
                capture_output=True,
                text=True,
                timeout=2.5,
                check=False,
            )
            if completed.returncode == 0 and completed.stdout.strip():
                commit = completed.stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            commit = None

    matches = (commit == PINNED_CHUTNEY_COMMIT) if commit else None
    return ChutneyStatus(
        configured=True,
        valid=True,
        path=str(expanded),
        commit=commit,
        commit_matches_pinned=matches,
        mode="chutney_cli",
        note=(
            f"Valid Chutney checkout detected at '{expanded}'"
            + (f" (commit {commit[:12]})." if commit else ".")
        ),
    )


def render_chutney_network_file(topology: TopologyModel) -> str:
    """Generate a Chutney Python network definition corresponding to an ONYX topology."""
    tor_nodes = [n for n in topology.nodes if n.execution == Execution.TOR_PROCESS]
    auth_count = sum(1 for n in tor_nodes if n.kind == NodeKind.DIR_AUTH)
    relay_count = sum(1 for n in tor_nodes if n.kind in (NodeKind.GUARD, NodeKind.MIDDLE))
    exit_count = sum(1 for n in tor_nodes if n.kind == NodeKind.EXIT)
    bridge_count = sum(1 for n in tor_nodes if n.kind == NodeKind.BRIDGE)
    client_count = sum(1 for n in tor_nodes if n.kind == NodeKind.TOR_CLIENT)
    hs_count = sum(1 for n in tor_nodes if n.kind == NodeKind.ONION_SERVICE)

    lines = [
        f"# ONYX Chutney network specification for topology '{topology.name}' ({topology.id})",
        'Authority = Node(tag="a", authority=1, relay=1, torrc="authority.tmpl")',
        'NonExitRelay = Node(tag="r", relay=1, torrc="relay-non-exit.tmpl")',
        'ExitRelay = Node(tag="e", relay=1, exit=1, torrc="relay.tmpl")',
        'Bridge = Node(tag="b", bridge=1, torrc="bridge.tmpl")',
        'Client = Node(tag="c", client=1, torrc="client.tmpl")',
        'HS = Node(tag="h", hs=1, torrc="hs-v3.tmpl")',
        "",
        "NODES = (",
        f"    Authority.getN({auth_count})",
        f"    + NonExitRelay.getN({relay_count})",
        f"    + ExitRelay.getN({exit_count})",
        f"    + Bridge.getN({bridge_count})",
        f"    + Client.getN({client_count})",
        f"    + HS.getN({hs_count})",
        ")",
        "ConfigureNodes(NODES)",
    ]
    return "\n".join(lines) + "\n"


def postprocess_chutney_torrc(
    torrc_text: str,
    *,
    control_socket: Path,
    allowed_authority_fps: set[str],
    lab_server_ports: list[int],
    lab_cidr: str,
) -> tuple[str, TorrcAuditReport]:
    """Post-process a Chutney-generated torrc to enforce ONYX ControlSocket, ExitPolicy, and audit."""
    filtered: list[str] = []
    for line in torrc_text.splitlines():
        low = line.strip().lower()
        if low.startswith(("controlport ", "controlsocket ", "exitpolicy ", "safelogging ")):
            continue
        filtered.append(line)

    filtered.extend(
        [
            f"ControlSocket {control_socket}",
            "CookieAuthentication 1",
            "SafeLogging 1",
            "ShutdownWaitLength 0",
            "UseDefaultFallbackDirs 0",
        ]
    )
    if any(line.strip().lower().startswith("exitrelay 1") for line in filtered):
        filtered.append("ExitPolicyRejectPrivate 0")
        filtered.append("ExitPolicyRejectLocalInterfaces 0")
        for port in sorted(set(lab_server_ports)) or [8080]:
            filtered.append(f"ExitPolicy accept 127.0.0.1:{port}")
    filtered.append("ExitPolicy reject *:*")

    updated = "\n".join(filtered) + "\n"
    report = audit_torrc(
        updated,
        allowed_authority_fps=allowed_authority_fps,
        lab_cidr=lab_cidr,
        isolation_level="process_only",
    )
    return updated, report
