"""JSON report exporter with strict JSON Schema validation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.reporting.schema import validate_report_json


def export_report_json(document: dict[str, Any], out_path: Path) -> int:
    """Validate `document` against `REPORT_JSON_SCHEMA` and write canonical JSON to `out_path`."""
    validate_report_json(document)
    text = json.dumps(document, indent=2, sort_keys=False, default=str)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(text, encoding="utf-8")
    return out_path.stat().st_size
