"""Async AF_UNIX JSON-RPC server for onyx-labd with SO_PEERCRED enforcement."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import socket
import struct
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from labd.ops.cap import (
    op_cap_start,
    op_cap_status,
    op_cap_stop,
    op_cap_validate_filter,
)
from labd.ops.common import LabOpError, LabRuntimeState
from labd.ops.fw import (
    op_fw_apply_country_dpi,
    op_fw_clear_country_dpi,
    op_fw_clear_selective_drop,
    op_fw_egress_lockdown,
    op_fw_heal_partition,
    op_fw_isolate_node,
    op_fw_isolation_stats,
    op_fw_partition,
    op_fw_selective_drop,
    op_fw_selective_drop_stats,
    op_fw_unisolate_node,
)
from labd.ops.lab import (
    op_lab_cleanup,
    op_lab_info,
    op_lab_inventory,
    op_lab_panic,
    op_lab_ping,
    op_lab_self_test,
    op_lab_verify_isolation,
)
from labd.ops.link import (
    op_link_create_bridge,
    op_link_create_veth,
    op_link_set_state,
    op_link_stats,
)
from labd.ops.ns import op_ns_create, op_ns_delete
from labd.ops.proc import (
    op_proc_read_tor_artifact,
    op_proc_run_probe,
    op_proc_set_auth_approved_routers,
    op_proc_signal,
    op_proc_spawn,
    op_proc_status,
    op_proc_stop,
    op_proc_tor_keygen,
)
from labd.ops.route import (
    op_route_apply_bgp_hijack,
    op_route_clear_bgp_hijack,
    op_route_list_bgp_hijack,
)
from labd.ops.tc import op_tc_apply, op_tc_clear, op_tc_show
from labd.schemas import (
    RPC_PARAM_MODELS,
    BridgeCreateParams,
    CapStartParams,
    CapStatusParams,
    CapStopParams,
    CapValidateFilterParams,
    FwClearCountryDpiParams,
    FwClearSelectiveDropParams,
    FwCountryDpiParams,
    FwHealPartitionParams,
    FwIsolateNodeParams,
    FwIsolationStatsParams,
    FwLockdownParams,
    FwPartitionParams,
    FwSelectiveDropParams,
    FwSelectiveDropStatsParams,
    FwUnisolateNodeParams,
    LabCleanupParams,
    LabPanicParams,
    LabVerifyIsolationParams,
    LinkSetStateParams,
    LinkStatsParams,
    NsCreateParams,
    NsDeleteParams,
    ProcReadTorArtifactParams,
    ProcRunProbeParams,
    ProcSetAuthApprovedRoutersParams,
    ProcSignalParams,
    ProcSpawnParams,
    ProcStatusParams,
    ProcStopParams,
    ProcTorKeygenParams,
    RouteApplyBgpHijackParams,
    RouteClearBgpHijackParams,
    RouteListBgpHijackParams,
    RpcError,
    RpcRequest,
    RpcResponse,
    TcApplyParams,
    TcClearParams,
    TcShowParams,
    VethCreateParams,
)

MAX_RPC_LINE_BYTES = 131_072
SO_PEERCRED = getattr(socket, "SO_PEERCRED", 17)

_READONLY_METHODS = frozenset(
    {
        "lab.ping",
        "lab.info",
        "lab.inventory",
        "link.stats",
        "tc.show",
        "proc.status",
        "proc.run_probe",
        "proc.read_tor_artifact",
        "cap.validate_filter",
        "cap.status",
        "fw.selective_drop_stats",
        "fw.isolation_stats",
        "route.list_bgp_hijack",
    }
)


def _log(log_dir: Path | None, event: str, **fields: Any) -> None:
    record = {
        "timestamp": datetime.now(UTC).isoformat(),
        "logger": "onyx.labd",
        "event": event,
        **fields,
    }
    line = json.dumps(record, sort_keys=True)
    print(line, flush=True)
    if log_dir is not None:
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            with (log_dir / "labd.log").open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        except OSError:
            pass


def dispatch_rpc_sync(
    state: LabRuntimeState,
    raw_payload: bytes,
    *,
    mutate_lock: threading.Lock | None = None,
) -> RpcResponse:
    """Validate and execute one closed JSON-RPC request synchronously (also directly unit-testable)."""
    req_id = "unknown"
    try:
        decoded = json.loads(raw_payload.decode("utf-8"))
        if isinstance(decoded, dict) and isinstance(decoded.get("id"), str):
            req_id = decoded["id"]
        req = RpcRequest.model_validate(decoded)
        req_id = req.id
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return RpcResponse(
            id=req_id,
            ok=False,
            error=RpcError(code="MALFORMED_JSON", message=f"Invalid JSON request: {exc}"),
        )
    except ValidationError as exc:
        return RpcResponse(
            id=req_id,
            ok=False,
            error=RpcError(
                code="INVALID_RPC_ENVELOPE",
                message="Request envelope failed strict schema validation.",
                details={"errors": exc.errors(include_url=False, include_context=False)},
            ),
        )

    param_model = RPC_PARAM_MODELS.get(req.method)
    if param_model is None:
        return RpcResponse(
            id=req.id,
            ok=False,
            error=RpcError(
                code="UNKNOWN_METHOD",
                message=f"Method '{req.method}' is not in the onyx-labd closed RPC allow-list.",
            ),
        )

    try:
        validated = param_model.model_validate(req.params)
    except ValidationError as exc:
        return RpcResponse(
            id=req.id,
            ok=False,
            error=RpcError(
                code="INVALID_PARAMS",
                message=f"Parameters for '{req.method}' failed validation.",
                details={"errors": exc.errors(include_url=False, include_context=False)},
            ),
        )

    def _invoke() -> dict[str, Any]:
        m = req.method
        if m == "lab.ping":
            return op_lab_ping(state)
        if m == "lab.info":
            return op_lab_info(state)
        if m == "lab.self_test":
            return op_lab_self_test(state)
        if m == "lab.inventory":
            return op_lab_inventory(state)
        if m == "lab.cleanup":
            assert isinstance(validated, LabCleanupParams)
            return op_lab_cleanup(state, validated)
        if m == "lab.panic":
            assert isinstance(validated, LabPanicParams)
            return op_lab_panic(state, validated)
        if m == "lab.verify_isolation":
            assert isinstance(validated, LabVerifyIsolationParams)
            return op_lab_verify_isolation(state, validated)
        if m == "ns.create":
            assert isinstance(validated, NsCreateParams)
            return op_ns_create(state, validated)
        if m == "ns.delete":
            assert isinstance(validated, NsDeleteParams)
            return op_ns_delete(state, validated)
        if m == "link.create_bridge":
            assert isinstance(validated, BridgeCreateParams)
            return op_link_create_bridge(state, validated)
        if m == "link.create_veth":
            assert isinstance(validated, VethCreateParams)
            return op_link_create_veth(state, validated)
        if m == "link.set_state":
            assert isinstance(validated, LinkSetStateParams)
            return op_link_set_state(state, validated)
        if m == "link.stats":
            assert isinstance(validated, LinkStatsParams)
            return op_link_stats(state, validated)
        if m == "tc.apply":
            assert isinstance(validated, TcApplyParams)
            return op_tc_apply(state, validated)
        if m == "tc.clear":
            assert isinstance(validated, TcClearParams)
            return op_tc_clear(state, validated)
        if m == "tc.show":
            assert isinstance(validated, TcShowParams)
            return op_tc_show(state, validated)
        if m == "fw.egress_lockdown":
            assert isinstance(validated, FwLockdownParams)
            return op_fw_egress_lockdown(state, validated)
        if m == "fw.partition":
            assert isinstance(validated, FwPartitionParams)
            return op_fw_partition(state, validated)
        if m == "fw.heal_partition":
            assert isinstance(validated, FwHealPartitionParams)
            return op_fw_heal_partition(state, validated)
        if m == "fw.selective_drop":
            assert isinstance(validated, FwSelectiveDropParams)
            return op_fw_selective_drop(state, validated)
        if m == "fw.clear_selective_drop":
            assert isinstance(validated, FwClearSelectiveDropParams)
            return op_fw_clear_selective_drop(state, validated)
        if m == "fw.selective_drop_stats":
            assert isinstance(validated, FwSelectiveDropStatsParams)
            return op_fw_selective_drop_stats(state, validated)
        if m == "fw.isolate_node":
            assert isinstance(validated, FwIsolateNodeParams)
            return op_fw_isolate_node(state, validated)
        if m == "fw.unisolate_node":
            assert isinstance(validated, FwUnisolateNodeParams)
            return op_fw_unisolate_node(state, validated)
        if m == "fw.isolation_stats":
            assert isinstance(validated, FwIsolationStatsParams)
            return op_fw_isolation_stats(state, validated)
        if m == "fw.apply_country_dpi":
            assert isinstance(validated, FwCountryDpiParams)
            return op_fw_apply_country_dpi(state, validated)
        if m == "fw.clear_country_dpi":
            assert isinstance(validated, FwClearCountryDpiParams)
            return op_fw_clear_country_dpi(state, validated)
        if m == "route.apply_bgp_hijack":
            assert isinstance(validated, RouteApplyBgpHijackParams)
            return op_route_apply_bgp_hijack(state, validated)
        if m == "route.clear_bgp_hijack":
            assert isinstance(validated, RouteClearBgpHijackParams)
            return op_route_clear_bgp_hijack(state, validated)
        if m == "route.list_bgp_hijack":
            assert isinstance(validated, RouteListBgpHijackParams)
            return op_route_list_bgp_hijack(state, validated)
        if m == "proc.tor_keygen":
            assert isinstance(validated, ProcTorKeygenParams)
            return op_proc_tor_keygen(state, validated)
        if m == "proc.spawn":
            assert isinstance(validated, ProcSpawnParams)
            return op_proc_spawn(state, validated)
        if m == "proc.run_probe":
            assert isinstance(validated, ProcRunProbeParams)
            return op_proc_run_probe(state, validated)
        if m == "proc.signal":
            assert isinstance(validated, ProcSignalParams)
            return op_proc_signal(state, validated)
        if m == "proc.stop":
            assert isinstance(validated, ProcStopParams)
            return op_proc_stop(state, validated)
        if m == "proc.status":
            assert isinstance(validated, ProcStatusParams)
            return op_proc_status(state, validated)
        if m == "proc.read_tor_artifact":
            assert isinstance(validated, ProcReadTorArtifactParams)
            return op_proc_read_tor_artifact(state, validated)
        if m == "proc.set_auth_approved_routers":
            assert isinstance(validated, ProcSetAuthApprovedRoutersParams)
            return op_proc_set_auth_approved_routers(state, validated)
        if m == "cap.validate_filter":
            assert isinstance(validated, CapValidateFilterParams)
            return op_cap_validate_filter(state, validated)
        if m == "cap.start":
            assert isinstance(validated, CapStartParams)
            return op_cap_start(state, validated)
        if m == "cap.stop":
            assert isinstance(validated, CapStopParams)
            return op_cap_stop(state, validated)
        if m == "cap.status":
            assert isinstance(validated, CapStatusParams)
            return op_cap_status(state, validated)
        raise LabOpError("UNKNOWN_METHOD", f"Unhandled method '{m}'.")

    try:
        if mutate_lock is not None and req.method not in _READONLY_METHODS:
            with mutate_lock:
                result = _invoke()
        else:
            result = _invoke()
        return RpcResponse(id=req.id, ok=True, result=result)
    except LabOpError as exc:
        return RpcResponse(
            id=req.id,
            ok=False,
            error=RpcError(code=exc.code, message=exc.message, details=exc.details),
        )
    except ValueError as exc:
        return RpcResponse(
            id=req.id,
            ok=False,
            error=RpcError(code="VALIDATION_ERROR", message=str(exc)),
        )
    except Exception as exc:
        return RpcResponse(
            id=req.id,
            ok=False,
            error=RpcError(code="INTERNAL_LABD_ERROR", message=f"Unexpected labd error: {exc}"),
        )


def _get_peer_uid(writer: asyncio.StreamWriter) -> int | None:
    sock = writer.get_extra_info("socket")
    if sock is None:
        return None
    try:
        creds = sock.getsockopt(socket.SOL_SOCKET, SO_PEERCRED, struct.calcsize("3i"))
        _pid, uid, _gid = struct.unpack("3i", creds)
        return int(uid)
    except OSError:
        return None


class LabdServer:
    """Async AF_UNIX JSON-RPC daemon hosting onyx-labd operations."""

    def __init__(self, state: LabRuntimeState, socket_path: Path) -> None:
        self.state = state
        self.socket_path = socket_path
        self._mutate_lock = threading.Lock()
        self._server: asyncio.AbstractServer | None = None
        self._allowed_uids = {state.lab_uid, os.getuid()}

    async def start(self) -> None:
        self.socket_path.parent.mkdir(parents=True, exist_ok=True)
        if self.socket_path.exists():
            self.socket_path.unlink()

        self._server = await asyncio.start_unix_server(
            self._handle_client,
            path=str(self.socket_path),
            limit=MAX_RPC_LINE_BYTES,
        )
        os.chmod(self.socket_path, 0o660)
        _log(
            self.state.log_dir,
            "labd_rpc_listening",
            socket=str(self.socket_path),
            allowed_uids=sorted(self._allowed_uids),
            uid=os.getuid(),
            gid=os.getgid(),
        )

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None
        self.socket_path.unlink(missing_ok=True)

    async def _handle_client(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        peer_uid = _get_peer_uid(writer)
        if peer_uid is None or peer_uid not in self._allowed_uids:
            _log(
                self.state.log_dir,
                "labd_peercred_rejected",
                peer_uid=peer_uid,
                allowed_uids=sorted(self._allowed_uids),
            )
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()
            return

        try:
            while True:
                try:
                    raw_line = await reader.readline()
                except ValueError:
                    resp = RpcResponse(
                        id="unknown",
                        ok=False,
                        error=RpcError(
                            code="PAYLOAD_TOO_LARGE",
                            message=f"RPC message exceeds {MAX_RPC_LINE_BYTES} bytes.",
                        ),
                    )
                    writer.write((resp.model_dump_json() + "\n").encode("utf-8"))
                    await writer.drain()
                    break
                if not raw_line:
                    break
                if not raw_line.strip():
                    continue
                response = await asyncio.to_thread(
                    dispatch_rpc_sync,
                    self.state,
                    raw_line,
                    mutate_lock=self._mutate_lock,
                )
                writer.write((response.model_dump_json() + "\n").encode("utf-8"))
                await writer.drain()
        except (ConnectionResetError, BrokenPipeError):
            pass
        finally:
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()
