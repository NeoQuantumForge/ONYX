#!/usr/bin/env python3
"""Inspect host binaries, filesystems, and ONYX feature readiness."""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def main() -> int:
    from app.cli import main as cli_main

    return cli_main(["check-env"])


if __name__ == "__main__":
    raise SystemExit(main())
