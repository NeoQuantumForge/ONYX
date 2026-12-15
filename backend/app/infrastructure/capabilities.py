"""Host and environment capability detection for ONYX."""

from __future__ import annotations

import platform
import shutil
import subprocess
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from app.core.config import NON_POSIX_FSTYPES, Settings, detect_filesystem_type
from app.core.provenance import Mode
from app.infrastructure.labd_client import sync_labd_rpc


class ToolProbe(BaseModel):
    name: str
    binary: str
    found: bool
    path: str | None = None
    version: str | None = None


class FeatureCapability(BaseModel):
    capability: str
    available: bool
    mode_scope: Mode
    reason: str
    remedy: str | None = None


class CapabilityReport(BaseModel):
    deployment: str
    runtime_dir: str
    runtime_fstype: str
    runtime_posix_ok: bool
    data_dir: str
    data_fstype: str
    labd_reachable: bool
    labd_socket: str
    unprivileged_userns_restricted: bool | None
    kernel_modules_present: dict[str, bool]
    tools: dict[str, ToolProbe]
    features: dict[str, FeatureCapability]


def detect_tor_pow_support(tor_binary: str) -> tuple[bool, str]:
    """Check whether the installed Tor binary was compiled with v3 onion-service PoW support."""
    resolved = shutil.which(tor_binary)
    if resolved is None:
        return False, "Tor binary not found on PATH."
    try:
        completed = subprocess.run(
            [resolved, "--list-modules"],
            capture_output=True,
            text=True,
            timeout=2.5,
            check=False,
        )
        raw = (completed.stdout or completed.stderr).strip()
        for line in raw.splitlines():
            parts = line.strip().lower().split(":", 1)
            if len(parts) == 2 and parts[0].strip() == "pow":
                if parts[1].strip() == "yes":
                    return True, "Tor compiled with Equi-X PoW module (`tor --list-modules` -> pow: yes)."
                return False, f"Tor built without PoW module (`tor --list-modules` -> {line.strip()})."
        return False, "Tor `--list-modules` did not report PoW module support."
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"Failed to probe Tor modules: {exc}"


def _probe_version(binary_path: str, flag: str = "--version") -> str | None:
    try:
        completed = subprocess.run(
            [binary_path, flag],
            capture_output=True,
            text=True,
            timeout=2.5,
            check=False,
        )
        raw = (completed.stdout or completed.stderr).strip()
        if not raw:
            return None
        return raw.splitlines()[0].strip()[:140]
    except (OSError, subprocess.TimeoutExpired):
        return None


def probe_tool(
    name: str,
    binary: str,
    *,
    version_flag: str | None = "--version",
    allow_restricted_install: bool = False,
) -> ToolProbe:
    resolved = shutil.which(binary)
    if resolved is None:
        if allow_restricted_install and "/" not in binary:
            for directory in ("/usr/bin", "/usr/sbin", "/bin", "/sbin"):
                candidate = Path(directory) / binary
                if candidate.is_file():
                    return ToolProbe(name=name, binary=binary, found=True, path=str(candidate), version=None)
        return ToolProbe(name=name, binary=binary, found=False)
    version = _probe_version(resolved, version_flag) if version_flag is not None else None
    return ToolProbe(name=name, binary=binary, found=True, path=resolved, version=version)


def _check_labd_socket(sock_path: Path) -> tuple[bool, bool, bool]:
    """Return `(labd_reachable, labd_emulation_tools_present, labd_capture_tools_present)` via `lab.ping`."""
    resp = sync_labd_rpc(sock_path, "lab.ping", {}, timeout_s=1.5)
    if not resp or not resp.get("ok"):
        return False, False, False
    result = resp.get("result") or {}
    if not result.get("rpc_implemented"):
        return False, False, False
    caps = result.get("capabilities") or {}
    ok = bool(caps.get("required_present", False)) and not bool(caps.get("privileged_detected", True))
    return (
        ok,
        bool(result.get("emulation_tools_present", False)),
        bool(result.get("capture_tools_present", False)),
    )


def _check_userns_restriction() -> bool | None:
    sysctl_path = Path("/proc/sys/kernel/apparmor_restrict_unprivileged_userns")
    if not sysctl_path.exists():
        return None
    try:
        return sysctl_path.read_text(encoding="utf-8").strip() == "1"
    except OSError:
        return None


def _check_kernel_modules() -> dict[str, bool]:
    """Check whether required networking modules are loaded or present under /lib/modules."""
    targets = ("sch_netem", "sch_htb", "sch_tbf", "nf_tables", "veth")
    loaded: set[str] = set()
    proc_mods = Path("/proc/modules")
    if proc_mods.exists():
        for line in proc_mods.read_text(encoding="utf-8", errors="replace").splitlines():
            if line:
                loaded.add(line.split()[0])

    mod_dir = Path("/lib/modules") / platform.release()
    result: dict[str, bool] = {}
    for mod in targets:
        if mod in loaded:
            result[mod] = True
            continue
        found_on_disk = mod_dir.exists() and any(mod_dir.rglob(f"{mod}.ko*"))
        result[mod] = found_on_disk
    return result


