"""Capture service orchestrating labd live captures, quotas, TShark/Parquet analysis, and import/export."""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from sqlalchemy import select

from app.capture.pcap import (
    detect_capture_format,
    export_capture_file,
    prepare_combined_capture,
    sha256_file,
)
from app.capture.tshark import (
    analyze_capture_file,
    extract_packets_tshark,
    read_packets_parquet,
    validate_display_filter,
)
from app.core.config import PROFILE_GUIDANCE, Settings
from app.core.errors import CapabilityUnavailableError, NotFoundError, OnyxError
from app.core.event_types import EventSeverity, SubjectRef
from app.core.events import EventBus, generate_prefixed_id
from app.core.logging import get_logger
from app.core.provenance import Mode
from app.database.engine import DatabaseManager
from app.database.models import CaptureRecord, EventRecord
from app.database.repositories.captures import CaptureRepository
from app.database.repositories.system import AuditRepository
from app.infrastructure.labd_client import LabdClient
from app.infrastructure.tor.manager import LiveDeploymentState, TorDeploymentManager
from app.monitoring.resources import ResourceSampler
from app.network.emulation import EmulationService

logger = get_logger(__name__)

MAX_IMPORT_BYTES = 256 * 1024 * 1024  # 256 MiB max HTTP upload size

VALID_VANTAGES = frozenset(
    {
        "client_uplink",
        "relay_interfaces",
        "server_uplink",
        "exit_egress",
        "bridge_port",
        "link",
        "loopback",
    }
)


