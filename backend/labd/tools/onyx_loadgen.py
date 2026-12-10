"""ONYX zero-capability bounded availability load generator (`python -m labd.tools.onyx_loadgen`).

Strictly bounded to laboratory targets inside ONYX_LAB_CIDR (validated by onyx-labd before spawn)
and capped by hard safety ceilings matching SECURITY_MODEL.md §7.
Supports:
  - `connection_exhaustion`: bounded TCP connect/hold load against a lab Tor relay ORPort or server
  - `bandwidth_flood`: bounded concurrent HTTP /payload downloads against a lab server (direct or Tor SOCKS)
Writes periodic JSONL telemetry to `--stats-file` for live backend/UI observation.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import signal
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from labd.tools.onyx_probe import run_http_download, run_tor_ttfb

HARD_MAX_CONNECTIONS = 10_000
HARD_MAX_RATE_PER_S = 1_000.0
HARD_MAX_DURATION_S = 600.0
HARD_MAX_CONCURRENCY = 256


def _write_stats(stats_file: Path | None, record: dict[str, Any]) -> None:
    line = json.dumps(record)
    if stats_file is not None:
        stats_file.parent.mkdir(parents=True, exist_ok=True)
        with stats_file.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    else:
        print(line, flush=True)


async def _run_connection_exhaustion(
    cfg: dict[str, Any],
    stats_file: Path | None,
    stop_event: asyncio.Event,
) -> None:
    target_host = str(cfg["target_host"])
    target_port = int(cfg["target_port"])
    max_connections = max(1, min(int(cfg.get("max_connections", 100)), HARD_MAX_CONNECTIONS))
    rate_per_s = max(1.0, min(float(cfg.get("rate_per_s", 20.0)), HARD_MAX_RATE_PER_S))
    duration_s = max(1.0, min(float(cfg.get("duration_s", 30.0)), HARD_MAX_DURATION_S))
    hold_s = max(0.05, min(float(cfg.get("hold_s", 2.0)), 30.0))
    max_concurrent = max(1, min(int(cfg.get("max_concurrent", 64)), HARD_MAX_CONCURRENCY))
    send_probe_bytes = bool(cfg.get("send_probe_bytes", False))

    started = time.monotonic()
    deadline = started + duration_s
    interval = 1.0 / rate_per_s

    attempted = 0
    established = 0
    failed = 0
    active_writers: set[asyncio.StreamWriter] = set()
    sem = asyncio.Semaphore(max_concurrent)
    tasks: set[asyncio.Task[None]] = set()

    async def _one_conn() -> None:
        nonlocal attempted, established, failed
        async with sem:
            if stop_event.is_set() or time.monotonic() >= deadline:
                return
            attempted += 1
            writer: asyncio.StreamWriter | None = None
            try:
                _reader, conn_writer = await asyncio.wait_for(
                    asyncio.open_connection(target_host, target_port),
                    timeout=3.0,
                )
                writer = conn_writer
                established += 1
                active_writers.add(conn_writer)
                if send_probe_bytes:
                    # Harmless 16-byte lab marker (causes ORPort TLS handshake/abort cleanly)
                    conn_writer.write(b"\x16\x03\x01\x00\x0bONYX-LAB-01")
                    await conn_writer.drain()
                remaining = max(0.05, min(hold_s, deadline - time.monotonic()))
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop_event.wait(), timeout=remaining)
            except Exception:
                failed += 1
            finally:
                if writer is not None:
                    active_writers.discard(writer)
                    with contextlib.suppress(Exception):
                        writer.close()
                        await writer.wait_closed()

    last_report = 0.0
    try:
        while not stop_event.is_set() and time.monotonic() < deadline and attempted < max_connections:
            t = asyncio.create_task(_one_conn())
            tasks.add(t)
            t.add_done_callback(tasks.discard)

            now = time.monotonic()
            if now - last_report >= 0.5:
                last_report = now
                _write_stats(
                    stats_file,
                    {
                        "mode": "connection_exhaustion",
                        "timestamp": datetime.now(UTC).isoformat(),
                        "mono_ns": time.monotonic_ns(),
                        "elapsed_s": round(now - started, 3),
                        "connections_attempted": attempted,
                        "connections_established": established,
                        "connections_failed": failed,
                        "active_open": len(active_writers),
                    },
                )
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=interval)
            except TimeoutError:
                pass

        # Wait briefly for in-flight connections unless stopped
        if tasks and not stop_event.is_set():
            wait_left = max(0.2, min(hold_s + 0.5, deadline - time.monotonic()))
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), timeout=wait_left)
    finally:
        for w in list(active_writers):
            with contextlib.suppress(Exception):
                w.close()
        for t in list(tasks):
            if not t.done():
                t.cancel()
        if tasks:
            with contextlib.suppress(Exception):
                await asyncio.gather(*tasks, return_exceptions=True)

        _write_stats(
            stats_file,
            {
                "mode": "connection_exhaustion",
                "final": True,
                "timestamp": datetime.now(UTC).isoformat(),
                "mono_ns": time.monotonic_ns(),
                "elapsed_s": round(time.monotonic() - started, 3),
                "connections_attempted": attempted,
                "connections_established": established,
                "connections_failed": failed,
                "active_open": 0,
            },
        )


async def _run_bandwidth_flood(
    cfg: dict[str, Any],
    stats_file: Path | None,
    stop_event: asyncio.Event,
) -> None:
    target_host = str(cfg["target_host"])
    target_port = int(cfg["target_port"])
    socks_host = cfg.get("socks_host")
    socks_port = cfg.get("socks_port")
    payload_bytes = max(4096, min(int(cfg.get("payload_bytes", 262_144)), 8 * 1024 * 1024))
    duration_s = max(1.0, min(float(cfg.get("duration_s", 30.0)), HARD_MAX_DURATION_S))
    concurrency = max(1, min(int(cfg.get("concurrency", 4)), 16))

    started = time.monotonic()
    deadline = started + duration_s
    total_bytes = 0
    completed = 0
    failed = 0

    async def _worker() -> None:
        nonlocal total_bytes, completed, failed
        while not stop_event.is_set() and time.monotonic() < deadline:
            if socks_host and socks_port:
                res = await asyncio.to_thread(
                    run_tor_ttfb,
                    str(socks_host),
                    int(socks_port),
                    target_host,
                    target_port,
                    http_path=f"/payload?bytes={payload_bytes}",
                    timeout_s=15.0,
                )
            else:
                res = await asyncio.to_thread(
                    run_http_download,
                    target_host,
                    target_port,
                    download_bytes=payload_bytes,
                    timeout_s=10.0,
                )
            if res.get("ok"):
                completed += 1
                total_bytes += int(res.get("bytes_received") or payload_bytes)
            else:
                failed += 1

    workers = [asyncio.create_task(_worker()) for _ in range(concurrency)]
    try:
        while not stop_event.is_set() and time.monotonic() < deadline:
            elapsed = max(0.001, time.monotonic() - started)
            _write_stats(
                stats_file,
                {
                    "mode": "bandwidth_flood",
                    "timestamp": datetime.now(UTC).isoformat(),
                    "mono_ns": time.monotonic_ns(),
                    "elapsed_s": round(elapsed, 3),
                    "transfers_completed": completed,
                    "transfers_failed": failed,
                    "total_bytes": total_bytes,
                    "aggregate_bps": round((total_bytes * 8.0) / elapsed, 1),
                },
            )
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=1.0)
            except TimeoutError:
                pass
    finally:
        stop_event.set()
        for w in workers:
            if not w.done():
                w.cancel()
        with contextlib.suppress(Exception):
            await asyncio.gather(*workers, return_exceptions=True)
        elapsed = max(0.001, time.monotonic() - started)
        _write_stats(
            stats_file,
            {
                "mode": "bandwidth_flood",
                "final": True,
                "timestamp": datetime.now(UTC).isoformat(),
                "mono_ns": time.monotonic_ns(),
                "elapsed_s": round(elapsed, 3),
                "transfers_completed": completed,
                "transfers_failed": failed,
                "total_bytes": total_bytes,
                "aggregate_bps": round((total_bytes * 8.0) / elapsed, 1),
            },
        )


async def _run(cfg: dict[str, Any], stats_file: Path | None) -> None:
    loop = asyncio.get_running_loop()
    stop_event = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop_event.set)

    mode = str(cfg.get("mode", "connection_exhaustion"))
    if mode == "bandwidth_flood":
        await _run_bandwidth_flood(cfg, stats_file, stop_event)
    else:
        await _run_connection_exhaustion(cfg, stats_file, stop_event)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ONYX bounded laboratory availability load generator")
    parser.add_argument("--config-json", required=True)
    parser.add_argument("--stats-file", default=None)
    args = parser.parse_args(argv)
    cfg = json.loads(args.config_json)
    stats_path = Path(args.stats_file) if args.stats_file else None
    asyncio.run(_run(cfg, stats_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
