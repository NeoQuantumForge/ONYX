"""CSV report exporter with strict column & provenance schema validation."""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

from app.reporting.schema import CSV_COLUMNS, REPORT_SCHEMA_VERSION, validate_report_csv


def export_report_csv(
    *,
    report_id: str,
    runs_meta: dict[str, dict[str, Any]],
    measurements: list[dict[str, Any]],
    stat_rows: list[dict[str, Any]],
    comparison_pairwise: list[dict[str, Any]],
    pcap_bundle: list[dict[str, Any]],
    out_path: Path,
) -> tuple[int, int]:
    """Write provenance-tagged CSV rows, validate against CSV schema, and return (size_bytes, row_count)."""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(CSV_COLUMNS), lineterminator="\n")
    writer.writeheader()

    rows_written = 0

    for m in measurements:
        rid = str(m.get("run_id") or "")
        rm = runs_meta.get(rid, {})
        writer.writerow(
            {
                "schema_version": REPORT_SCHEMA_VERSION,
                "report_id": report_id,
                "record_type": "measurement",
                "section_id": "performance_measurements",
                "run_id": rid,
                "experiment_id": rm.get("experiment_id", ""),
                "experiment_version": rm.get("experiment_version", ""),
                "repetition": rm.get("repetition", ""),
                "seed": rm.get("seed", ""),
                "phase": m.get("phase") or "",
                "metric": m.get("metric") or "",
                "value": m.get("value", ""),
                "unit": m.get("unit") or "",
                "n": 1,
                "ci_95_low": "",
                "ci_95_high": "",
                "mode": str(m.get("mode") or "real").lower(),
                "conditions_emulated": str(bool(m.get("conditions_emulated", False))).lower(),
                "source": m.get("source") or "",
                "method": m.get("method") or "",
                "timestamp": m.get("ts") or "",
                "mono_ns": m.get("mono_ns") or "",
                "artifact_sha256": "",
            }
        )
        rows_written += 1

    for s in stat_rows:
        rid = str(s.get("run_id") or "")
        rm = runs_meta.get(rid, {})
        ci = s.get("ci_95") or [None, None]
        writer.writerow(
            {
                "schema_version": REPORT_SCHEMA_VERSION,
                "report_id": report_id,
                "record_type": "statistical_summary",
                "section_id": "statistical_results",
                "run_id": rid,
                "experiment_id": rm.get("experiment_id", ""),
                "experiment_version": rm.get("experiment_version", ""),
                "repetition": rm.get("repetition", ""),
                "seed": rm.get("seed", ""),
                "phase": s.get("phase") or "all",
                "metric": s.get("metric") or "",
                "value": s.get("mean") if s.get("mean") is not None else "",
                "unit": s.get("unit") or "",
                "n": s.get("n", 0),
                "ci_95_low": ci[0] if isinstance(ci, list) and len(ci) == 2 and ci[0] is not None else "",
                "ci_95_high": ci[1] if isinstance(ci, list) and len(ci) == 2 and ci[1] is not None else "",
                "mode": "inferred",
                "conditions_emulated": str(bool(s.get("conditions_emulated", False))).lower(),
                "source": "research.statistics",
                "method": "descriptive_stats_bootstrap_ci",
                "timestamp": "",
                "mono_ns": "",
                "artifact_sha256": "",
            }
        )
        rows_written += 1

    for p in comparison_pairwise:
        ci = p.get("delta_mean_ci_95") or [None, None]
        writer.writerow(
            {
                "schema_version": REPORT_SCHEMA_VERSION,
                "report_id": report_id,
                "record_type": "comparison_pairwise",
                "section_id": "statistical_results",
                "run_id": f"{p.get('run_a', '')}_vs_{p.get('run_b', '')}",
                "experiment_id": "",
                "experiment_version": "",
                "repetition": "",
                "seed": "",
                "phase": "comparison",
                "metric": f"{p.get('metric', '')}_delta_mean",
                "value": p.get("delta_mean") if p.get("delta_mean") is not None else "",
                "unit": "",
                "n": int(p.get("n_a", 0)) + int(p.get("n_b", 0)),
                "ci_95_low": ci[0] if isinstance(ci, list) and len(ci) == 2 and ci[0] is not None else "",
                "ci_95_high": ci[1] if isinstance(ci, list) and len(ci) == 2 and ci[1] is not None else "",
                "mode": "inferred",
                "conditions_emulated": "",
                "source": "experiments.comparison",
                "method": "mann_whitney_u_holm_bonferroni",
                "timestamp": "",
                "mono_ns": "",
                "artifact_sha256": "",
            }
        )
        rows_written += 1

    for cap in pcap_bundle:
        writer.writerow(
            {
                "schema_version": REPORT_SCHEMA_VERSION,
                "report_id": report_id,
                "record_type": "pcap_artifact",
                "section_id": "packet_analysis",
                "run_id": cap.get("run_id") or "",
                "experiment_id": "",
                "experiment_version": "",
                "repetition": "",
                "seed": "",
                "phase": cap.get("phase") or "",
                "metric": "capture_packets",
                "value": cap.get("packets", 0),
                "unit": "count",
                "n": cap.get("packets", 0),
                "ci_95_low": "",
                "ci_95_high": "",
                "mode": "real",
                "conditions_emulated": "",
                "source": f"pcap:{cap.get('vantage', 'capture')}",
                "method": cap.get("format", "pcapng"),
                "timestamp": "",
                "mono_ns": "",
                "artifact_sha256": cap.get("sha256") or "",
            }
        )
        rows_written += 1

    if rows_written == 0:
        for rid, rm in runs_meta.items():
            writer.writerow(
                {
                    "schema_version": REPORT_SCHEMA_VERSION,
                    "report_id": report_id,
                    "record_type": "metadata",
                    "section_id": "experiment_id",
                    "run_id": rid,
                    "experiment_id": rm.get("experiment_id", ""),
                    "experiment_version": rm.get("experiment_version", ""),
                    "repetition": rm.get("repetition", ""),
                    "seed": rm.get("seed", ""),
                    "phase": "",
                    "metric": "run_metadata",
                    "value": "",
                    "unit": "",
                    "n": 0,
                    "ci_95_low": "",
                    "ci_95_high": "",
                    "mode": "metadata",
                    "conditions_emulated": "",
                    "source": "experiments.engine",
                    "method": "run_record",
                    "timestamp": rm.get("started_at") or "",
                    "mono_ns": "",
                    "artifact_sha256": "",
                }
            )
            rows_written += 1

    csv_text = buf.getvalue()
    validate_report_csv(csv_text)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(csv_text, encoding="utf-8")
    return out_path.stat().st_size, rows_written
