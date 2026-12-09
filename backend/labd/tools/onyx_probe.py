"""ONYX active network probe runner (`python -m labd.tools.onyx_probe`).

Executes inside a client network namespace (or loopback) with zero Linux capabilities and emits a
single JSON object on stdout containing real wall/monotonic-clocked network measurements.
"""

from __future__ import annotations

import argparse
import asyncio
import ipaddress
import json
import socket
import statistics
import struct
import sys
import time
from datetime import UTC, datetime
from typing import Any

_UDP_MAGIC = b"OXP1"
_UDP_STRUCT = struct.Struct("!4sIQ")  # magic (4B), seq (4B), send_mono_ns (8B) = 16B


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, round((pct / 100.0) * (len(ordered) - 1))))
    return ordered[idx]


def run_tcp_rtt(host: str, port: int, *, count: int = 10, timeout_s: float = 5.0) -> dict[str, Any]:
    """Measure direct TCP connect + echo RTT over `count` probes."""
    samples_ms: list[float] = []
    connect_ms: list[float] = []
    failures = 0
    last_error: str | None = None

    t_deadline = time.monotonic() + timeout_s
    for idx in range(count):
        remaining = t_deadline - time.monotonic()
        if remaining <= 0.05:
            failures += count - idx
            last_error = last_error or "probe deadline exceeded"
            break
        t0 = time.monotonic_ns()
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(min(remaining, max(1.0, timeout_s / max(1, count))))
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.connect((host, port))
            t_conn = time.monotonic_ns()
            payload = f"OXP-{idx:05d}\n".encode("ascii")
            t_echo0 = time.monotonic_ns()
            sock.sendall(payload)
            recv = b""
            while len(recv) < len(payload):
                chunk = sock.recv(len(payload) - len(recv))
                if not chunk:
                    raise EOFError("TCP echo peer closed prematurely")
                recv += chunk
            t_echo1 = time.monotonic_ns()
            connect_ms.append((t_conn - t0) / 1_000_000.0)
            samples_ms.append((t_echo1 - t_echo0) / 1_000_000.0)
        except Exception as exc:
            failures += 1
            last_error = str(exc)
        finally:
            sock.close()

    ok = len(samples_ms) > 0
    return {
        "probe_kind": "tcp_rtt",
        "ok": ok,
        "target": f"{host}:{port}",
        "count": count,
        "succeeded": len(samples_ms),
        "failed": failures,
        "rtt_min_ms": round(min(samples_ms), 3) if samples_ms else None,
        "rtt_mean_ms": round(statistics.fmean(samples_ms), 3) if samples_ms else None,
        "rtt_median_ms": round(statistics.median(samples_ms), 3) if samples_ms else None,
        "rtt_p95_ms": round(_percentile(samples_ms, 95.0), 3) if samples_ms else None,
        "rtt_max_ms": round(max(samples_ms), 3) if samples_ms else None,
        "connect_mean_ms": round(statistics.fmean(connect_ms), 3) if connect_ms else None,
        "samples_ms": [round(v, 3) for v in samples_ms[:50]],
        "error": last_error if not ok else None,
        "source": "probe:tcp_rtt",
        "timestamp": datetime.now(UTC).isoformat(),
        "mono_ns": time.monotonic_ns(),
    }


