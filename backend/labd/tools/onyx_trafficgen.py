"""ONYX deterministic traffic generator (`python -m labd.tools.onyx_trafficgen`).

Supports `tcp`, `udp`, `http` transports across `direct`, `tor_socks`, `onion` paths (UDP direct only)
with `continuous`, `bursty`, `poisson`, `constant_rate` (cover mode), and `burst_masking` (cover mode)
schedules seeded for reproducibility.
Writes periodic JSONL stats to `--stats-file` so the backend streams live real metrics.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import signal
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from labd.tools.onyx_probe import run_http_download, run_tcp_rtt, run_tor_ttfb, run_udp_seq


def _next_delay(pattern: str, base_interval_s: float, rng: random.Random, step: int) -> float:
    if pattern == "constant_rate":
        return max(0.05, base_interval_s)
    if pattern == "burst_masking":
        # Smooth dummy pacing with bounded +/-10% deterministic jitter to mask burst gaps
        return max(0.05, base_interval_s * rng.uniform(0.90, 1.10))
    if pattern == "poisson":
        lam = 1.0 / max(0.05, base_interval_s)
        return max(0.02, min(10.0, rng.expovariate(lam)))
    if pattern == "bursty":
        # 5-step burst followed by quiet window
        if step % 6 == 5:
            return base_interval_s * 4.0
        return max(0.05, base_interval_s * 0.35)
    return max(0.05, base_interval_s)


async def _run_generator(cfg: dict[str, Any], stats_file: Path | None) -> None:
    loop = asyncio.get_running_loop()
    stop_event = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    transport = str(cfg.get("transport", "http"))
    path_mode = str(cfg.get("path", "direct"))
    pattern = str(cfg.get("pattern", "continuous"))
    rate_rps = float(cfg.get("rate_rps", 1.0))
    payload_bytes = int(cfg.get("payload_bytes", 65536))
    seed = int(cfg.get("seed", 42))
    target_host = str(cfg["target_host"])
    target_port = int(cfg["target_port"])
    socks_host = cfg.get("socks_host")
    socks_port = cfg.get("socks_port")
    duration_s = float(cfg.get("duration_s", 300.0))

    if transport == "udp" and path_mode != "direct":
        raise ValueError("UDP traffic generation is supported on the 'direct' path only.")

    rng = random.Random(seed)  # noqa: S311
    base_interval = 1.0 / max(0.1, rate_rps)
    deadline = time.monotonic() + duration_s
    step = 0

    while not stop_event.is_set() and time.monotonic() < deadline:
        step += 1
        sample: dict[str, Any]
        if path_mode in ("tor_socks", "onion") and socks_host and socks_port:
            http_path = f"/payload?bytes={payload_bytes}" if payload_bytes > 0 else "/"
            sample = await asyncio.to_thread(
                run_tor_ttfb,
                str(socks_host),
                int(socks_port),
                target_host,
                target_port,
                http_path=http_path,
                timeout_s=15.0,
            )
        elif transport == "udp":
            sample = await run_udp_seq(
                target_host,
                target_port,
                count=min(200, max(20, int(rate_rps * 20))),
                rate_pps=500,
                timeout_s=5.0,
            )
        elif transport == "tcp":
            sample = await asyncio.to_thread(
                run_tcp_rtt,
                target_host,
                target_port,
                count=3,
                timeout_s=5.0,
            )
        else:
            sample = await asyncio.to_thread(
                run_http_download,
                target_host,
                target_port,
                download_bytes=payload_bytes,
                timeout_s=10.0,
            )

        record = {
            "step": step,
            "generator_id": cfg.get("generator_id"),
            "cover_mode": bool(cfg.get("cover_mode", False)),
            "transport": transport,
            "path": path_mode,
            "pattern": pattern,
            "payload_bytes": payload_bytes,
            "timestamp": datetime.now(UTC).isoformat(),
            "mono_ns": time.monotonic_ns(),
            "sample": sample,
        }
        line = json.dumps(record)
        if stats_file is not None:
            stats_file.parent.mkdir(parents=True, exist_ok=True)
            with stats_file.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        else:
            print(line, flush=True)

        delay = _next_delay(pattern, base_interval, rng, step)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=delay)
        except TimeoutError:
            pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ONYX deterministic traffic generator")
    parser.add_argument("--config-json", required=True)
    parser.add_argument("--stats-file", default=None)
    args = parser.parse_args(argv)
    cfg = json.loads(args.config_json)
    stats_path = Path(args.stats_file) if args.stats_file else None
    asyncio.run(_run_generator(cfg, stats_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
