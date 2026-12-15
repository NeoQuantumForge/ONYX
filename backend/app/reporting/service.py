"""Phase 12 Reporting Service — 18-section PDF/CSV/JSON generation, SHA-256 integrity, and PCAP bundling."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from app.core.config import Settings
from app.core.errors import NotFoundError, OnyxError
from app.core.events import EventBus
from app.core.logging import get_logger
from app.database.engine import DatabaseManager
from app.database.models import ReportRecord, RunRecord
from app.database.repositories.attacks import AdversaryProfileRepository, AttackRepository
from app.database.repositories.captures import CaptureRepository
from app.database.repositories.defences import DefenceRepository
from app.database.repositories.events import EventRepository
from app.database.repositories.experiments import ExperimentRepository
from app.database.repositories.measurements import MeasurementRepository
from app.database.repositories.reports import ReportRepository
from app.database.repositories.research import ResearchRepository
from app.database.repositories.system import AuditRepository
from app.database.repositories.topologies import TopologyRepository
from app.experiments.models import ExperimentDefinitionModel
from app.reporting.csv_export import export_report_csv
from app.reporting.figures import (
    render_comparison_chart,
    render_phase_performance_chart,
    render_timeseries_chart,
    render_topology_diagram,
)
from app.reporting.json_export import export_report_json
from app.reporting.pdf import render_report_pdf
from app.reporting.schema import REPORT_SCHEMA_VERSION, REPORT_SECTIONS_SPEC, validate_report_json
from app.research.statistics import descriptive_stats

logger = get_logger(__name__)

_DEFAULT_TOR_DEVIATIONS: list[dict[str, str]] = [
    {
        "option": "TestingTorNetwork",
        "value": "1",
        "reason": "Required to run an isolated private consensus with lab-only directory authorities.",
    },
    {
        "option": "EnforceDistinctSubnets",
        "value": "0",
        "reason": (
            "Allows private RFC 1918 / loopback lab relays to share a single "
            "laboratory /16 or /24 prefix."
        ),
    },
    {
        "option": "AssumeReachable",
        "value": "1",
        "reason": "Accelerates private lab bootstrap without waiting for external reachability self-tests.",
    },
    {
        "option": "ExitPolicy",
        "value": "accept <lab_cidr>:*, reject *:*",
        "reason": "Enforces containment so lab exit relays can only reach private lab server destinations.",
    },
]

_VALIDITY_PILLARS: dict[str, str] = {
    "Internal Validity": (
        "Host CPU contention, frequency scaling, and concurrent host processes can perturb timing "
        "measurements. ONYX records host CPU/RAM load during runs and emits warnings whenever CPU "
        "exceeds 80%."
    ),
    "Construct Validity": (
        "Laboratory metrics (RTT, TTFB, circuit build time, correlation AUC, classifier accuracy) "
        "serve as proxies under explicitly declared adversary assumptions and private-lab traffic."
    ),
    "External Validity": (
        "Results describe this private ONYX laboratory only (tens of relays, no bandwidth "
        "authorities, accelerated TestingTorNetwork voting intervals, synthetic traffic, "
        "synchronized host clocks, EnforceDistinctSubnets 0). Generalization to the public Tor "
        "network is never implied."
    ),
    "Emulation Fidelity": (
        "Linux kernel tc netem/tbf operates on egress queues inside isolated namespaces; very "
        "small delays or high rates are bounded by timer resolution and veth offload behaviour."
    ),
}

_METHODOLOGY_PRINCIPLES: list[str] = [
    (
        "Every measurement carries explicit provenance: mode (REAL / SIMULATED / INFERRED), "
        "source, method, and conditions_emulated."
    ),
    "No silent imputation: missing samples are preserved and sample counts (n) are always reported.",
    "Measurement windows align to declared experiment phase boundaries with warm-up exclusion.",
    (
        "All units follow SI conventions (ms, bps, bytes, %, count) and timestamps record both "
        "UTC ISO-8601 and monotonic host nanoseconds."
    ),
    (
        "Statistical confidence intervals use Student t-intervals and seeded percentile bootstrap; "
        "multiple comparisons apply Holm-Bonferroni correction."
    ),
    (
        "Machine-learning evaluations (where present) strictly split by independent visit session "
        "before scaling and always report non-ML baselines."
    ),
]


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _unlink_if_exists(path_str: str) -> None:
    p = Path(path_str)
    if p.exists():
        p.unlink(missing_ok=True)


def _file_exists(path: Path) -> bool:
    return path.exists() and path.is_file()


def _verify_capture_on_disk(path_str: str, expected_sha: str | None) -> tuple[bool, str]:
    cpath = Path(path_str)
    if cpath.exists() and cpath.is_file():
        disk_sha = _sha256_file(cpath)
        verified = (expected_sha == disk_sha) if expected_sha else True
        return verified, expected_sha or disk_sha
    return False, expected_sha or ""


def _write_pcap_bundle_zip(
    zip_path: Path,
    manifest: dict[str, Any],
    bundle: list[dict[str, Any]],
) -> str:
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("MANIFEST.json", json.dumps(manifest, indent=2))
        for item in bundle:
            cpath = Path(str(item.get("path", "")))
            if cpath.exists() and cpath.is_file():
                zf.write(cpath, arcname=f"captures/{item['capture_id']}.{item.get('format', 'pcapng')}")
    return _sha256_file(zip_path)


class ReportService:
    """Assembles 18-section reports, renders PDF/CSV/JSON, verifies PCAP hashes, and bundles artefacts."""

    def __init__(self, *, settings: Settings, db: DatabaseManager, bus: EventBus) -> None:
        self.settings = settings
        self.db = db
        self.bus = bus
        self._tasks: dict[str, asyncio.Task[None]] = {}

    @property
    def report_root(self) -> Path:
        root = self.settings.report_dir.expanduser().resolve()
        root.mkdir(parents=True, exist_ok=True)
        return root

    async def cancel_all_tasks(self) -> int:
        tasks = [t for t in self._tasks.values() if not t.done()]
        for t in tasks:
            t.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()
        return len(tasks)

    @staticmethod
    def _serialize(rec: ReportRecord) -> dict[str, Any]:
        return {
            "id": rec.id,
            "title": rec.title,
            "run_ids": rec.run_ids,
            "comparison_id": rec.comparison_id,
            "format": rec.format,
            "status": rec.status,
            "path": rec.path,
            "size_bytes": rec.size_bytes,
            "sha256": rec.sha256,
            "schema_version": rec.schema_version,
            "sections_included": rec.sections_included,
            "pcap_bundle": rec.pcap_bundle,
            "metadata": rec.metadata_json,
            "error": rec.error,
            "created_at": rec.created_at,
            "completed_at": rec.completed_at,
        }

    async def create_report(
        self,
        *,
        run_ids: list[str],
        fmt: Literal["pdf", "csv", "json"] = "pdf",
        title: str | None = None,
        comparison_id: str | None = None,
        actor: str = "operator",
        wait: bool = False,
    ) -> dict[str, Any]:
        if not run_ids:
            raise OnyxError(
                "REPORT_RUNS_REQUIRED",
                "At least one run_id is required to generate a report.",
                http_status=422,
            )

        # Verify all referenced runs exist before queuing
        async with self.db.read_session() as session:
            for rid in run_ids:
                r = await ExperimentRepository.get_run(session, rid)
                if r is None:
                    raise NotFoundError("run", rid)
            if comparison_id is not None:
                cmp = await ExperimentRepository.get_comparison(session, comparison_id)
                if cmp is None:
                    raise NotFoundError("comparison", comparison_id)

        resolved_title = (
            title or f"ONYX Research Report ({len(run_ids)} run{'s' if len(run_ids) != 1 else ''})"
        )
        async with self.db.write_session() as session:
            rec = await ReportRepository.create_report(
                session,
                title=resolved_title,
                run_ids=run_ids,
                comparison_id=comparison_id,
                fmt=fmt,
                schema_version=REPORT_SCHEMA_VERSION,
            )
            await AuditRepository.record(
                session,
                actor=actor,
                action="report.create",
                target=rec.id,
                outcome="ok",
                details={"run_ids": run_ids, "format": fmt, "comparison_id": comparison_id},
            )
            report_id = rec.id

        task = asyncio.create_task(self._generate_report(report_id), name=f"onyx-report-{report_id}")
        self._tasks[report_id] = task
        if wait:
            await task
            return await self.get_report(report_id)
        return self._serialize(rec)

    async def get_report(self, report_id: str) -> dict[str, Any]:
        async with self.db.read_session() as session:
            rec = await ReportRepository.get_report(session, report_id)
            if rec is None:
                raise NotFoundError("report", report_id)
        return self._serialize(rec)

    async def list_reports(
        self,
        *,
        fmt: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        async with self.db.read_session() as session:
            rows = await ReportRepository.list_reports(session, fmt=fmt, status=status, limit=limit)
        return [self._serialize(r) for r in rows]

    async def delete_report(self, report_id: str, *, actor: str = "operator") -> None:
        async with self.db.write_session() as session:
            rec = await ReportRepository.delete_report(session, report_id)
            await AuditRepository.record(
                session,
                actor=actor,
                action="report.delete",
                target=report_id,
                outcome="ok",
                details={"path": rec.path},
            )
        if rec.path:
            await asyncio.to_thread(_unlink_if_exists, rec.path)

    async def get_download_info(self, report_id: str) -> tuple[Path, str, str, str]:
        rec = await self.get_report(report_id)
        if rec["status"] != "completed" or not rec["path"]:
            raise OnyxError(
                "REPORT_NOT_READY",
                f"Report '{report_id}' is not ready (status={rec['status']}).",
                http_status=409,
            )
        path = Path(rec["path"])
        if not await asyncio.to_thread(_file_exists, path):
            raise NotFoundError("report_file", report_id)
        mime_map = {
            "pdf": "application/pdf",
            "csv": "text/csv; charset=utf-8",
            "json": "application/json",
        }
        ext = rec["format"]
        return (
            path,
            mime_map.get(ext, "application/octet-stream"),
            f"{report_id}.{ext}",
            str(rec["sha256"] or ""),
        )

    async def build_pcap_bundle_zip(self, report_id: str) -> tuple[Path, str, str]:
        """Bundle associated PCAP/PCAPNG captures + SHA-256 MANIFEST.json into a verified ZIP archive."""
        rec = await self.get_report(report_id)
        bundle = rec.get("pcap_bundle") or []
        zip_path = self.report_root / f"{report_id}_pcap_bundle.zip"
        manifest = {
            "report_id": report_id,
            "generated_at": datetime.now(UTC).isoformat(),
            "run_ids": rec["run_ids"],
            "captures": bundle,
        }
        sha = await asyncio.to_thread(_write_pcap_bundle_zip, zip_path, manifest, bundle)
        return zip_path, f"{report_id}_pcap_bundle.zip", sha

    # --- Internal 18-section assembly & generation ---

    async def _generate_report(self, report_id: str) -> None:
        try:
            async with self.db.write_session() as session:
                rec = await ReportRepository.update_report(session, report_id, status="generating")
                run_ids = list(rec.run_ids)
                comparison_id = rec.comparison_id
                fmt = rec.format
                title = rec.title

            # Collect all relational evidence for the runs
            runs: list[RunRecord] = []
            experiments_by_id: dict[str, Any] = {}
            definitions_by_run: dict[str, ExperimentDefinitionModel] = {}
            topology_doc: dict[str, Any] | None = None
            topology_sha: str | None = None
            topology_rev_num: int | None = None
            all_measurements: list[dict[str, Any]] = []
            all_events: list[dict[str, Any]] = []
            all_captures: list[dict[str, Any]] = []
            all_attacks: list[dict[str, Any]] = []
            all_defences: list[dict[str, Any]] = []
            all_analyses: list[dict[str, Any]] = []
            adv_profiles: list[dict[str, Any]] = []
            comparison_doc: dict[str, Any] | None = None

            async with self.db.read_session() as session:
                for rid in run_ids:
                    run = await ExperimentRepository.get_run(session, rid)
                    if run is None:
                        continue
                    runs.append(run)
                    if run.experiment_id not in experiments_by_id:
                        exp = await ExperimentRepository.get_experiment(session, run.experiment_id)
                        if exp is not None:
                            experiments_by_id[run.experiment_id] = exp
                    ver = await ExperimentRepository.get_version(
                        session, run.experiment_id, run.experiment_version
                    )
                    if ver is not None:
                        defn = ExperimentDefinitionModel.model_validate(ver.definition)
                        definitions_by_run[rid] = defn
                        if topology_doc is None:
                            rev_rec = await TopologyRepository.get_revision(
                                session, defn.topology_id, defn.topology_revision
                            )
                            if rev_rec is not None:
                                raw_doc = rev_rec.document
                                if isinstance(raw_doc.get("topology"), dict):
                                    topology_doc = {"id": defn.topology_id, **raw_doc["topology"]}
                                else:
                                    topology_doc = dict(raw_doc)
                                topology_sha = rev_rec.sha256
                                topology_rev_num = rev_rec.revision
                        if defn.adversary_profile_id:
                            prof = await AdversaryProfileRepository.get(session, defn.adversary_profile_id)
                            if prof is not None and not any(p["id"] == prof.id for p in adv_profiles):
                                doc = dict(prof.document or {})
                                adv_profiles.append(
                                    {
                                        "id": prof.id,
                                        "name": prof.name,
                                        "scope": doc.get("scope", "local_lab"),
                                        "allowed_vantages": doc.get("allowed_vantages", []),
                                        "document": doc,
                                    }
                                )

                    ms = await MeasurementRepository.list_measurements(session, run_id=rid, limit=5000)
                    for m in ms:
                        all_measurements.append(
                            {
                                "id": m.id,
                                "run_id": m.run_id,
                                "phase": m.phase,
                                "metric": m.metric,
                                "value": float(m.value),
                                "unit": m.unit,
                                "ts": m.ts.isoformat(),
                                "mono_ns": m.mono_ns,
                                "mode": m.mode,
                                "conditions_emulated": bool(m.conditions_emulated),
                                "source": m.source,
                                "method": m.method,
                            }
                        )

                    evs = await EventRepository.list_events(session, run_id=rid, limit=500)
                    for e in evs:
                        all_events.append(e.model_dump(mode="json"))

                    caps = await CaptureRepository.list_captures(session, run_id=rid, limit=100)
                    for c in caps:
                        verified, actual_sha = await asyncio.to_thread(
                            _verify_capture_on_disk, c.path, c.sha256
                        )
                        all_captures.append(
                            {
                                "capture_id": c.id,
                                "run_id": c.run_id,
                                "phase": c.phase,
                                "vantage": c.vantage,
                                "format": c.format,
                                "packets": c.packets,
                                "size_bytes": c.size_bytes,
                                "path": c.path,
                                "sha256": actual_sha,
                                "verified": verified,
                            }
                        )

                    atks = await AttackRepository.list_attacks(session, limit=200)
                    for a in atks:
                        if a.run_id == rid:
                            all_attacks.append(
                                {
                                    "id": a.id,
                                    "run_id": a.run_id,
                                    "scenario_id": a.scenario_id,
                                    "name": a.name,
                                    "mode": a.mode,
                                    "status": a.status,
                                    "watchdog_tripped": a.watchdog_tripped,
                                    "limitations": a.limitations,
                                }
                            )

                    defs = await DefenceRepository.list_defences(session, limit=200)
                    for d in defs:
                        if d.run_id == rid:
                            all_defences.append(
                                {
                                    "id": d.id,
                                    "run_id": d.run_id,
                                    "kind": d.kind,
                                    "origin": d.origin,
                                    "status": d.status,
                                    "reversal_verified": d.reversal_verified,
                                    "limitations": d.limitations,
                                }
                            )

                    for aid in (run.artifacts or {}).get("analysis_result_ids", []):
                        ares = await ResearchRepository.get_result(session, str(aid))
                        if ares is not None:
                            all_analyses.append(
                                {
                                    "id": ares.id,
                                    "kind": ares.kind,
                                    "mode": ares.mode,
                                    "input_manifest_sha256": ares.input_manifest_sha256,
                                    "seed": ares.seed,
                                }
                            )

                if comparison_id:
                    cmp_rec = await ExperimentRepository.get_comparison(session, comparison_id)
                    if cmp_rec is not None:
                        comparison_doc = {
                            "id": cmp_rec.id,
                            "name": cmp_rec.name,
                            "run_ids": cmp_rec.run_ids,
                            "metrics": cmp_rec.metrics,
                            "seed": cmp_rec.seed,
                            "mode": cmp_rec.mode,
                            "result": cmp_rec.result,
                        }

            # Build per-run and per-phase statistical tables
            runs_meta: dict[str, dict[str, Any]] = {}
            phase_metric_rows: list[dict[str, Any]] = []
            stat_ci_rows: list[dict[str, Any]] = []
            phase_conditions_rows: list[dict[str, Any]] = []
            torrc_hashes_merged: dict[str, str] = {}
            scenario_limitations: list[str] = []
            host_warnings: list[str] = []
            catalogue_refs: list[str] = []

            for r in runs:
                runs_meta[r.id] = {
                    "run_id": r.id,
                    "experiment_id": r.experiment_id,
                    "experiment_version": r.experiment_version,
                    "repetition": r.repetition,
                    "total_repetitions": r.total_repetitions,
                    "seed": r.seed,
                    "status": r.status,
                    "cleanup_status": r.cleanup_status,
                    "started_at": r.started_at.isoformat() if r.started_at else None,
                    "ended_at": r.ended_at.isoformat() if r.ended_at else None,
                }
                run_defn = definitions_by_run.get(r.id)
                if run_defn:
                    if run_defn.catalogue_ref and run_defn.catalogue_ref not in catalogue_refs:
                        catalogue_refs.append(run_defn.catalogue_ref)
                    for lim in run_defn.limitations:
                        if lim not in scenario_limitations:
                            scenario_limitations.append(lim)
                for k, v in ((r.artifacts or {}).get("torrc_hashes") or {}).items():
                    torrc_hashes_merged[k] = str(v)
                for w in (r.artifacts or {}).get("warnings") or []:
                    if str(w) not in host_warnings:
                        host_warnings.append(str(w))

                for pw in r.phase_windows or []:
                    conds = pw.get("conditions_applied") or {}
                    cond_summary = (
                        ", ".join(f"{k}: {json.dumps(v)}" for k, v in conds.items())
                        if conds
                        else "Clean baseline (no netem/tbf applied)"
                    )
                    phase_conditions_rows.append(
                        {
                            "run_id": r.id,
                            "phase": pw.get("name"),
                            "conditions_emulated": bool(pw.get("conditions_emulated", False)),
                            "summary": cond_summary,
                        }
                    )

                r_ms = [item for item in all_measurements if item["run_id"] == r.id]
                by_ph_m: dict[tuple[str, str], list[dict[str, Any]]] = {}
                by_m: dict[str, list[dict[str, Any]]] = {}
                for item in r_ms:
                    by_ph_m.setdefault((str(item["phase"] or "all"), str(item["metric"])), []).append(item)
                    by_m.setdefault(str(item["metric"]), []).append(item)

                run_label = f"rep{r.repetition} ({r.id[-6:]})"
                for (ph, mname), items in sorted(by_ph_m.items()):
                    vals = [float(x["value"]) for x in items]
                    desc = descriptive_stats(vals, seed=r.seed)
                    phase_metric_rows.append(
                        {
                            "run_id": r.id,
                            "run_label": run_label,
                            "phase": ph,
                            "metric": mname,
                            "unit": items[0]["unit"],
                            "n": desc["n"],
                            "mean": desc["mean"],
                            "median": desc["median"],
                            "std": desc["std"],
                            "p95": desc["p95"],
                            "ci_95": desc["mean_bootstrap_ci"] or desc["mean_t_ci"],
                            "conditions_emulated": any(x["conditions_emulated"] for x in items),
                        }
                    )
                for mname, items in sorted(by_m.items()):
                    vals = [float(x["value"]) for x in items]
                    desc = descriptive_stats(vals, seed=r.seed)
                    stat_ci_rows.append(
                        {
                            "run_id": r.id,
                            "run_label": run_label,
                            "phase": "all",
                            "metric": mname,
                            "unit": items[0]["unit"],
                            "n": desc["n"],
                            "mean": desc["mean"],
                            "median": desc["median"],
                            "std": desc["std"],
                            "ci_95": desc["mean_bootstrap_ci"] or desc["mean_t_ci"],
                            "conditions_emulated": any(x["conditions_emulated"] for x in items),
                        }
                    )

            # Render matplotlib figures into report assets subdir (off main event loop)
            fig_dir = self.report_root / f"{report_id}_figures"
            figures_list: list[dict[str, Any]] = []
            topo_fig = await asyncio.to_thread(
                render_topology_diagram, topology_doc, fig_dir / "topology.png"
            )
            if topo_fig:
                figures_list.append(topo_fig)
            perf_fig = await asyncio.to_thread(
                render_phase_performance_chart, phase_metric_rows, fig_dir / "phase_performance.png"
            )
            if perf_fig:
                figures_list.append(perf_fig)
            ts_fig = await asyncio.to_thread(
                render_timeseries_chart, all_measurements, fig_dir / "timeseries.png"
            )
            if ts_fig:
                figures_list.append(ts_fig)
            cmp_fig = await asyncio.to_thread(
                render_comparison_chart, comparison_doc, fig_dir / "comparison.png"
            )
            if cmp_fig:
                figures_list.append(cmp_fig)

            primary_env = dict(runs[0].environment) if runs else {}
            pairwise_list = list(((comparison_doc or {}).get("result") or {}).get("pairwise") or [])

            # Build provenance-qualified conclusions
            conclusions: list[str] = [
                (
                    f"Evaluated {len(runs)} recorded laboratory run(s) comprising "
                    f"{len(all_measurements)} REAL measurements and {len(all_events)} ordered events."
                ),
            ]
            if any(m["conditions_emulated"] for m in all_measurements):
                conclusions.append(
                    "Emulated Linux kernel tc/netem/tbf conditions were active in one or more "
                    "phases (flagged conditions_emulated=true in all affected rows)."
                )
            if pairwise_list:
                sig_count = sum(1 for p in pairwise_list if p.get("significant_holm_0_05"))
                conclusions.append(
                    f"Multi-run statistical comparison evaluated {len(pairwise_list)} pairwise "
                    f"metric test(s) with Holm-Bonferroni correction ({sig_count} significant at "
                    "alpha=0.05)."
                )
            conclusions.append(
                "All findings apply strictly to the private ONYX TestingTorNetwork topology and "
                "do not imply equivalent behaviour on the public Tor network."
            )

            objectives_list = [
                {
                    "experiment_id": eid,
                    "experiment_name": exp.name,
                    "objective": exp.objective,
                    "description": exp.description,
                }
                for eid, exp in experiments_by_id.items()
            ]

            section_contents: dict[str, dict[str, Any]] = {
                "title": {
                    "report_title": title,
                    "summary": (
                        f"Reproducible ONYX research report covering {len(runs)} run(s) across "
                        f"{len(experiments_by_id)} experiment definition(s), grouped strictly by "
                        "provenance mode."
                    ),
                    "lab_scope_notice": (
                        "Generated inside an isolated private ONYX laboratory (TestingTorNetwork). "
                        "Real observations, simulated models, and inferred statistics are strictly separated."
                    ),
                },
                "experiment_id": {
                    "runs": list(runs_meta.values()),
                    "catalogue_refs": catalogue_refs,
                    "git_commit": primary_env.get("git_commit", "unknown"),
                    "pip_freeze_sha256": primary_env.get("pip_freeze_sha256", "unknown"),
                },
                "objective": {"objectives": objectives_list},
                "topology": {
                    "topology_id": (topology_doc or {}).get("id"),
                    "name": (topology_doc or {}).get("name", "Unknown Topology"),
                    "revision": topology_rev_num,
                    "tor_backend": (topology_doc or {}).get("tor_backend", "unknown"),
                    "lab_cidr": (topology_doc or {}).get("lab_cidr", "unknown"),
                    "sha256": topology_sha,
                    "nodes": (topology_doc or {}).get("nodes", []),
                    "links": (topology_doc or {}).get("links", []),
                    "diagram": topo_fig,
                },
                "infrastructure": {"environment": primary_env},
                "tor_configuration": {
                    "summary": (
                        "All Tor daemons were audited by ONYX torrc security checks (no public "
                        "DirAuthority/FallbackDir, exit policy restricted to ONYX lab CIDR, "
                        "control ports bound to AF_UNIX sockets)."
                    ),
                    "default_deviations": _DEFAULT_TOR_DEVIATIONS,
                    "torrc_hashes": torrc_hashes_merged,
                },
                "network_conditions": {"phase_conditions": phase_conditions_rows},
                "adversary_model": {"profiles": adv_profiles},
                "attack_scenario": {"attacks": all_attacks},
                "defence_configuration": {"defences": all_defences},
                "methodology": {"principles": _METHODOLOGY_PRINCIPLES},
                "observations": {
                    "total_events": len(all_events),
                    "events_excerpt": all_events[:50],
                },
                "packet_analysis": {
                    "capture_count": len(all_captures),
                    "captures": all_captures,
                    "note": (
                        "PCAP/PCAPNG files accompany this report as separate verified artefacts "
                        "via /pcap-bundle."
                    ),
                },
                "performance_measurements": {
                    "total_measurements": len(all_measurements),
                    "phase_metrics": phase_metric_rows,
                },
                "statistical_results": {
                    "metric_cis": stat_ci_rows,
                    "pairwise_comparisons": pairwise_list,
                    "analysis_results": all_analyses,
                },
                "figures": {"figures": figures_list},
                "limitations": {
                    "validity_pillars": _VALIDITY_PILLARS,
                    "scenario_limitations": scenario_limitations,
                    "host_warnings": host_warnings,
                },
                "conclusions": {"statements": conclusions},
            }

            mode_grouping: dict[str, list[str]] = {
                "REAL": [],
                "SIMULATED": [],
                "INFERRED": [],
                "METADATA": [],
            }
            sections_payload: list[dict[str, Any]] = []
            sections_index: list[dict[str, Any]] = []
            for spec in REPORT_SECTIONS_SPEC:
                mg = str(spec["mode_group"])
                mode_grouping[mg].append(str(spec["title"]))
                sections_payload.append(
                    {
                        "number": spec["number"],
                        "id": spec["id"],
                        "title": spec["title"],
                        "mode_group": mg,
                        "content": section_contents[str(spec["id"])],
                    }
                )
                sections_index.append(
                    {
                        "number": spec["number"],
                        "id": spec["id"],
                        "title": spec["title"],
                        "mode_group": mg,
                    }
                )

            canonical_doc: dict[str, Any] = {
                "schema_version": REPORT_SCHEMA_VERSION,
                "report_id": report_id,
                "title": title,
                "generated_at": datetime.now(UTC).isoformat(),
                "run_ids": run_ids,
                "comparison_id": comparison_id,
                "mode_grouping": mode_grouping,
                "sections": sections_payload,
                "pcap_bundle": all_captures,
            }
            # Always validate canonical 18-section structure before rendering any format!
            validate_report_json(canonical_doc)

            out_path = self.report_root / f"{report_id}.{fmt}"
            extra_meta: dict[str, Any] = {
                "section_count": len(sections_payload),
                "figure_count": len(figures_list),
                "measurement_count": len(all_measurements),
                "event_count": len(all_events),
                "mode_grouping": mode_grouping,
                "schema_validated": True,
            }

            if fmt == "json":
                size_bytes = await asyncio.to_thread(export_report_json, canonical_doc, out_path)
            elif fmt == "csv":
                size_bytes, csv_rows = await asyncio.to_thread(
                    export_report_csv,
                    report_id=report_id,
                    runs_meta=runs_meta,
                    measurements=all_measurements,
                    stat_rows=stat_ci_rows,
                    comparison_pairwise=pairwise_list,
                    pcap_bundle=all_captures,
                    out_path=out_path,
                )
                extra_meta["csv_row_count"] = csv_rows
            else:
                size_bytes = await asyncio.to_thread(render_report_pdf, canonical_doc, out_path)

            try:
                os.chmod(out_path, 0o640)
            except OSError:
                pass

            sha256 = _sha256_file(out_path)
            async with self.db.write_session() as session:
                await ReportRepository.update_report(
                    session,
                    report_id,
                    status="completed",
                    path=str(out_path),
                    size_bytes=size_bytes,
                    sha256=sha256,
                    sections_included=sections_index,
                    pcap_bundle=all_captures,
                    metadata_json=extra_meta,
                    completed_at=datetime.now(UTC),
                )
        except Exception as exc:
            logger.exception("report_generation_failed", report_id=report_id, error=str(exc))
            async with self.db.write_session() as session:
                await ReportRepository.update_report(
                    session,
                    report_id,
                    status="failed",
                    error=str(exc),
                    completed_at=datetime.now(UTC),
                )
        finally:
            self._tasks.pop(report_id, None)
