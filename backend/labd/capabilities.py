"""Linux capability and binary introspection for onyx-labd."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

# Linux capability bit numbers (include/uapi/linux/capability.h)
CAP_NET_ADMIN = 12
CAP_NET_RAW = 13
CAP_SYS_MODULE = 16
CAP_SYS_ADMIN = 21

REQUIRED_LAB_CAPS: dict[str, int] = {
    "CAP_NET_ADMIN": CAP_NET_ADMIN,
    "CAP_NET_RAW": CAP_NET_RAW,
    "CAP_SYS_ADMIN": CAP_SYS_ADMIN,
}

LAB_BINARIES: tuple[str, ...] = (
    "ip",
    "tc",
    "nft",
    "tcpdump",
    "dumpcap",
    "ethtool",
    "tor",
    "obfs4proxy",
)


def read_capability_masks(status_path: Path = Path("/proc/self/status")) -> dict[str, int]:
    """Parse CapEff and CapBnd hex bitmasks from /proc/self/status."""
    masks: dict[str, int] = {}
    if not status_path.exists():
        return masks
    for line in status_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith(("CapEff:", "CapBnd:", "CapPrm:", "CapInh:", "CapAmb:")):
            key, _, raw = line.partition(":")
            try:
                masks[key] = int(raw.strip(), 16)
            except ValueError:
                continue
    return masks


def inspect_lab_capabilities(status_path: Path = Path("/proc/self/status")) -> dict[str, Any]:
    """Verify required least-privilege capabilities and ensure container is not privileged."""
    masks = read_capability_masks(status_path)
    cap_eff = masks.get("CapEff", 0)
    cap_bnd = masks.get("CapBnd", 0)

    effective: dict[str, bool] = {
        name: bool(cap_eff & (1 << bit)) for name, bit in REQUIRED_LAB_CAPS.items()
    }
    required_present = all(effective.values())
    # CAP_SYS_MODULE is absent under cap_drop: [ALL] + cap_add: [NET_ADMIN, NET_RAW, SYS_ADMIN]
    privileged_detected = bool(cap_eff & (1 << CAP_SYS_MODULE))

    return {
        "cap_eff_hex": f"{cap_eff:016x}",
        "cap_bnd_hex": f"{cap_bnd:016x}",
        "effective": effective,
        "required_present": required_present,
        "privileged_detected": privileged_detected,
    }


def inspect_network_isolation(sys_net_dir: Path = Path("/sys/class/net")) -> dict[str, Any]:
    """Confirm labd runs with network_mode: none (loopback interface only)."""
    if not sys_net_dir.exists():
        return {"interfaces": [], "loopback_only": False}
    ifaces = sorted(entry.name for entry in sys_net_dir.iterdir())
    return {
        "interfaces": ifaces,
        "loopback_only": ifaces == ["lo"],
    }


def inspect_lab_tools() -> dict[str, str | None]:
    """Locate required lab executables inside the labd environment."""
    return {binary: shutil.which(binary) for binary in LAB_BINARIES}
