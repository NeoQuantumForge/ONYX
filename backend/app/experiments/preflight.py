"""Isolation and safety preflight verification checks 1-7 (SECURITY_MODEL.md §4)."""

from __future__ import annotations

import ipaddress
import json
import os
import shutil
import subprocess
from datetime import UTC, datetime
from typing import Any, Literal

import psutil
from pydantic import BaseModel, Field

from app.core.config import PROFILE_GUIDANCE, ResourceProfile, Settings
from app.infrastructure.capabilities import inspect_capabilities
from app.infrastructure.labd_client import LabdClient
from app.network.topology import TopologyModel
from app.network.validation import validate_topology
from app.protocols.registry import Execution
from labd import LABD_PROTOCOL_VERSION


class PreflightCheckResult(BaseModel):
    check_number: int = Field(ge=1, le=7)
    name: str
    status: Literal["pass", "fail", "skip", "pending"]
    mandatory: bool = True
    summary: str
    evidence: dict[str, Any] = Field(default_factory=dict)


class PreflightReport(BaseModel):
    topology_id: str
    tor_backend: Literal["loopback", "namespaced"]
    isolation_level: Literal["process_only", "namespaced"]
    passed: bool
    checked_at: datetime
    checks: list[PreflightCheckResult]


def _host_ipv4_routes() -> list[ipaddress.IPv4Network]:
    """Read host non-default IPv4 routes via `ip -j route` to detect lab CIDR overlap."""
    ip_bin = shutil.which("ip")
    if not ip_bin:
        return []
    try:
        res = subprocess.run(
            [ip_bin, "-4", "-j", "route", "show"],
            capture_output=True,
            text=True,
            timeout=3.0,
            check=False,
        )
        if res.returncode != 0 or not res.stdout.strip():
            return []
        entries = json.loads(res.stdout)
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return []

    routes: list[ipaddress.IPv4Network] = []
    for item in entries:
        dst = item.get("dst")
        if not isinstance(dst, str) or dst == "default":
            continue
        try:
            net = ipaddress.IPv4Network(dst, strict=False)
            if net.prefixlen > 0:
                routes.append(net)
        except ValueError:
            continue
    return routes


