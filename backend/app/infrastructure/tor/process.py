"""Backend Tor process supervisor, embedded lab HTTP server, and SOCKS5h probe helper."""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import json
import os
import signal
import socket
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psutil

from app.core.errors import OnyxError
from app.core.logging import get_logger

logger = get_logger(__name__)


def is_tcp_port_available(host: str, port: int) -> bool:
    """Probe whether `(host, port)` can be bound cleanly without touching foreign processes."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
            return True
        except OSError:
            return False


def allocate_loopback_port(
    preferred: int | None,
    used_ports: set[int],
    *,
    start_range: int = 19000,
    end_range: int = 29999,
) -> int:
    """Select an unused, currently bindable TCP port on 127.0.0.1."""
    if preferred is not None and 1024 <= preferred <= 65535 and preferred not in used_ports:
        if is_tcp_port_available("127.0.0.1", preferred):
            used_ports.add(preferred)
            return preferred

    for candidate in range(start_range, end_range):
        if candidate in used_ports:
            continue
        if is_tcp_port_available("127.0.0.1", candidate):
            used_ports.add(candidate)
            return candidate
    raise OnyxError(
        "LOOPBACK_PORT_EXHAUSTED",
        f"Could not allocate an available loopback TCP port in {start_range}..{end_range}.",
        http_status=503,
    )


@dataclass
class ManagedProcess:
    node_id: str
    node_name: str
    kind: str
    torrc_path: Path
    log_file: Path
    control_socket: Path
    process: asyncio.subprocess.Process
    pid: int
    started_mono: float


class LabHttpServer:
    """Lightweight asyncio loopback HTTP/1.1 server for `server` (`lab_host`) nodes in Phase 6."""

    def __init__(self, node_id: str, node_name: str, port: int) -> None:
        self.node_id = node_id
        self.node_name = node_name
        self.port = port
        self._server: asyncio.AbstractServer | None = None
        self.request_count = 0

    async def start(self) -> None:
        self._server = await asyncio.start_server(
            self._handle_client,
            host="127.0.0.1",
            port=self.port,
        )

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            with contextlib.suppress(Exception):
                await self._server.wait_closed()
            self._server = None

    async def _handle_client(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        try:
            raw_head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=10.0)
            req_line = raw_head.decode("latin-1", errors="replace").splitlines()[0]
            parts = req_line.split()
            path = parts[1] if len(parts) >= 2 else "/"
            self.request_count += 1

            payload_obj: dict[str, Any] = {
                "service": "onyx-lab-httpd",
                "node_id": self.node_id,
                "node_name": self.node_name,
                "port": self.port,
                "path": path,
                "request_count": self.request_count,
                "mode": "real",
            }
            if path.startswith("/payload"):
                body = json.dumps(payload_obj).encode("utf-8") + b"\n" + (b"X" * 4096)
                content_type = "application/octet-stream"
            else:
                body = json.dumps(payload_obj).encode("utf-8")
                content_type = "application/json"

            response = (
                f"HTTP/1.1 200 OK\r\n"
                f"Content-Type: {content_type}\r\n"
                f"Content-Length: {len(body)}\r\n"
                f"X-ONYX-Server: {self.node_name}\r\n"
                f"Connection: close\r\n\r\n"
            ).encode("latin-1") + body
            writer.write(response)
            await writer.drain()
        except Exception as exc:
            logger.debug("lab_httpd_client_closed", node_id=self.node_id, error=str(exc))
        finally:
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()


class TorProcessSupervisor:
    """Supervises loopback Tor daemon subprocesses and lab HTTP servers with zero-orphan cleanup."""

    def __init__(self, tor_binary: str, manifest_path: Path) -> None:
        self.tor_binary = tor_binary
        self.manifest_path = manifest_path
        self._processes: dict[str, ManagedProcess] = {}
        self._http_servers: dict[str, LabHttpServer] = {}

    @property
    def managed_node_ids(self) -> list[str]:
        return list(self._processes.keys())

    def get_process(self, node_id: str) -> ManagedProcess | None:
        return self._processes.get(node_id)

    def get_http_server(self, node_id: str) -> LabHttpServer | None:
        return self._http_servers.get(node_id)

    def list_http_servers(self) -> list[LabHttpServer]:
        return list(self._http_servers.values())

    def _persist_manifest(self) -> None:
        self.manifest_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        entries = [
            {
                "node_id": proc.node_id,
                "node_name": proc.node_name,
                "kind": proc.kind,
                "pid": proc.pid,
                "torrc": str(proc.torrc_path),
            }
            for proc in self._processes.values()
            if proc.process.returncode is None
        ]
        self.manifest_path.write_text(json.dumps({"pids": entries}, indent=2), encoding="utf-8")

    async def start_http_server(self, node_id: str, node_name: str, port: int) -> LabHttpServer:
        srv = LabHttpServer(node_id=node_id, node_name=node_name, port=port)
        await srv.start()
        self._http_servers[node_id] = srv
        return srv

    async def start_tor_node(
        self,
        *,
        node_id: str,
        node_name: str,
        kind: str,
        torrc_path: Path,
        log_file: Path,
        control_socket: Path,
    ) -> ManagedProcess:
        await asyncio.to_thread(log_file.parent.mkdir, parents=True, exist_ok=True)
        await asyncio.to_thread(control_socket.unlink, missing_ok=True)

        env = {
            "PATH": os.environ.get("PATH", "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"),
            "HOME": str(torrc_path.parent),
            "LANG": "C.UTF-8",
        }
        proc = await asyncio.create_subprocess_exec(
            self.tor_binary,
            "-f",
            str(torrc_path),
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
            env=env,
            start_new_session=True,
        )
        assert proc.pid is not None
        managed = ManagedProcess(
            node_id=node_id,
            node_name=node_name,
            kind=kind,
            torrc_path=torrc_path,
            log_file=log_file,
            control_socket=control_socket,
            process=proc,
            pid=proc.pid,
            started_mono=time.monotonic(),
        )
        self._processes[node_id] = managed
        self._persist_manifest()
        return managed

    def get_process_metrics(self, node_id: str) -> tuple[bool, float | None, float | None]:
        """Return `(alive, rss_mb, cpu_percent)` using psutil for a managed Tor daemon."""
        managed = self._processes.get(node_id)
        if managed is None or managed.process.returncode is not None:
            return False, None, None
        try:
            p = psutil.Process(managed.pid)
            if not p.is_running() or p.status() == psutil.STATUS_ZOMBIE:
                return False, None, None
            rss_mb = round(p.memory_info().rss / (1024 * 1024), 2)
            cpu_pct = round(p.cpu_percent(interval=None), 1)
            return True, rss_mb, cpu_pct
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return False, None, None

    def read_log_warnings(self, node_id: str, *, max_lines: int = 30) -> list[str]:
        managed = self._processes.get(node_id)
        if managed is None or not managed.log_file.is_file():
            return []
        try:
            lines = managed.log_file.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return []
        warnings = [ln for ln in lines if "[warn]" in ln or "[err]" in ln]
        return warnings[-max_lines:]

    async def stop_node(self, node_id: str, *, grace_s: float = 5.0) -> bool:
        """Stop a single managed Tor daemon cleanly via SIGTERM -> wait -> SIGKILL."""
        managed = self._processes.pop(node_id, None)
        if managed is None:
            return False
        await self._terminate_process(managed, grace_s=grace_s)
        managed.control_socket.unlink(missing_ok=True)
        self._persist_manifest()
        return True

    async def stop_all(self, *, grace_s: float = 5.0) -> int:
        """Stop all supervised Tor daemons and lab HTTP servers; guarantees zero orphan PIDs."""
        servers = list(self._http_servers.values())
        self._http_servers.clear()
        for srv in servers:
            await srv.stop()

        procs = list(self._processes.values())
        self._processes.clear()
        if procs:
            await asyncio.gather(
                *(self._terminate_process(p, grace_s=grace_s) for p in procs),
                return_exceptions=True,
            )
            for p in procs:
                p.control_socket.unlink(missing_ok=True)
        self._persist_manifest()
        return len(procs)

    @staticmethod
    async def _terminate_process(managed: ManagedProcess, *, grace_s: float = 5.0) -> None:
        proc = managed.process
        if proc.returncode is None:
            with contextlib.suppress(ProcessLookupError, OSError):
                os.killpg(proc.pid, signal.SIGTERM)
            try:
                await asyncio.wait_for(proc.wait(), timeout=grace_s)
            except TimeoutError:
                with contextlib.suppress(ProcessLookupError, OSError):
                    os.killpg(proc.pid, signal.SIGKILL)
                with contextlib.suppress(TimeoutError, Exception):
                    await asyncio.wait_for(proc.wait(), timeout=3.0)
        # Double-check via psutil so no child PT helper (e.g. obfs4proxy) lingers
        with contextlib.suppress(psutil.NoSuchProcess, psutil.AccessDenied):
            p = psutil.Process(managed.pid)
            for child in p.children(recursive=True):
                with contextlib.suppress(psutil.NoSuchProcess, psutil.AccessDenied):
                    child.kill()
            if p.is_running() and p.status() != psutil.STATUS_ZOMBIE:
                p.kill()

    @staticmethod
    def cleanup_stale_manifest(manifest_path: Path) -> int:
        """Kill any stale ONYX-launched Tor PIDs recorded in a manifest from a crashed backend."""
        if not manifest_path.is_file():
            return 0
        killed = 0
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            manifest_path.unlink(missing_ok=True)
            return 0
        for item in data.get("pids", []):
            pid = item.get("pid")
            torrc = str(item.get("torrc", ""))
            if not isinstance(pid, int):
                continue
            try:
                p = psutil.Process(pid)
                cmdline = " ".join(p.cmdline())
                # Only kill processes that are genuinely our torrc-configured Tor daemons!
                if "tor" in p.name().lower() and torrc and torrc in cmdline:
                    for child in p.children(recursive=True):
                        with contextlib.suppress(psutil.NoSuchProcess, psutil.AccessDenied):
                            child.kill()
                    p.terminate()
                    try:
                        p.wait(timeout=3.0)
                    except psutil.TimeoutExpired:
                        p.kill()
                    killed += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        manifest_path.unlink(missing_ok=True)
        return killed


@dataclass(frozen=True)
class SocksHttpProbeResult:
    ok: bool
    target_host: str
    target_port: int
    path: str
    http_status: int | None
    latency_ms: float
    bytes_received: int
    body_preview: str
    server_header: str | None = None
    error: str | None = None


async def probe_http_via_socks5h(
    *,
    socks_host: str,
    socks_port: int,
    target_host: str,
    target_port: int,
    path: str = "/",
    timeout_s: float = 30.0,
) -> SocksHttpProbeResult:
    """Perform a real HTTP/1.1 GET through a Tor client's SOCKS5h port (ATYP=DOMAIN, no DNS leak)."""
    t0 = time.monotonic()
    writer: asyncio.StreamWriter | None = None
    try:
        reader, conn_writer = await asyncio.wait_for(
            asyncio.open_connection(socks_host, socks_port),
            timeout=timeout_s,
        )
        writer = conn_writer
        # RFC 1928 Greeting: VER=5, NMETHODS=1, NO AUTH(0)
        conn_writer.write(b"\x05\x01\x00")
        await conn_writer.drain()
        greeting_resp = await asyncio.wait_for(reader.readexactly(2), timeout=timeout_s)
        if greeting_resp != b"\x05\x00":
            return SocksHttpProbeResult(
                ok=False,
                target_host=target_host,
                target_port=target_port,
                path=path,
                http_status=None,
                latency_ms=round((time.monotonic() - t0) * 1000.0, 2),
                bytes_received=0,
                body_preview="",
                error=f"SOCKS5 handshake rejected: {greeting_resp!r}",
            )

        try:
            ipv4_obj = ipaddress.IPv4Address(target_host)
            connect_req = b"\x05\x01\x00\x01" + ipv4_obj.packed + target_port.to_bytes(2, "big")
        except ValueError:
            host_bytes = target_host.encode("ascii")
            if len(host_bytes) > 255:
                raise ValueError("Target hostname exceeds 255 bytes") from None
            connect_req = (
                b"\x05\x01\x00\x03"
                + bytes([len(host_bytes)])
                + host_bytes
                + target_port.to_bytes(2, "big")
            )
        conn_writer.write(connect_req)
        await conn_writer.drain()

        reply_head = await asyncio.wait_for(reader.readexactly(4), timeout=timeout_s)
        if reply_head[0] != 5 or reply_head[1] != 0:
            return SocksHttpProbeResult(
                ok=False,
                target_host=target_host,
                target_port=target_port,
                path=path,
                http_status=None,
                latency_ms=round((time.monotonic() - t0) * 1000.0, 2),
                bytes_received=0,
                body_preview="",
                error=f"SOCKS5 CONNECT failed with reply code 0x{reply_head[1]:02x}",
            )
        atyp = reply_head[3]
        if atyp == 1:
            await asyncio.wait_for(reader.readexactly(6), timeout=timeout_s)
        elif atyp == 3:
            alen = (await asyncio.wait_for(reader.readexactly(1), timeout=timeout_s))[0]
            await asyncio.wait_for(reader.readexactly(alen + 2), timeout=timeout_s)
        elif atyp == 4:
            await asyncio.wait_for(reader.readexactly(18), timeout=timeout_s)

        http_req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {target_host}:{target_port}\r\n"
            f"User-Agent: ONYX-Probe/1.0\r\n"
            f"Connection: close\r\n\r\n"
        ).encode("ascii")
        conn_writer.write(http_req)
        await conn_writer.drain()

        raw_resp = await asyncio.wait_for(reader.read(65536), timeout=timeout_s)
        elapsed_ms = round((time.monotonic() - t0) * 1000.0, 2)
        if not raw_resp:
            return SocksHttpProbeResult(
                ok=False,
                target_host=target_host,
                target_port=target_port,
                path=path,
                http_status=None,
                latency_ms=elapsed_ms,
                bytes_received=0,
                body_preview="",
                error="Empty HTTP response over Tor SOCKS5h stream",
            )

        head_bytes, _, body_bytes = raw_resp.partition(b"\r\n\r\n")
        head_lines = head_bytes.decode("latin-1", errors="replace").splitlines()
        status_code: int | None = None
        if head_lines:
            parts = head_lines[0].split()
            if len(parts) >= 2 and parts[1].isdigit():
                status_code = int(parts[1])
        server_hdr: str | None = None
        for ln in head_lines[1:]:
            if ln.lower().startswith("x-onyx-server:"):
                server_hdr = ln.split(":", 1)[1].strip()
        preview = body_bytes.decode("utf-8", errors="replace")[:512]
        return SocksHttpProbeResult(
            ok=status_code is not None and 200 <= status_code < 400,
            target_host=target_host,
            target_port=target_port,
            path=path,
            http_status=status_code,
            latency_ms=elapsed_ms,
            bytes_received=len(raw_resp),
            body_preview=preview,
            server_header=server_hdr,
        )
    except Exception as exc:
        return SocksHttpProbeResult(
            ok=False,
            target_host=target_host,
            target_port=target_port,
            path=path,
            http_status=None,
            latency_ms=round((time.monotonic() - t0) * 1000.0, 2),
            bytes_received=0,
            body_preview="",
            error=str(exc),
        )
    finally:
        if writer is not None:
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()
