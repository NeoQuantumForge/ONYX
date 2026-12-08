"""Real-time host resource monitoring and dynamic experiment admission calculations."""

from __future__ import annotations

import asyncio
import os
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psutil
from pydantic import BaseModel

from app.core.config import PROFILE_GUIDANCE, ResourceProfile, Settings
from app.core.events import EventBus, MetricPointSeries
from app.core.logging import get_logger
from app.core.provenance import Mode

logger = get_logger(__name__)

# Estimated per-daemon steady-state RSS budget (bytes) used for conservative admission checks.
ESTIMATED_TOR_PROCESS_BYTES = 75 * 1024 * 1024


class DiskUsageSnapshot(BaseModel):
    path: str
    total_bytes: int
    used_bytes: int
    free_bytes: int
    percent_used: float


class AdmissionBudget(BaseModel):
    profile: ResourceProfile
    advisory_max_tor_processes: int
    dynamically_admissible_tor_processes: int
    effective_tor_process_ceiling: int
    min_free_ram_reserve_bytes: int
    effective_capture_quota_bytes: int
    allow_ml_workloads: bool
    timing_experiment_safe: bool
    notes: list[str]


class ResourceSnapshot(BaseModel):
    timestamp: datetime
    mode: Mode = Mode.REAL
    source: str = "monitor:psutil"
    cpu_percent: float
    cpu_logical_cores: int
    cpu_physical_cores: int | None
    load_avg_1m: float | None
    ram_total_bytes: int
    ram_available_bytes: int
    ram_used_bytes: int
    ram_percent: float
    swap_used_bytes: int
    backend_rss_bytes: int
    backend_open_fds: int
    disks: dict[str, DiskUsageSnapshot]
    admission: AdmissionBudget


def _disk_snapshot(path: Path) -> DiskUsageSnapshot:
    target = path.expanduser()
    while not target.exists() and target.parent != target:
        target = target.parent
    usage = shutil.disk_usage(target)
    pct = round((usage.used / usage.total) * 100.0, 2) if usage.total else 0.0
    return DiskUsageSnapshot(
        path=str(path.expanduser()),
        total_bytes=usage.total,
        used_bytes=usage.used,
        free_bytes=usage.free,
        percent_used=pct,
    )


def sample_resources(settings: Settings, active_profile: ResourceProfile | None = None) -> ResourceSnapshot:
    """Read genuine host CPU, memory, disk, and process metrics via psutil."""
    profile = active_profile or settings.profile
    guidance = PROFILE_GUIDANCE[profile]

    cpu_pct = float(psutil.cpu_percent(interval=None))
    vm = psutil.virtual_memory()
    swap = psutil.swap_memory()
    proc = psutil.Process(os.getpid())
    proc_rss = int(proc.memory_info().rss)
    open_fds = proc.num_fds() if hasattr(proc, "num_fds") else 0

    try:
        load_1m: float | None = round(os.getloadavg()[0], 2)
    except OSError:
        load_1m = None

    disks = {
        "runtime": _disk_snapshot(settings.runtime_dir),
        "data": _disk_snapshot(settings.data_dir),
        "captures": _disk_snapshot(settings.capture_dir),
    }

    headroom_ram = max(0, int(vm.available) - guidance.min_free_ram_bytes)
    dynamic_tor = headroom_ram // ESTIMATED_TOR_PROCESS_BYTES
    effective_tor = min(guidance.advisory_max_tor_processes, dynamic_tor)

    cap_free = disks["captures"].free_bytes
    usable_above_floor = max(0, cap_free - guidance.min_free_disk_bytes)
    effective_capture_quota = min(
        guidance.max_capture_quota_cap_bytes,
        int(cap_free * guidance.max_capture_quota_fraction),
        usable_above_floor,
    )

    notes: list[str] = []
    timing_safe = cpu_pct < 80.0
    if not timing_safe:
        notes.append(
            f"Host CPU is {cpu_pct:.1f}% (>=80%); timing-sensitive measurements may exhibit contention."
        )
    if vm.available < guidance.min_free_ram_bytes:
        notes.append("Available RAM is below profile reserve; new Tor process deployments will be refused.")
    if usable_above_floor == 0:
        notes.append("Capture volume free disk is at or below the 5 GiB safety floor; live capture disabled.")

    admission = AdmissionBudget(
        profile=profile,
        advisory_max_tor_processes=guidance.advisory_max_tor_processes,
        dynamically_admissible_tor_processes=dynamic_tor,
        effective_tor_process_ceiling=effective_tor,
        min_free_ram_reserve_bytes=guidance.min_free_ram_bytes,
        effective_capture_quota_bytes=effective_capture_quota,
        allow_ml_workloads=guidance.allow_ml_workloads,
        timing_experiment_safe=timing_safe,
        notes=notes,
    )

    return ResourceSnapshot(
        timestamp=datetime.now(UTC),
        cpu_percent=cpu_pct,
        cpu_logical_cores=psutil.cpu_count(logical=True) or 1,
        cpu_physical_cores=psutil.cpu_count(logical=False),
        load_avg_1m=load_1m,
        ram_total_bytes=int(vm.total),
        ram_available_bytes=int(vm.available),
        ram_used_bytes=int(vm.used),
        ram_percent=float(vm.percent),
        swap_used_bytes=int(swap.used),
        backend_rss_bytes=proc_rss,
        backend_open_fds=open_fds,
        disks=disks,
        admission=admission,
    )


class ResourceSampler:
    """Periodic background task publishing real host telemetry to the WebSocket `metrics` topic."""

    def __init__(self, settings: Settings, bus: EventBus, *, interval_s: float = 2.0) -> None:
        self._settings = settings
        self._bus = bus
        self._interval_s = interval_s
        self._task: asyncio.Task[None] | None = None
        self.latest: ResourceSnapshot | None = None
        self.active_profile: ResourceProfile = settings.profile
        # Prime psutil's non-blocking cpu_percent counter
        psutil.cpu_percent(interval=None)

    def start(self) -> None:
        self.latest = sample_resources(self._settings, self.active_profile)
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    def snapshot_now(self) -> ResourceSnapshot:
        snap = sample_resources(self._settings, self.active_profile)
        self.latest = snap
        return snap

    async def _loop(self) -> None:
        while True:
            await asyncio.sleep(self._interval_s)
            try:
                snap = self.snapshot_now()
                ts_iso = snap.timestamp.isoformat()
                host_subj: dict[str, str | None] = {"node_id": "host"}
                self._bus.broadcast_metrics(
                    [
                        MetricPointSeries(
                            metric="host_cpu_percent",
                            subject=host_subj,
                            points=[(ts_iso, snap.cpu_percent)],
                            unit="%",
                            mode=Mode.REAL.value,
                        ),
                        MetricPointSeries(
                            metric="host_ram_available_mib",
                            subject=host_subj,
                            points=[(ts_iso, round(snap.ram_available_bytes / (1024 * 1024), 1))],
                            unit="MiB",
                            mode=Mode.REAL.value,
                        ),
                    ]
                )
            except Exception:
                logger.exception("resource_sampler_iteration_failed")

    def diagnostics_dict(self) -> dict[str, Any]:
        return {
            "active_profile": self.active_profile.value,
            "interval_s": self._interval_s,
            "running": self._task is not None and not self._task.done(),
        }