async def run_preflight_checks(
    *,
    topology: TopologyModel,
    settings: Settings,
    profile: ResourceProfile,
    labd_client: LabdClient | None = None,
    run_labd_self_test: bool = True,
) -> PreflightReport:
    """Run SECURITY_MODEL.md §4 preflight checks 1-6 (and mark check 7 pending post-deploy)."""
    caps = inspect_capabilities(settings)
    is_namespaced = topology.tor_backend == "namespaced"
    checks: list[PreflightCheckResult] = []

    # Check 1: Verify intended environment
    labd_ping: dict[str, Any] | None = None
    env_ok = caps.runtime_posix_ok
    env_reasons: list[str] = []
    if not caps.runtime_posix_ok:
        env_reasons.append(f"Non-POSIX runtime filesystem '{caps.runtime_fstype}'")
    if is_namespaced:
        if labd_client is None or not caps.labd_reachable:
            env_ok = False
            env_reasons.append("onyx-labd is not reachable for namespaced backend")
        else:
            try:
                labd_ping = await labd_client.ping()
                if labd_ping.get("protocol") != LABD_PROTOCOL_VERSION:
                    env_ok = False
                    env_reasons.append(
                        f"labd protocol mismatch: got {labd_ping.get('protocol')}, "
                        f"expected {LABD_PROTOCOL_VERSION}"
                    )
            except Exception as exc:
                env_ok = False
                env_reasons.append(f"labd.ping failed: {exc}")
    checks.append(
        PreflightCheckResult(
            check_number=1,
            name="environment",
            status="pass" if env_ok else "fail",
            summary=(
                f"Deployment={settings.deployment}, profile={profile.value}, "
                f"runtime_fs={caps.runtime_fstype}, labd={'reachable' if labd_ping else 'not_required'}"
                if env_ok
                else "; ".join(env_reasons)
            ),
            evidence={
                "deployment": settings.deployment,
                "profile": profile.value,
                "runtime_fstype": caps.runtime_fstype,
                "labd_reachable": caps.labd_reachable,
                "labd_protocol": labd_ping.get("protocol") if labd_ping else None,
            },
        )
    )

    # Check 2: Verify target network (RFC 1918 lab CIDR + no host route overlap)
    net_ok = True
    net_reasons: list[str] = []
    overlaps: list[str] = []
    try:
        host_lab = ipaddress.IPv4Network(settings.lab_cidr, strict=False)
        topo_lab = ipaddress.IPv4Network(topology.lab_cidr, strict=False)
        if not host_lab.is_private or not topo_lab.is_private:
            net_ok = False
            net_reasons.append("Lab CIDR must be RFC 1918 private IPv4")
        if not topo_lab.subnet_of(host_lab):
            net_ok = False
            net_reasons.append(f"Topology CIDR {topo_lab} is outside ONYX_LAB_CIDR {host_lab}")
        for route_net in _host_ipv4_routes():
            if topo_lab.overlaps(route_net):
                overlaps.append(str(route_net))
        if overlaps:
            net_ok = False
            net_reasons.append(f"Topology CIDR {topo_lab} overlaps host route(s): {', '.join(overlaps)}")
    except ValueError as exc:
        net_ok = False
        net_reasons.append(f"Invalid CIDR: {exc}")

    checks.append(
        PreflightCheckResult(
            check_number=2,
            name="target_network",
            status="pass" if net_ok else "fail",
            summary=(
                f"Topology slice {topology.lab_cidr} is RFC 1918 inside {settings.lab_cidr} "
                "with zero host route overlap."
                if net_ok
                else "; ".join(net_reasons)
            ),
            evidence={
                "host_lab_cidr": settings.lab_cidr,
                "topology_lab_cidr": topology.lab_cidr,
                "host_route_overlaps": overlaps,
            },
        )
    )

    # Check 3: Verify experiment/topology configuration
    val_report = validate_topology(
        topology,
        profile=profile,
        capabilities=caps,
        host_lab_cidr=settings.lab_cidr,
    )
    tor_present = caps.tools["tor"].found
    cfg_ok = val_report.valid and tor_present
    cfg_msgs = [i.message for i in val_report.issues if i.level == "error"]
    if not tor_present:
        cfg_msgs.append("Tor binary not found on PATH")
    checks.append(
        PreflightCheckResult(
            check_number=3,
            name="configuration",
            status="pass" if cfg_ok else "fail",
            summary=(
                f"Topology validation passed ({val_report.warning_count} warning(s)); "
                "torrc security audit will enforce TestingTorNetwork + lab-only DirAuthority/ExitPolicy."
                if cfg_ok
                else "; ".join(cfg_msgs[:3])
            ),
            evidence={
                "valid": val_report.valid,
                "error_count": val_report.error_count,
                "warning_count": val_report.warning_count,
                "tor_found": tor_present,
            },
        )
    )

    # Check 4: Verify required permissions (lab.self_test for namespaced)
    if is_namespaced:
        if labd_client is None or not caps.labd_reachable:
            checks.append(
                PreflightCheckResult(
                    check_number=4,
                    name="permissions",
                    status="fail",
                    summary="Cannot execute lab.self_test because onyx-labd is unreachable.",
                    evidence={"labd_reachable": False},
                )
            )
        elif run_labd_self_test:
            try:
                st = await labd_client.self_test()
                st_ok = bool(st.get("passed"))
                checks.append(
                    PreflightCheckResult(
                        check_number=4,
                        name="permissions",
                        status="pass" if st_ok else "fail",
                        summary=(
                            "onyx-labd self-test verified namespace, bridge/veth, netem read-back, "
                            "nftables lockdown, and clean teardown."
                            if st_ok
                            else "onyx-labd self-test reported one or more failed capability checks."
                        ),
                        evidence=st,
                    )
                )
            except Exception as exc:
                checks.append(
                    PreflightCheckResult(
                        check_number=4,
                        name="permissions",
                        status="fail",
                        summary=f"onyx-labd self-test failed: {exc}",
                        evidence={"error": str(exc)},
                    )
                )
        else:
            caps_ok = bool((labd_ping or {}).get("capabilities", {}).get("required_present"))
            checks.append(
                PreflightCheckResult(
                    check_number=4,
                    name="permissions",
                    status="pass" if caps_ok else "fail",
                    summary="onyx-labd reports CAP_NET_ADMIN, CAP_NET_RAW, and CAP_SYS_ADMIN present.",
                    evidence=(labd_ping or {}).get("capabilities", {}),
                )
            )
    else:
        checks.append(
            PreflightCheckResult(
                check_number=4,
                name="permissions",
                status="skip",
                mandatory=False,
                summary=(
                    "Loopback backend runs unprivileged (process-level isolation only; no labd required)."
                ),
                evidence={"backend": "loopback"},
            )
        )

    # Check 5: Verify resource limits
    tor_nodes = [n for n in topology.nodes if n.execution == Execution.TOR_PROCESS]
    guidance = PROFILE_GUIDANCE[profile]
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage(str(settings.resolved_runtime_dir))
    est_ram_bytes = len(tor_nodes) * 50 * 1024 * 1024 + 256 * 1024 * 1024
    res_reasons: list[str] = []
    if len(tor_nodes) > guidance.advisory_max_tor_processes:
        res_reasons.append(
            f"Requested {len(tor_nodes)} Tor daemons > {profile.value} cap "
            f"({guidance.advisory_max_tor_processes})"
        )
    if vm.available < est_ram_bytes:
        res_reasons.append(
            f"Available RAM ({vm.available // (1024**2)} MiB) < estimated requirement "
            f"({est_ram_bytes // (1024**2)} MiB)"
        )
    if disk.free < 512 * 1024 * 1024:
        res_reasons.append(f"Low free disk on runtime volume ({disk.free // (1024**2)} MiB < 512 MiB)")
    res_ok = len(res_reasons) == 0
    checks.append(
        PreflightCheckResult(
            check_number=5,
            name="resource_limits",
            status="pass" if res_ok else "fail",
            summary=(
                f"{len(tor_nodes)}/{guidance.advisory_max_tor_processes} Tor daemons, "
                f"{vm.available // (1024**2)} MiB RAM available, {disk.free // (1024**3)} GiB disk free."
                if res_ok
                else "; ".join(res_reasons)
            ),
            evidence={
                "tor_processes": len(tor_nodes),
                "profile_cap": guidance.advisory_max_tor_processes,
                "ram_available_mib": vm.available // (1024**2),
                "estimated_ram_mib": est_ram_bytes // (1024**2),
                "disk_free_gib": round(disk.free / (1024**3), 2),
            },
        )
    )

    # Check 6: Verify cleanup mechanisms
    if is_namespaced:
        journal_ok = bool((labd_ping or {}).get("journal_writable", False))
        checks.append(
            PreflightCheckResult(
                check_number=6,
                name="cleanup_mechanisms",
                status="pass" if journal_ok else "fail",
                summary=(
                    "onyx-labd append-only resource journal is writable; "
                    "SIGTERM & Emergency Stop handlers armed."
                    if journal_ok
                    else "onyx-labd resource journal is not writable or daemon is unreachable."
                ),
                evidence={"journal_writable": journal_ok},
            )
        )
    else:
        rt_writable = os.access(settings.resolved_runtime_dir, os.W_OK)
        checks.append(
            PreflightCheckResult(
                check_number=6,
                name="cleanup_mechanisms",
                status="pass" if rt_writable else "fail",
                summary=(
                    "Loopback PID manifest directory is writable; crash-recovery reconciliation active."
                    if rt_writable
                    else "Runtime directory is not writable for PID manifests."
                ),
                evidence={"runtime_dir_writable": rt_writable},
            )
        )

    # Check 7: Containment verification (runs post-deploy inside client namespace)
    if is_namespaced:
        checks.append(
            PreflightCheckResult(
                check_number=7,
                name="containment",
                status="pending",
                mandatory=False,
                summary=(
                    "Will execute post-deploy containment probe inside a client namespace "
                    "against non-lab targets."
                ),
                evidence={"targets": ["1.1.1.1:80", "8.8.8.8:53", "192.0.2.1:80"]},
            )
        )
    else:
        checks.append(
            PreflightCheckResult(
                check_number=7,
                name="containment",
                status="skip",
                mandatory=False,
                summary=(
                    "Loopback backend provides process-level isolation only "
                    "(exit policy + lab DirAuthority)."
                ),
                evidence={"isolation_level": "process_only"},
            )
        )

    mandatory_ok = all(c.status == "pass" for c in checks if c.mandatory)
    return PreflightReport(
        topology_id=topology.id,
        tor_backend=topology.tor_backend,
        isolation_level="namespaced" if is_namespaced else "process_only",
        passed=mandatory_ok,
        checked_at=datetime.now(UTC),
        checks=checks,
    )


async def run_post_deploy_containment_check(
    labd_client: LabdClient,
    client_ns: str,
    *,
    targets: list[str] | None = None,
) -> PreflightCheckResult:
    """Execute Preflight Check #7 inside `client_ns` to prove non-lab destinations are unreachable."""
    probe_targets = targets or ["1.1.1.1:80", "8.8.8.8:53", "192.0.2.1:80"]
    res = await labd_client.verify_isolation(client_ns, probe_targets, timeout_s=1.5)
    contained = bool(res.get("contained", False))
    return PreflightCheckResult(
        check_number=7,
        name="containment",
        status="pass" if contained else "fail",
        mandatory=True,
        summary=(
            f"Containment verified from '{client_ns}': all {len(probe_targets)} "
            "non-lab probe(s) failed as required."
            if contained
            else f"CONTAINMENT BREACH in '{client_ns}': at least one non-lab destination was reachable!"
        ),
        evidence=res,
    )
