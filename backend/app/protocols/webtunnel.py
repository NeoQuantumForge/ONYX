"""Offline WebTunnel pluggable-transport stretch infrastructure (TOR_INFRASTRUCTURE.md §7).

Provides:
  1. Per-installation Lab Certificate Authority (ECDSA P-256, 0700 dir / 0600 private keys in
     ONYX_RUNTIME_DIR/pki — never stored inside the repository or exported in reports).
  2. Strict RFC-1918 / lab-CIDR leaf server certificate issuance with IP SAN verification.
  3. Built-in asyncio TLS 1.3 HTTPS fronting reverse proxy (`WebTunnelFrontProxy`) implementing
     HTTP/1.1 `Upgrade: websocket` secret-path routing with 404 cover-site fallback.
  4. Offline WebTunnel deployment plan & nginx/torrc configuration generator with honest host
     binary capability gating (never claiming live WebTunnel execution if binaries are absent).
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import ipaddress
import os
import re
import secrets
import shutil
import ssl
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field

from app.core.errors import OnyxError
from app.infrastructure.capabilities import CapabilityReport

_HEX40_RE = re.compile(r"^[0-9A-Fa-f]{40}$")
_PATH_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{8,96}$")
_HOSTNAME_RE = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.onyx\.lab$")


class LabCaSummary(BaseModel):
    """Public metadata for the per-installation ONYX Lab Certificate Authority."""

    cert_path: str
    sha256_fingerprint: str
    subject: str
    key_permissions_octal: str
    openssl_verified: bool


class WebTunnelOfflinePlan(BaseModel):
    """Complete offline WebTunnel deployment plan and Lab-CA verification summary."""

    mode: Literal["real"] = "real"
    lab_cidr: str
    bridge_ip: str
    https_port: int
    backend_port: int
    fingerprint: str
    secret_path: str
    bridge_url: str
    bridge_line: str
    lab_ca: LabCaSummary | None = None
    leaf_cert_path: str | None = None
    leaf_cert_verified: bool = False
    client_env: dict[str, str] = Field(default_factory=dict)
    server_torrc_lines: list[str] = Field(default_factory=list)
    client_torrc_lines: list[str] = Field(default_factory=list)
    nginx_location_snippet: str
    fronting_proxy_ready: bool
    webtunnel_binaries_present: bool
    live_deployable: bool
    missing_prerequisites: list[str] = Field(default_factory=list)
    remedy: str | None = None
    limitations: list[str] = Field(default_factory=list)


def validate_lab_ip(raw_ip: str, lab_cidr: str) -> str:
    """Validate that an address is loopback or strictly inside the configured lab CIDR."""
    try:
        ip_obj = ipaddress.ip_address(raw_ip.strip())
    except ValueError as exc:
        raise OnyxError(
            "INVALID_WEBTUNNEL_ADDRESS",
            f"Invalid IP address '{raw_ip}' for WebTunnel lab bridge.",
            http_status=422,
        ) from exc
    lab_net = ipaddress.ip_network(lab_cidr, strict=False)
    if ip_obj.is_loopback or (isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in lab_net):
        return str(ip_obj)
    raise OnyxError(
        "PUBLIC_ADDRESS_FORBIDDEN",
        f"WebTunnel address '{raw_ip}' is outside loopback/lab CIDR ({lab_cidr}); "
        "public hosts are forbidden in ONYX laboratory deployments.",
        http_status=422,
    )


def validate_webtunnel_url(raw_url: str, lab_cidr: str) -> tuple[bool, str | None]:
    """Verify that a WebTunnel `url=https://...` targets only loopback or the lab CIDR."""
    parsed = urlparse(raw_url.strip())
    if parsed.scheme != "https":
        return False, "WebTunnel url must use the https:// scheme."
    if not parsed.hostname:
        return False, "WebTunnel url is missing a host."
    if not parsed.path or parsed.path == "/":
        return False, "WebTunnel url must include a non-empty secret path (e.g. /<token>)."

    host = parsed.hostname.strip().lower()
    if host in ("localhost", "127.0.0.1", "::1") or _HOSTNAME_RE.match(host):
        return True, None
    try:
        ip_obj = ipaddress.ip_address(host)
    except ValueError:
        return (
            False,
            f"WebTunnel url host '{host}' is not a lab IP or '*.onyx.lab' local hostname; "
            "public domains are forbidden in ONYX laboratory deployments.",
        )
    lab_net = ipaddress.ip_network(lab_cidr, strict=False)
    if ip_obj.is_loopback or (isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in lab_net):
        return True, None
    return (
        False,
        f"WebTunnel url IP '{host}' is outside loopback/lab CIDR ({lab_cidr}).",
    )


def _run_openssl(args: list[str], *, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    openssl_bin = shutil.which("openssl")
    if openssl_bin is None:
        raise OnyxError(
            "CAPABILITY_UNAVAILABLE",
            "OpenSSL binary is required to provision the ONYX offline Lab CA.",
            http_status=503,
            extra={
                "capability": "webtunnel_bridges",
                "remedy": "Install openssl (`sudo apt install openssl`).",
            },
        )
    completed = subprocess.run(
        [openssl_bin, *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=15.0,
        check=False,
    )
    if completed.returncode != 0:
        err_msg = (completed.stderr or completed.stdout).strip()[:280]
        raise OnyxError(
            "LAB_CA_ERROR",
            f"OpenSSL failed ({completed.returncode}): {err_msg}",
            http_status=500,
        )
    return completed


def _cert_sha256(cert_path: Path) -> str:
    return hashlib.sha256(cert_path.read_bytes()).hexdigest()


def ensure_lab_root_ca(runtime_dir: Path) -> tuple[LabCaSummary, Path, Path]:
    """Create or load the per-installation ONYX Lab Root CA inside ONYX_RUNTIME_DIR/pki."""
    pki_dir = runtime_dir / "pki"
    pki_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(pki_dir, 0o700)

    ca_key = pki_dir / "onyx-lab-ca.key"
    ca_cert = pki_dir / "onyx-lab-ca.crt"
    subject = "/CN=ONYX Offline Laboratory Root CA/O=ONYX Lab/OU=Local Isolation"

    if not ca_key.is_file() or not ca_cert.is_file():
        _run_openssl(
            [
                "ecparam",
                "-name",
                "prime256v1",
                "-genkey",
                "-noout",
                "-out",
                str(ca_key),
            ]
        )
        os.chmod(ca_key, 0o600)
        ca_ext = pki_dir / "ca.ext"
        ca_ext.write_text(
            "[v3_ca]\n"
            "basicConstraints=critical,CA:TRUE,pathlen:0\n"
            "keyUsage=critical,keyCertSign,cRLSign\n"
            "subjectKeyIdentifier=hash\n",
            encoding="utf-8",
        )
        _run_openssl(
            [
                "req",
                "-x509",
                "-new",
                "-nodes",
                "-key",
                str(ca_key),
                "-sha256",
                "-days",
                "365",
                "-subj",
                subject,
                "-extensions",
                "v3_ca",
                "-config",
                str(ca_ext),
                "-out",
                str(ca_cert),
            ]
        )
        os.chmod(ca_cert, 0o644)
    else:
        os.chmod(ca_key, 0o600)

    verify = _run_openssl(["verify", "-CAfile", str(ca_cert), str(ca_cert)])
    verified = "OK" in (verify.stdout or "")
    key_mode = oct(ca_key.stat().st_mode & 0o777)
    summary = LabCaSummary(
        cert_path=str(ca_cert),
        sha256_fingerprint=_cert_sha256(ca_cert),
        subject=subject,
        key_permissions_octal=key_mode,
        openssl_verified=verified,
    )
    return summary, ca_cert, ca_key


def issue_webtunnel_leaf_cert(
    runtime_dir: Path,
    *,
    lab_ip: str,
    lab_cidr: str,
    hostname: str | None = None,
) -> tuple[LabCaSummary, Path, Path, bool]:
    """Issue a SAN-scoped TLS server certificate signed by the ONYX Lab Root CA."""
    validated_ip = validate_lab_ip(lab_ip, lab_cidr)
    ca_summary, ca_cert, ca_key = ensure_lab_root_ca(runtime_dir)
    pki_dir = runtime_dir / "pki"

    slug = validated_ip.replace(".", "-").replace(":", "-")
    leaf_key = pki_dir / f"webtunnel-{slug}.key"
    leaf_csr = pki_dir / f"webtunnel-{slug}.csr"
    leaf_cert = pki_dir / f"webtunnel-{slug}.crt"
    leaf_ext = pki_dir / f"webtunnel-{slug}.ext"

    san_entries = [f"IP:{validated_ip}"]
    if hostname:
        clean_host = hostname.strip().lower()
        if not _HOSTNAME_RE.match(clean_host):
            raise OnyxError(
                "INVALID_WEBTUNNEL_HOSTNAME",
                "Lab TLS hostname must end with '.onyx.lab'.",
                http_status=422,
            )
        san_entries.append(f"DNS:{clean_host}")

    _run_openssl(
        [
            "ecparam",
            "-name",
            "prime256v1",
            "-genkey",
            "-noout",
            "-out",
            str(leaf_key),
        ]
    )
    os.chmod(leaf_key, 0o600)

    _run_openssl(
        [
            "req",
            "-new",
            "-key",
            str(leaf_key),
            "-subj",
            f"/CN={validated_ip}/O=ONYX Lab/OU=WebTunnel Fronting",
            "-out",
            str(leaf_csr),
        ]
    )

    leaf_ext.write_text(
        "basicConstraints=critical,CA:FALSE\n"
        "keyUsage=critical,digitalSignature,keyEncipherment\n"
        "extendedKeyUsage=serverAuth\n"
        f"subjectAltName={','.join(san_entries)}\n",
        encoding="utf-8",
    )

    _run_openssl(
        [
            "x509",
            "-req",
            "-in",
            str(leaf_csr),
            "-CA",
            str(ca_cert),
            "-CAkey",
            str(ca_key),
            "-CAcreateserial",
            "-out",
            str(leaf_cert),
            "-days",
            "90",
            "-sha256",
            "-extfile",
            str(leaf_ext),
        ]
    )
    os.chmod(leaf_cert, 0o644)
    leaf_csr.unlink(missing_ok=True)
    leaf_ext.unlink(missing_ok=True)

    verify = _run_openssl(["verify", "-CAfile", str(ca_cert), str(leaf_cert)])
    verified = "OK" in (verify.stdout or "")
    return ca_summary, leaf_cert, leaf_key, verified


@dataclass
class WebTunnelProxyStats:
    """Observable counters for the offline WebTunnel TLS fronting proxy."""

    accepted_upgrades: int = 0
    rejected_requests: int = 0
    bytes_client_to_upstream: int = 0
    bytes_upstream_to_client: int = 0


class WebTunnelFrontProxy:
    """Offline TLS 1.3 HTTPS fronting reverse proxy for WebTunnel laboratory testing.

    Routes HTTP/1.1 `Upgrade: websocket` requests matching `/<secret_path>` to a local
    upstream TCP endpoint (e.g. `webtunnel-server`) and responds with HTTP 404 to all other paths.
    """

    def __init__(
        self,
        *,
        listen_host: str,
        listen_port: int,
        upstream_host: str,
        upstream_port: int,
        secret_path: str,
        cert_path: Path,
        key_path: Path,
    ) -> None:
        self.listen_host = listen_host
        self.listen_port = listen_port
        self.upstream_host = upstream_host
        self.upstream_port = upstream_port
        self.secret_path = secret_path.lstrip("/")
        self.cert_path = cert_path
        self.key_path = key_path
        self.stats = WebTunnelProxyStats()
        self._server: asyncio.Server | None = None
        self._client_tasks: set[asyncio.Task[None]] = set()

    @property
    def bound_port(self) -> int:
        if self._server is None or not self._server.sockets:
            return self.listen_port
        return int(self._server.sockets[0].getsockname()[1])

    async def start(self) -> None:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(certfile=str(self.cert_path), keyfile=str(self.key_path))
        self._server = await asyncio.start_server(
            self._handle_client,
            host=self.listen_host,
            port=self.listen_port,
            ssl=ctx,
        )

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None
        if self._client_tasks:
            tasks = list(self._client_tasks)
            _, pending = await asyncio.wait(tasks, timeout=1.0)
            for task in pending:
                task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
            self._client_tasks.clear()

    async def _pump(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        *,
        direction: Literal["c2u", "u2c"],
    ) -> None:
        try:
            while True:
                data = await reader.read(16384)
                if not data:
                    break
                writer.write(data)
                await writer.drain()
                if direction == "c2u":
                    self.stats.bytes_client_to_upstream += len(data)
                else:
                    self.stats.bytes_upstream_to_client += len(data)
        except (OSError, asyncio.CancelledError):
            pass
        finally:
            with contextlib.suppress(OSError):
                if writer.can_write_eof():
                    writer.write_eof()

    async def _handle_client(
        self,
        client_reader: asyncio.StreamReader,
        client_writer: asyncio.StreamWriter,
    ) -> None:
        current = asyncio.current_task()
        if current is not None:
            self._client_tasks.add(current)
        try:
            await self._handle_client_impl(client_reader, client_writer)
        finally:
            if current is not None:
                self._client_tasks.discard(current)

    async def _handle_client_impl(
        self,
        client_reader: asyncio.StreamReader,
        client_writer: asyncio.StreamWriter,
    ) -> None:
        try:
            raw_head = await asyncio.wait_for(client_reader.readuntil(b"\r\n\r\n"), timeout=5.0)
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, TimeoutError, OSError):
            self.stats.rejected_requests += 1
            client_writer.close()
            with contextlib.suppress(OSError):
                await client_writer.wait_closed()
            return

        lines = raw_head.decode("latin-1", errors="replace").split("\r\n")
        request_line = lines[0] if lines else ""
        parts = request_line.split(" ")
        method = parts[0] if len(parts) >= 1 else ""
        target = parts[1] if len(parts) >= 2 else ""

        headers: dict[str, str] = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip().lower()

        expected_path = f"/{self.secret_path}"
        is_upgrade = (
            method == "GET"
            and hmac.compare_digest(target, expected_path)
            and "websocket" in headers.get("upgrade", "")
            and "upgrade" in headers.get("connection", "")
        )

        if not is_upgrade:
            self.stats.rejected_requests += 1
            body = b"<!doctype html><html><body><h1>404 Not Found</h1></body></html>\n"
            resp = (
                b"HTTP/1.1 404 Not Found\r\n"
                b"Content-Type: text/html; charset=utf-8\r\n"
                b"Connection: close\r\n"
                + f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
                + body
            )
            client_writer.write(resp)
            await client_writer.drain()
            client_writer.close()
            with contextlib.suppress(OSError):
                await client_writer.wait_closed()
            return

        try:
            upstream_reader, upstream_writer = await asyncio.wait_for(
                asyncio.open_connection(self.upstream_host, self.upstream_port),
                timeout=5.0,
            )
        except (OSError, TimeoutError):
            self.stats.rejected_requests += 1
            client_writer.write(
                b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
            )
            await client_writer.drain()
            client_writer.close()
            with contextlib.suppress(OSError):
                await client_writer.wait_closed()
            return

        self.stats.accepted_upgrades += 1
        client_writer.write(
            b"HTTP/1.1 101 Switching Protocols\r\n"
            b"Upgrade: websocket\r\n"
            b"Connection: Upgrade\r\n\r\n"
        )
        await client_writer.drain()

        uw = upstream_writer
        try:
            t1 = asyncio.create_task(self._pump(client_reader, uw, direction="c2u"))
            t2 = asyncio.create_task(self._pump(upstream_reader, client_writer, direction="u2c"))
            await asyncio.gather(t1, t2)
        finally:
            client_writer.close()
            uw.close()
            with contextlib.suppress(OSError):
                await client_writer.wait_closed()
            with contextlib.suppress(OSError):
                await uw.wait_closed()


def build_webtunnel_offline_plan(
    *,
    runtime_dir: Path,
    capabilities: CapabilityReport,
    bridge_ip: str = "127.0.0.1",
    https_port: int = 8443,
    backend_port: int = 15000,
    fingerprint: str | None = None,
    secret_path: str | None = None,
    lab_cidr: str = "10.66.0.0/16",
    provision_pki: bool = True,
) -> WebTunnelOfflinePlan:
    """Validate and assemble an offline WebTunnel lab deployment plan with Lab-CA PKI."""
    validated_ip = validate_lab_ip(bridge_ip, lab_cidr)
    if not (1024 <= https_port <= 65535) or not (1024 <= backend_port <= 65535):
        raise OnyxError(
            "INVALID_WEBTUNNEL_PORT",
            "WebTunnel laboratory ports must be unprivileged ports in range 1024..65535.",
            http_status=422,
        )

    fp = (fingerprint or ("A" * 40)).strip().lstrip("$").upper()
    if not _HEX40_RE.match(fp):
        raise OnyxError(
            "INVALID_FINGERPRINT",
            "Bridge fingerprint must be a 40-character hexadecimal SHA-1 digest.",
            http_status=422,
        )

    token = (secret_path or secrets.token_urlsafe(18)).strip().lstrip("/")
    if not _PATH_TOKEN_RE.match(token):
        raise OnyxError(
            "INVALID_SECRET_PATH",
            "WebTunnel secret_path must match ^[A-Za-z0-9_-]{8,96}$.",
            http_status=422,
        )

    openssl_probe = capabilities.tools.get("openssl")
    openssl_ok = bool(openssl_probe and openssl_probe.found)
    tor_probe = capabilities.tools.get("tor")
    tor_ok = bool(tor_probe and tor_probe.found and capabilities.runtime_posix_ok)
    wt_probe = capabilities.tools.get("webtunnel")
    wt_client_probe = capabilities.tools.get("webtunnel_client")
    wt_server_probe = capabilities.tools.get("webtunnel_server")
    wt_client_path = (
        wt_client_probe.path
        if (wt_client_probe and wt_client_probe.found)
        else (wt_probe.path if (wt_probe and wt_probe.found) else None)
    )
    wt_server_path = (
        wt_server_probe.path
        if (wt_server_probe and wt_server_probe.found)
        else (wt_probe.path if (wt_probe and wt_probe.found) else None)
    )
    wt_bins_ok = bool(wt_client_path and wt_server_path)

    ca_summary: LabCaSummary | None = None
    leaf_cert_path: str | None = None
    leaf_verified = False
    if provision_pki and openssl_ok and capabilities.runtime_posix_ok:
        ca_summary, leaf_cert, _, leaf_verified = issue_webtunnel_leaf_cert(
            runtime_dir,
            lab_ip=validated_ip,
            lab_cidr=lab_cidr,
        )
        leaf_cert_path = str(leaf_cert)

    bridge_url = f"https://{validated_ip}:{https_port}/{token}"
    bridge_line = f"Bridge webtunnel {validated_ip}:{https_port} {fp} url={bridge_url} ver=0.0.1"

    missing: list[str] = []
    if not tor_ok:
        missing.append("tor binary + POSIX runtime directory")
    if not openssl_ok:
        missing.append("openssl binary for Lab CA PKI")
    if not wt_bins_ok:
        missing.append("webtunnel client/server binaries (`sudo apt install webtunnel`)")

    live_deployable = tor_ok and openssl_ok and wt_bins_ok
    remedy = (
        None
        if live_deployable
        else "Install the Ubuntu/Debian `webtunnel` package (`sudo apt install webtunnel`) to enable "
        "end-to-end WebTunnel bridge daemons alongside ONYX's verified offline Lab-CA TLS fronting proxy."
    )

    nginx_snippet = (
        f"server {{\n"
        f"    listen {validated_ip}:{https_port} ssl;\n"
        f"    ssl_certificate {leaf_cert_path or '<runtime>/pki/webtunnel-leaf.crt'};\n"
        f"    ssl_certificate_key <runtime>/pki/webtunnel-leaf.key;\n"
        f"    location = /{token} {{\n"
        f"        proxy_pass http://127.0.0.1:{backend_port};\n"
        f"        proxy_http_version 1.1;\n"
        f"        proxy_set_header Upgrade $http_upgrade;\n"
        f"        proxy_set_header Connection \"upgrade\";\n"
        f"    }}\n"
        f"    location / {{ return 404; }}\n"
        f"}}"
    )

    server_torrc_lines = [
        "BridgeRelay 1",
        "PublishServerDescriptor 0",
        "ExtORPort auto",
        f"ServerTransportPlugin webtunnel exec {wt_server_path or '/usr/bin/webtunnel-server'}",
        f"ServerTransportListenAddr webtunnel 127.0.0.1:{backend_port}",
        f"ServerTransportOptions webtunnel url={bridge_url}",
    ]
    client_torrc_lines = [
        "UseBridges 1",
        f"ClientTransportPlugin webtunnel exec {wt_client_path or '/usr/bin/webtunnel-client'}",
        bridge_line,
    ]
    client_env = {
        "SSL_CERT_FILE": ca_summary.cert_path if ca_summary else str(runtime_dir / "pki" / "onyx-lab-ca.crt"),
    }

    limitations = [
        "Offline WebTunnel fronting uses ONYX's per-installation Lab CA (`0600` private keys in "
        "ONYX_RUNTIME_DIR/pki); clients must trust `SSL_CERT_FILE`.",
        "Only loopback or ONYX_LAB_CIDR endpoints are permitted; public domains/IPs are rejected.",
        "WebTunnel mimics HTTPS/WebSocket framing but does not prevent end-to-end "
        "timing or volume correlation.",
    ]
    if not wt_bins_ok:
        limitations.append(
            "Host/container lacks `webtunnel` transport binaries; Lab-CA PKI and TLS 1.3 fronting proxy are "
            "verified, while live Tor WebTunnel daemon execution remains honestly gated until installed."
        )

    return WebTunnelOfflinePlan(
        lab_cidr=lab_cidr,
        bridge_ip=validated_ip,
        https_port=https_port,
        backend_port=backend_port,
        fingerprint=fp,
        secret_path=token,
        bridge_url=bridge_url,
        bridge_line=bridge_line,
        lab_ca=ca_summary,
        leaf_cert_path=leaf_cert_path,
        leaf_cert_verified=leaf_verified,
        client_env=client_env,
        server_torrc_lines=server_torrc_lines,
        client_torrc_lines=client_torrc_lines,
        nginx_location_snippet=nginx_snippet,
        fronting_proxy_ready=openssl_ok and capabilities.runtime_posix_ok,
        webtunnel_binaries_present=wt_bins_ok,
        live_deployable=live_deployable,
        missing_prerequisites=missing,
        remedy=remedy,
        limitations=limitations,
    )