async def run_udp_seq(
    host: str,
    port: int,
    *,
    count: int = 2000,
    rate_pps: int = 1000,
    timeout_s: float = 15.0,
) -> dict[str, Any]:
    """Send `count` sequenced UDP probes and measure exact loss %, RFC 3550 jitter, dup & reorder."""
    loop = asyncio.get_running_loop()
    received_rtts_ms: list[float] = []
    seen_seqs: set[int] = set()
    duplicate_count = 0
    reordered_count = 0
    highest_seq = -1
    rfc3550_jitter_ms = 0.0
    prev_transit_ms: float | None = None

    done_event = asyncio.Event()

    class _ClientProto(asyncio.DatagramProtocol):
        def datagram_received(self, data: bytes, _addr: tuple[str, int]) -> None:
            nonlocal duplicate_count, reordered_count, highest_seq, rfc3550_jitter_ms, prev_transit_ms
            if len(data) < _UDP_STRUCT.size:
                return
            magic, seq, send_ns = _UDP_STRUCT.unpack_from(data, 0)
            if magic != _UDP_MAGIC:
                return
            now_ns = time.monotonic_ns()
            rtt_ms = max(0.0, (now_ns - send_ns) / 1_000_000.0)
            if seq in seen_seqs:
                duplicate_count += 1
                return
            seen_seqs.add(seq)
            if seq < highest_seq:
                reordered_count += 1
            else:
                highest_seq = seq
            received_rtts_ms.append(rtt_ms)
            if prev_transit_ms is not None:
                diff = abs(rtt_ms - prev_transit_ms)
                rfc3550_jitter_ms += (diff - rfc3550_jitter_ms) / 16.0
            prev_transit_ms = rtt_ms
            if len(seen_seqs) >= count:
                done_event.set()

    transport, _ = await loop.create_datagram_endpoint(
        _ClientProto,
        remote_addr=(host, port),
    )

    start_ns = time.monotonic_ns()
    interval_s = 1.0 / max(1, rate_pps)
    try:
        # Pace in small batches so 2,000 probes complete cleanly without socket buffer bursts
        batch_size = max(1, min(10, rate_pps // 100 or 1))
        for seq in range(count):
            pkt = _UDP_STRUCT.pack(_UDP_MAGIC, seq, time.monotonic_ns())
            transport.sendto(pkt)
            if (seq + 1) % batch_size == 0:
                target_elapsed = (seq + 1) * interval_s
                actual_elapsed = (time.monotonic_ns() - start_ns) / 1e9
                sleep_s = target_elapsed - actual_elapsed
                if sleep_s > 0.0005:
                    await asyncio.sleep(sleep_s)
                else:
                    await asyncio.sleep(0)
            if (time.monotonic_ns() - start_ns) / 1e9 > timeout_s:
                break
        # Drain in-flight replies
        tail_wait = min(1.0, max(0.35, timeout_s * 0.1))
        if not done_event.is_set():
            try:
                await asyncio.wait_for(done_event.wait(), timeout=tail_wait)
            except TimeoutError:
                pass
    finally:
        transport.close()

    received_unique = len(seen_seqs)
    lost = max(0, count - received_unique)
    loss_pct = (lost / count) * 100.0 if count > 0 else 0.0
    elapsed_s = (time.monotonic_ns() - start_ns) / 1e9

    return {
        "probe_kind": "udp_seq",
        "ok": received_unique > 0 or loss_pct >= 99.9,
        "target": f"{host}:{port}",
        "sent": count,
        "received": received_unique,
        "lost": lost,
        "loss_pct": round(loss_pct, 3),
        "duplicate_count": duplicate_count,
        "reordered_count": reordered_count,
        "jitter_ms": round(rfc3550_jitter_ms, 3),
        "rtt_mean_ms": round(statistics.fmean(received_rtts_ms), 3) if received_rtts_ms else None,
        "rtt_median_ms": round(statistics.median(received_rtts_ms), 3) if received_rtts_ms else None,
        "rtt_p95_ms": round(_percentile(received_rtts_ms, 95.0), 3) if received_rtts_ms else None,
        "duration_s": round(elapsed_s, 3),
        "source": "probe:udp_seq",
        "timestamp": datetime.now(UTC).isoformat(),
        "mono_ns": time.monotonic_ns(),
    }


def run_http_download(
    host: str,
    port: int,
    *,
    download_bytes: int = 524_288,
    timeout_s: float = 20.0,
) -> dict[str, Any]:
    """Measure HTTP goodput (bps / Mbit/s) downloading `/payload?bytes=N` directly."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout_s)
    t_start = time.monotonic_ns()
    t_first_byte: int | None = None
    total_body = 0
    http_status: int | None = None
    error: str | None = None

    try:
        sock.connect((host, port))
        req = (
            f"GET /payload?bytes={download_bytes} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            f"Connection: close\r\n\r\n"
        ).encode("ascii")
        sock.sendall(req)
        header_buf = b""
        header_done = False
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            if t_first_byte is None:
                t_first_byte = time.monotonic_ns()
            if not header_done:
                header_buf += chunk
                sep = header_buf.find(b"\r\n\r\n")
                if sep != -1:
                    header_done = True
                    first_line = header_buf[:sep].split(b"\r\n", 1)[0].decode("latin-1", errors="replace")
                    parts = first_line.split()
                    if len(parts) >= 2 and parts[1].isdigit():
                        http_status = int(parts[1])
                    total_body += len(header_buf) - (sep + 4)
            else:
                total_body += len(chunk)
    except Exception as exc:
        error = str(exc)
    finally:
        sock.close()

    t_end = time.monotonic_ns()
    duration_s = max(1e-6, (t_end - t_start) / 1e9)
    ttfb_ms = ((t_first_byte - t_start) / 1_000_000.0) if t_first_byte is not None else None
    goodput_bps = (total_body * 8.0) / duration_s
    ok = error is None and http_status == 200 and total_body > 0

    return {
        "probe_kind": "http_download",
        "ok": ok,
        "target": f"{host}:{port}",
        "http_status": http_status,
        "requested_bytes": download_bytes,
        "bytes_received": total_body,
        "duration_s": round(duration_s, 4),
        "ttfb_ms": round(ttfb_ms, 3) if ttfb_ms is not None else None,
        "goodput_bps": round(goodput_bps, 2),
        "goodput_mbit_s": round(goodput_bps / 1_000_000.0, 4),
        "error": error,
        "source": "probe:http_download",
        "timestamp": datetime.now(UTC).isoformat(),
        "mono_ns": t_end,
    }


def run_tor_ttfb(
    socks_host: str,
    socks_port: int,
    target_host: str,
    target_port: int,
    *,
    http_path: str = "/",
    timeout_s: float = 25.0,
) -> dict[str, Any]:
    """Perform an RFC 1928 SOCKS5h HTTP request through Tor and measure TTFB + goodput."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout_s)
    t_start = time.monotonic_ns()
    t_first_byte: int | None = None
    http_status: int | None = None
    body_bytes = 0
    error: str | None = None

    try:
        sock.connect((socks_host, socks_port))
        # SOCKS5 greeting: version 5, 1 method, no-auth (0x00)
        sock.sendall(b"\x05\x01\x00")
        greeting = sock.recv(2)
        if len(greeting) < 2 or greeting[0] != 5 or greeting[1] != 0:
            raise OSError(f"SOCKS5 greeting rejected: {greeting!r}")

        try:
            ipv4_obj = ipaddress.IPv4Address(target_host)
            connect_req = b"\x05\x01\x00\x01" + ipv4_obj.packed + struct.pack("!H", target_port)
        except ValueError:
            host_bytes = target_host.encode("ascii")
            if len(host_bytes) > 255:
                raise ValueError("Target hostname exceeds 255 bytes") from None
            connect_req = (
                b"\x05\x01\x00\x03"
                + bytes([len(host_bytes)])
                + host_bytes
                + struct.pack("!H", target_port)
            )
        sock.sendall(connect_req)
        rep = sock.recv(4)
        if len(rep) < 4 or rep[1] != 0:
            code = rep[1] if len(rep) >= 2 else -1
            raise OSError(f"SOCKS5 CONNECT failed with reply code {code}")
        atyp = rep[3]
        if atyp == 1:
            sock.recv(6)
        elif atyp == 3:
            alen = sock.recv(1)[0]
            sock.recv(alen + 2)
        elif atyp == 4:
            sock.recv(18)

        t_req = time.monotonic_ns()
        req = (
            f"GET {http_path} HTTP/1.1\r\n"
            f"Host: {target_host}\r\n"
            f"Connection: close\r\n\r\n"
        ).encode("ascii")
        sock.sendall(req)

        buf = b""
        header_done = False
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            if t_first_byte is None:
                t_first_byte = time.monotonic_ns()
            if not header_done:
                buf += chunk
                sep = buf.find(b"\r\n\r\n")
                if sep != -1:
                    header_done = True
                    first = buf[:sep].split(b"\r\n", 1)[0].decode("latin-1", errors="replace")
                    parts = first.split()
                    if len(parts) >= 2 and parts[1].isdigit():
                        http_status = int(parts[1])
                    body_bytes += len(buf) - (sep + 4)
            else:
                body_bytes += len(chunk)
    except Exception as exc:
        error = str(exc)
        t_req = t_start
    finally:
        sock.close()

    t_end = time.monotonic_ns()
    total_ms = (t_end - t_start) / 1_000_000.0
    ttfb_ms = ((t_first_byte - t_req) / 1_000_000.0) if t_first_byte is not None else None
    duration_s = max(1e-6, (t_end - t_start) / 1e9)
    goodput_bps = (body_bytes * 8.0) / duration_s
    ok = error is None and http_status is not None and 200 <= http_status < 400

    return {
        "probe_kind": "tor_ttfb",
        "ok": ok,
        "socks": f"{socks_host}:{socks_port}",
        "target": f"{target_host}:{target_port}{http_path}",
        "http_status": http_status,
        "ttfb_ms": round(ttfb_ms, 3) if ttfb_ms is not None else None,
        "total_ms": round(total_ms, 3),
        "bytes_received": body_bytes,
        "goodput_bps": round(goodput_bps, 2),
        "goodput_mbit_s": round(goodput_bps / 1_000_000.0, 4),
        "error": error,
        "source": "probe:tor_ttfb",
        "timestamp": datetime.now(UTC).isoformat(),
        "mono_ns": t_end,
    }


def run_containment_probe(targets: list[str], *, timeout_s: float = 1.5) -> dict[str, Any]:
    """Attempt outbound connections to non-lab targets; MUST all fail for containment to pass."""
    results: list[dict[str, Any]] = []
    any_reachable = False

    for target in targets:
        host, _, port_s = target.rpartition(":")
        port = int(port_s)
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout_s)
        t0 = time.monotonic_ns()
        reachable = False
        reason = ""
        try:
            sock.connect((host, port))
            reachable = True
            any_reachable = True
            reason = "CONNECTED (CONTAINMENT BREACH)"
        except OSError as exc:
            reason = f"{type(exc).__name__}: {exc}"
        finally:
            sock.close()
        elapsed_ms = (time.monotonic_ns() - t0) / 1_000_000.0
        results.append(
            {
                "target": target,
                "reachable": reachable,
                "reason": reason,
                "elapsed_ms": round(elapsed_ms, 2),
            }
        )

    return {
        "probe_kind": "containment",
        "ok": not any_reachable,
        "contained": not any_reachable,
        "results": results,
        "source": "probe:containment",
        "timestamp": datetime.now(UTC).isoformat(),
        "mono_ns": time.monotonic_ns(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ONYX active network probe runner")
    parser.add_argument(
        "--kind",
        required=True,
        choices=["tcp_rtt", "udp_seq", "http_download", "tor_ttfb", "containment"],
    )
    parser.add_argument("--target-host", default=None)
    parser.add_argument("--target-port", type=int, default=8080)
    parser.add_argument("--socks-host", default=None)
    parser.add_argument("--socks-port", type=int, default=None)
    parser.add_argument("--http-path", default="/")
    parser.add_argument("--count", type=int, default=10)
    parser.add_argument("--rate-pps", type=int, default=1000)
    parser.add_argument("--download-bytes", type=int, default=524_288)
    parser.add_argument("--timeout-s", type=float, default=15.0)
    parser.add_argument("--targets", default="")
    args = parser.parse_args(argv)

    if args.kind == "tcp_rtt":
        if not args.target_host:
            raise SystemExit("--target-host required for tcp_rtt")
        out = run_tcp_rtt(args.target_host, args.target_port, count=args.count, timeout_s=args.timeout_s)
    elif args.kind == "udp_seq":
        if not args.target_host:
            raise SystemExit("--target-host required for udp_seq")
        out = asyncio.run(
            run_udp_seq(
                args.target_host,
                args.target_port,
                count=args.count,
                rate_pps=args.rate_pps,
                timeout_s=args.timeout_s,
            )
        )
    elif args.kind == "http_download":
        if not args.target_host:
            raise SystemExit("--target-host required for http_download")
        out = run_http_download(
            args.target_host,
            args.target_port,
            download_bytes=args.download_bytes,
            timeout_s=args.timeout_s,
        )
    elif args.kind == "tor_ttfb":
        if not args.target_host or not args.socks_host or not args.socks_port:
            raise SystemExit("--target-host, --socks-host, --socks-port required for tor_ttfb")
        out = run_tor_ttfb(
            args.socks_host,
            args.socks_port,
            args.target_host,
            args.target_port,
            http_path=args.http_path,
            timeout_s=args.timeout_s,
        )
    else:
        targets = [t.strip() for t in args.targets.split(",") if t.strip()]
        if not targets:
            targets = ["1.1.1.1:80", "8.8.8.8:53", "192.0.2.1:80"]
        out = run_containment_probe(targets, timeout_s=min(args.timeout_s, 3.0))

    print(json.dumps(out), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
