"""Research Engine orchestration service (Phase 11).

Coordinates asynchronous analysis jobs across:
  - `statistics`: descriptive statistics, correlation, time-series CUSUM/EWMA, Wilson stability, recovery
  - `correlation`: S17 traffic correlation (real S17 datasets, entry/exit captures, or benchmark)
  - `fingerprinting`: S20 website fingerprinting pipeline (strict session split, zero-leakage, baselines)
  - `anomaly`: S28 anomaly detection (Rolling Z-score, EWMA control charts, baseline-only Isolation Forest)
  - `comparison`: multi-metric & capture-to-capture distribution comparison with Holm-Bonferroni correction

Enforces:
  - `ANALYTICS_WRITER` strict `Mode.INFERRED` provenance on all persisted results
  - `VisibilityContext` enforcement when `adversary_profile_id` is supplied (raises 403 on violation)
  - SHA-256 input hashing of every consumed capture, dataset manifest, and inline payload
  - Deterministic reproducibility (`reproduce_result`) with stored environment & library versions
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import platform
import sys
from pathlib import Path
from typing import Any, Literal

import numpy as np
import scipy
import sklearn
from sqlalchemy import desc, select

from app.attacks.adversary import VisibilityContext
from app.attacks.service import AttackService
from app.capture.pcap import sha256_file
from app.capture.service import CaptureService
from app.capture.tshark import extract_packets_tshark, read_packets_parquet
from app.core.config import Settings
from app.core.errors import NotFoundError, OnyxError
from app.core.event_types import EventSeverity, SubjectRef
from app.core.events import EventBus, generate_prefixed_id
from app.core.logging import get_logger
from app.core.provenance import ANALYTICS_WRITER, Mode
from app.database.engine import DatabaseManager
from app.database.models import (
    AnalysisJobRecord,
    AnalysisResultRecord,
    AttackRecord,
    CaptureRecord,
    CircuitRecord,
    MeasurementRecord,
)
from app.database.repositories.captures import CaptureRepository
from app.database.repositories.research import ResearchRepository
from app.database.repositories.system import AuditRepository
from app.infrastructure.tor.manager import TorDeploymentManager
from app.research.anomaly_detection import (
    generate_synthetic_anomaly_windows,
    run_anomaly_detection,
)
from app.research.comparison import (
    extract_capture_feature_distributions,
    run_multi_metric_comparison,
)
from app.research.correlation import (
    extract_binned_series_from_packets,
    generate_synthetic_correlation_benchmark,
    run_correlation_analysis,
)
from app.research.fingerprinting import (
    VisitSessionTrace,
    run_fingerprinting_pipeline,
    slice_sessions_from_s20_manifest,
)
from app.research.statistics import (
    cusum_changepoints,
    descriptive_stats,
    ewma_series,
    normalized_cross_correlation,
    pearson_with_ci,
    rolling_stats,
    spearman_with_ci,
    wilson_score_ci,
)

logger = get_logger(__name__)

AnalysisKind = Literal["statistics", "correlation", "fingerprinting", "anomaly", "comparison"]


def _sha256_json(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _runtime_environment() -> dict[str, Any]:
    return {
        "python": platform.python_version(),
        "python_executable": sys.executable,
        "platform": platform.platform(),
        "numpy": np.__version__,
        "scipy": scipy.__version__,
        "scikit_learn": sklearn.__version__,
    }


def _file_exists(path_str: str | None) -> bool:
    return bool(path_str and Path(path_str).is_file())


def _read_contained_manifest(manifest_path_str: str, datasets_root: Path) -> tuple[Path, bytes]:
    manifest_path = Path(manifest_path_str).resolve()
    root_resolved = datasets_root.resolve()
    try:
        manifest_path.relative_to(root_resolved)
    except ValueError as exc:
        raise OnyxError(
            "INVALID_DATASET_PATH",
            f"Dataset manifest path '{manifest_path}' is outside ONYX datasets directory.",
            http_status=403,
        ) from exc
    if not manifest_path.is_file():
        raise OnyxError(
            "DATASET_MANIFEST_MISSING",
            f"Dataset manifest file '{manifest_path}' not found on disk.",
            http_status=404,
        )
    return manifest_path, manifest_path.read_bytes()


def _compute_manifest_hash(
    *,
    kind: str,
    inputs: list[dict[str, Any]],
    params: dict[str, Any],
    seed: int,
) -> str:
    return _sha256_json(
        {
            "kind": kind,
            "inputs": sorted(
                inputs, key=lambda x: (str(x.get("kind")), str(x.get("ref_id")), str(x.get("sha256")))
            ),
            "params": params,
            "seed": seed,
        }
    )


class ResearchService:
    """Orchestrates Phase 11 analysis jobs, dataset discovery, visibility checks, and reproduction."""

    def __init__(
        self,
        *,
        settings: Settings,
        db: DatabaseManager,
        bus: EventBus,
        tor_manager: TorDeploymentManager,
        capture_service: CaptureService,
        attack_service: AttackService,
    ) -> None:
        self.settings = settings
        self.db = db
        self.bus = bus
        self.tor_manager = tor_manager
        self.capture = capture_service
        self.attacks = attack_service
        self._tasks: dict[str, asyncio.Task[None]] = {}

    async def cancel_all_tasks(self) -> int:
        count = 0
        for job_id, task in list(self._tasks.items()):
            if not task.done():
                task.cancel()
                count += 1
            self._tasks.pop(job_id, None)
        return count

    # ------------------------------------------------------------------
    # Dataset & Capture Discovery for Traffic Research UI
    # ------------------------------------------------------------------

    async def list_datasets(self) -> dict[str, Any]:
        """List available S17-S20 dataset manifests and stored captures for analysis selection."""
        datasets: list[dict[str, Any]] = []
        async with self.db.read_session() as session:
            stmt = (
                select(AttackRecord)
                .where(AttackRecord.kind == "traffic_collection", AttackRecord.status == "completed")
                .order_by(desc(AttackRecord.created_at))
                .limit(100)
            )
            res = await session.execute(stmt)
            attack_rows = list(res.scalars().all())
            capture_rows = await CaptureRepository.list_captures(session, limit=100)

        for atk in attack_rows:
            obs = atk.observations or {}
            meas = atk.measurements or {}
            manifest_path = str(obs.get("dataset_manifest_path") or "")
            manifest_sha = str(obs.get("dataset_manifest_sha256") or "")
            exists = await asyncio.to_thread(_file_exists, manifest_path)
            datasets.append(
                {
                    "attack_id": atk.id,
                    "scenario_id": atk.scenario_id,
                    "name": atk.name,
                    "deployment_id": atk.deployment_id,
                    "adversary_profile_id": atk.adversary_profile_id,
                    "manifest_path": manifest_path,
                    "manifest_sha256": manifest_sha,
                    "manifest_exists": exists,
                    "captures_count": int(meas.get("captures_collected") or 0),
                    "sessions_count": int(meas.get("ground_truth_sessions") or 0),
                    "successful_sessions": int(meas.get("successful_sessions") or 0),
                    "total_packets": int(meas.get("total_packets") or 0),
                    "created_at": atk.created_at.isoformat(),
                }
            )

        captures_summary: list[dict[str, Any]] = []
        for cap in capture_rows:
            if cap.status not in ("completed", "stopped", "imported", "limit_reached"):
                continue
            captures_summary.append(
                {
                    "capture_id": cap.id,
                    "deployment_id": cap.deployment_id,
                    "node_id": cap.node_id,
                    "node_name": cap.node_name,
                    "vantage": cap.vantage,
                    "source": cap.source,
                    "packets": cap.packets,
                    "wire_bytes": cap.wire_bytes,
                    "sha256": cap.sha256,
                    "has_parquet": await asyncio.to_thread(_file_exists, cap.parquet_path),
                    "created_at": cap.created_at.isoformat(),
                }
            )

        return {
            "datasets": datasets,
            "captures": captures_summary,
            "datasets_count": len(datasets),
            "captures_count": len(captures_summary),
        }

    # ------------------------------------------------------------------
    # Visibility & Input Loading Helpers
    # ------------------------------------------------------------------

    async def _build_visibility_context(
        self,
        *,
        adversary_profile_id: str | None,
        deployment_id: str | None,
    ) -> VisibilityContext | None:
        if not adversary_profile_id:
            return None
        profile = await self.attacks.get_profile(adversary_profile_id)
        return self.attacks.build_visibility_context(profile, deployment_id=deployment_id)

    async def _load_capture_with_packets(
        self,
        capture_id: str,
        *,
        vctx: VisibilityContext | None = None,
        max_packets: int = 50_000,
    ) -> tuple[CaptureRecord, list[dict[str, Any]], dict[str, Any]]:
        async with self.db.read_session() as session:
            cap = await CaptureRepository.get(session, capture_id)
        if cap is None:
            raise NotFoundError("capture", capture_id)

        if vctx is not None:
            vctx.assert_capture_allowed(
                capture_id=cap.id,
                node_id=cap.node_id,
                node_name=cap.node_name,
                vantage=cap.vantage,
            )

        pcap_path = Path(cap.path)
        sha = cap.sha256
        pcap_exists = await asyncio.to_thread(_file_exists, cap.path)
        if not sha and pcap_exists:
            sha = await asyncio.to_thread(sha256_file, pcap_path)
        if not sha:
            sha = _sha256_json({"capture_id": cap.id, "packets": cap.packets})

        packets: list[dict[str, Any]] = []
        parquet_exists = await asyncio.to_thread(_file_exists, cap.parquet_path)
        if cap.parquet_path and parquet_exists:
            packets, _ = await asyncio.to_thread(
                read_packets_parquet, Path(cap.parquet_path), offset=0, limit=max_packets
            )
        elif pcap_exists:
            packets = await asyncio.to_thread(
                extract_packets_tshark,
                pcap_path,
                tshark_bin=self.settings.tshark_binary,
                node_directory=cap.tor_node_directory or [],
            )
            packets = packets[:max_packets]
        else:
            raise OnyxError(
                "CAPTURE_FILE_MISSING",
                f"Neither Parquet cache nor PCAP file exists on disk for capture '{capture_id}'.",
                http_status=404,
            )

        input_entry = {
            "kind": "capture",
            "ref_id": cap.id,
            "label": f"{cap.node_name or cap.node_id or 'imported'} ({cap.vantage})",
            "path": str(cap.path),
            "sha256": sha,
            "vantage": cap.vantage,
            "packets": len(packets),
        }
        return cap, packets, input_entry

    async def _load_dataset_manifest(
        self,
        attack_id: str,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        async with self.db.read_session() as session:
            atk = await session.get(AttackRecord, attack_id)
        if atk is None:
            raise NotFoundError("attack_dataset", attack_id)
        obs = atk.observations or {}
        manifest_path_str = str(obs.get("dataset_manifest_path") or "")
        if not manifest_path_str:
            raise OnyxError(
                "DATASET_MANIFEST_MISSING",
                f"Attack '{attack_id}' does not reference a Phase 9 traffic dataset manifest.",
                http_status=422,
            )
        manifest_path, raw_bytes = await asyncio.to_thread(
            _read_contained_manifest, manifest_path_str, self.attacks.datasets_root
        )
        sha = hashlib.sha256(raw_bytes).hexdigest()
        manifest = json.loads(raw_bytes.decode("utf-8"))
        input_entry = {
            "kind": "dataset_manifest",
            "ref_id": attack_id,
            "label": f"{atk.scenario_id} dataset ({attack_id})",
            "path": str(manifest_path),
            "sha256": sha,
            "scenario_id": atk.scenario_id,
        }
        return manifest, input_entry

    async def _load_deployment_telemetry_windows(
        self,
        *,
        deployment_id: str | None,
        node_id: str | None = None,
        window_s: float = 5.0,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Assemble real per-window telemetry from deployment measurements and circuits for S28."""
        live = self.tor_manager.get_active(deployment_id)
        dep_id = deployment_id or (live.deployment_id if live else None)
        if not dep_id:
            raise OnyxError(
                "NO_ACTIVE_DEPLOYMENT",
                "Live deployment anomaly detection requires a deployment_id or an active deployment.",
                http_status=409,
            )

        async with self.db.read_session() as session:
            m_stmt = (
                select(MeasurementRecord)
                .where(MeasurementRecord.deployment_id == dep_id)
                .order_by(MeasurementRecord.ts)
                .limit(5000)
            )
            m_rows = list((await session.execute(m_stmt)).scalars().all())
            c_stmt = (
                select(CircuitRecord)
                .where(CircuitRecord.deployment_id == dep_id)
                .order_by(CircuitRecord.created_at)
                .limit(2000)
            )
            c_rows = list((await session.execute(c_stmt)).scalars().all())

        # Bucket measurements & circuit events into uniform windows
        all_ts: list[float] = [m.ts.timestamp() for m in m_rows] + [c.created_at.timestamp() for c in c_rows]
        if not all_ts:
            raise OnyxError(
                "INSUFFICIENT_TELEMETRY",
                f"Deployment '{dep_id}' has no measurements or circuit records yet for S28 analysis.",
                http_status=422,
            )

        t0 = min(all_ts)
        t1 = max(all_ts)
        w_s = max(1.0, float(window_s))
        n_win = max(6, min(200, int((t1 - t0) / w_s) + 1))

        buckets: list[dict[str, Any]] = [
            {
                "window_index": i,
                "ts_s": round(i * w_s, 3),
                "phase": "baseline" if i < max(3, n_win // 3) else "monitor",
                "is_attack": None,
                "features": {
                    "circuit_count": 0.0,
                    "circuit_failures": 0.0,
                    "circuit_failure_rate": 0.0,
                    "bytes_total": 0.0,
                    "rtt_ms_mean": 0.0,
                },
                "_rtt_vals": [],
            }
            for i in range(n_win)
        ]

        for c in c_rows:
            if node_id:
                hop_ids = [str(h.get("node_id") or "") for h in (c.path or [])]
                if c.controller_node_id != node_id and node_id not in hop_ids:
                    continue
            idx = min(n_win - 1, max(0, int((c.created_at.timestamp() - t0) / w_s)))
            b = buckets[idx]
            b["features"]["circuit_count"] += 1.0
            if c.status == "FAILED":
                b["features"]["circuit_failures"] += 1.0
            b["features"]["bytes_total"] += float((c.bytes_read or 0) + (c.bytes_written or 0))

        for m in m_rows:
            if node_id and str((m.subject or {}).get("node_id") or "") != node_id:
                continue
            idx = min(n_win - 1, max(0, int((m.ts.timestamp() - t0) / w_s)))
            b = buckets[idx]
            if "rtt" in m.metric or "ttfb" in m.metric:
                b["_rtt_vals"].append(float(m.value))
            elif "bytes" in m.metric or "throughput" in m.metric:
                b["features"]["bytes_total"] += float(m.value)

        windows: list[dict[str, Any]] = []
        for b in buckets:
            cc = b["features"]["circuit_count"]
            cf = b["features"]["circuit_failures"]
            b["features"]["circuit_failure_rate"] = round(cf / cc, 6) if cc > 0 else 0.0
            rtts = b.pop("_rtt_vals")
            b["features"]["rtt_ms_mean"] = round(float(np.mean(rtts)), 4) if rtts else 0.0
            windows.append(b)

        input_entry = {
            "kind": "deployment_telemetry",
            "ref_id": dep_id,
            "label": f"Deployment telemetry ({dep_id}, {n_win} windows)",
            "path": None,
            "sha256": _sha256_json(windows),
            "node_id": node_id,
            "window_s": w_s,
        }
        return windows, input_entry

    # ------------------------------------------------------------------
    # Prepare & Validate Inputs Synchronously Before Queueing Job
    # ------------------------------------------------------------------

    async def _prepare_job_execution(
        self,
        *,
        kind: AnalysisKind,
        params: dict[str, Any],
        seed: int,
        deployment_id: str | None,
        adversary_profile_id: str | None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Validate inputs, enforce VisibilityContext, load artefacts, and return `(inputs, payload)`."""
        vctx = await self._build_visibility_context(
            adversary_profile_id=adversary_profile_id,
            deployment_id=deployment_id,
        )

        if kind == "statistics":
            inputs: list[dict[str, Any]] = []
            series_x = params.get("values") or params.get("series_x")
            series_y = params.get("series_y")
            capture_id = params.get("capture_id")
            if capture_id:
                _cap, pkts, cap_in = await self._load_capture_with_packets(str(capture_id), vctx=vctx)
                inputs.append(cap_in)
                dists = extract_capture_feature_distributions(pkts)
                field_name = str(params.get("capture_field") or "ip_len_bytes")
                series_x = dists.get(field_name) or dists["ip_len_bytes"]
            else:
                if not isinstance(series_x, list) or len(series_x) == 0:
                    raise OnyxError(
                        "INVALID_ANALYSIS_INPUT",
                        "Statistics job requires 'values'/'series_x' (non-empty list) or 'capture_id'.",
                        http_status=422,
                    )
                inputs.append(
                    {
                        "kind": "inline_series",
                        "ref_id": "series_x",
                        "label": f"Inline series ({len(series_x)} samples)",
                        "path": None,
                        "sha256": _sha256_json({"x": series_x, "y": series_y}),
                    }
                )
            return inputs, {"series_x": series_x, "series_y": series_y, "params": params, "seed": seed}

        if kind == "correlation":
            inputs = []
            bin_ms = float(params.get("bin_ms", 100.0))
            lag_window_ms = float(params.get("lag_window_ms", 2000.0))
            methods = list(params.get("methods") or ["pearson", "spearman", "xcorr"])
            dataset_attack_id = params.get("dataset_attack_id")
            entry_capture_id = params.get("entry_capture_id")
            exit_capture_id = params.get("exit_capture_id")
            use_synthetic = bool(params.get("synthetic_benchmark", False))
            direct_entry = params.get("entry_flows")
            direct_exit = params.get("exit_flows")

            if dataset_attack_id:
                manifest, man_in = await self._load_dataset_manifest(str(dataset_attack_id))
                inputs.append(man_in)
                vis_caps = manifest.get("adversary_visible_captures") or []
                entry_meta = next(
                    (c for c in vis_caps if c.get("vantage") in ("client_uplink", "relay_interfaces")), None
                )
                exit_meta = next(
                    (c for c in vis_caps if c.get("vantage") in ("server_uplink", "exit_egress")), None
                )
                if entry_meta is None or exit_meta is None:
                    raise OnyxError(
                        "CORRELATION_CAPTURES_MISSING",
                        f"Dataset '{dataset_attack_id}' must include both entry and exit captures.",
                        http_status=422,
                    )
                e_cap, e_pkts, e_in = await self._load_capture_with_packets(
                    str(entry_meta["capture_id"]), vctx=vctx
                )
                x_cap, x_pkts, x_in = await self._load_capture_with_packets(
                    str(exit_meta["capture_id"]), vctx=vctx
                )
                inputs.extend([e_in, x_in])

                # Enforce ground-truth access ONLY for evaluation step
                if vctx is not None:
                    vctx.assert_ground_truth_access(step="evaluation")

                gt_rows = manifest.get("evaluation_only_ground_truth") or []
                entry_flows: list[dict[str, Any]] = []
                exit_flows: list[dict[str, Any]] = []
                gt_pairs: list[tuple[str, str]] = []

                # Slice per ground-truth flow window if multiple flows exist, plus whole-capture pair
                if (
                    len(gt_rows) >= 2
                    and e_cap.wall_start is not None
                    and e_cap.mono_start is not None
                    and x_cap.wall_start is not None
                    and x_cap.mono_start is not None
                ):
                    e_wall = e_cap.wall_start.timestamp()
                    e_mono = int(e_cap.mono_start)
                    x_wall = x_cap.wall_start.timestamp()
                    x_mono = int(x_cap.mono_start)
                    for idx, row in enumerate(gt_rows, start=1):
                        t0m = row.get("start_mono_ns")
                        t1m = row.get("end_mono_ns")
                        if t0m is None or t1m is None:
                            continue
                        e_t0 = e_wall + (int(t0m) - e_mono) / 1e9 - 0.1
                        e_t1 = e_wall + (int(t1m) - e_mono) / 1e9 + 0.3
                        x_t0 = x_wall + (int(t0m) - x_mono) / 1e9 - 0.1
                        x_t1 = x_wall + (int(t1m) - x_mono) / 1e9 + 0.3
                        _, e_vals = extract_binned_series_from_packets(
                            e_pkts, bin_ms=bin_ms, t_start=e_t0, t_end=e_t1
                        )
                        _, x_vals = extract_binned_series_from_packets(
                            x_pkts, bin_ms=bin_ms, t_start=x_t0, t_end=x_t1
                        )
                        if len(e_vals) >= 4 and len(x_vals) >= 4:
                            m_len = min(len(e_vals), len(x_vals))
                            eid = f"entry_flow_{idx:02d}"
                            xid = f"exit_flow_{idx:02d}"
                            entry_flows.append({"flow_id": eid, "values": e_vals[:m_len]})
                            exit_flows.append({"flow_id": xid, "values": x_vals[:m_len]})
                            gt_pairs.append((eid, xid))

                if not entry_flows:
                    all_t = [
                        float(p["time_epoch"]) for p in (e_pkts + x_pkts) if p.get("time_epoch") is not None
                    ]
                    t0 = min(all_t) if all_t else 0.0
                    t1 = max(all_t) if all_t else 1.0
                    _, e_vals = extract_binned_series_from_packets(
                        e_pkts, bin_ms=bin_ms, t_start=t0, t_end=t1
                    )
                    _, x_vals = extract_binned_series_from_packets(
                        x_pkts, bin_ms=bin_ms, t_start=t0, t_end=t1
                    )
                    entry_flows = [{"flow_id": f"entry_{e_cap.id}", "values": e_vals}]
                    exit_flows = [{"flow_id": f"exit_{x_cap.id}", "values": x_vals}]
                    gt_pairs = [(entry_flows[0]["flow_id"], exit_flows[0]["flow_id"])]

                return inputs, {
                    "entry_flows": entry_flows,
                    "exit_flows": exit_flows,
                    "ground_truth_pairs": gt_pairs,
                    "bin_ms": bin_ms,
                    "lag_window_ms": lag_window_ms,
                    "methods": methods,
                    "concurrent_flows_for_base_rate": params.get("concurrent_flows_for_base_rate"),
                    "seed": seed,
                    "input_source": "real_s17_dataset",
                    "extra_metadata": {"dataset_attack_id": dataset_attack_id},
                }

            if entry_capture_id and exit_capture_id:
                e_cap, e_pkts, e_in = await self._load_capture_with_packets(str(entry_capture_id), vctx=vctx)
                x_cap, x_pkts, x_in = await self._load_capture_with_packets(str(exit_capture_id), vctx=vctx)
                inputs.extend([e_in, x_in])
                all_t = [float(p["time_epoch"]) for p in (e_pkts + x_pkts) if p.get("time_epoch") is not None]
                t0 = min(all_t) if all_t else 0.0
                t1 = max(all_t) if all_t else 1.0
                _, e_vals = extract_binned_series_from_packets(e_pkts, bin_ms=bin_ms, t_start=t0, t_end=t1)
                _, x_vals = extract_binned_series_from_packets(x_pkts, bin_ms=bin_ms, t_start=t0, t_end=t1)
                eid = f"entry_{e_cap.id}"
                xid = f"exit_{x_cap.id}"
                return inputs, {
                    "entry_flows": [{"flow_id": eid, "values": e_vals}],
                    "exit_flows": [{"flow_id": xid, "values": x_vals}],
                    "ground_truth_pairs": [(eid, xid)],
                    "bin_ms": bin_ms,
                    "lag_window_ms": lag_window_ms,
                    "methods": methods,
                    "concurrent_flows_for_base_rate": params.get("concurrent_flows_for_base_rate"),
                    "seed": seed,
                    "input_source": "real_capture_pair",
                    "extra_metadata": {
                        "entry_capture_id": entry_capture_id,
                        "exit_capture_id": exit_capture_id,
                    },
                }

            if (
                isinstance(direct_entry, list)
                and isinstance(direct_exit, list)
                and direct_entry
                and direct_exit
            ):
                gt_raw = params.get("ground_truth_pairs") or []
                gt_pairs = [
                    (str(p[0]), str(p[1])) for p in gt_raw if isinstance(p, (list, tuple)) and len(p) == 2
                ]
                inputs.append(
                    {
                        "kind": "inline_correlation_flows",
                        "ref_id": "inline_flows",
                        "label": f"{len(direct_entry)} entry x {len(direct_exit)} exit series",
                        "path": None,
                        "sha256": _sha256_json({"entry": direct_entry, "exit": direct_exit, "gt": gt_pairs}),
                    }
                )
                return inputs, {
                    "entry_flows": direct_entry,
                    "exit_flows": direct_exit,
                    "ground_truth_pairs": gt_pairs,
                    "bin_ms": bin_ms,
                    "lag_window_ms": lag_window_ms,
                    "methods": methods,
                    "concurrent_flows_for_base_rate": params.get("concurrent_flows_for_base_rate"),
                    "seed": seed,
                    "input_source": "inline_series",
                    "extra_metadata": {},
                }

            if use_synthetic:
                num_flows = max(2, min(int(params.get("num_flows", 5)), 15))
                duration_s = max(2.0, min(float(params.get("duration_s", 10.0)), 60.0))
                true_lag_ms = float(params.get("true_lag_ms", 300.0))
                noise_std = max(0.0, min(float(params.get("noise_std", 0.25)), 2.0))
                bench = generate_synthetic_correlation_benchmark(
                    num_flows=num_flows,
                    duration_s=duration_s,
                    bin_ms=bin_ms,
                    true_lag_ms=true_lag_ms,
                    noise_std=noise_std,
                    seed=seed,
                )
                inputs.append(
                    {
                        "kind": "synthetic_benchmark",
                        "ref_id": f"synth_corr_seed_{seed}",
                        "label": f"Synthetic known-lag benchmark (lag={true_lag_ms} ms, N={num_flows})",
                        "path": None,
                        "sha256": _sha256_json(bench),
                    }
                )
                return inputs, {
                    "entry_flows": bench["entry_flows"],
                    "exit_flows": bench["exit_flows"],
                    "ground_truth_pairs": bench["ground_truth_pairs"],
                    "bin_ms": bin_ms,
                    "lag_window_ms": lag_window_ms,
                    "methods": methods,
                    "concurrent_flows_for_base_rate": params.get("concurrent_flows_for_base_rate")
                    or num_flows,
                    "seed": seed,
                    "input_source": "synthetic_validation",
                    "extra_metadata": {
                        "true_lag_ms": true_lag_ms,
                        "noise_std": noise_std,
                    },
                }

            raise OnyxError(
                "INVALID_ANALYSIS_INPUT",
                "Correlation job requires 'dataset_attack_id', ('entry_capture_id' + 'exit_capture_id'), "
                "inline 'entry_flows'+'exit_flows', or 'synthetic_benchmark=true'.",
                http_status=422,
            )

        if kind == "fingerprinting":
            inputs = []
            dataset_attack_id = params.get("dataset_attack_id")
            inline_sessions = params.get("sessions")
            sessions: list[VisitSessionTrace] = []

            if dataset_attack_id:
                manifest, man_in = await self._load_dataset_manifest(str(dataset_attack_id))
                inputs.append(man_in)
                vis_caps = manifest.get("adversary_visible_captures") or []
                if not vis_caps:
                    raise OnyxError(
                        "FINGERPRINTING_CAPTURE_MISSING",
                        f"S20 dataset '{dataset_attack_id}' has no recorded client_uplink capture.",
                        http_status=422,
                    )
                cap_rec, pkts, cap_in = await self._load_capture_with_packets(
                    str(vis_caps[0]["capture_id"]), vctx=vctx
                )
                inputs.append(cap_in)
                if vctx is not None:
                    vctx.assert_ground_truth_access(step="evaluation")
                sessions = slice_sessions_from_s20_manifest(
                    manifest=manifest,
                    packets=pkts,
                    capture_wall_start_s=cap_rec.wall_start.timestamp() if cap_rec.wall_start else None,
                    capture_mono_start_ns=cap_rec.mono_start,
                    client_ip=cap_rec.node_ip,
                )
            elif isinstance(inline_sessions, list) and inline_sessions:
                for idx, raw in enumerate(inline_sessions, start=1):
                    sessions.append(
                        VisitSessionTrace(
                            visit_id=str(raw.get("visit_id") or f"v{idx:04d}"),
                            site_id=str(raw.get("site_id") or "site_1"),
                            packets=list(raw.get("packets") or []),
                            monitored=bool(raw.get("monitored", True)),
                        )
                    )
                inputs.append(
                    {
                        "kind": "inline_wf_sessions",
                        "ref_id": "inline_sessions",
                        "label": f"{len(sessions)} inline visit sessions",
                        "path": None,
                        "sha256": _sha256_json(inline_sessions),
                    }
                )
            else:
                raise OnyxError(
                    "INVALID_ANALYSIS_INPUT",
                    "Fingerprinting job requires 'dataset_attack_id' (real S20 dataset) or 'sessions'.",
                    http_status=422,
                )

            if len(sessions) < 4:
                raise OnyxError(
                    "INSUFFICIENT_SESSIONS",
                    f"Fingerprinting requires at least 4 visit sessions (loaded {len(sessions)}).",
                    http_status=422,
                )
            return inputs, {
                "sessions": sessions,
                "feature_set": str(params.get("feature_set") or "combined"),
                "model_kind": str(params.get("model_kind") or "random_forest"),
                "test_size": float(params.get("test_size", 0.3)),
                "cv_folds": int(params.get("cv_folds", 3)),
                "cumul_points": int(params.get("cumul_points", 20)),
                "seed": seed,
                "unmonitored_site_ids": params.get("unmonitored_site_ids"),
                "open_world_base_rates": params.get("open_world_base_rates"),
                "n_estimators": int(params.get("n_estimators", 100)),
                "knn_neighbors": int(params.get("knn_neighbors", 3)),
            }

        if kind == "anomaly":
            inputs = []
            inline_windows = params.get("windows")
            use_synthetic = bool(params.get("synthetic_benchmark", False))
            input_source = "real_telemetry"

            if isinstance(inline_windows, list) and inline_windows:
                windows = inline_windows
                input_source = "inline_windows"
                inputs.append(
                    {
                        "kind": "inline_anomaly_windows",
                        "ref_id": "inline_windows",
                        "label": f"{len(windows)} telemetry windows",
                        "path": None,
                        "sha256": _sha256_json(windows),
                    }
                )
            elif use_synthetic:
                windows = generate_synthetic_anomaly_windows(
                    baseline_windows=max(8, min(int(params.get("baseline_windows", 24)), 120)),
                    attack_windows=max(3, min(int(params.get("attack_windows", 12)), 80)),
                    post_windows=max(3, min(int(params.get("post_windows", 12)), 80)),
                    window_s=float(params.get("window_s", 5.0)),
                    attack_shift_sigma=float(params.get("attack_shift_sigma", 4.5)),
                    seed=seed,
                )
                input_source = "synthetic_validation"
                inputs.append(
                    {
                        "kind": "synthetic_anomaly_benchmark",
                        "ref_id": f"synth_anom_seed_{seed}",
                        "label": f"Synthetic S28 anomaly benchmark ({len(windows)} windows)",
                        "path": None,
                        "sha256": _sha256_json(windows),
                    }
                )
            else:
                windows, dep_in = await self._load_deployment_telemetry_windows(
                    deployment_id=deployment_id,
                    node_id=params.get("node_id"),
                    window_s=float(params.get("window_s", 5.0)),
                )
                inputs.append(dep_in)

            return inputs, {
                "windows": windows,
                "feature_keys": params.get("feature_keys"),
                "baseline_count": params.get("baseline_count"),
                "z_threshold": float(params.get("z_threshold", 3.0)),
                "rolling_window": int(params.get("rolling_window", 5)),
                "ewma_alpha": float(params.get("ewma_alpha", 0.3)),
                "ewma_sigma_L": float(params.get("ewma_sigma_L", 3.0)),
                "enable_isolation_forest": bool(params.get("enable_isolation_forest", True)),
                "if_contamination": float(params.get("if_contamination", 0.05)),
                "seed": seed,
                "input_source": input_source,
                "deployment_id": deployment_id,
                "node_id": params.get("node_id"),
            }

        if kind == "comparison":
            inputs = []
            cap_a_id = params.get("capture_a_id")
            cap_b_id = params.get("capture_b_id")
            metrics_a = params.get("metrics_a")
            metrics_b = params.get("metrics_b")

            if cap_a_id and cap_b_id:
                cap_a, pkts_a, in_a = await self._load_capture_with_packets(str(cap_a_id), vctx=vctx)
                cap_b, pkts_b, in_b = await self._load_capture_with_packets(str(cap_b_id), vctx=vctx)
                inputs.extend([in_a, in_b])
                burst_gap_ms = float(params.get("burst_gap_ms", 50.0))
                dists_a = extract_capture_feature_distributions(pkts_a, burst_gap_ms=burst_gap_ms)
                dists_b = extract_capture_feature_distributions(pkts_b, burst_gap_ms=burst_gap_ms)
                units = {
                    "ip_len_bytes": "bytes",
                    "tcp_len_bytes": "bytes",
                    "tls_record_length_bytes": "bytes",
                    "iat_ms": "ms",
                    "burst_bytes": "bytes",
                }
                return inputs, {
                    "group_a_label": str(
                        params.get("group_a_label") or f"{cap_a.node_name or cap_a.id} ({cap_a.vantage})"
                    ),
                    "group_b_label": str(
                        params.get("group_b_label") or f"{cap_b.node_name or cap_b.id} ({cap_b.vantage})"
                    ),
                    "metrics_a": dists_a,
                    "metrics_b": dists_b,
                    "units": units,
                    "alpha": float(params.get("alpha", 0.05)),
                    "seed": seed,
                    "n_resamples": int(params.get("n_resamples", 1000)),
                    "hypothesis": params.get("hypothesis"),
                }

            if isinstance(metrics_a, dict) and isinstance(metrics_b, dict) and (metrics_a or metrics_b):
                inputs.append(
                    {
                        "kind": "inline_comparison_groups",
                        "ref_id": "inline_groups",
                        "label": (
                            f"{params.get('group_a_label', 'Group A')} vs "
                            f"{params.get('group_b_label', 'Group B')}"
                        ),
                        "path": None,
                        "sha256": _sha256_json({"a": metrics_a, "b": metrics_b}),
                    }
                )
                return inputs, {
                    "group_a_label": str(params.get("group_a_label") or "Baseline"),
                    "group_b_label": str(params.get("group_b_label") or "Treatment"),
                    "metrics_a": metrics_a,
                    "metrics_b": metrics_b,
                    "units": dict(params.get("units") or {}),
                    "alpha": float(params.get("alpha", 0.05)),
                    "seed": seed,
                    "n_resamples": int(params.get("n_resamples", 2000)),
                    "hypothesis": params.get("hypothesis"),
                }

            raise OnyxError(
                "INVALID_ANALYSIS_INPUT",
                "Comparison job requires ('capture_a_id' + 'capture_b_id') or ('metrics_a' + 'metrics_b').",
                http_status=422,
            )

        raise OnyxError("UNSUPPORTED_ANALYSIS_KIND", f"Unknown analysis kind '{kind}'.", http_status=422)

    # ------------------------------------------------------------------
    # Pure Synchronous Compute Dispatch (runs via asyncio.to_thread)
    # ------------------------------------------------------------------

    @staticmethod
    def _compute_sync(kind: AnalysisKind, payload: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        if kind == "statistics":
            sx = payload["series_x"]
            sy = payload.get("series_y")
            p = payload.get("params") or {}
            seed = int(payload["seed"])
            n_resamples = max(200, min(int(p.get("n_resamples", 2000)), 10_000))
            confidence = max(0.5, min(float(p.get("confidence", 0.95)), 0.999))
            desc_x = descriptive_stats(sx, seed=seed, n_resamples=n_resamples, confidence=confidence)
            clean_x = [float(v) for v in sx if v is not None]
            out: dict[str, Any] = {
                "mode": "inferred",
                "descriptive": desc_x,
                "time_series": {
                    "rolling": rolling_stats(clean_x, window=int(p.get("rolling_window", 5))),
                    "ewma": ewma_series(clean_x, alpha=float(p.get("ewma_alpha", 0.3))),
                    "cusum": cusum_changepoints(
                        clean_x,
                        threshold_sigma=float(p.get("cusum_threshold_sigma", 4.0)),
                        drift_sigma=float(p.get("cusum_drift_sigma", 0.5)),
                    ),
                },
            }
            if isinstance(sy, list) and len(sy) >= 3:
                out["descriptive_y"] = descriptive_stats(
                    sy, seed=seed + 17, n_resamples=n_resamples, confidence=confidence
                )
                out["pearson"] = pearson_with_ci(
                    sx, sy, confidence=confidence, seed=seed + 31, n_resamples=min(n_resamples, 1000)
                )
                out["spearman"] = spearman_with_ci(
                    sx, sy, confidence=confidence, seed=seed + 47, n_resamples=min(n_resamples, 500)
                )
                out["xcorr"] = normalized_cross_correlation(
                    sx,
                    sy,
                    max_lag=int(p.get("max_lag", 10)),
                    n_surrogates=int(p.get("n_surrogates", 200)),
                    seed=seed + 61,
                )
            if p.get("wilson_successes") is not None and p.get("wilson_total") is not None:
                out["wilson_stability"] = wilson_score_ci(
                    int(p["wilson_successes"]), int(p["wilson_total"]), confidence=confidence
                )
            lims = [
                (
                    "Statistical summaries describe only the provided laboratory sample and report "
                    "explicit sample size n without silent imputation."
                ),
                "Bootstrap intervals are deterministic for the recorded seed and resample count.",
            ]
            return out, lims

        if kind == "correlation":
            res = run_correlation_analysis(
                entry_flows=payload["entry_flows"],
                exit_flows=payload["exit_flows"],
                ground_truth_pairs=payload["ground_truth_pairs"],
                bin_ms=float(payload["bin_ms"]),
                lag_window_ms=float(payload["lag_window_ms"]),
                methods=list(payload["methods"]),
                concurrent_flows_for_base_rate=payload.get("concurrent_flows_for_base_rate"),
                seed=int(payload["seed"]),
                input_source=str(payload["input_source"]),
                extra_metadata=payload.get("extra_metadata"),
            )
            return res, list(res.get("limitations") or [])

        if kind == "fingerprinting":
            res = run_fingerprinting_pipeline(
                payload["sessions"],
                feature_set=payload["feature_set"],
                model_kind=payload["model_kind"],
                test_size=float(payload["test_size"]),
                cv_folds=int(payload["cv_folds"]),
                cumul_points=int(payload["cumul_points"]),
                seed=int(payload["seed"]),
                unmonitored_site_ids=payload.get("unmonitored_site_ids"),
                open_world_base_rates=payload.get("open_world_base_rates"),
                n_estimators=int(payload["n_estimators"]),
                knn_neighbors=int(payload["knn_neighbors"]),
            )
            return res, list(res.get("limitations") or [])

        if kind == "anomaly":
            res = run_anomaly_detection(
                payload["windows"],
                feature_keys=payload.get("feature_keys"),
                baseline_count=payload.get("baseline_count"),
                z_threshold=float(payload["z_threshold"]),
                rolling_window=int(payload["rolling_window"]),
                ewma_alpha=float(payload["ewma_alpha"]),
                ewma_sigma_L=float(payload["ewma_sigma_L"]),
                enable_isolation_forest=bool(payload["enable_isolation_forest"]),
                if_contamination=float(payload["if_contamination"]),
                seed=int(payload["seed"]),
                input_source=str(payload["input_source"]),
            )
            return res, list(res.get("limitations") or [])

        if kind == "comparison":
            res = run_multi_metric_comparison(
                group_a_label=str(payload["group_a_label"]),
                group_b_label=str(payload["group_b_label"]),
                metrics_a=payload["metrics_a"],
                metrics_b=payload["metrics_b"],
                units=payload.get("units"),
                alpha=float(payload["alpha"]),
                seed=int(payload["seed"]),
                n_resamples=int(payload["n_resamples"]),
                hypothesis=payload.get("hypothesis"),
            )
            return res, list(res.get("limitations") or [])

        raise ValueError(f"Unsupported analysis kind: {kind}")

    # ------------------------------------------------------------------
    # Public Job Lifecycle
    # ------------------------------------------------------------------

    async def submit_job(
        self,
        *,
        kind: AnalysisKind,
        params: dict[str, Any],
        seed: int = 42,
        deployment_id: str | None = None,
        run_id: str | None = None,
        adversary_profile_id: str | None = None,
        actor: str = "operator",
        wait: bool = False,
    ) -> dict[str, Any]:
        """Validate inputs & visibility, persist queued analysis job, and schedule worker execution."""
        # Provenance gate: research engine can ONLY emit Mode.INFERRED results
        ANALYTICS_WRITER.validate(
            Mode.INFERRED,
            source=f"research.{kind}",
            method=f"analysis_job:{kind}",
        )

        inputs, compute_payload = await self._prepare_job_execution(
            kind=kind,
            params=params,
            seed=seed,
            deployment_id=deployment_id,
            adversary_profile_id=adversary_profile_id,
        )
        manifest_sha = _compute_manifest_hash(kind=kind, inputs=inputs, params=params, seed=seed)
        job_id = generate_prefixed_id("ajob")

        async with self.db.write_session() as session:
            rec = await ResearchRepository.create_job(
                session,
                job_id=job_id,
                kind=kind,
                deployment_id=deployment_id,
                run_id=run_id,
                adversary_profile_id=adversary_profile_id,
                inputs=inputs,
                input_manifest_sha256=manifest_sha,
                params=params,
                seed=seed,
            )
            await AuditRepository.record(
                session,
                actor=actor,
                action="research.submit_job",
                target=job_id,
                outcome="ok",
                details={"kind": kind, "seed": seed, "input_manifest_sha256": manifest_sha},
            )
            ev_q = await self.bus.stage_in_tx(
                session,
                event_type="research.analysis_queued",
                payload={
                    "job_id": job_id,
                    "kind": kind,
                    "seed": seed,
                    "input_manifest_sha256": manifest_sha,
                },
                source=f"research.{kind}",
                mode=Mode.INFERRED,
                severity=EventSeverity.INFO,
                subject=SubjectRef(deployment_id=deployment_id, job_id=job_id),
                run_id=run_id,
            )
            serialized = self._serialize_job(rec)
        self.bus.fanout(ev_q)

        task = asyncio.create_task(
            self._run_job_background(
                job_id=job_id,
                kind=kind,
                inputs=inputs,
                manifest_sha=manifest_sha,
                params=params,
                seed=seed,
                compute_payload=compute_payload,
                deployment_id=deployment_id,
                run_id=run_id,
            )
        )
        self._tasks[job_id] = task

        if wait:
            await task
            return await self.get_job(job_id)
        return serialized

    async def _run_job_background(
        self,
        *,
        job_id: str,
        kind: AnalysisKind,
        inputs: list[dict[str, Any]],
        manifest_sha: str,
        params: dict[str, Any],
        seed: int,
        compute_payload: dict[str, Any],
        deployment_id: str | None,
        run_id: str | None,
    ) -> None:
        try:
            async with self.db.write_session() as session:
                await ResearchRepository.mark_running(session, job_id)

            result_body, limitations = await asyncio.to_thread(self._compute_sync, kind, compute_payload)

            # Enforce ANALYTICS_WRITER provenance validation before persisting result
            tag = ANALYTICS_WRITER.validate(
                Mode.INFERRED,
                source=f"research.{kind}",
                method=f"analysis:{kind}",
            )
            result_id = generate_prefixed_id("ares")
            env_info = _runtime_environment()

            extra_events: list[Any] = []
            async with self.db.write_session() as session:
                await ResearchRepository.create_result(
                    session,
                    result_id=result_id,
                    job_id=job_id,
                    kind=kind,
                    mode=tag.mode.value,
                    inputs=inputs,
                    input_manifest_sha256=manifest_sha,
                    params=params,
                    seed=seed,
                    environment=env_info,
                    result=result_body,
                    limitations=limitations,
                )
                await ResearchRepository.mark_completed(session, job_id, result_id=result_id)
                ev_done = await self.bus.stage_in_tx(
                    session,
                    event_type="research.analysis_completed",
                    payload={
                        "job_id": job_id,
                        "result_id": result_id,
                        "kind": kind,
                        "seed": seed,
                        "input_manifest_sha256": manifest_sha,
                    },
                    source=f"research.{kind}",
                    mode=Mode.INFERRED,
                    severity=EventSeverity.INFO,
                    subject=SubjectRef(deployment_id=deployment_id, job_id=job_id),
                    run_id=run_id,
                )
                extra_events.append(ev_done)

                # Emit `defence.anomaly_detected` when S28 anomaly detection flags windows
                if kind == "anomaly":
                    dets = result_body.get("detectors") or {}
                    flagged_total = sum(int((d or {}).get("flagged_count") or 0) for d in dets.values())
                    if flagged_total > 0:
                        ev_anom = await self.bus.stage_in_tx(
                            session,
                            event_type="defence.anomaly_detected",
                            payload={
                                "job_id": job_id,
                                "result_id": result_id,
                                "flagged_detections_total": flagged_total,
                                "detectors": {
                                    k: int((v or {}).get("flagged_count") or 0) for k, v in dets.items()
                                },
                                "input_source": result_body.get("input_source"),
                            },
                            source="research.anomaly_detection",
                            mode=Mode.INFERRED,
                            severity=EventSeverity.WARNING,
                            subject=SubjectRef(
                                deployment_id=deployment_id,
                                node_id=compute_payload.get("node_id"),
                                job_id=job_id,
                            ),
                            run_id=run_id,
                        )
                        extra_events.append(ev_anom)

            for ev in extra_events:
                self.bus.fanout(ev)
        except Exception as exc:
            logger.exception("research_analysis_job_failed", job_id=job_id, kind=kind)
            async with self.db.write_session() as session:
                await ResearchRepository.mark_failed(session, job_id, str(exc))
                ev_fail = await self.bus.stage_in_tx(
                    session,
                    event_type="research.analysis_failed",
                    payload={"job_id": job_id, "kind": kind, "error": str(exc)},
                    source=f"research.{kind}",
                    mode=Mode.INFERRED,
                    severity=EventSeverity.ERROR,
                    subject=SubjectRef(deployment_id=deployment_id, job_id=job_id),
                    run_id=run_id,
                )
            self.bus.fanout(ev_fail)
        finally:
            self._tasks.pop(job_id, None)

    async def get_job(self, job_id: str) -> dict[str, Any]:
        async with self.db.read_session() as session:
            rec = await ResearchRepository.get_job(session, job_id)
        if rec is None:
            raise NotFoundError("analysis_job", job_id)
        return self._serialize_job(rec)

    async def list_jobs(
        self,
        *,
        kind: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        async with self.db.read_session() as session:
            rows = await ResearchRepository.list_jobs(session, kind=kind, status=status, limit=limit)
        return [self._serialize_job(r) for r in rows]

    async def get_result(self, result_id: str) -> dict[str, Any]:
        async with self.db.read_session() as session:
            rec = await ResearchRepository.get_result(session, result_id)
        if rec is None:
            raise NotFoundError("analysis_result", result_id)
        return self._serialize_result(rec)

    async def list_results(
        self,
        *,
        kind: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        async with self.db.read_session() as session:
            rows = await ResearchRepository.list_results(session, kind=kind, limit=limit)
        return [self._serialize_result(r) for r in rows]

    async def reproduce_result(
        self,
        result_id: str,
        *,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Re-execute a stored result from persisted inputs, params, and seed, verifying match."""
        async with self.db.read_session() as session:
            orig_res = await ResearchRepository.get_result(session, result_id)
            if orig_res is None:
                raise NotFoundError("analysis_result", result_id)
            orig_job = await ResearchRepository.get_job(session, orig_res.job_id)

        new_job = await self.submit_job(
            kind=orig_res.kind,  # type: ignore[arg-type]
            params=dict(orig_res.params or {}),
            seed=int(orig_res.seed),
            deployment_id=orig_job.deployment_id if orig_job else None,
            run_id=orig_job.run_id if orig_job else None,
            adversary_profile_id=orig_job.adversary_profile_id if orig_job else None,
            actor=actor,
            wait=True,
        )
        if new_job["status"] != "completed" or not new_job.get("result_id"):
            raise OnyxError(
                "REPRODUCE_FAILED",
                f"Reproduction job failed: {new_job.get('error')}",
                http_status=500,
            )
        repro_res = await self.get_result(str(new_job["result_id"]))
        orig_sha = _sha256_json(orig_res.result)
        repro_sha = _sha256_json(repro_res["result"])
        return {
            "original_result_id": orig_res.id,
            "reproduced_job_id": new_job["id"],
            "reproduced_result_id": repro_res["id"],
            "input_manifest_match": orig_res.input_manifest_sha256 == repro_res["input_manifest_sha256"],
            "result_exact_match": orig_sha == repro_sha,
            "original_input_manifest_sha256": orig_res.input_manifest_sha256,
            "reproduced_input_manifest_sha256": repro_res["input_manifest_sha256"],
            "original_result_sha256": orig_sha,
            "reproduced_result_sha256": repro_sha,
            "reproduced_result": repro_res,
        }

    @staticmethod
    def _serialize_job(rec: AnalysisJobRecord) -> dict[str, Any]:
        return {
            "id": rec.id,
            "kind": rec.kind,
            "status": rec.status,
            "deployment_id": rec.deployment_id,
            "run_id": rec.run_id,
            "adversary_profile_id": rec.adversary_profile_id,
            "inputs": list(rec.inputs or []),
            "input_manifest_sha256": rec.input_manifest_sha256,
            "params": dict(rec.params or {}),
            "seed": rec.seed,
            "result_id": rec.result_id,
            "error": rec.error,
            "created_at": rec.created_at.isoformat(),
            "started_at": rec.started_at.isoformat() if rec.started_at else None,
            "ended_at": rec.ended_at.isoformat() if rec.ended_at else None,
        }

    @staticmethod
    def _serialize_result(rec: AnalysisResultRecord) -> dict[str, Any]:
        return {
            "id": rec.id,
            "job_id": rec.job_id,
            "kind": rec.kind,
            "mode": rec.mode,
            "inputs": list(rec.inputs or []),
            "input_manifest_sha256": rec.input_manifest_sha256,
            "params": dict(rec.params or {}),
            "seed": rec.seed,
            "environment": dict(rec.environment or {}),
            "result": dict(rec.result or {}),
            "limitations": list(rec.limitations or []),
            "created_at": rec.created_at.isoformat(),
        }
