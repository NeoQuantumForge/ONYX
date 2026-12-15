"""Typed async and sync AF_UNIX JSON-RPC client for onyx-labd."""

from __future__ import annotations

import asyncio
import json
import socket
import uuid
from pathlib import Path
from typing import Any

from app.core.errors import CapabilityUnavailableError, OnyxError
from labd.schemas import NetemSpec


def sync_labd_rpc(
    socket_path: Path,
    method: str,
    params: dict[str, Any] | None = None,
    *,
    timeout_s: float = 3.0,
) -> dict[str, Any] | None:
    """Synchronous one-shot JSON-RPC call to onyx-labd (for capability checks and CLI panic).

    Returns the parsed response dict or None if the socket is absent/unreachable.
    """
    if not socket_path.exists():
        return None
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(timeout_s)
    try:
        sock.connect(str(socket_path))
        req = {
            "id": f"sync-{uuid.uuid4().hex[:8]}",
            "method": method,
            "params": params or {},
        }
        sock.sendall((json.dumps(req) + "\n").encode("utf-8"))
        buf = b""
        while b"\n" not in buf:
            chunk = sock.recv(65536)
            if not chunk:
                break
            buf += chunk
        if not buf:
            return None
        parsed = json.loads(buf.decode("utf-8").splitlines()[0])
        return parsed if isinstance(parsed, dict) else None
    except (OSError, json.JSONDecodeError):
        return None
    finally:
        sock.close()


