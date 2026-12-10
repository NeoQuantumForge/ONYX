"""ONYX laboratory HTTP + TCP Echo + UDP Sequence Echo server (`python -m labd.tools.onyx_httpd`).

Runs inside lab server namespaces (or loopback) with zero Linux capabilities to serve:
  - HTTP: `/`, `/health`, `/payload?bytes=N` (deterministic payload stream for goodput tests)
  - TCP echo: echoes line/frame back immediately for direct TCP RTT probes
  - UDP echo: echoes 24-byte sequenced probe datagrams for loss/jitter/duplication/reordering tests
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import random
import re
import signal
import sys
import urllib.parse
from datetime import UTC, datetime
from typing import Any

_PAYLOAD_BLOCK = (b"ONYX-LAB-PAYLOAD-0123456789ABCDEF" * 2048)[:65536]
_MAX_PAYLOAD_BYTES = 64 * 1024 * 1024
_SITE_INDEX_RE = re.compile(r"^/site/(\d{1,3})$")
_SITE_ASSET_RE = re.compile(r"^/site/(\d{1,3})/asset/(\d{1,2})$")


def _build_synthetic_site(site_id: int) -> tuple[bytes, list[dict[str, Any]]]:
    """Deterministically generate a synthetic S20 lab webpage and its embedded asset manifest."""
    rng = random.Random(900_000 + site_id * 7919)  # noqa: S311
    html_bytes = rng.randint(4_096, 48_000)
    asset_count = rng.randint(2, 8)
    assets: list[dict[str, Any]] = []
    tags: list[str] = []
    for idx in range(asset_count):
        asset_size = rng.randint(2_048, 65_536)
        asset_path = f"/site/{site_id}/asset/{idx}?bytes={asset_size}"
        assets.append({"path": asset_path, "bytes": asset_size})
        tags.append(f'<script src="{asset_path}"></script>')
    header_html = (
        f"<!doctype html><html><head><title>ONYX Lab Site {site_id}</title>"
        + "".join(tags)
        + f"</head><body><h1>Synthetic Lab Page {site_id}</h1><pre>"
    )
    footer_html = "</pre></body></html>"
    pad_len = max(64, html_bytes - len(header_html) - len(footer_html))
    filler = (f"SITE{site_id:03d}-CONTENT-BLOCK-" * ((pad_len // 20) + 2))[:pad_len]
    return (header_html + filler + footer_html).encode("utf-8"), assets


class _UdpEchoProtocol(asyncio.DatagramProtocol):
    def __init__(self) -> None:
        self.transport: asyncio.DatagramTransport | None = None

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = transport  # type: ignore[assignment]

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        if self.transport is not None:
            self.transport.sendto(data, addr)


async def _handle_http(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    *,
    server_name: str,
) -> None:
    try:
        raw_req = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=5.0)
    except Exception:
        writer.close()
        return

    try:
        first_line = raw_req.split(b"\r\n", 1)[0].decode("latin-1", errors="replace")
        parts = first_line.split()
        target = parts[1] if len(parts) >= 2 else "/"
        parsed = urllib.parse.urlsplit(target)
        path = parsed.path

        if path == "/payload":
            qs = urllib.parse.parse_qs(parsed.query)
            raw_bytes = int((qs.get("bytes") or ["65536"])[0])
            size = max(1, min(raw_bytes, _MAX_PAYLOAD_BYTES))
            header = (
                f"HTTP/1.1 200 OK\r\n"
                f"Content-Type: application/octet-stream\r\n"
                f"Content-Length: {size}\r\n"
                f"X-ONYX-Lab-Server: {server_name}\r\n"
                f"Connection: close\r\n\r\n"
            ).encode("ascii")
            writer.write(header)
            await writer.drain()
            remaining = size
            while remaining > 0:
                chunk_len = min(remaining, len(_PAYLOAD_BLOCK))
                writer.write(_PAYLOAD_BLOCK[:chunk_len])
                await writer.drain()
                remaining -= chunk_len
        elif _SITE_INDEX_RE.fullmatch(path):
            site_id = int(_SITE_INDEX_RE.fullmatch(path).group(1))  # type: ignore[union-attr]
            body, assets = _build_synthetic_site(site_id)
            manifest_hdr = json.dumps(assets, separators=(",", ":"))
            writer.write(
                (
                    f"HTTP/1.1 200 OK\r\n"
                    f"Content-Type: text/html; charset=utf-8\r\n"
                    f"Content-Length: {len(body)}\r\n"
                    f"X-ONYX-Lab-Server: {server_name}\r\n"
                    f"X-ONYX-Site-ID: {site_id}\r\n"
                    f"X-ONYX-Site-Assets: {manifest_hdr}\r\n"
                    f"Connection: close\r\n\r\n"
                ).encode("ascii")
                + body
            )
            await writer.drain()
        elif _SITE_ASSET_RE.fullmatch(path):
            qs = urllib.parse.parse_qs(parsed.query)
            raw_bytes = int((qs.get("bytes") or ["8192"])[0])
            size = max(1, min(raw_bytes, 4 * 1024 * 1024))
            header = (
                f"HTTP/1.1 200 OK\r\n"
                f"Content-Type: application/octet-stream\r\n"
                f"Content-Length: {size}\r\n"
                f"X-ONYX-Lab-Server: {server_name}\r\n"
                f"Connection: close\r\n\r\n"
            ).encode("ascii")
            writer.write(header)
            await writer.drain()
            remaining = size
            while remaining > 0:
                chunk_len = min(remaining, len(_PAYLOAD_BLOCK))
                writer.write(_PAYLOAD_BLOCK[:chunk_len])
                await writer.drain()
                remaining -= chunk_len
        elif path == "/health":
            body = json.dumps(
                {"status": "ok", "server": server_name, "ts": datetime.now(UTC).isoformat()}
            ).encode("utf-8")
            writer.write(
                (
                    f"HTTP/1.1 200 OK\r\n"
                    f"Content-Type: application/json\r\n"
                    f"Content-Length: {len(body)}\r\n"
                    f"Connection: close\r\n\r\n"
                ).encode("ascii")
                + body
            )
            await writer.drain()
        else:
            body = json.dumps(
                {
                    "service": "onyx-httpd",
                    "server": server_name,
                    "path": path,
                    "timestamp": datetime.now(UTC).isoformat(),
                    "isolation": "private_lab_only",
                }
            ).encode("utf-8")
            writer.write(
                (
                    f"HTTP/1.1 200 OK\r\n"
                    f"Content-Type: application/json\r\n"
                    f"Content-Length: {len(body)}\r\n"
                    f"X-ONYX-Lab-Server: {server_name}\r\n"
                    f"Connection: close\r\n\r\n"
                ).encode("ascii")
                + body
            )
            await writer.drain()
    except Exception:
        return
    finally:
        with contextlib.suppress(Exception):
            writer.close()
            await writer.wait_closed()


async def _handle_tcp_echo(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while True:
            data = await asyncio.wait_for(reader.read(4096), timeout=10.0)
            if not data:
                break
            writer.write(data)
            await writer.drain()
    except Exception:
        return
    finally:
        with contextlib.suppress(Exception):
            writer.close()
            await writer.wait_closed()


async def _serve(
    *,
    host: str,
    http_port: int,
    tcp_echo_port: int,
    udp_echo_port: int,
    server_name: str,
) -> None:
    loop = asyncio.get_running_loop()
    stop_event = asyncio.Event()

    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    http_srv = await asyncio.start_server(
        lambda r, w: _handle_http(r, w, server_name=server_name),
        host=host,
        port=http_port,
        reuse_address=True,
    )
    tcp_srv = await asyncio.start_server(
        _handle_tcp_echo,
        host=host,
        port=tcp_echo_port,
        reuse_address=True,
    )
    udp_transport, _ = await loop.create_datagram_endpoint(
        _UdpEchoProtocol,
        local_addr=(host, udp_echo_port),
    )

    print(
        json.dumps(
            {
                "event": "onyx_httpd_ready",
                "server": server_name,
                "host": host,
                "http_port": http_port,
                "tcp_echo_port": tcp_echo_port,
                "udp_echo_port": udp_echo_port,
            }
        ),
        flush=True,
    )

    try:
        await stop_event.wait()
    finally:
        udp_transport.close()
        http_srv.close()
        tcp_srv.close()
        await http_srv.wait_closed()
        await tcp_srv.wait_closed()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ONYX lab HTTP/TCP/UDP server")
    parser.add_argument("--host", required=True)
    parser.add_argument("--http-port", type=int, default=8080)
    parser.add_argument("--tcp-echo-port", type=int, default=8081)
    parser.add_argument("--udp-echo-port", type=int, default=8082)
    parser.add_argument("--name", default="onyx-lab-server")
    args = parser.parse_args(argv)
    asyncio.run(
        _serve(
            host=args.host,
            http_port=args.http_port,
            tcp_echo_port=args.tcp_echo_port,
            udp_echo_port=args.udp_echo_port,
            server_name=args.name,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
