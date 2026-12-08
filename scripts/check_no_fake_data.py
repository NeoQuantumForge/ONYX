#!/usr/bin/env python3
"""CI guard preventing fabricated/hard-coded numeric mock telemetry in ONYX frontend pages.

Per ONYX Phase 3 acceptance criteria & Engineering Guardrail ("Never create decorative
features that pretend to perform technical operations"):
- Scans `frontend/src/pages/**/*.{ts,tsx}` (or supplied paths) for:
  1. Mock/fake/dummy dataset identifiers or `Math.random(...)` calls.
  2. Hard-coded numeric arrays/objects with telemetry keys (cpu, ram, rtt, latency,
     throughput, bandwidth, loss, jitter, circuits, nodes, packets, bytes, etc.).
  3. Hard-coded numeric telemetry literals directly inside JSX elements
     (e.g., `>14.3%<`, `>42 ms<`, `>12.4 Mbps<`, `>3.2 GiB<`, `>128 pkt/s<`).
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PAGES_DIR = REPO_ROOT / "frontend" / "src" / "pages"

TELEMETRY_KEYS = (
    r"cpu|ram|memory|latency|rtt|ttfb|throughput|goodput|bandwidth|loss|jitter|"
    r"packet_rate|packets|circuits|streams|nodes|daemons|bytes|mib|gib|bps|mbps|kbps"
)

RULES: list[tuple[str, re.Pattern[str], str]] = [
    (
        "NO_MATH_RANDOM",
        re.compile(r"\bMath\.random\s*\("),
        "Math.random() is forbidden in UI pages (synthetic/fabricated telemetry risk).",
    ),
    (
        "NO_MOCK_IDENTIFIERS",
        re.compile(
            r"\b(?:const|let|var)\s+\w*(?:mock|fake|dummy|placeholder|sample_?(?:data|metrics|series|events))\w*\s*=",
            re.IGNORECASE,
        ),
        "Mock/fake/placeholder data declarations are forbidden in UI pages.",
    ),
    (
        "NO_HARDCODED_METRIC_OBJECTS",
        re.compile(
            rf"\{{[^{{}}]*\b(?:{TELEMETRY_KEYS})\w*\s*:\s*\d+(?:\.\d+)?[^{{}}]*\}}",
            re.IGNORECASE,
        ),
        "Hard-coded numeric telemetry object literal detected in UI page.",
    ),
    (
        "NO_HARDCODED_SERIES_TUPLES",
        re.compile(
            r"\[\s*\[\s*['\"][^'\"]+['\"]\s*,\s*\d+(?:\.\d+)?\s*\]\s*,\s*\[\s*['\"][^'\"]+['\"]\s*,\s*\d+(?:\.\d+)?\s*\]",
        ),
        "Hard-coded time-series tuple array detected in UI page.",
    ),
    (
        "NO_HARDCODED_JSX_METRICS",
        re.compile(
            r">\s*\d+(?:\.\d+)?\s*(?:%|ms|µs|us|Mbps|Kbps|Gbps|B/s|KB/s|MB/s|pkt/s|pps|daemons|circuits|relays)\s*<",
        ),
        "Hard-coded numeric metric literal inside JSX element; bind to live backend state instead.",
    ),
]


@dataclass(frozen=True)
class Violation:
    file: Path
    line: int
    rule: str
    message: str
    snippet: str


def scan_source(path: Path, text: str) -> list[Violation]:
    """Scan a single source string for fabricated/hard-coded metric violations."""
    violations: list[Violation] = []
    # Strip single-line and block comments before matching so documentation comments do not false-positive.
    cleaned = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.DOTALL)
    cleaned = re.sub(r"//[^\n]*", "", cleaned)

    for rule_id, pattern, message in RULES:
        for match in pattern.finditer(cleaned):
            line_no = cleaned.count("\n", 0, match.start()) + 1
            snippet = match.group(0).strip().replace("\n", " ")[:120]
            violations.append(
                Violation(
                    file=path,
                    line=line_no,
                    rule=rule_id,
                    message=message,
                    snippet=snippet,
                )
            )
    return violations


def scan_paths(paths: list[Path]) -> list[Violation]:
    files: list[Path] = []
    for p in paths:
        if p.is_dir():
            files.extend(sorted(p.rglob("*.ts")))
            files.extend(sorted(p.rglob("*.tsx")))
        elif p.is_file():
            files.append(p)
    all_violations: list[Violation] = []
    for file_path in files:
        all_violations.extend(scan_source(file_path, file_path.read_text(encoding="utf-8")))
    return all_violations


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    targets = [Path(a) for a in args] if args else [DEFAULT_PAGES_DIR]
    violations = scan_paths(targets)
    if violations:
        print(f"FAIL: Found {len(violations)} fabricated/hard-coded metric violation(s):", file=sys.stderr)
        for v in violations:
            print(f"  {v.file}:{v.line} [{v.rule}] {v.message} -> {v.snippet}", file=sys.stderr)
        return 1
    print(f"OK: Zero hard-coded/fabricated telemetry violations in {[str(t) for t in targets]}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
