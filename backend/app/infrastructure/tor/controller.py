"""Async Tor Control Protocol v1 client over AF_UNIX ControlSocket (zero threads per daemon).

Implements SAFECOOKIE/COOKIE authentication, synchronous command/reply framing, live 650 event
streaming, and pure parsers for CIRC, STREAM, ORCONN, BW, CIRC_BW, STATUS_CLIENT, GUARD,
HS_DESC, and GETINFO ns/all consensus snapshots.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import hmac
import os
import re
import shlex
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.core.errors import OnyxError
from app.core.logging import get_logger

logger = get_logger(__name__)

_SERVER_HASH_KEY = b"Tor safe cookie authentication server-to-controller hash"
_CLIENT_HASH_KEY = b"Tor safe cookie authentication controller-to-server hash"
_KW_RE = re.compile(r"^([A-Z0-9_]+)=(.*)$")
_HOP_RE = re.compile(r"^\$([0-9A-Fa-f]{40})(?:[~=](.+))?$")


@dataclass(frozen=True)
class ControlReply:
    code: int
    lines: list[str]
    data_blocks: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return 200 <= self.code < 300


@dataclass(frozen=True)
class ParsedHop:
    fingerprint: str
    nickname: str | None = None


@dataclass(frozen=True)
class ParsedCircuit:
    tor_circ_id: str
    status: str
    hops: list[ParsedHop]
    build_flags: list[str]
    purpose: str | None = None
    hs_state: str | None = None
    rend_query: str | None = None
    time_created: str | None = None
    reason: str | None = None
    remote_reason: str | None = None


@dataclass(frozen=True)
class ParsedStream:
    tor_stream_id: str
    status: str
    tor_circ_id: str | None
    target: str
    purpose: str | None = None
    reason: str | None = None


@dataclass(frozen=True)
class ParsedOrconn:
    target: str
    status: str
    fingerprint: str | None = None
    nickname: str | None = None
    reason: str | None = None
    ncircs: int | None = None
    conn_id: str | None = None


@dataclass(frozen=True)
class ConsensusRouterEntry:
    nickname: str
    fingerprint: str
    published: str
    address: str
    or_port: int
    dir_port: int
    flags: list[str] = field(default_factory=list)
    bandwidth: int | None = None


@dataclass(frozen=True)
class BootstrapStatus:
    progress: int
    tag: str
    summary: str


@dataclass(frozen=True)
class ParsedHsDesc:
    action: str
    address: str
    auth_type: str | None = None
    hsdir_fingerprint: str | None = None
    hsdir_nickname: str | None = None
    reason: str | None = None


@dataclass(frozen=True)
class ParsedGuard:
    guard_type: str
    fingerprint: str | None
    nickname: str | None
    status: str


def parse_hop_token(token: str) -> ParsedHop:
    m = _HOP_RE.match(token.strip())
    if m:
        return ParsedHop(fingerprint=m.group(1).upper(), nickname=m.group(2))
    cleaned = token.strip().lstrip("$")
    if "~" in cleaned:
        fp, nick = cleaned.split("~", 1)
        return ParsedHop(fingerprint=fp.upper(), nickname=nick)
    if "=" in cleaned:
        fp, nick = cleaned.split("=", 1)
        return ParsedHop(fingerprint=fp.upper(), nickname=nick)
    return ParsedHop(fingerprint=cleaned.upper(), nickname=None)


def parse_circ_line(raw: str) -> ParsedCircuit | None:
    """Parse a Tor `CIRC` event body or `GETINFO circuit-status` line."""
    tokens = raw.strip().split()
    if len(tokens) < 2:
        return None
    circ_id = tokens[0]
    status = tokens[1].upper()
    idx = 2
    hops: list[ParsedHop] = []

    if idx < len(tokens):
        maybe_path = tokens[idx]
        # Path starts with '$' (or is a comma list of relay identifiers) and is not KEY=VAL
        if maybe_path.startswith("$") or not _KW_RE.match(maybe_path):
            hops = [parse_hop_token(part) for part in maybe_path.split(",") if part.strip()]
            idx += 1

    kvs: dict[str, str] = {}
    for tok in tokens[idx:]:
        m = _KW_RE.match(tok)
        if m:
            kvs[m.group(1)] = m.group(2)

    raw_flags = kvs.get("BUILD_FLAGS", "")
    build_flags = [f for f in raw_flags.split(",") if f] if raw_flags else []
    return ParsedCircuit(
        tor_circ_id=circ_id,
        status=status,
        hops=hops,
        build_flags=build_flags,
        purpose=kvs.get("PURPOSE"),
        hs_state=kvs.get("HS_STATE"),
        rend_query=kvs.get("REND_QUERY"),
        time_created=kvs.get("TIME_CREATED"),
        reason=kvs.get("REASON"),
        remote_reason=kvs.get("REMOTE_REASON"),
    )


def parse_stream_line(raw: str) -> ParsedStream | None:
    """Parse a Tor `STREAM` event body or `GETINFO stream-status` line."""
    tokens = raw.strip().split()
    if len(tokens) < 4:
        return None
    stream_id = tokens[0]
    status = tokens[1].upper()
    circ_raw = tokens[2]
    tor_circ_id = None if circ_raw == "0" else circ_raw
    target = tokens[3]

    kvs: dict[str, str] = {}
    for tok in tokens[4:]:
        m = _KW_RE.match(tok)
        if m:
            kvs[m.group(1)] = m.group(2)
    return ParsedStream(
        tor_stream_id=stream_id,
        status=status,
        tor_circ_id=tor_circ_id,
        target=target,
        purpose=kvs.get("PURPOSE"),
        reason=kvs.get("REASON"),
    )


def parse_orconn_line(raw: str) -> ParsedOrconn | None:
    """Parse a Tor `ORCONN` event body or `GETINFO orconn-status` line."""
    tokens = raw.strip().split()
    if len(tokens) < 2:
        return None
    target = tokens[0]
    status = tokens[1].upper()
    hop = parse_hop_token(target) if target.startswith("$") else None
    kvs: dict[str, str] = {}
    for tok in tokens[2:]:
        m = _KW_RE.match(tok)
        if m:
            kvs[m.group(1)] = m.group(2)
    ncircs: int | None = None
    if "NCIRCS" in kvs:
        with contextlib.suppress(ValueError):
            ncircs = int(kvs["NCIRCS"])
    return ParsedOrconn(
        target=target,
        status=status,
        fingerprint=hop.fingerprint if hop else None,
        nickname=hop.nickname if hop else None,
        reason=kvs.get("REASON"),
        ncircs=ncircs,
        conn_id=kvs.get("ID"),
    )


def parse_ns_all(raw: str) -> list[ConsensusRouterEntry]:
    """Parse `GETINFO ns/all` router status entries with exact hex fingerprint decoding."""
    entries: list[ConsensusRouterEntry] = []
    current: dict[str, Any] | None = None

    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("r "):
            if current is not None:
                entries.append(ConsensusRouterEntry(**current))
            parts = line.split()
            if len(parts) < 9:
                current = None
                continue
            nickname = parts[1]
            ident_b64 = parts[2]
            padded = ident_b64 + "=" * (-len(ident_b64) % 4)
            try:
                fp_hex = base64.b64decode(padded).hex().upper()
            except ValueError:
                fp_hex = ident_b64
            published = f"{parts[4]}T{parts[5]}Z"
            address = parts[6]
            try:
                or_port = int(parts[7])
                dir_port = int(parts[8])
            except ValueError:
                or_port, dir_port = 0, 0
            current = {
                "nickname": nickname,
                "fingerprint": fp_hex,
                "published": published,
                "address": address,
                "or_port": or_port,
                "dir_port": dir_port,
                "flags": [],
                "bandwidth": None,
            }
        elif line.startswith("s ") and current is not None:
            current["flags"] = line.split()[1:]
        elif line.startswith("w ") and current is not None:
            for tok in line.split()[1:]:
                if tok.startswith("Bandwidth="):
                    with contextlib.suppress(ValueError):
                        current["bandwidth"] = int(tok.split("=", 1)[1])

    if current is not None:
        entries.append(ConsensusRouterEntry(**current))
    return entries


def parse_bootstrap_status(raw: str) -> BootstrapStatus | None:
    """Parse `STATUS_CLIENT` or `GETINFO status/bootstrap-phase` bootstrap progress."""
    if "BOOTSTRAP" not in raw:
        return None
    progress_m = re.search(r"PROGRESS=(\d+)", raw)
    tag_m = re.search(r"TAG=([^\s]+)", raw)
    summary_m = re.search(r'SUMMARY="([^"]*)"', raw)
    if not progress_m:
        return None
    return BootstrapStatus(
        progress=min(100, max(0, int(progress_m.group(1)))),
        tag=tag_m.group(1) if tag_m else "",
        summary=summary_m.group(1) if summary_m else "",
    )


def parse_bw_line(raw: str) -> tuple[int, int] | None:
    parts = raw.strip().split()
    if len(parts) < 2:
        return None
    try:
        return int(parts[0]), int(parts[1])
    except ValueError:
        return None


def parse_circ_bw_line(raw: str) -> tuple[str, int, int] | None:
    kvs: dict[str, str] = {}
    for tok in raw.strip().split():
        m = _KW_RE.match(tok)
        if m:
            kvs[m.group(1)] = m.group(2)
    circ_id = kvs.get("ID")
    if not circ_id:
        return None
    try:
        read_b = int(kvs.get("READ", "0"))
        written_b = int(kvs.get("WRITTEN", "0"))
    except ValueError:
        return None
    return circ_id, read_b, written_b


def parse_hs_desc_line(raw: str) -> ParsedHsDesc | None:
    parts = raw.strip().split()
    if len(parts) < 2:
        return None
    action = parts[0].upper()
    address = parts[1]
    auth_type = parts[2] if len(parts) > 2 else None
    hsdir_fp: str | None = None
    hsdir_nick: str | None = None
    if len(parts) > 3 and parts[3].startswith("$"):
        hop = parse_hop_token(parts[3])
        hsdir_fp = hop.fingerprint
        hsdir_nick = hop.nickname
    reason: str | None = None
    for tok in parts[4:]:
        if tok.startswith("REASON="):
            reason = tok.split("=", 1)[1]
    return ParsedHsDesc(
        action=action,
        address=address,
        auth_type=auth_type,
        hsdir_fingerprint=hsdir_fp,
        hsdir_nickname=hsdir_nick,
        reason=reason,
    )


def parse_guard_line(raw: str) -> ParsedGuard | None:
    parts = raw.strip().split()
    if len(parts) < 3:
        return None
    guard_type = parts[0]
    hop = parse_hop_token(parts[1]) if parts[1].startswith("$") else None
    status = parts[2]
    return ParsedGuard(
        guard_type=guard_type,
        fingerprint=hop.fingerprint if hop else None,
        nickname=hop.nickname if hop else parts[1],
        status=status,
    )


EventCallback = Callable[[str, str], Awaitable[None]]


class TorControlClient:
    """Async Tor control-protocol client using a single asyncio StreamReader/Writer per daemon."""

    def __init__(
        self,
        control_socket: Path,
        *,
        node_id: str,
        on_event: EventCallback | None = None,
        on_disconnect: Callable[[str], Awaitable[None]] | None = None,
    ) -> None:
        self.control_socket = control_socket
        self.node_id = node_id
        self._on_event = on_event
        self._on_disconnect = on_disconnect
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._reader_task: asyncio.Task[None] | None = None
        self._cmd_lock = asyncio.Lock()
        self._pending_future: asyncio.Future[ControlReply] | None = None
        self._connected = False
        self._closing = False

    @property
    def connected(self) -> bool:
        return self._connected and self._writer is not None and not self._writer.is_closing()

    async def connect(self, *, timeout_s: float = 10.0) -> None:
        """Open the AF_UNIX ControlSocket, spawn reader task, and authenticate via SAFECOOKIE/COOKIE."""
        self._closing = False
        reader, writer = await asyncio.wait_for(
            asyncio.open_unix_connection(str(self.control_socket)),
            timeout=timeout_s,
        )
        self._reader = reader
        self._writer = writer
        self._connected = True
        self._reader_task = asyncio.create_task(
            self._read_loop(), name=f"onyx-torctl-{self.node_id}"
        )
        try:
            await self._authenticate()
        except Exception:
            await self.close()
            raise

    async def close(self) -> None:
        """Close the control connection and cancel the reader task cleanly."""
        self._closing = True
        self._connected = False
        if self._pending_future and not self._pending_future.done():
            self._pending_future.set_exception(ConnectionError("TorControlClient closed"))
        if self._reader_task is not None:
            self._reader_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._reader_task
            self._reader_task = None
        if self._writer is not None:
            self._writer.close()
            with contextlib.suppress(Exception):
                await self._writer.wait_closed()
            self._writer = None
        self._reader = None

    async def _authenticate(self) -> None:
        info = await self.send_command("PROTOCOLINFO 1")
        if not info.ok:
            raise OnyxError(
                "TOR_CONTROL_AUTH_FAILED",
                f"PROTOCOLINFO failed on '{self.node_id}': {' | '.join(info.lines)}",
                http_status=500,
            )

        methods: set[str] = set()
        cookie_file: str | None = None
        for line in info.lines:
            if line.startswith("AUTH "):
                for tok in shlex.split(line[5:]):
                    if tok.startswith("METHODS="):
                        methods.update(m.strip().upper() for m in tok[8:].split(",") if m.strip())
                    elif tok.startswith("COOKIEFILE="):
                        cookie_file = tok[11:]

        if "SAFECOOKIE" in methods and cookie_file:
            cookie_bytes = await asyncio.to_thread(Path(cookie_file).read_bytes)
            client_nonce = os.urandom(32)
            chal = await self.send_command(f"AUTHCHALLENGE SAFECOOKIE {client_nonce.hex().upper()}")
            if not chal.ok or not chal.lines:
                raise OnyxError(
                    "TOR_CONTROL_AUTH_FAILED",
                    f"AUTHCHALLENGE SAFECOOKIE failed on '{self.node_id}': {' | '.join(chal.lines)}",
                    http_status=500,
                )
            chal_kvs: dict[str, str] = {}
            for tok in chal.lines[0].split():
                if "=" in tok:
                    k, v = tok.split("=", 1)
                    chal_kvs[k.upper()] = v
            server_hash = bytes.fromhex(chal_kvs["SERVERHASH"])
            server_nonce = bytes.fromhex(chal_kvs["SERVERNONCE"])
            expected_server = hmac.new(
                _SERVER_HASH_KEY,
                cookie_bytes + client_nonce + server_nonce,
                hashlib.sha256,
            ).digest()
            if not hmac.compare_digest(server_hash, expected_server):
                raise OnyxError(
                    "TOR_CONTROL_AUTH_FAILED",
                    f"SAFECOOKIE server HMAC verification failed on '{self.node_id}'.",
                    http_status=500,
                )
            client_hash = hmac.new(
                _CLIENT_HASH_KEY,
                cookie_bytes + client_nonce + server_nonce,
                hashlib.sha256,
            ).digest()
            auth = await self.send_command(f"AUTHENTICATE {client_hash.hex().upper()}")
        elif "COOKIE" in methods and cookie_file:
            cookie_bytes = await asyncio.to_thread(Path(cookie_file).read_bytes)
            auth = await self.send_command(f"AUTHENTICATE {cookie_bytes.hex().upper()}")
        elif "NULL" in methods:
            auth = await self.send_command("AUTHENTICATE")
        else:
            raise OnyxError(
                "TOR_CONTROL_AUTH_FAILED",
                f"No supported Tor control auth method on '{self.node_id}' (methods={sorted(methods)}).",
                http_status=500,
            )

        if not auth.ok:
            raise OnyxError(
                "TOR_CONTROL_AUTH_FAILED",
                f"Tor control authentication rejected on '{self.node_id}': {' | '.join(auth.lines)}",
                http_status=500,
            )

    async def send_command(self, command: str, *, timeout_s: float = 10.0) -> ControlReply:
        """Send a single control-protocol command and await its complete reply."""
        if not self.connected or self._writer is None:
            raise ConnectionError(f"Tor control socket for '{self.node_id}' is not connected.")
        async with self._cmd_lock:
            loop = asyncio.get_running_loop()
            fut: asyncio.Future[ControlReply] = loop.create_future()
            self._pending_future = fut
            self._writer.write(f"{command}\r\n".encode())
            await self._writer.drain()
            try:
                return await asyncio.wait_for(fut, timeout=timeout_s)
            finally:
                if self._pending_future is fut:
                    self._pending_future = None

    async def get_info(self, key: str, *, timeout_s: float = 10.0) -> str:
        """Query `GETINFO <key>` and return the decoded value (single-line or multi-line)."""
        reply = await self.send_command(f"GETINFO {key}", timeout_s=timeout_s)
        if not reply.ok:
            raise OnyxError(
                "TOR_CONTROL_ERROR",
                f"GETINFO {key} failed on '{self.node_id}': {' | '.join(reply.lines)}",
                http_status=502,
            )
        if key in reply.data_blocks:
            return reply.data_blocks[key]
        prefix = f"{key}="
        for line in reply.lines:
            if line.startswith(prefix):
                return line[len(prefix) :]
        return ""

    async def set_events(self, events: list[str]) -> None:
        cmd = "SETEVENTS " + " ".join(events) if events else "SETEVENTS"
        reply = await self.send_command(cmd)
        if not reply.ok:
            raise OnyxError(
                "TOR_CONTROL_ERROR",
                f"SETEVENTS failed on '{self.node_id}': {' | '.join(reply.lines)}",
                http_status=502,
            )

    async def signal(self, sig: str) -> None:
        reply = await self.send_command(f"SIGNAL {sig}")
        if not reply.ok:
            raise OnyxError(
                "TOR_CONTROL_ERROR",
                f"SIGNAL {sig} failed on '{self.node_id}': {' | '.join(reply.lines)}",
                http_status=502,
            )

    async def set_conf(self, options: dict[str, str]) -> None:
        pairs = " ".join(f'{k}="{v}"' if " " in str(v) else f"{k}={v}" for k, v in options.items())
        reply = await self.send_command(f"SETCONF {pairs}")
        if not reply.ok:
            raise OnyxError(
                "TOR_CONTROL_ERROR",
                f"SETCONF failed on '{self.node_id}': {' | '.join(reply.lines)}",
                http_status=502,
            )

    async def get_conf(self, keys: list[str], *, timeout_s: float = 10.0) -> dict[str, list[str]]:
        """Query `GETCONF <k1> <k2> ...` and return a mapping of option name -> list of values."""
        if not keys:
            return {}
        cmd = "GETCONF " + " ".join(keys)
        reply = await self.send_command(cmd, timeout_s=timeout_s)
        if not reply.ok:
            raise OnyxError(
                "TOR_CONTROL_ERROR",
                f"GETCONF failed on '{self.node_id}': {' | '.join(reply.lines)}",
                http_status=502,
            )
        result: dict[str, list[str]] = {k: [] for k in keys}
        key_lookup = {k.lower(): k for k in keys}
        for line in reply.lines:
            raw = line.strip()
            if not raw or raw == "OK":
                continue
            if "=" in raw:
                k, v = raw.split("=", 1)
                canonical = key_lookup.get(k.strip().lower(), k.strip())
                result.setdefault(canonical, []).append(v.strip())
            else:
                canonical = key_lookup.get(raw.lower(), raw)
                result.setdefault(canonical, [])
        return result

    async def reset_conf(self, keys: list[str], *, timeout_s: float = 10.0) -> None:
        """Reset runtime options back to defaults via `RESETCONF <k1> <k2> ...`."""
        if not keys:
            return
        reply = await self.send_command("RESETCONF " + " ".join(keys), timeout_s=timeout_s)
        if not reply.ok:
            raise OnyxError(
                "TOR_CONTROL_ERROR",
                f"RESETCONF failed on '{self.node_id}': {' | '.join(reply.lines)}",
                http_status=502,
            )

    async def extend_circuit(
        self,
        circ_id: str,
        fingerprints: list[str],
        *,
        purpose: str | None = None,
    ) -> str:
        path_str = ",".join(fp.lstrip("$").upper() for fp in fingerprints)
        cmd = f"EXTENDCIRCUIT {circ_id} {path_str}"
        if purpose:
            cmd += f" purpose={purpose}"
        reply = await self.send_command(cmd)
        if not reply.ok:
            raise OnyxError(
                "TOR_CONTROL_ERROR",
                f"EXTENDCIRCUIT failed on '{self.node_id}': {' | '.join(reply.lines)}",
                http_status=502,
            )
        # Expected reply: "250 EXTENDED <circ_id>"
        for line in reply.lines:
            parts = line.split()
            if len(parts) >= 2 and parts[0].upper() == "EXTENDED":
                return parts[1]
        return circ_id

    async def attach_stream(self, stream_id: str, circ_id: str) -> None:
        reply = await self.send_command(f"ATTACHSTREAM {stream_id} {circ_id}")
        if not reply.ok:
            raise OnyxError(
                "TOR_CONTROL_ERROR",
                f"ATTACHSTREAM failed on '{self.node_id}': {' | '.join(reply.lines)}",
                http_status=502,
            )

    async def close_circuit(self, circ_id: str) -> None:
        reply = await self.send_command(f"CLOSECIRCUIT {circ_id}")
        if not reply.ok:
            raise OnyxError(
                "TOR_CONTROL_ERROR",
                f"CLOSECIRCUIT failed on '{self.node_id}': {' | '.join(reply.lines)}",
                http_status=502,
            )

    async def _read_data_block(self) -> str:
        assert self._reader is not None
        chunks: list[str] = []
        while True:
            raw = await self._reader.readline()
            if not raw:
                raise ConnectionError("EOF while reading Tor control data block")
            line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
            if line == ".":
                break
            if line.startswith(".."):
                line = line[1:]
            chunks.append(line)
        return "\n".join(chunks)

    async def _dispatch_event(self, event_lines: list[str], data_blocks: dict[str, str]) -> None:
        if not self._on_event or not event_lines:
            return
        first = event_lines[0]
        parts = first.split(" ", 1)
        event_name = parts[0].upper()
        body = parts[1] if len(parts) > 1 else ""
        if data_blocks:
            body = "\n".join(data_blocks.values())
        elif len(event_lines) > 1:
            body = "\n".join([body, *event_lines[1:]]).strip()
        try:
            await self._on_event(event_name, body)
        except Exception as exc:
            logger.warning(
                "tor_event_callback_error",
                node_id=self.node_id,
                tor_event=event_name,
                error=str(exc),
            )

    async def _read_loop(self) -> None:
        assert self._reader is not None
        sync_lines: list[str] = []
        sync_blocks: dict[str, str] = {}
        ev_lines: list[str] = []
        ev_blocks: dict[str, str] = {}

        try:
            while True:
                raw = await self._reader.readline()
                if not raw:
                    break
                line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                if len(line) < 4 or not line[:3].isdigit():
                    continue
                code = int(line[:3])
                sep = line[3]
                content = line[4:]

                if code == 650:
                    if sep == "+":
                        ev_lines.append(content)
                        ev_blocks[content.split()[0] if content else "data"] = (
                            await self._read_data_block()
                        )
                    elif sep == "-":
                        ev_lines.append(content)
                    else:
                        ev_lines.append(content)
                        lines_copy = ev_lines
                        blocks_copy = ev_blocks
                        ev_lines = []
                        ev_blocks = {}
                        await self._dispatch_event(lines_copy, blocks_copy)
                else:
                    if sep == "+":
                        key_name = content.split("=", 1)[0] if "=" in content else content
                        sync_lines.append(content)
                        sync_blocks[key_name] = await self._read_data_block()
                    elif sep == "-":
                        sync_lines.append(content)
                    else:
                        sync_lines.append(content)
                        reply = ControlReply(code=code, lines=sync_lines, data_blocks=sync_blocks)
                        sync_lines = []
                        sync_blocks = {}
                        if self._pending_future is not None and not self._pending_future.done():
                            self._pending_future.set_result(reply)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if not self._closing:
                logger.debug("tor_control_read_loop_ended", node_id=self.node_id, error=str(exc))
        finally:
            self._connected = False
            if self._pending_future is not None and not self._pending_future.done():
                self._pending_future.set_exception(ConnectionError("Tor control socket disconnected"))
            if not self._closing and self._on_disconnect is not None:
                with contextlib.suppress(Exception):
                    await self._on_disconnect(self.node_id)