def inspect_capabilities(settings: Settings) -> CapabilityReport:
    """Inspect host binaries, filesystems, kernel modules, and labd reachability."""
    runtime_fstype = detect_filesystem_type(settings.runtime_dir)
    data_fstype = detect_filesystem_type(settings.data_dir)
    runtime_posix_ok = runtime_fstype.lower() not in NON_POSIX_FSTYPES

    tools: dict[str, ToolProbe] = {
        "tor": probe_tool("tor", settings.tor_binary),
        "tor_gencert": probe_tool("tor-gencert", "tor-gencert", version_flag=None),
        "tshark": probe_tool("tshark", settings.tshark_binary),
        "editcap": probe_tool("editcap", "editcap"),
        "dumpcap": probe_tool("dumpcap", settings.dumpcap_binary, allow_restricted_install=True),
        "tcpdump": probe_tool("tcpdump", settings.tcpdump_binary),
        "ip": probe_tool("ip", "ip", version_flag="-V"),
        "tc": probe_tool("tc", "tc", version_flag="-V"),
        "nft": probe_tool("nft", "nft"),
        "ethtool": probe_tool("ethtool", "ethtool"),
        "obfs4proxy": probe_tool("obfs4proxy", settings.pt_obfs4_binary, version_flag="-version"),
        "lyrebird": probe_tool("lyrebird", "lyrebird", version_flag="-version"),
        "openssl": probe_tool("openssl", "openssl", version_flag="version"),
        "webtunnel": probe_tool("webtunnel", "webtunnel", version_flag=None),
        "webtunnel_client": probe_tool("webtunnel-client", "webtunnel-client", version_flag=None),
        "webtunnel_server": probe_tool("webtunnel-server", "webtunnel-server", version_flag=None),
        "snowflake_client": probe_tool("snowflake-client", "snowflake-client", version_flag=None),
        "docker": probe_tool("docker", "docker"),
    }

    labd_sock = settings.resolved_labd_socket
    labd_ok, labd_emu_tools_ok, labd_cap_tools_ok = _check_labd_socket(labd_sock)
    kmods = _check_kernel_modules()
    tor_ok = tools["tor"].found and runtime_posix_ok
    tor_pow_ok, tor_pow_reason = (
        detect_tor_pow_support(settings.tor_binary)
        if tools["tor"].found
        else (False, "Tor binary not found.")
    )
    pt_obfs4_ok = tools["obfs4proxy"].found or tools["lyrebird"].found
    pt_webtunnel_bins_ok = (
        tools["webtunnel"].found
        or (tools["webtunnel_client"].found and tools["webtunnel_server"].found)
    )
    openssl_ok = tools["openssl"].found
    webtunnel_live_ok = tor_ok and openssl_ok and pt_webtunnel_bins_ok
    capture_bin_ok = labd_cap_tools_ok or tools["dumpcap"].found or tools["tcpdump"].found
    emulation_ready = labd_ok and (
        labd_emu_tools_ok or (tools["ip"].found and tools["tc"].found and tools["nft"].found)
    )

    features: dict[str, FeatureCapability] = {
        "topology_architect": FeatureCapability(
            capability="topology_architect",
            available=True,
            mode_scope=Mode.REAL,
            reason="Control-plane topology persistence and validation require only the backend database.",
        ),
        "globe_visualization": FeatureCapability(
            capability="globe_visualization",
            available=True,
            mode_scope=Mode.REAL,
            reason="3D Globe Mode shares backend topology and event streams.",
        ),
        "loopback_tor": FeatureCapability(
            capability="loopback_tor",
            available=tor_ok,
            mode_scope=Mode.REAL,
            reason=(
                "Tor binary present and runtime directory is POSIX-compliant."
                if tor_ok
                else "Requires installed 'tor' binary and POSIX ONYX_RUNTIME_DIR."
            ),
            remedy=None
            if tor_ok
            else "Install Tor (`sudo apt install tor`) and keep ONYX_RUNTIME_DIR on ext4.",
        ),
        "namespaced_tor": FeatureCapability(
            capability="namespaced_tor",
            available=tor_ok and labd_ok,
            mode_scope=Mode.REAL,
            reason=(
                "Tor binary and privileged onyx-labd socket are active."
                if (tor_ok and labd_ok)
                else "Requires 'tor' binary and running 'onyx-labd' daemon (Phase 7)."
            ),
            remedy=(
                None
                if (tor_ok and labd_ok)
                else (
                    "Install Tor and start onyx-labd "
                    "(`sudo ./scripts/onyx-labd.sh start` or Docker `--profile netlab`)."
                )
            ),
        ),
        "traffic_emulation": FeatureCapability(
            capability="traffic_emulation",
            available=emulation_ready,
            mode_scope=Mode.REAL,
            reason=(
                "onyx-labd, iproute2 (ip/tc), and nftables are ready."
                if emulation_ready
                else "Requires running onyx-labd plus ip, tc, nft, and sch_netem/sch_htb kernel modules."
            ),
            remedy=(
                None
                if labd_ok
                else (
                    "Start onyx-labd (Phase 7) and ensure iproute2, nftables, and ethtool are installed."
                )
            ),
        ),
        "live_capture": FeatureCapability(
            capability="live_capture",
            available=labd_ok and capture_bin_ok,
            mode_scope=Mode.REAL,
            reason=(
                "onyx-labd and dumpcap/tcpdump are available for live namespace capture."
                if (labd_ok and capture_bin_ok)
                else (
                    "Live capture requires onyx-labd (CAP_NET_RAW) and dumpcap (PCAPNG) or tcpdump."
                )
            ),
            remedy=None
            if (labd_ok and capture_bin_ok)
            else "Install tshark/dumpcap (`sudo apt install tshark`) and start onyx-labd.",
        ),
        "offline_pcap_analysis": FeatureCapability(
            capability="offline_pcap_analysis",
            available=tools["tshark"].found,
            mode_scope=Mode.INFERRED,
            reason=(
                f"TShark available ({tools['tshark'].version or 'found'})."
                if tools["tshark"].found
                else "TShark binary not found on PATH."
            ),
            remedy=None if tools["tshark"].found else "Install TShark (`sudo apt install tshark`).",
        ),
        "obfs4_bridges": FeatureCapability(
            capability="obfs4_bridges",
            available=tor_ok and pt_obfs4_ok,
            mode_scope=Mode.REAL,
            reason=(
                "Tor and obfs4 transport binary available."
                if (tor_ok and pt_obfs4_ok)
                else "Requires both Tor and obfs4proxy (or lyrebird)."
            ),
            remedy=None
            if (tor_ok and pt_obfs4_ok)
            else "Install obfs4proxy (`sudo apt install tor obfs4proxy`).",
        ),
        "webtunnel_bridges": FeatureCapability(
            capability="webtunnel_bridges",
            available=webtunnel_live_ok,
            mode_scope=Mode.REAL,
            reason=(
                "Tor, OpenSSL Lab CA, and WebTunnel transport binaries are available."
                if webtunnel_live_ok
                else (
                    "Offline Lab-CA PKI and TLS 1.3 fronting proxy are ready (OpenSSL present), "
                    "but `webtunnel` client/server binaries are not installed."
                    if (tor_ok and openssl_ok)
                    else "Requires Tor, OpenSSL (Lab CA), and WebTunnel transport binaries."
                )
            ),
            remedy=None
            if webtunnel_live_ok
            else "Install webtunnel (`sudo apt install webtunnel openssl`) to enable live WebTunnel daemons.",
        ),
        "tor_hs_pow": FeatureCapability(
            capability="tor_hs_pow",
            available=tor_ok and tor_pow_ok,
            mode_scope=Mode.REAL,
            reason=tor_pow_reason,
            remedy=(
                None
                if (tor_ok and tor_pow_ok)
                else "Install a Tor >= 0.4.8 build compiled with `--enable-gpl` / Equi-X PoW support."
            ),
        ),
        "simulation_models": FeatureCapability(
            capability="simulation_models",
            available=True,
            mode_scope=Mode.SIMULATED,
            reason="Analytical and Monte-Carlo research models execute without root or external daemons.",
        ),
    }

    return CapabilityReport(
        deployment=settings.deployment,
        runtime_dir=str(settings.runtime_dir.expanduser()),
        runtime_fstype=runtime_fstype,
        runtime_posix_ok=runtime_posix_ok,
        data_dir=str(settings.data_dir.expanduser()),
        data_fstype=data_fstype,
        labd_reachable=labd_ok,
        labd_socket=str(labd_sock),
        unprivileged_userns_restricted=_check_userns_restriction(),
        kernel_modules_present=kmods,
        tools=tools,
        features=features,
    )


def collect_environment_snapshot(settings: Settings) -> dict[str, Any]:
    """Capture host OS, Python, and path metadata for reproducibility records."""
    chutney_ok = bool(settings.chutney_path and settings.chutney_path.expanduser().exists())
    return {
        "os": platform.system(),
        "kernel": platform.release(),
        "platform": platform.platform(),
        "architecture": platform.machine(),
        "python_version": platform.python_version(),
        "deployment": settings.deployment,
        "env": settings.env,
        "profile": settings.profile.value,
        "lab_cidr": settings.lab_cidr,
        "chutney_configured": chutney_ok,
        "capture_default_snaplen": settings.capture_snaplen,
        "analysis_workers": settings.analysis_workers,
        "analysis_threads": settings.analysis_threads,
    }
