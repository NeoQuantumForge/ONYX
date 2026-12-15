"""Canonical 18-section report specification, JSON Schema validator, and CSV schema validator."""

from __future__ import annotations

import csv
import io
from typing import Any

import jsonschema

REPORT_SCHEMA_VERSION = "1.0.0"

# Canonical 18 sections per RESEARCH_METHODOLOGY.md §7 & DEVELOPMENT_ROADMAP.md Phase 12
REPORT_SECTIONS_SPEC: tuple[dict[str, Any], ...] = (
    {
        "number": 1,
        "id": "title",
        "title": "1. Title & Executive Provenance Summary",
        "mode_group": "METADATA",
    },
    {
        "number": 2,
        "id": "experiment_id",
        "title": "2. Experiment Identification & Reproducibility",
        "mode_group": "METADATA",
    },
    {"number": 3, "id": "objective", "title": "3. Objective & Hypothesis", "mode_group": "METADATA"},
    {"number": 4, "id": "topology", "title": "4. Topology (Diagram & Table)", "mode_group": "REAL"},
    {
        "number": 5,
        "id": "infrastructure",
        "title": "5. Infrastructure & Environment Snapshot",
        "mode_group": "REAL",
    },
    {
        "number": 6,
        "id": "tor_configuration",
        "title": "6. Tor Configuration & Deviations from Defaults",
        "mode_group": "REAL",
    },
    {
        "number": 7,
        "id": "network_conditions",
        "title": "7. Network Conditions per Phase",
        "mode_group": "REAL",
    },
    {
        "number": 8,
        "id": "adversary_model",
        "title": "8. Adversary Model & Visibility Scope",
        "mode_group": "SIMULATED",
    },
    {
        "number": 9,
        "id": "attack_scenario",
        "title": "9. Attack Scenario Execution",
        "mode_group": "SIMULATED",
    },
    {
        "number": 10,
        "id": "defence_configuration",
        "title": "10. Defence Configuration & Audit",
        "mode_group": "REAL",
    },
    {
        "number": 11,
        "id": "methodology",
        "title": "11. Methodology & Measurement Protocol",
        "mode_group": "METADATA",
    },
    {
        "number": 12,
        "id": "observations",
        "title": "12. Observations (Event Timeline Excerpt)",
        "mode_group": "REAL",
    },
    {
        "number": 13,
        "id": "packet_analysis",
        "title": "13. Packet-Analysis Findings & PCAP Artefacts",
        "mode_group": "REAL",
    },
    {
        "number": 14,
        "id": "performance_measurements",
        "title": "14. Performance Measurements",
        "mode_group": "REAL",
    },
    {
        "number": 15,
        "id": "statistical_results",
        "title": "15. Statistical Results (CIs, Effect Sizes, n)",
        "mode_group": "INFERRED",
    },
    {"number": 16, "id": "figures", "title": "16. Figures & Visual Evidence", "mode_group": "INFERRED"},
    {"number": 17, "id": "limitations", "title": "17. Validity & Limitations", "mode_group": "METADATA"},
    {"number": 18, "id": "conclusions", "title": "18. Conclusions", "mode_group": "INFERRED"},
)

REPORT_JSON_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "ONYX Research Report Document",
    "type": "object",
    "required": [
        "schema_version",
        "report_id",
        "title",
        "generated_at",
        "run_ids",
        "mode_grouping",
        "sections",
        "pcap_bundle",
    ],
    "properties": {
        "schema_version": {"type": "string", "minLength": 1},
        "report_id": {"type": "string", "pattern": "^rep_"},
        "title": {"type": "string", "minLength": 1},
        "generated_at": {"type": "string", "minLength": 10},
        "run_ids": {"type": "array", "items": {"type": "string"}, "minItems": 1},
        "comparison_id": {"type": ["string", "null"]},
        "mode_grouping": {
            "type": "object",
            "required": ["REAL", "SIMULATED", "INFERRED", "METADATA"],
            "properties": {
                "REAL": {"type": "array", "items": {"type": "string"}},
                "SIMULATED": {"type": "array", "items": {"type": "string"}},
                "INFERRED": {"type": "array", "items": {"type": "string"}},
                "METADATA": {"type": "array", "items": {"type": "string"}},
            },
        },
        "sections": {
            "type": "array",
            "minItems": 18,
            "maxItems": 18,
            "items": {
                "type": "object",
                "required": ["number", "id", "title", "mode_group", "content"],
                "properties": {
                    "number": {"type": "integer", "minimum": 1, "maximum": 18},
                    "id": {"type": "string", "minLength": 1},
                    "title": {"type": "string", "minLength": 1},
                    "mode_group": {"type": "string", "enum": ["REAL", "SIMULATED", "INFERRED", "METADATA"]},
                    "content": {"type": "object"},
                },
            },
        },
        "pcap_bundle": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["capture_id", "format", "size_bytes", "sha256", "verified"],
            },
        },
    },
}

CSV_COLUMNS: tuple[str, ...] = (
    "schema_version",
    "report_id",
    "record_type",
    "section_id",
    "run_id",
    "experiment_id",
    "experiment_version",
    "repetition",
    "seed",
    "phase",
    "metric",
    "value",
    "unit",
    "n",
    "ci_95_low",
    "ci_95_high",
    "mode",
    "conditions_emulated",
    "source",
    "method",
    "timestamp",
    "mono_ns",
    "artifact_sha256",
)


def validate_report_json(document: dict[str, Any]) -> None:
    """Validate a report JSON dictionary strictly against `REPORT_JSON_SCHEMA`."""
    jsonschema.validate(instance=document, schema=REPORT_JSON_SCHEMA)
    ids = [s["id"] for s in document["sections"]]
    expected_ids = [s["id"] for s in REPORT_SECTIONS_SPEC]
    if ids != expected_ids:
        msg = f"Report JSON section order mismatch: got {ids}, expected {expected_ids}"
        raise ValueError(msg)


def validate_report_csv(csv_text: str) -> dict[str, Any]:
    """Validate an ONYX report CSV export against the canonical column and provenance schema."""
    reader = csv.DictReader(io.StringIO(csv_text))
    if reader.fieldnames is None:
        raise ValueError("CSV report has no header row.")
    if tuple(reader.fieldnames) != CSV_COLUMNS:
        raise ValueError(f"CSV header mismatch: got {tuple(reader.fieldnames)}, expected {CSV_COLUMNS}")
    valid_modes = {"real", "simulated", "inferred", "metadata"}
    valid_record_types = {
        "measurement",
        "statistical_summary",
        "comparison_pairwise",
        "pcap_artifact",
        "metadata",
    }
    row_count = 0
    for idx, row in enumerate(reader, start=2):
        row_count += 1
        mode = (row.get("mode") or "").lower()
        if mode not in valid_modes:
            raise ValueError(f"CSV row {idx}: invalid provenance mode '{mode}'")
        rtype = row.get("record_type") or ""
        if rtype not in valid_record_types:
            raise ValueError(f"CSV row {idx}: invalid record_type '{rtype}'")
        if not row.get("report_id", "").startswith("rep_"):
            raise ValueError(f"CSV row {idx}: invalid report_id '{row.get('report_id')}'")
        if row.get("value"):
            float(row["value"])
    if row_count == 0:
        raise ValueError("CSV report must contain at least one data row.")
    return {"valid": True, "row_count": row_count, "columns": list(CSV_COLUMNS)}