class LabdClient:
    """Async typed client communicating with onyx-labd over AF_UNIX newline-delimited JSON-RPC."""

    def __init__(self, socket_path: Path, *, default_timeout_s: float = 30.0) -> None:
        self.socket_path = socket_path
        self.default_timeout_s = default_timeout_s

    def is_socket_present(self) -> bool:
        return self.socket_path.exists()

    async def call(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        *,
        timeout_s: float | None = None,
    ) -> dict[str, Any]:
        """Execute a typed RPC method against onyx-labd and return the result payload."""
        effective_timeout = timeout_s if timeout_s is not None else self.default_timeout_s
        if not self.socket_path.exists():
            raise CapabilityUnavailableError(
                "labd",
                f"onyx-labd socket not found at '{self.socket_path}'.",
                "Start onyx-labd (`sudo ./scripts/onyx-labd.sh start` "
                "or `docker compose --profile netlab up -d`).",
            )

        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_unix_connection(str(self.socket_path), limit=1_048_576),
                timeout=min(5.0, effective_timeout),
            )
        except (OSError, TimeoutError) as exc:
            raise CapabilityUnavailableError(
                "labd",
                f"Unable to connect to onyx-labd at '{self.socket_path}': {exc}",
                "Verify onyx-labd is running and socket group permissions match backend GID.",
            ) from exc

        req_id = f"rpc-{uuid.uuid4().hex[:10]}"
        payload = json.dumps({"id": req_id, "method": method, "params": params or {}}) + "\n"
        try:
            writer.write(payload.encode("utf-8"))
            await asyncio.wait_for(writer.drain(), timeout=min(5.0, effective_timeout))
            raw_line = await asyncio.wait_for(reader.readline(), timeout=effective_timeout)
        except TimeoutError as exc:
            raise OnyxError(
                "LABD_RPC_TIMEOUT",
                f"onyx-labd RPC '{method}' timed out after {effective_timeout}s.",
                http_status=504,
            ) from exc
        except OSError as exc:
            raise CapabilityUnavailableError(
                "labd",
                f"onyx-labd connection failed during '{method}': {exc}",
                "Check onyx-labd logs and restart the daemon.",
            ) from exc
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:  # noqa: S110
                pass

        if not raw_line:
            raise OnyxError(
                "LABD_EMPTY_RESPONSE",
                f"onyx-labd closed the connection without responding to '{method}'.",
                http_status=502,
            )

        try:
            resp = json.loads(raw_line.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise OnyxError(
                "LABD_PROTOCOL_ERROR",
                f"Malformed JSON response from onyx-labd for '{method}': {exc}",
                http_status=502,
            ) from exc

        if not resp.get("ok"):
            err = resp.get("error") or {}
            code = str(err.get("code") or "LABD_ERROR")
            msg = str(err.get("message") or f"onyx-labd rejected '{method}'")
            status = 422 if code in ("INVALID_PARAMS", "VALIDATION_ERROR", "UNKNOWN_METHOD") else 500
            raise OnyxError(
                f"LABD_{code}",
                msg,
                http_status=status,
                extra={"labd_error": err},
            )

        result = resp.get("result")
        return result if isinstance(result, dict) else {}

    # --- Typed operation wrappers ---

    async def ping(self) -> dict[str, Any]:
        return await self.call("lab.ping", {}, timeout_s=3.0)

    async def info(self) -> dict[str, Any]:
        return await self.call("lab.info", {}, timeout_s=5.0)

    async def self_test(self) -> dict[str, Any]:
        return await self.call("lab.self_test", {}, timeout_s=20.0)

    async def inventory(self) -> dict[str, Any]:
        return await self.call("lab.inventory", {}, timeout_s=5.0)

    async def cleanup(self, deployment_id: str) -> dict[str, Any]:
        return await self.call("lab.cleanup", {"deployment_id": deployment_id}, timeout_s=30.0)

    async def panic(self, reason: str = "Operator triggered emergency stop") -> dict[str, Any]:
        return await self.call("lab.panic", {"reason": reason}, timeout_s=30.0)

    async def verify_isolation(
        self,
        ns: str,
        targets: list[str] | None = None,
        *,
        timeout_s: float = 1.5,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"ns": ns, "timeout_s": timeout_s}
        if targets is not None:
            params["targets"] = targets
        return await self.call("lab.verify_isolation", params, timeout_s=20.0)

    async def ns_create(self, deployment_id: str, name: str) -> dict[str, Any]:
        return await self.call("ns.create", {"deployment_id": deployment_id, "name": name})

    async def ns_delete(self, name: str) -> dict[str, Any]:
        return await self.call("ns.delete", {"name": name})

    async def link_create_bridge(
        self,
        deployment_id: str,
        ns: str,
        name: str,
        addr: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"deployment_id": deployment_id, "ns": ns, "name": name}
        if addr is not None:
            params["addr"] = addr
        return await self.call("link.create_bridge", params)

    async def link_create_veth(
        self,
        *,
        deployment_id: str,
        ns_a: str,
        ns_b: str,
        if_a: str,
        if_b: str,
        addr_a: str | None = None,
        addr_b: str | None = None,
        bridge_a: str | None = None,
        disable_offloads: bool = True,
    ) -> dict[str, Any]:
        return await self.call(
            "link.create_veth",
            {
                "deployment_id": deployment_id,
                "ns_a": ns_a,
                "ns_b": ns_b,
                "if_a": if_a,
                "if_b": if_b,
                "addr_a": addr_a,
                "addr_b": addr_b,
                "bridge_a": bridge_a,
                "disable_offloads": disable_offloads,
            },
        )

    async def link_set_state(self, ns: str, iface: str, state: str) -> dict[str, Any]:
        return await self.call("link.set_state", {"ns": ns, "iface": iface, "state": state})

    async def link_stats(self, ns: str, iface: str) -> dict[str, Any]:
        return await self.call("link.stats", {"ns": ns, "iface": iface}, timeout_s=5.0)

    async def tc_apply(self, ns: str, iface: str, spec: NetemSpec) -> dict[str, Any]:
        return await self.call(
            "tc.apply",
            {"ns": ns, "iface": iface, "spec": spec.model_dump(mode="json")},
        )

    async def tc_clear(self, ns: str, iface: str) -> dict[str, Any]:
        return await self.call("tc.clear", {"ns": ns, "iface": iface})

    async def tc_show(self, ns: str, iface: str) -> dict[str, Any]:
        return await self.call("tc.show", {"ns": ns, "iface": iface}, timeout_s=5.0)

    async def fw_egress_lockdown(self, deployment_id: str, ns: str, lab_cidr: str) -> dict[str, Any]:
        return await self.call(
            "fw.egress_lockdown",
            {"deployment_id": deployment_id, "ns": ns, "lab_cidr": lab_cidr},
        )

    async def fw_partition(
        self,
        deployment_id: str,
        ns: str,
        partition_id: str,
        set_a: list[str],
        set_b: list[str],
    ) -> dict[str, Any]:
        return await self.call(
            "fw.partition",
            {
                "deployment_id": deployment_id,
                "ns": ns,
                "partition_id": partition_id,
                "set_a": set_a,
                "set_b": set_b,
            },
        )

    async def fw_heal_partition(self, ns: str, partition_id: str) -> dict[str, Any]:
        return await self.call("fw.heal_partition", {"ns": ns, "partition_id": partition_id})

    async def fw_selective_drop(
        self,
        *,
        deployment_id: str,
        ns: str,
        drop_id: str,
        drop_probability: float,
        direction: str = "both",
        peer_ip: str | None = None,
        min_bytes: int | None = None,
        max_bytes: int | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "deployment_id": deployment_id,
            "ns": ns,
            "drop_id": drop_id,
            "drop_probability": drop_probability,
            "direction": direction,
        }
        if peer_ip is not None:
            params["peer_ip"] = peer_ip
        if min_bytes is not None:
            params["min_bytes"] = min_bytes
        if max_bytes is not None:
            params["max_bytes"] = max_bytes
        return await self.call("fw.selective_drop", params)

    async def fw_clear_selective_drop(self, ns: str, drop_id: str) -> dict[str, Any]:
        return await self.call("fw.clear_selective_drop", {"ns": ns, "drop_id": drop_id})

    async def fw_selective_drop_stats(self, ns: str, drop_id: str) -> dict[str, Any]:
        return await self.call(
            "fw.selective_drop_stats",
            {"ns": ns, "drop_id": drop_id},
            timeout_s=5.0,
        )

    async def fw_isolate_node(
        self,
        *,
        deployment_id: str,
        ns: str,
        isolation_id: str,
    ) -> dict[str, Any]:
        return await self.call(
            "fw.isolate_node",
            {"deployment_id": deployment_id, "ns": ns, "isolation_id": isolation_id},
        )

    async def fw_unisolate_node(self, ns: str, isolation_id: str) -> dict[str, Any]:
        return await self.call(
            "fw.unisolate_node",
            {"ns": ns, "isolation_id": isolation_id},
        )

    async def fw_isolation_stats(self, ns: str, isolation_id: str) -> dict[str, Any]:
        return await self.call(
            "fw.isolation_stats",
            {"ns": ns, "isolation_id": isolation_id},
            timeout_s=5.0,
        )

    async def fw_apply_country_dpi(
        self,
        *,
        deployment_id: str,
        ns: str,
        country_code: str,
        mode: str,
        bypass_method: str = "none",
        webtunnel_port: int = 8443,
    ) -> dict[str, Any]:
        return await self.call(
            "fw.apply_country_dpi",
            {
                "deployment_id": deployment_id,
                "ns": ns,
                "country_code": country_code,
                "mode": mode,
                "bypass_method": bypass_method,
                "webtunnel_port": webtunnel_port,
            },
        )

    async def fw_clear_country_dpi(self, ns: str, country_code: str) -> dict[str, Any]:
        return await self.call(
            "fw.clear_country_dpi",
            {"ns": ns, "country_code": country_code},
        )

    async def route_apply_bgp_hijack(
        self,
        *,
        deployment_id: str,
        ns: str,
        hijack_id: str,
        announced_prefix: str,
        rogue_as: str,
        asymmetric_raptor: bool = False,
        detour_delay_ms: float = 0.0,
        nexthop_ip: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "deployment_id": deployment_id,
            "ns": ns,
            "hijack_id": hijack_id,
            "announced_prefix": announced_prefix,
            "rogue_as": rogue_as,
            "asymmetric_raptor": asymmetric_raptor,
            "detour_delay_ms": detour_delay_ms,
        }
        if nexthop_ip is not None:
            params["nexthop_ip"] = nexthop_ip
        return await self.call("route.apply_bgp_hijack", params)

    async def route_clear_bgp_hijack(self, ns: str, hijack_id: str) -> dict[str, Any]:
        return await self.call(
            "route.clear_bgp_hijack",
            {"ns": ns, "hijack_id": hijack_id},
        )

    async def route_list_bgp_hijack(self, ns: str) -> dict[str, Any]:
        return await self.call("route.list_bgp_hijack", {"ns": ns}, timeout_s=5.0)

    async def proc_tor_keygen(
        self,
        *,
        deployment_id: str,
        node_rel_dir: str,
        is_authority: bool = False,
        address: str | None = None,
        dir_port: int | None = None,
        create_hs_dir: bool = False,
    ) -> dict[str, Any]:
        return await self.call(
            "proc.tor_keygen",
            {
                "deployment_id": deployment_id,
                "node_rel_dir": node_rel_dir,
                "is_authority": is_authority,
                "address": address,
                "dir_port": dir_port,
                "create_hs_dir": create_hs_dir,
            },
            timeout_s=30.0,
        )

    async def proc_spawn(self, params: dict[str, Any]) -> dict[str, Any]:
        return await self.call("proc.spawn", params, timeout_s=20.0)

    async def proc_run_probe(self, params: dict[str, Any], *, timeout_s: float = 45.0) -> dict[str, Any]:
        return await self.call("proc.run_probe", params, timeout_s=timeout_s)

    async def proc_signal(self, proc_id: str, signal_name: str) -> dict[str, Any]:
        return await self.call("proc.signal", {"proc_id": proc_id, "signal_name": signal_name})

    async def proc_stop(self, proc_id: str, timeout_s: float = 5.0) -> dict[str, Any]:
        return await self.call("proc.stop", {"proc_id": proc_id, "timeout_s": timeout_s})

    async def proc_status(self, proc_id: str) -> dict[str, Any]:
        return await self.call("proc.status", {"proc_id": proc_id}, timeout_s=5.0)

    async def proc_read_tor_artifact(
        self,
        node_rel_dir: str,
        artifact: str,
    ) -> dict[str, Any]:
        return await self.call(
            "proc.read_tor_artifact",
            {"node_rel_dir": node_rel_dir, "artifact": artifact},
            timeout_s=5.0,
        )

    async def proc_set_auth_approved_routers(
        self,
        *,
        node_rel_dir: str,
        action: str,
        fingerprint: str,
    ) -> dict[str, Any]:
        return await self.call(
            "proc.set_auth_approved_routers",
            {
                "node_rel_dir": node_rel_dir,
                "action": action,
                "fingerprint": fingerprint,
            },
            timeout_s=5.0,
        )

    async def cap_validate_filter(self, bpf_filter: str) -> dict[str, Any]:
        return await self.call(
            "cap.validate_filter",
            {"bpf_filter": bpf_filter},
            timeout_s=8.0,
        )

    async def cap_start(
        self,
        *,
        deployment_id: str,
        capture_id: str,
        ns: str,
        iface: str,
        rel_dir: str,
        bpf_filter: str = "",
        snaplen: int = 256,
        max_bytes: int = 268_435_456,
        max_seconds: int = 3600,
        rotate_bytes: int | None = None,
        ring_files: int = 5,
        capture_comment: str = "",
        prefer_tool: str = "auto",
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "deployment_id": deployment_id,
            "capture_id": capture_id,
            "ns": ns,
            "iface": iface,
            "rel_dir": rel_dir,
            "bpf_filter": bpf_filter,
            "snaplen": snaplen,
            "max_bytes": max_bytes,
            "max_seconds": max_seconds,
            "ring_files": ring_files,
            "capture_comment": capture_comment,
            "prefer_tool": prefer_tool,
        }
        if rotate_bytes is not None:
            params["rotate_bytes"] = rotate_bytes
        return await self.call("cap.start", params, timeout_s=15.0)

    async def cap_stop(self, capture_id: str, timeout_s: float = 5.0) -> dict[str, Any]:
        return await self.call(
            "cap.stop",
            {"capture_id": capture_id, "timeout_s": timeout_s},
            timeout_s=timeout_s + 10.0,
        )

    async def cap_status(self, capture_id: str) -> dict[str, Any]:
        return await self.call("cap.status", {"capture_id": capture_id}, timeout_s=5.0)