def _parse_iso_dt(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
    except ValueError:
        return None


def _sanitize_filename(name: str | None) -> str:
    if not name:
        return "imported.pcapng"
    base = Path(name).name
    cleaned = re.sub(r"[^a-zA-Z0-9._-]", "_", base)[:120]
    return cleaned or "imported.pcapng"


class CaptureService:
    """Manages live labd captures, ring-buffer monitoring, offline imports, and TShark/Parquet caches."""

    def __init__(
        self,
        *,
        settings: Settings,
        db: DatabaseManager,
        bus: EventBus,
        sampler: ResourceSampler,
        tor_manager: TorDeploymentManager,
        labd_client: LabdClient,
        emulation_service: EmulationService | None = None,
    ) -> None:
        self.settings = settings
        self.db = db
        self.bus = bus
        self.sampler = sampler
        self.tor_manager = tor_manager
        self.labd = labd_client
        self.emulation = emulation_service
        self._monitors: dict[str, asyncio.Task[None]] = {}
        self._stop_locks: dict[str, asyncio.Lock] = {}

    @property
    def capture_root(self) -> Path:
        root = self.settings.capture_dir.expanduser().resolve()
        root.mkdir(parents=True, exist_ok=True)
        return root

    @property
    def derived_root(self) -> Path:
        root = (self.settings.resolved_data_dir / "derived" / "captures").resolve()
        root.mkdir(parents=True, exist_ok=True)
        return root

    def _get_stop_lock(self, capture_id: str) -> asyncio.Lock:
        lock = self._stop_locks.get(capture_id)
        if lock is None:
            lock = asyncio.Lock()
            self._stop_locks[capture_id] = lock
        return lock

    def _quota_cap_bytes(self) -> int:
        guidance = PROFILE_GUIDANCE[self.sampler.active_profile]
        return int(guidance.max_capture_quota_cap_bytes)

    def _build_node_directory(self, live: LiveDeploymentState) -> list[dict[str, Any]]:
        """Snapshot deployment node IPs and Tor/service ports for address-level channel mapping."""
        directory: list[dict[str, Any]] = []
        ns_plan = live.ns_plan
        if ns_plan is None:
            return directory
        for node_id, nplan in ns_plan.nodes.items():
            tplan = live.plans.get(node_id)
            directory.append(
                {
                    "node_id": node_id,
                    "node_name": nplan.node_name,
                    "kind": nplan.kind,
                    "ip": nplan.ipv4_address,
                    "or_port": tplan.or_port if tplan else None,
                    "dir_port": tplan.dir_port if tplan else None,
                    "pt_port": tplan.pt_port if tplan else None,
                    "socks_port": tplan.socks_port if tplan else None,
                    "http_port": live.server_ports.get(node_id),
                }
            )
        return directory

    def _resolve_target(
        self,
        *,
        deployment_id: str | None,
        node_id: str,
        vantage: str,
        bpf_filter: str,
    ) -> tuple[LiveDeploymentState, str, str, str, str, str]:
        """Resolve `(live, netns, iface, node_name, node_ip, effective_bpf)` for a live capture."""
        if vantage not in VALID_VANTAGES:
            raise OnyxError(
                "INVALID_CAPTURE_VANTAGE",
                f"Unsupported capture vantage '{vantage}'. Valid values: {sorted(VALID_VANTAGES)}.",
                http_status=422,
            )

        live = self.tor_manager.get_active(deployment_id)
        if live is None:
            raise OnyxError(
                "NO_ACTIVE_DEPLOYMENT",
                "Live packet capture requires an active deployment.",
                http_status=409,
            )
        if live.tor_backend != "namespaced" or live.ns_plan is None:
            raise CapabilityUnavailableError(
                "live_capture",
                "Live per-node packet capture requires a Namespaced deployment managed by onyx-labd "
                "(the Loopback backend shares host 'lo' across all processes).",
                "Deploy a Namespaced topology (e.g. lab-min-ns or lab-small-ns) with onyx-labd running, "
                "or use POST /api/v1/captures/import for offline PCAP/PCAPNG analysis.",
            )

        nplan = live.ns_plan.nodes.get(node_id)
        if nplan is None:
            raise NotFoundError("node", node_id)

        if vantage == "link":
            target_ns = live.ns_plan.core_ns
            target_iface = nplan.veth_core
        else:
            target_ns = nplan.ns_name
            target_iface = nplan.veth_node

        effective_bpf = bpf_filter.strip()
        if vantage == "exit_egress" and not effective_bpf and live.server_hosts:
            server_ips = sorted(set(live.server_hosts.values()))
            effective_bpf = " or ".join(f"host {ip}" for ip in server_ips)

        return live, target_ns, target_iface, nplan.node_name, nplan.ipv4_address, effective_bpf

    async def validate_bpf_filter(self, bpf_filter: str) -> dict[str, Any]:
        """Validate BPF capture filter syntax via labd `cap.validate_filter`."""
        return await self.labd.cap_validate_filter(bpf_filter)

    async def start_capture(
        self,
        *,
        node_id: str,
        vantage: str,
        deployment_id: str | None = None,
        run_id: str | None = None,
        phase: str | None = None,
        bpf_filter: str = "",
        snaplen: int = 65535,
        max_bytes: int | None = None,
        max_seconds: int | None = None,
        rotate_bytes: int | None = None,
        ring_files: int = 5,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Validate limits & BPF filter, launch capture via labd, persist record, and start monitor."""
        live, target_ns, target_iface, node_name, node_ip, effective_bpf = self._resolve_target(
            deployment_id=deployment_id,
            node_id=node_id,
            vantage=vantage,
            bpf_filter=bpf_filter,
        )

        # Enforce per-capture and global profile capture-dir quotas
        quota_cap = self._quota_cap_bytes()
        eff_max_bytes = min(
            max_bytes if max_bytes is not None else self.settings.capture_max_bytes,
            self.settings.capture_max_bytes,
            quota_cap,
        )
        eff_max_seconds = min(
            max_seconds if max_seconds is not None else self.settings.capture_max_seconds,
            self.settings.capture_max_seconds,
        )
        if rotate_bytes is not None:
            if rotate_bytes > eff_max_bytes:
                rotate_bytes = max(1_048_576, eff_max_bytes // max(1, ring_files))

        async with self.db.read_session() as session:
            used_bytes = await CaptureRepository.total_stored_bytes(session)
        if used_bytes >= quota_cap:
            raise OnyxError(
                "CAPTURE_QUOTA_EXCEEDED",
                f"Capture storage quota reached ({used_bytes} / {quota_cap} bytes for profile "
                f"'{self.sampler.active_profile.value}'). Delete old captures or switch profile.",
                http_status=422,
            )

        conditions_emulated = False
        if self.emulation is not None:
            conditions_emulated = bool(
                self.emulation.has_active_conditions(live.deployment_id)
                if hasattr(self.emulation, "has_active_conditions")
                else False
            )

        capture_id = generate_prefixed_id("cap")
        node_directory = self._build_node_directory(live)

        comment_payload = {
            "onyx_capture_id": capture_id,
            "deployment_id": live.deployment_id,
            "run_id": run_id,
            "phase": phase,
            "node_id": node_id,
            "node_name": node_name,
            "node_ip": node_ip,
            "vantage": vantage,
            "netns": target_ns,
            "interface": target_iface,
            "bpf_filter": effective_bpf,
            "or_ports": sorted(
                {int(n["or_port"]) for n in node_directory if isinstance(n.get("or_port"), int)}
            ),
            "offloads_disabled": True,
            "conditions_emulated": conditions_emulated,
        }
        capture_comment = json.dumps(comment_payload, sort_keys=True)

        labd_res = await self.labd.cap_start(
            deployment_id=live.deployment_id,
            capture_id=capture_id,
            ns=target_ns,
            iface=target_iface,
            rel_dir=capture_id,
            bpf_filter=effective_bpf,
            snaplen=snaplen,
            max_bytes=eff_max_bytes,
            max_seconds=eff_max_seconds,
            rotate_bytes=rotate_bytes,
            ring_files=ring_files,
            capture_comment=capture_comment,
        )

        now = datetime.now(UTC)
        wall_start = _parse_iso_dt(labd_res.get("wall_start")) or now
        mono_start = int(labd_res.get("mono_start") or 0)
        file_format = str(labd_res.get("format") or "pcapng")
        files = list(labd_res.get("files") or [])
        primary_path = (
            str((self.capture_root / files[0]["rel_path"]).resolve())
            if files
            else str((self.capture_root / capture_id / f"{capture_id}.{file_format}").resolve())
        )

        record = CaptureRecord(
            id=capture_id,
            deployment_id=live.deployment_id,
            run_id=run_id,
            phase=phase,
            node_id=node_id,
            node_name=node_name,
            node_ip=node_ip,
            netns=target_ns,
            interface=target_iface,
            vantage=vantage,
            source="live",
            bpf_filter=effective_bpf,
            snaplen=snaplen,
            max_bytes=eff_max_bytes,
            max_seconds=eff_max_seconds,
            rotate_bytes=rotate_bytes,
            ring_files=ring_files,
            path=primary_path,
            ring_paths=files,
            parquet_path=None,
            format=file_format,
            size_bytes=sum(int(f.get("size_bytes", 0)) for f in files),
            packets=0,
            wire_bytes=0,
            sha256=None,
            wall_start=wall_start,
            wall_end=None,
            mono_start=mono_start,
            mono_end=None,
            status="capturing",
            conditions_emulated=conditions_emulated,
            offloads_disabled=True,
            iface_counters_start=labd_res.get("iface_counters_start"),
            iface_counters_end=None,
            tor_node_directory=node_directory,
            analysis_summary=None,
            original_filename=None,
            error=None,
            created_at=now,
            updated_at=now,
        )

        async with self.db.write_session() as session:
            await CaptureRepository.create(session, record)
            await AuditRepository.record(
                session,
                actor=actor,
                action="capture.start",
                target=capture_id,
                outcome="ok",
                details={
                    "deployment_id": live.deployment_id,
                    "node_id": node_id,
                    "vantage": vantage,
                    "ns": target_ns,
                    "iface": target_iface,
                    "bpf_filter": effective_bpf,
                    "snaplen": snaplen,
                    "tool": labd_res.get("tool"),
                },
            )
            envelope = await self.bus.stage_in_tx(
                session,
                event_type="capture.started",
                payload={
                    "capture_id": capture_id,
                    "deployment_id": live.deployment_id,
                    "node_id": node_id,
                    "node_name": node_name,
                    "vantage": vantage,
                    "interface": target_iface,
                    "format": file_format,
                    "tool": labd_res.get("tool"),
                    "bpf_filter": effective_bpf,
                    "snaplen": snaplen,
                    "wall_start": wall_start.isoformat(),
                    "mono_start": mono_start,
                },
                source="capture.service",
                mode=Mode.REAL,
                severity=EventSeverity.INFO,
                run_id=run_id,
                phase=phase,
                subject=SubjectRef(node_id=node_id, deployment_id=live.deployment_id),
            )
        self.bus.fanout(envelope)

        # Launch background ring-rotation & limit-reached monitor
        self._monitors[capture_id] = asyncio.create_task(
            self._monitor_capture(capture_id),
            name=f"onyx-cap-monitor-{capture_id}",
        )
        return self.serialize_record(record)

    async def _monitor_capture(self, capture_id: str) -> None:
        """Poll labd capture status to emit `capture.rotated` and auto-finalize on limit reach."""
        known_files: set[str] = set()
        try:
            while True:
                await asyncio.sleep(2.0)
                try:
                    status = await self.labd.cap_status(capture_id)
                except Exception:
                    break
                if not status.get("exists"):
                    break

                files = list(status.get("files") or [])
                file_names = {str(f.get("filename") or "") for f in files if f.get("filename")}
                total_bytes = int(status.get("total_bytes") or 0)

                if known_files and file_names - known_files:
                    async with self.db.write_session() as session:
                        rec = await CaptureRepository.update_fields(
                            session,
                            capture_id,
                            ring_paths=files,
                            size_bytes=total_bytes,
                        )
                        if rec is not None:
                            env = await self.bus.stage_in_tx(
                                session,
                                event_type="capture.rotated",
                                payload={
                                    "capture_id": capture_id,
                                    "segment_count": len(files),
                                    "total_bytes": total_bytes,
                                    "new_files": sorted(file_names - known_files),
                                },
                                source="capture.service",
                                mode=Mode.REAL,
                                severity=EventSeverity.INFO,
                                run_id=rec.run_id,
                                phase=rec.phase,
                                subject=SubjectRef(node_id=rec.node_id, deployment_id=rec.deployment_id),
                            )
                            self.bus.fanout(env)
                known_files = file_names

                if not status.get("running"):
                    limit_reached = bool(status.get("limit_reached"))
                    await self.stop_capture(
                        capture_id,
                        actor="capture-watchdog",
                        limit_reached_hint=limit_reached,
                    )
                    break
        except asyncio.CancelledError:
            return
        except Exception as exc:
            logger.warning("capture_monitor_error", capture_id=capture_id, error=str(exc))

    async def stop_capture(
        self,
        capture_id: str,
        *,
        actor: str = "operator",
        limit_reached_hint: bool = False,
    ) -> dict[str, Any]:
        """Stop a live capture via labd, hash all segments, run TShark analysis, and cache Parquet."""
        async with self._get_stop_lock(capture_id):
            mon = self._monitors.pop(capture_id, None)
            if mon is not None and mon is not asyncio.current_task():
                mon.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await mon

            async with self.db.read_session() as session:
                record = await CaptureRepository.get(session, capture_id)
            if record is None:
                raise NotFoundError("capture", capture_id)

            if record.status not in ("capturing", "analyzing"):
                return self.serialize_record(record)

            labd_stop: dict[str, Any] = {}
            if self.labd.is_socket_present():
                try:
                    labd_stop = await self.labd.cap_stop(capture_id, timeout_s=6.0)
                except Exception as exc:
                    logger.warning("labd_cap_stop_failed", capture_id=capture_id, error=str(exc))

            limit_reached = bool(limit_reached_hint or labd_stop.get("limit_reached"))
            wall_end = _parse_iso_dt(labd_stop.get("wall_end")) or datetime.now(UTC)
            mono_end = labd_stop.get("mono_end")
            counters_start = labd_stop.get("iface_counters_start") or record.iface_counters_start
            counters_end = labd_stop.get("iface_counters_end")

            # Resolve capture files on disk (from labd result or local scan fallback)
            raw_files = list(labd_stop.get("files") or [])
            file_paths: list[Path] = []
            ring_meta: list[dict[str, Any]] = []
            if raw_files:
                for item in raw_files:
                    rel = item.get("rel_path")
                    p = (self.capture_root / rel).resolve() if rel else Path(str(item.get("path", "")))
                    if p.is_file():
                        file_paths.append(p)
                        ring_meta.append(
                            {
                                "rel_path": str(p.relative_to(self.capture_root)),
                                "filename": p.name,
                                "size_bytes": int(p.stat().st_size),
                                "sha256": str(item.get("sha256") or sha256_file(p)),
                            }
                        )
            else:
                cap_dir = self.capture_root / capture_id
                if cap_dir.is_dir():
                    for p in sorted(cap_dir.iterdir(), key=lambda x: x.name):
                        if p.is_file() and (".pcap" in p.name or p.suffix in (".pcapng", ".pcap")):
                            file_paths.append(p)
                            ring_meta.append(
                                {
                                    "rel_path": str(p.relative_to(self.capture_root)),
                                    "filename": p.name,
                                    "size_bytes": int(p.stat().st_size),
                                    "sha256": sha256_file(p),
                                }
                            )

            total_size = sum(int(m["size_bytes"]) for m in ring_meta)
            primary_path = str(file_paths[0]) if file_paths else record.path
            primary_sha = ring_meta[0]["sha256"] if len(ring_meta) == 1 else (
                sha256_file(file_paths[0]) if file_paths else None
            )

            async with self.db.write_session() as session:
                await CaptureRepository.update_fields(
                    session,
                    capture_id,
                    status="analyzing",
                    path=primary_path,
                    ring_paths=ring_meta,
                    size_bytes=total_size,
                    sha256=primary_sha,
                    wall_end=wall_end,
                    mono_end=int(mono_end) if mono_end is not None else None,
                    iface_counters_start=counters_start,
                    iface_counters_end=counters_end,
                )
                stop_env = await self.bus.stage_in_tx(
                    session,
                    event_type="capture.stopped",
                    payload={
                        "capture_id": capture_id,
                        "deployment_id": record.deployment_id,
                        "node_id": record.node_id,
                        "segment_count": len(ring_meta),
                        "size_bytes": total_size,
                        "sha256": primary_sha,
                        "limit_reached": limit_reached,
                    },
                    source="capture.service",
                    mode=Mode.REAL,
                    severity=EventSeverity.INFO,
                    run_id=record.run_id,
                    phase=record.phase,
                    subject=SubjectRef(node_id=record.node_id, deployment_id=record.deployment_id),
                )
                limit_env = None
                if limit_reached:
                    limit_env = await self.bus.stage_in_tx(
                        session,
                        event_type="capture.limit_reached",
                        payload={
                            "capture_id": capture_id,
                            "max_bytes": record.max_bytes,
                            "max_seconds": record.max_seconds,
                            "size_bytes": total_size,
                        },
                        source="capture.service",
                        mode=Mode.REAL,
                        severity=EventSeverity.WARNING,
                        run_id=record.run_id,
                        phase=record.phase,
                        subject=SubjectRef(node_id=record.node_id, deployment_id=record.deployment_id),
                    )
            self.bus.fanout(stop_env)
            if limit_env is not None:
                self.bus.fanout(limit_env)

            # Run unprivileged TShark dissection & Parquet caching
            try:
                summary, parquet_path = await self._run_analysis(
                    capture_id=capture_id,
                    source_paths=file_paths,
                    vantage_ip=record.node_ip,
                    node_directory=list(record.tor_node_directory or []),
                    iface_counters_start=counters_start,
                    iface_counters_end=counters_end,
                    bpf_filter=record.bpf_filter,
                    input_hashes=ring_meta,
                )
                final_status = "limit_reached" if limit_reached else "completed"
                async with self.db.write_session() as session:
                    updated = await CaptureRepository.update_fields(
                        session,
                        capture_id,
                        status=final_status,
                        packets=int(summary["packet_count"]),
                        wire_bytes=int(summary["wire_bytes"]),
                        parquet_path=str(parquet_path),
                        analysis_summary=summary,
                        error=None,
                    )
                    await AuditRepository.record(
                        session,
                        actor=actor,
                        action="capture.stop",
                        target=capture_id,
                        outcome="ok",
                        details={
                            "packets": summary["packet_count"],
                            "wire_bytes": summary["wire_bytes"],
                            "size_bytes": total_size,
                            "limit_reached": limit_reached,
                        },
                    )
                    ana_env = await self.bus.stage_in_tx(
                        session,
                        event_type="capture.analysis_completed",
                        payload={
                            "capture_id": capture_id,
                            "packet_count": summary["packet_count"],
                            "wire_bytes": summary["wire_bytes"],
                            "sha256": primary_sha,
                            "estimated_cells": summary["cell_count_estimate"]["estimated_cells"],
                            "flow_count": len(summary["flows"]),
                        },
                        source="capture.tshark",
                        mode=Mode.INFERRED,
                        severity=EventSeverity.INFO,
                        run_id=record.run_id,
                        phase=record.phase,
                        subject=SubjectRef(node_id=record.node_id, deployment_id=record.deployment_id),
                    )
                self.bus.fanout(ana_env)
                assert updated is not None
                return self.serialize_record(updated)
            except Exception as exc:
                async with self.db.write_session() as session:
                    failed = await CaptureRepository.update_fields(
                        session,
                        capture_id,
                        status="failed",
                        error=str(exc),
                    )
                assert failed is not None
                return self.serialize_record(failed)

    async def _run_analysis(
        self,
        *,
        capture_id: str,
        source_paths: list[Path],
        vantage_ip: str | None,
        node_directory: list[dict[str, Any]],
        iface_counters_start: dict[str, Any] | None,
        iface_counters_end: dict[str, Any] | None,
        bpf_filter: str,
        input_hashes: list[dict[str, Any]],
        burst_gap_ms: float = 50.0,
    ) -> tuple[dict[str, Any], Path]:
        combined = await asyncio.to_thread(
            prepare_combined_capture,
            source_paths,
            self.derived_root,
            capture_id,
        )
        parquet_path = self.derived_root / f"{capture_id}.parquet"
        summary = await asyncio.to_thread(
            analyze_capture_file,
            combined,
            parquet_path=parquet_path,
            tshark_bin=self.settings.tshark_binary,
            vantage_ip=vantage_ip,
            node_directory=node_directory,
            iface_counters_start=iface_counters_start,
            iface_counters_end=iface_counters_end,
            bpf_filter=bpf_filter,
            input_hashes=input_hashes,
            burst_gap_ms=burst_gap_ms,
        )
        return summary, parquet_path

    async def import_capture(
        self,
        *,
        filename: str | None,
        content: bytes,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Import an offline PCAP or PCAPNG file (source=imported, never bound to a run) and analyze it."""
        if not content:
            raise OnyxError("EMPTY_CAPTURE_UPLOAD", "Uploaded capture file is empty.", http_status=422)
        if len(content) > MAX_IMPORT_BYTES:
            raise OnyxError(
                "CAPTURE_UPLOAD_TOO_LARGE",
                f"Capture import exceeds maximum allowed upload size ({MAX_IMPORT_BYTES} bytes).",
                http_status=413,
            )

        fmt = detect_capture_format(content[:4])
        if fmt is None:
            raise OnyxError(
                "INVALID_CAPTURE_FORMAT",
                "Uploaded file is neither a valid PCAP nor PCAPNG file (magic header mismatch).",
                http_status=422,
            )

        quota_cap = self._quota_cap_bytes()
        async with self.db.read_session() as session:
            used_bytes = await CaptureRepository.total_stored_bytes(session)
        if used_bytes + len(content) > quota_cap:
            raise OnyxError(
                "CAPTURE_QUOTA_EXCEEDED",
                f"Importing {len(content)} bytes would exceed the active profile capture quota "
                f"({quota_cap} bytes).",
                http_status=422,
            )

        capture_id = generate_prefixed_id("cap")
        safe_orig = _sanitize_filename(filename)
        cap_dir = self.capture_root / capture_id
        cap_dir.mkdir(parents=True, exist_ok=True)
        dest_path = cap_dir / f"{capture_id}.{fmt}"
        await asyncio.to_thread(dest_path.write_bytes, content)
        digest = await asyncio.to_thread(sha256_file, dest_path)

        rel_path = str(dest_path.resolve().relative_to(self.capture_root))
        ring_meta = [
            {
                "rel_path": rel_path,
                "filename": dest_path.name,
                "size_bytes": len(content),
                "sha256": digest,
            }
        ]

        summary, parquet_path = await self._run_analysis(
            capture_id=capture_id,
            source_paths=[dest_path],
            vantage_ip=None,
            node_directory=[],
            iface_counters_start=None,
            iface_counters_end=None,
            bpf_filter="",
            input_hashes=ring_meta,
        )

        now = datetime.now(UTC)
        first_ep = summary.get("first_epoch")
        last_ep = summary.get("last_epoch")
        wall_start = datetime.fromtimestamp(float(first_ep), tz=UTC) if first_ep is not None else now
        wall_end = datetime.fromtimestamp(float(last_ep), tz=UTC) if last_ep is not None else wall_start

        record = CaptureRecord(
            id=capture_id,
            deployment_id=None,
            run_id=None,
            phase=None,
            node_id=None,
            node_name=None,
            node_ip=None,
            netns=None,
            interface=None,
            vantage="imported",
            source="imported",
            bpf_filter="",
            snaplen=0,
            max_bytes=len(content),
            max_seconds=0,
            rotate_bytes=None,
            ring_files=1,
            path=str(dest_path.resolve()),
            ring_paths=ring_meta,
            parquet_path=str(parquet_path),
            format=fmt,
            size_bytes=len(content),
            packets=int(summary["packet_count"]),
            wire_bytes=int(summary["wire_bytes"]),
            sha256=digest,
            wall_start=wall_start,
            wall_end=wall_end,
            mono_start=None,
            mono_end=None,
            status="completed",
            conditions_emulated=False,
            offloads_disabled=False,
            iface_counters_start=None,
            iface_counters_end=None,
            tor_node_directory=[],
            analysis_summary=summary,
            original_filename=safe_orig,
            error=None,
            created_at=now,
            updated_at=now,
        )

        async with self.db.write_session() as session:
            await CaptureRepository.create(session, record)
            await AuditRepository.record(
                session,
                actor=actor,
                action="capture.import",
                target=capture_id,
                outcome="ok",
                details={
                    "original_filename": safe_orig,
                    "format": fmt,
                    "size_bytes": len(content),
                    "packets": summary["packet_count"],
                    "sha256": digest,
                },
            )
            envelope = await self.bus.stage_in_tx(
                session,
                event_type="capture.analysis_completed",
                payload={
                    "capture_id": capture_id,
                    "source": "imported",
                    "original_filename": safe_orig,
                    "packet_count": summary["packet_count"],
                    "wire_bytes": summary["wire_bytes"],
                    "sha256": digest,
                    "estimated_cells": summary["cell_count_estimate"]["estimated_cells"],
                    "flow_count": len(summary["flows"]),
                },
                source="capture.tshark",
                mode=Mode.INFERRED,
                severity=EventSeverity.INFO,
            )
        self.bus.fanout(envelope)
        return self.serialize_record(record)

    def _resolve_segment_paths(self, record: CaptureRecord) -> list[Path]:
        paths: list[Path] = []
        for seg in list(record.ring_paths or []):
            rel = seg.get("rel_path")
            if isinstance(rel, str) and rel:
                cand = (self.capture_root / rel).resolve()
                if cand.is_file():
                    paths.append(cand)
        if not paths and record.path:
            p = Path(record.path)
            if p.is_file():
                paths.append(p)
        return paths

    async def list_captures(
        self,
        *,
        deployment_id: str | None = None,
        run_id: str | None = None,
        node_id: str | None = None,
        source: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        async with self.db.read_session() as session:
            rows = await CaptureRepository.list_captures(
                session,
                deployment_id=deployment_id,
                run_id=run_id,
                node_id=node_id,
                source=source,
                status=status,
                limit=limit,
            )
            total_bytes = await CaptureRepository.total_stored_bytes(session)
        return {
            "captures": [self.serialize_record(r) for r in rows],
            "count": len(rows),
            "total_stored_bytes": total_bytes,
            "quota_cap_bytes": self._quota_cap_bytes(),
        }

    async def get_capture(self, capture_id: str) -> dict[str, Any]:
        async with self.db.read_session() as session:
            record = await CaptureRepository.get(session, capture_id)
        if record is None:
            raise NotFoundError("capture", capture_id)

        live_status: dict[str, Any] | None = None
        if record.status == "capturing" and self.labd.is_socket_present():
            with contextlib.suppress(Exception):
                live_status = await self.labd.cap_status(capture_id)
        data = self.serialize_record(record)
        if live_status is not None and live_status.get("exists"):
            data["size_bytes"] = int(live_status.get("total_bytes") or data["size_bytes"])
            data["live_elapsed_s"] = live_status.get("elapsed_s")
        return data

    async def get_summary(self, capture_id: str, *, burst_gap_ms: float | None = None) -> dict[str, Any]:
        async with self.db.read_session() as session:
            record = await CaptureRepository.get(session, capture_id)
        if record is None:
            raise NotFoundError("capture", capture_id)
        if record.status == "capturing":
            raise OnyxError(
                "CAPTURE_IN_PROGRESS",
                "Stop the capture before requesting full TShark analysis summary.",
                http_status=409,
            )

        cached = record.analysis_summary
        needs_recompute = cached is None
        if (
            cached is not None
            and burst_gap_ms is not None
            and abs(float((cached.get("timing") or {}).get("burst_gap_ms", 50.0)) - burst_gap_ms) > 1e-6
        ):
            needs_recompute = True

        if needs_recompute:
            source_paths = self._resolve_segment_paths(record)
            summary, parquet_path = await self._run_analysis(
                capture_id=capture_id,
                source_paths=source_paths,
                vantage_ip=record.node_ip,
                node_directory=list(record.tor_node_directory or []),
                iface_counters_start=record.iface_counters_start,
                iface_counters_end=record.iface_counters_end,
                bpf_filter=record.bpf_filter,
                input_hashes=list(record.ring_paths or []),
                burst_gap_ms=burst_gap_ms if burst_gap_ms is not None else 50.0,
            )
            async with self.db.write_session() as session:
                await CaptureRepository.update_fields(
                    session,
                    capture_id,
                    packets=int(summary["packet_count"]),
                    wire_bytes=int(summary["wire_bytes"]),
                    parquet_path=str(parquet_path),
                    analysis_summary=summary,
                )
            cached = summary

        assert cached is not None
        return {
            "capture_id": record.id,
            "source": record.source,
            "vantage": record.vantage,
            "format": record.format,
            "status": record.status,
            "mode": Mode.REAL if record.source == "live" else Mode.INFERRED,
            "conditions_emulated": record.conditions_emulated,
            "offloads_disabled": record.offloads_disabled,
            "sha256": record.sha256,
            **cached,
        }

    async def get_flows(self, capture_id: str) -> dict[str, Any]:
        summary = await self.get_summary(capture_id)
        return {
            "capture_id": capture_id,
            "flows": summary.get("flows") or [],
            "tcp_conversations": summary.get("tcp_conversations") or [],
            "tor_channels": summary.get("tor_channels") or [],
            "flow_count": len(summary.get("flows") or []),
            "channel_count": len(summary.get("tor_channels") or []),
        }

    async def get_packets(
        self,
        capture_id: str,
        *,
        offset: int = 0,
        limit: int = 100,
        display_filter: str = "",
    ) -> dict[str, Any]:
        async with self.db.read_session() as session:
            record = await CaptureRepository.get(session, capture_id)
        if record is None:
            raise NotFoundError("capture", capture_id)
        if record.status == "capturing":
            raise OnyxError(
                "CAPTURE_IN_PROGRESS",
                "Stop the capture before querying the dissected packet table.",
                http_status=409,
            )

        cleaned_filter = validate_display_filter(display_filter) if display_filter else ""
        if not cleaned_filter and record.parquet_path:
            parquet_file = Path(record.parquet_path)
            if await asyncio.to_thread(parquet_file.is_file):
                rows, total = await asyncio.to_thread(
                    read_packets_parquet,
                    parquet_file,
                    offset=offset,
                    limit=limit,
                )
                return {
                    "capture_id": capture_id,
                    "offset": offset,
                    "limit": limit,
                    "total": total,
                    "filtered": False,
                    "display_filter": "",
                    "source": "parquet_cache",
                    "packets": rows,
                }

        source_paths = self._resolve_segment_paths(record)
        combined = await asyncio.to_thread(
            prepare_combined_capture,
            source_paths,
            self.derived_root,
            capture_id,
        )
        rows = await asyncio.to_thread(
            extract_packets_tshark,
            combined,
            tshark_bin=self.settings.tshark_binary,
            display_filter=cleaned_filter,
            node_directory=list(record.tor_node_directory or []),
        )
        total = len(rows)
        sliced = rows[offset : offset + limit]
        return {
            "capture_id": capture_id,
            "offset": offset,
            "limit": limit,
            "total": total,
            "filtered": bool(cleaned_filter),
            "display_filter": cleaned_filter,
            "source": "tshark_filter" if cleaned_filter else "tshark_direct",
            "packets": sliced,
        }

    async def get_timeline(self, capture_id: str) -> dict[str, Any]:
        """Align capture throughput bins with Tor and emulation events on the shared host clock."""
        async with self.db.read_session() as session:
            record = await CaptureRepository.get(session, capture_id)
        if record is None:
            raise NotFoundError("capture", capture_id)

        summary = await self.get_summary(capture_id)
        volume_bins = list(summary.get("volume_bins") or [])

        window_start = record.wall_start
        window_end = record.wall_end
        if window_start is None and summary.get("first_epoch") is not None:
            window_start = datetime.fromtimestamp(float(summary["first_epoch"]), tz=UTC)
        if window_end is None and summary.get("last_epoch") is not None:
            window_end = datetime.fromtimestamp(float(summary["last_epoch"]), tz=UTC)

        overlay_events: list[dict[str, Any]] = []
        if window_start is not None and window_end is not None and record.source == "live":
            pad_start = window_start - timedelta(seconds=5)
            pad_end = window_end + timedelta(seconds=5)
            async with self.db.read_session() as session:
                stmt = (
                    select(EventRecord)
                    .where(
                        EventRecord.timestamp >= pad_start,
                        EventRecord.timestamp <= pad_end,
                        EventRecord.category.in_(["tor", "emulation", "capture"]),
                    )
                    .order_by(EventRecord.seq.asc())
                    .limit(300)
                )
                result = await session.execute(stmt)
                for ev in result.scalars().all():
                    subj = ev.subject or {}
                    if record.deployment_id and subj.get("deployment_id") not in (None, record.deployment_id):
                        continue
                    overlay_events.append(
                        {
                            "seq": ev.seq,
                            "event_id": ev.event_id,
                            "event_type": ev.event_type,
                            "category": ev.category,
                            "severity": ev.severity,
                            "mode": ev.mode,
                            "timestamp": ev.timestamp.isoformat(),
                            "mono_ns": ev.mono_ns,
                            "subject": subj,
                            "payload": ev.payload,
                        }
                    )

        return {
            "capture_id": capture_id,
            "deployment_id": record.deployment_id,
            "vantage": record.vantage,
            "bin_width_s": summary.get("volume_bin_width_s", 1.0),
            "wall_start": window_start.isoformat() if window_start else None,
            "wall_end": window_end.isoformat() if window_end else None,
            "mono_start": record.mono_start,
            "mono_end": record.mono_end,
            "host_clock_synchronized": record.source == "live",
            "sync_note": (
                "All lab namespaces share the host kernel CLOCK_MONOTONIC/CLOCK_REALTIME clock; "
                "capture bins, Tor control events, and emulation markers align to host clock resolution "
                "(a lab advantage real adversaries lack)."
                if record.source == "live"
                else (
                    "Imported PCAP/PCAPNG timestamps are from the source file; "
                    "not aligned to a live lab run."
                )
            ),
            "volume_bins": volume_bins,
            "overlay_events": overlay_events,
        }

    async def prepare_download(
        self,
        capture_id: str,
        target_format: Literal["pcap", "pcapng"],
    ) -> tuple[Path, str, str, str]:
        """Export capture as `pcapng` or `pcap` (via `editcap -F pcap`) and return path & SHA-256."""
        async with self.db.read_session() as session:
            record = await CaptureRepository.get(session, capture_id)
        if record is None:
            raise NotFoundError("capture", capture_id)
        if record.status == "capturing":
            raise OnyxError(
                "CAPTURE_IN_PROGRESS",
                "Stop the capture before exporting or downloading it.",
                http_status=409,
            )

        source_paths = self._resolve_segment_paths(record)
        export_dir = self.derived_root / "exports"
        export_path = export_dir / f"{capture_id}.{target_format}"
        await asyncio.to_thread(
            export_capture_file,
            source_paths,
            target_format,
            export_path,
        )
        digest = await asyncio.to_thread(sha256_file, export_path)
        media_type = (
            "application/vnd.tcpdump.pcap"
            if target_format == "pcap"
            else "application/x-pcapng"
        )
        download_name = f"{capture_id}.{target_format}"
        return export_path, download_name, digest, media_type

    async def delete_capture(self, capture_id: str, *, actor: str = "operator") -> dict[str, Any]:
        """Stop (if running) and permanently remove a capture, its files, and derived Parquet cache."""
        async with self.db.read_session() as session:
            record = await CaptureRepository.get(session, capture_id)
        if record is None:
            raise NotFoundError("capture", capture_id)

        if record.status == "capturing":
            await self.stop_capture(capture_id, actor=actor)

        # Remove capture files and derived artefacts safely under managed directories
        cap_dir = (self.capture_root / capture_id).resolve()
        if cap_dir.is_dir():
            with contextlib.suppress(OSError):
                shutil.rmtree(cap_dir)
        for derived_file in (
            self.derived_root / f"{capture_id}.parquet",
            self.derived_root / f"{capture_id}_merged.pcapng",
            self.derived_root / "exports" / f"{capture_id}.pcap",
            self.derived_root / "exports" / f"{capture_id}.pcapng",
        ):
            with contextlib.suppress(OSError):
                derived_file.unlink(missing_ok=True)

        async with self.db.write_session() as session:
            await CaptureRepository.delete(session, capture_id)
            await AuditRepository.record(
                session,
                actor=actor,
                action="capture.delete",
                target=capture_id,
                outcome="ok",
                details={"source": record.source, "vantage": record.vantage},
            )
        return {"capture_id": capture_id, "deleted": True}

    async def stop_all_active(self, *, actor: str = "system") -> int:
        """Stop all currently running live captures (called on Emergency Stop and shutdown)."""
        active_ids = list(self._monitors.keys())
        stopped = 0
        for cid in active_ids:
            try:
                await self.stop_capture(cid, actor=actor)
                stopped += 1
            except Exception as exc:
                logger.warning("capture_stop_all_item_failed", capture_id=cid, error=str(exc))
        return stopped

    def serialize_record(self, rec: CaptureRecord) -> dict[str, Any]:
        return {
            "id": rec.id,
            "deployment_id": rec.deployment_id,
            "run_id": rec.run_id,
            "phase": rec.phase,
            "node_id": rec.node_id,
            "node_name": rec.node_name,
            "node_ip": rec.node_ip,
            "netns": rec.netns,
            "interface": rec.interface,
            "vantage": rec.vantage,
            "source": rec.source,
            "mode": Mode.REAL if rec.source == "live" else Mode.INFERRED,
            "bpf_filter": rec.bpf_filter,
            "snaplen": rec.snaplen,
            "max_bytes": rec.max_bytes,
            "max_seconds": rec.max_seconds,
            "rotate_bytes": rec.rotate_bytes,
            "ring_files": rec.ring_files,
            "format": rec.format,
            "size_bytes": rec.size_bytes,
            "packets": rec.packets,
            "wire_bytes": rec.wire_bytes,
            "sha256": rec.sha256,
            "ring_paths": list(rec.ring_paths or []),
            "parquet_cached": bool(rec.parquet_path and Path(rec.parquet_path).is_file()),
            "wall_start": rec.wall_start,
            "wall_end": rec.wall_end,
            "mono_start": rec.mono_start,
            "mono_end": rec.mono_end,
            "status": rec.status,
            "conditions_emulated": rec.conditions_emulated,
            "offloads_disabled": rec.offloads_disabled,
            "original_filename": rec.original_filename,
            "error": rec.error,
            "created_at": rec.created_at,
            "updated_at": rec.updated_at,
        }
