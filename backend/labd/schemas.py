"""Strict Pydantic v2 schemas for the closed onyx-labd JSON-RPC protocol."""

from __future__ import annotations

import ipaddress
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

NS_NAME_PATTERN = re.compile(r"^onyx-[a-z0-9]{4,12}-[a-z0-9]{1,12}$")
IFACE_NAME_PATTERN = re.compile(r"^(eth0|ox[a-z0-9]{1,13})$")
BRIDGE_NAME_PATTERN = re.compile(r"^oxbr[a-z0-9]{1,11}$")
DEPLOYMENT_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{3,48}$")
PARTITION_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{2,48}$")
DROP_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{2,48}$")
ISOLATION_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{2,48}$")
HIJACK_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{2,48}$")
PROC_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_.:-]{2,64}$")
CAPTURE_ID_PATTERN = re.compile(r"^cap_[a-zA-Z0-9_-]{4,44}$")

DEFAULT_LAB_CIDR = "10.66.0.0/16"


def validate_ns_name(value: str) -> str:
    if not NS_NAME_PATTERN.fullmatch(value):
        raise ValueError(f"Namespace '{value}' must match ^onyx-[a-z0-9]{{4,12}}-[a-z0-9]{{1,12}}$.")
    return value


def validate_iface_name(value: str) -> str:
    if len(value) > 15 or not IFACE_NAME_PATTERN.fullmatch(value):
        raise ValueError(f"Interface '{value}' must be 'eth0' or 'ox*' (<= 15 ASCII chars).")
    return value


def validate_bridge_name(value: str) -> str:
    if len(value) > 15 or not BRIDGE_NAME_PATTERN.fullmatch(value):
        raise ValueError(f"Bridge '{value}' must match ^oxbr[a-z0-9]{{1,11}}$ (<= 15 chars).")
    return value


def validate_lab_ipv4(value: str, lab_cidr: str = DEFAULT_LAB_CIDR) -> str:
    net = ipaddress.IPv4Network(lab_cidr, strict=False)
    ip = ipaddress.IPv4Address(value)
    if ip not in net or ip in (net.network_address, net.broadcast_address):
        raise ValueError(f"IPv4 address '{value}' is outside allowed lab CIDR '{net}'.")
    return str(ip)


def validate_lab_interface_cidr(value: str, lab_cidr: str = DEFAULT_LAB_CIDR) -> str:
    net = ipaddress.IPv4Network(lab_cidr, strict=False)
    iface = ipaddress.IPv4Interface(value)
    if iface.ip not in net or not iface.network.subnet_of(net):
        raise ValueError(f"Interface CIDR '{value}' is outside allowed lab CIDR '{net}'.")
    if iface.network.prefixlen < net.prefixlen or iface.network.prefixlen > 30:
        raise ValueError(f"Interface CIDR '{value}' has unsupported prefix length.")
    return str(iface)


def validate_lab_prefix(value: str, lab_cidr: str = DEFAULT_LAB_CIDR) -> str:
    net = ipaddress.IPv4Network(lab_cidr, strict=False)
    prefix = ipaddress.IPv4Network(value, strict=False)
    if not prefix.subnet_of(net):
        raise ValueError(f"BGP prefix '{value}' is outside allowed lab CIDR '{net}'.")
    if prefix.prefixlen < net.prefixlen or prefix.prefixlen > 32:
        raise ValueError(f"BGP prefix '{value}' has unsupported prefix length.")
    return str(prefix)


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EmptyParams(_StrictModel):
    pass


class LabCleanupParams(_StrictModel):
    deployment_id: str = Field(pattern=DEPLOYMENT_ID_PATTERN.pattern)


class LabPanicParams(_StrictModel):
    reason: str = Field(default="Operator triggered emergency stop", max_length=256)


class LabVerifyIsolationParams(_StrictModel):
    ns: str
    targets: list[str] = Field(
        default_factory=lambda: ["1.1.1.1:80", "8.8.8.8:53", "192.0.2.1:80"],
        min_length=1,
        max_length=8,
    )
    timeout_s: float = Field(default=1.5, ge=0.2, le=5.0)

    @field_validator("ns")
    @classmethod
    def _v_ns(cls, v: str) -> str:
        return validate_ns_name(v)

    @field_validator("targets")
    @classmethod
    def _v_targets(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in values:
            host, sep, port_s = item.rpartition(":")
            if not sep:
                raise ValueError(f"Target '{item}' must be '<ipv4>:<port>'.")
            ip = ipaddress.IPv4Address(host)
            port = int(port_s)
            if port < 1 or port > 65535:
                raise ValueError(f"Invalid port in target '{item}'.")
            cleaned.append(f"{ip}:{port}")
        return cleaned


class NsCreateParams(_StrictModel):
    deployment_id: str = Field(pattern=DEPLOYMENT_ID_PATTERN.pattern)
    name: str

    @field_validator("name")
    @classmethod
    def _v_name(cls, v: str) -> str:
        return validate_ns_name(v)


class NsDeleteParams(_StrictModel):
    name: str

    @field_validator("name")
    @classmethod
    def _v_name(cls, v: str) -> str:
        return validate_ns_name(v)


class BridgeCreateParams(_StrictModel):
    deployment_id: str = Field(pattern=DEPLOYMENT_ID_PATTERN.pattern)
    ns: str
    name: str
    addr: str | None = None

    @field_validator("ns")
    @classmethod
    def _v_ns(cls, v: str) -> str:
        return validate_ns_name(v)

    @field_validator("name")
    @classmethod
    def _v_name(cls, v: str) -> str:
        return validate_bridge_name(v)


class VethCreateParams(_StrictModel):
    deployment_id: str = Field(pattern=DEPLOYMENT_ID_PATTERN.pattern)
    ns_a: str
    ns_b: str
    if_a: str
    if_b: str
    addr_a: str | None = None
    addr_b: str | None = None
    bridge_a: str | None = None
    disable_offloads: bool = True

    @field_validator("ns_a", "ns_b")
    @classmethod
    def _v_ns(cls, v: str) -> str:
        return validate_ns_name(v)

    @field_validator("if_a", "if_b")
    @classmethod
    def _v_if(cls, v: str) -> str:
        return validate_iface_name(v)

    @field_validator("bridge_a")
    @classmethod
    def _v_br(cls, v: str | None) -> str | None:
        return validate_bridge_name(v) if v is not None else None


class LinkSetStateParams(_StrictModel):
    ns: str
    iface: str
    state: Literal["up", "down"]

    @field_validator("ns")
    @classmethod
    def _v_ns(cls, v: str) -> str:
        return validate_ns_name(v)

    @field_validator("iface")
    @classmethod
    def _v_if(cls, v: str) -> str:
        return validate_iface_name(v)


class LinkStatsParams(_StrictModel):
    ns: str
    iface: str

    @field_validator("ns")
    @classmethod
    def _v_ns(cls, v: str) -> str:
        return validate_ns_name(v)

    @field_validator("iface")
    @classmethod
    def _v_if(cls, v: str) -> str:
        return validate_iface_name(v)


class NetemSpec(_StrictModel):
    delay_ms: float = Field(default=0.0, ge=0.0, le=10_000.0)
    jitter_ms: float = Field(default=0.0, ge=0.0, le=5_000.0)
    jitter_distribution: Literal["uniform", "normal", "pareto", "paretonormal"] = "normal"
    loss_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    loss_correlation_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    duplicate_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    reorder_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    corrupt_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    rate_kbit: int | None = Field(default=None, ge=8, le=10_000_000)
    peer_ip: str | None = None

    @model_validator(mode="after")
    def _validate_combinations(self) -> NetemSpec:
        if self.reorder_pct > 0.0 and self.delay_ms <= 0.0:
            raise ValueError("reorder_pct > 0 requires delay_ms > 0 in Linux netem.")
        if self.jitter_ms > 0.0 and self.delay_ms <= 0.0:
            raise ValueError("jitter_ms > 0 requires delay_ms > 0 in Linux netem.")
        if self.peer_ip is not None:
            ipaddress.IPv4Address(self.peer_ip)
        return self

    def has_netem_impairments(self) -> bool:
        return any(
            val > 0.0
            for val in (
                self.delay_ms,
                self.jitter_ms,
                self.loss_pct,
                self.duplicate_pct,
                self.reorder_pct,
                self.corrupt_pct,
            )
        )

    def has_any_condition(self) -> bool:
        return self.has_netem_impairments() or self.rate_kbit is not None


class TcApplyParams(_StrictModel):
    ns: str
    iface: str
    spec: NetemSpec

    @field_validator("ns")
    @classmethod
    def _v_ns(cls, v: str) -> str:
        return validate_ns_name(v)

    @field_validator("iface")
    @classmethod
    def _v_if(cls, v: str) -> str:
        return validate_iface_name(v)


class TcClearParams(_StrictModel):
    ns: str
    iface: str

    @field_validator("ns")
    @classmethod
    def _v_ns(cls, v: str) -> str:
        return validate_ns_name(v)

    @field_validator("iface")
    @classmethod
    def _v_if(cls, v: str) -> str:
        return validate_iface_name(v)


class TcShowParams(_StrictModel):
    ns: str
    iface: str

    @field_validator("ns")
    @classmethod
    def _v_ns(cls, v: str) -> str:
        return validate_ns_name(v)

    @field_validator("iface")
    @classmethod
    def _v_if(cls, v: str) -> str:
        return validate_iface_name(v)


class FwLockdownParams(_StrictModel):
    deployment_id: str = Field(pattern=DEPLOYMENT_ID_PATTERN.pattern)
    ns: str
    lab_cidr: str

    @field_validator("ns")
    @classmethod
    def _v_ns(cls, v: str) -> str:
        return validate_ns_name(v)

    @field_validator("lab_cidr")
    @classmethod
    def _v_cidr(cls, v: str) -> str:
        net = ipaddress.IPv4Network(v, strict=False)
        if not net.is_private:
            raise ValueError(f"lab_cidr '{v}' must be RFC 1918 private.")
        return str(net)


class FwPartitionParams(_StrictModel):
    deployment_id: str = Field(pattern=DEPLOYMENT_ID_PATTERN.pattern)
    ns: str
    partition_id: str = Field(pattern=PARTITION_ID_PATTERN.pattern)
    set_a: list[str] = Field(min_length=1, max_length=64)
    set_b: list[str] = Field(min_length=1, max_length=64)

    @field_validator("ns")
    @classmethod
    def _v_ns(cls, v: str) -> str:
        return validate_ns_name(v)


class FwHealPartitionParams(_StrictModel):
    ns: str
    partition_id: str = Field(pattern=PARTITION_ID_PATTERN.pattern)

    @field_validator("ns")
    @classmethod
    def _v_ns(cls, v: str) -> str:
        return validate_ns_name(v)


class FwSelectiveDropParams(_StrictModel):
    deployment_id: str = Field(pattern=DEPLOYMENT_ID_PATTERN.pattern)
    ns: str
    drop_id: str = Field(pattern=DROP_ID_PATTERN.pattern)
    drop_probability: float = Field(ge=0.01, le=1.0)
    direction: Literal["egress", "ingress", "both"] = "both"
    peer_ip: str | None = None
    min_bytes: int | None = Field(default=None, ge=20, le=65535)
    max_bytes: int | None = Field(default=None, ge=20, le=65535)

    @field_validator("ns")
    @classmethod
    def _v_ns(cls, v: str) -> str:
        return validate_ns_name(v)

    @model_validator(mode="after")
    def _v_bounds(self) -> FwSelectiveDropParams:
        if self.peer_ip is not None:
            ipaddress.IPv4Address(self.peer_ip)
        if self.min_bytes is not None and self.max_bytes is not None and self.min_bytes > self.max_bytes:
            raise ValueError("min_bytes must be <= max_bytes.")
        return self


class FwClearSelectiveDropParams(_StrictModel):
    ns: str
    drop_id: str = Field(pattern=DROP_ID_PATTERN.pattern)

    @field_validator("ns")
    @classmethod
    def _v_ns(cls, v: str) -> str:
        return validate_ns_name(v)


class FwSelectiveDropStatsParams(_StrictModel):
    ns: str
    drop_id: str = Field(pattern=DROP_ID_PATTERN.pattern)

    @field_validator("ns")
    @classmethod
    def _v_ns(cls, v: str) -> str:
        return validate_ns_name(v)


class FwIsolateNodeParams(_StrictModel):
    deployment_id: str = Field(pattern=DEPLOYMENT_ID_PATTERN.pattern)
    ns: str
    isolation_id: str = Field(pattern=ISOLATION_ID_PATTERN.pattern)

    @field_validator("ns")
    @classmethod
    def _v_ns(cls, v: str) -> str:
        return validate_ns_name(v)


class FwUnisolateNodeParams(_StrictModel):
    ns: str
    isolation_id: str = Field(pattern=ISOLATION_ID_PATTERN.pattern)

    @field_validator("ns")
    @classmethod
    def _v_ns(cls, v: str) -> str:
        return validate_ns_name(v)


class FwIsolationStatsParams(_StrictModel):
    ns: str
    isolation_id: str = Field(pattern=ISOLATION_ID_PATTERN.pattern)

    @field_validator("ns")
    @classmethod
    def _v_ns(cls, v: str) -> str:
        return validate_ns_name(v)


class FwCountryDpiParams(_StrictModel):
    deployment_id: str = Field(pattern=DEPLOYMENT_ID_PATTERN.pattern)
    ns: str
    country_code: str = Field(pattern=r"^[A-Z]{2}$")
    mode: Literal[
        "off",
        "tls_directory_block",
        "active_probing_obfs4_block",
        "full_blackout",
    ]
    bypass_method: Literal["none", "webtunnel", "satellite_bridge"] = "none"
    webtunnel_port: int = Field(default=8443, ge=1, le=65535)

    @field_validator("ns")
    @classmethod
    def _v_ns(cls, v: str) -> str:
        return validate_ns_name(v)


class FwClearCountryDpiParams(_StrictModel):
    ns: str
    country_code: str = Field(pattern=r"^[A-Z]{2}$")

    @field_validator("ns")
    @classmethod
    def _v_ns(cls, v: str) -> str:
        return validate_ns_name(v)


class RouteApplyBgpHijackParams(_StrictModel):
    deployment_id: str = Field(pattern=DEPLOYMENT_ID_PATTERN.pattern)
    ns: str
    hijack_id: str = Field(pattern=HIJACK_ID_PATTERN.pattern)
    announced_prefix: str
    rogue_as: str = Field(pattern=r"^AS[0-9]{1,10}$")
    asymmetric_raptor: bool = False
    detour_delay_ms: float = Field(default=0.0, ge=0.0, le=2000.0)
    nexthop_ip: str | None = None

    @field_validator("ns")
    @classmethod
    def _v_ns(cls, v: str) -> str:
        return validate_ns_name(v)

    @field_validator("announced_prefix")
    @classmethod
    def _v_prefix(cls, v: str) -> str:
        return validate_lab_prefix(v)

    @field_validator("nexthop_ip")
    @classmethod
    def _v_nh(cls, v: str | None) -> str | None:
        return validate_lab_ipv4(v) if v is not None else None


class RouteClearBgpHijackParams(_StrictModel):
    ns: str
    hijack_id: str = Field(pattern=HIJACK_ID_PATTERN.pattern)

    @field_validator("ns")
    @classmethod
    def _v_ns(cls, v: str) -> str:
        return validate_ns_name(v)


class RouteListBgpHijackParams(_StrictModel):
    ns: str

    @field_validator("ns")
    @classmethod
    def _v_ns(cls, v: str) -> str:
        return validate_ns_name(v)


class ProcTorKeygenParams(_StrictModel):
    deployment_id: str = Field(pattern=DEPLOYMENT_ID_PATTERN.pattern)
    node_rel_dir: str = Field(pattern=r"^[a-zA-Z0-9_/-]{1,80}$")
    is_authority: bool = False
    address: str | None = None
    dir_port: int | None = Field(default=None, ge=1, le=65535)
    create_hs_dir: bool = False

    @field_validator("node_rel_dir")
    @classmethod
    def _v_rel_dir(cls, v: str) -> str:
        if ".." in v or v.startswith("/"):
            raise ValueError("node_rel_dir must be a safe relative path without '..'.")
        return v


class ProcSpawnParams(_StrictModel):
    deployment_id: str = Field(pattern=DEPLOYMENT_ID_PATTERN.pattern)
    proc_id: str = Field(pattern=PROC_ID_PATTERN.pattern)
    kind: Literal["tor", "onyx-httpd", "onyx-trafficgen", "onyx-loadgen"]
    ns: str
    torrc_rel_path: str | None = None
    log_rel_path: str | None = None
    listen_host: str | None = None
    http_port: int | None = Field(default=None, ge=1, le=65535)
    tcp_echo_port: int | None = Field(default=None, ge=1, le=65535)
    udp_echo_port: int | None = Field(default=None, ge=1, le=65535)
    generator_config: dict[str, Any] | None = None
    loadgen_config: dict[str, Any] | None = None

    @field_validator("ns")
    @classmethod
    def _v_ns(cls, v: str) -> str:
        return validate_ns_name(v)

    @field_validator("torrc_rel_path", "log_rel_path")
    @classmethod
    def _v_rel(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if ".." in v or v.startswith("/"):
            raise ValueError("Relative paths must not start with '/' or contain '..'.")
        if not re.fullmatch(r"[a-zA-Z0-9_./-]{1,120}", v):
            raise ValueError(f"Invalid relative path '{v}'.")
        return v


class ProcRunProbeParams(_StrictModel):
    ns: str
    probe_kind: Literal["tcp_rtt", "udp_seq", "http_download", "tor_ttfb", "containment"]
    target_host: str | None = None
    target_port: int | None = Field(default=None, ge=1, le=65535)
    socks_host: str | None = None
    socks_port: int | None = Field(default=None, ge=1, le=65535)
    http_path: str = Field(default="/", max_length=128)
    count: int = Field(default=10, ge=1, le=5000)
    rate_pps: int = Field(default=500, ge=1, le=5000)
    download_bytes: int = Field(default=524_288, ge=1024, le=33_554_432)
    timeout_s: float = Field(default=15.0, ge=0.5, le=120.0)
    targets: list[str] | None = None

    @field_validator("ns")
    @classmethod
    def _v_ns(cls, v: str) -> str:
        return validate_ns_name(v)


class ProcSignalParams(_StrictModel):
    proc_id: str = Field(pattern=PROC_ID_PATTERN.pattern)
    signal_name: Literal["SIGTERM", "SIGKILL", "SIGHUP", "SIGINT"]


class ProcStopParams(_StrictModel):
    proc_id: str = Field(pattern=PROC_ID_PATTERN.pattern)
    timeout_s: float = Field(default=5.0, ge=0.5, le=30.0)


class ProcStatusParams(_StrictModel):
    proc_id: str = Field(pattern=PROC_ID_PATTERN.pattern)


class ProcReadTorArtifactParams(_StrictModel):
    node_rel_dir: str = Field(pattern=r"^[a-zA-Z0-9_/-]{1,80}$")
    artifact: Literal["obfs4_bridgeline", "onion_hostname"]

    @field_validator("node_rel_dir")
    @classmethod
    def _v_rel_dir(cls, v: str) -> str:
        if ".." in v or v.startswith("/"):
            raise ValueError("node_rel_dir must be a safe relative path without '..'.")
        return v


class ProcSetAuthApprovedRoutersParams(_StrictModel):
    node_rel_dir: str = Field(pattern=r"^[a-zA-Z0-9_/-]{1,80}$")
    action: Literal["reject", "badexit", "clear"]
    fingerprint: str = Field(pattern=r"^[0-9A-Fa-f]{40}$")

    @field_validator("node_rel_dir")
    @classmethod
    def _v_rel_dir(cls, v: str) -> str:
        if ".." in v or v.startswith("/"):
            raise ValueError("node_rel_dir must be a safe relative path without '..'.")
        return v

    @field_validator("fingerprint")
    @classmethod
    def _v_fp(cls, v: str) -> str:
        return v.upper()


def validate_bpf_text(value: str) -> str:
    cleaned = value.strip()
    if len(cleaned) > 512:
        raise ValueError("BPF capture filter must be <= 512 characters.")
    for ch in cleaned:
        if ord(ch) < 32 or ord(ch) > 126:
            raise ValueError("BPF capture filter may contain printable ASCII characters only.")
    return cleaned


class CapValidateFilterParams(_StrictModel):
    bpf_filter: str = Field(default="", max_length=512)

    @field_validator("bpf_filter")
    @classmethod
    def _v_bpf(cls, v: str) -> str:
        return validate_bpf_text(v)


class CapStartParams(_StrictModel):
    deployment_id: str = Field(pattern=DEPLOYMENT_ID_PATTERN.pattern)
    capture_id: str = Field(pattern=CAPTURE_ID_PATTERN.pattern)
    ns: str
    iface: str
    rel_dir: str = Field(pattern=r"^[a-zA-Z0-9_/-]{2,96}$")
    bpf_filter: str = Field(default="", max_length=512)
    snaplen: int = Field(default=256, ge=64, le=262_144)
    max_bytes: int = Field(default=268_435_456, ge=65_536, le=4_294_967_296)
    max_seconds: int = Field(default=3600, ge=1, le=86_400)
    rotate_bytes: int | None = Field(default=None, ge=1_048_576, le=1_073_741_824)
    ring_files: int = Field(default=5, ge=1, le=50)
    capture_comment: str = Field(default="", max_length=2048)
    prefer_tool: Literal["auto", "dumpcap", "tcpdump"] = "auto"

    @field_validator("ns")
    @classmethod
    def _v_ns(cls, v: str) -> str:
        return validate_ns_name(v)

    @field_validator("iface")
    @classmethod
    def _v_if(cls, v: str) -> str:
        return validate_iface_name(v)

    @field_validator("rel_dir")
    @classmethod
    def _v_rel_dir(cls, v: str) -> str:
        if ".." in v or v.startswith("/"):
            raise ValueError("rel_dir must be a safe relative path without '..'.")
        return v

    @field_validator("bpf_filter")
    @classmethod
    def _v_bpf(cls, v: str) -> str:
        return validate_bpf_text(v)

    @field_validator("capture_comment")
    @classmethod
    def _v_comment(cls, v: str) -> str:
        if "\x00" in v:
            raise ValueError("capture_comment must not contain NUL bytes.")
        return v


class CapStopParams(_StrictModel):
    capture_id: str = Field(pattern=CAPTURE_ID_PATTERN.pattern)
    timeout_s: float = Field(default=5.0, ge=0.5, le=30.0)


class CapStatusParams(_StrictModel):
    capture_id: str = Field(pattern=CAPTURE_ID_PATTERN.pattern)


class RpcRequest(_StrictModel):
    id: str = Field(min_length=1, max_length=64)
    method: str = Field(min_length=3, max_length=64)
    params: dict[str, Any] = Field(default_factory=dict)


class RpcError(_StrictModel):
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class RpcResponse(_StrictModel):
    id: str
    ok: bool
    result: dict[str, Any] | None = None
    error: RpcError | None = None


RPC_PARAM_MODELS: dict[str, type[BaseModel]] = {
    "lab.ping": EmptyParams,
    "lab.info": EmptyParams,
    "lab.self_test": EmptyParams,
    "lab.inventory": EmptyParams,
    "lab.cleanup": LabCleanupParams,
    "lab.panic": LabPanicParams,
    "lab.verify_isolation": LabVerifyIsolationParams,
    "ns.create": NsCreateParams,
    "ns.delete": NsDeleteParams,
    "link.create_bridge": BridgeCreateParams,
    "link.create_veth": VethCreateParams,
    "link.set_state": LinkSetStateParams,
    "link.stats": LinkStatsParams,
    "tc.apply": TcApplyParams,
    "tc.clear": TcClearParams,
    "tc.show": TcShowParams,
    "fw.egress_lockdown": FwLockdownParams,
    "fw.partition": FwPartitionParams,
    "fw.heal_partition": FwHealPartitionParams,
    "fw.selective_drop": FwSelectiveDropParams,
    "fw.clear_selective_drop": FwClearSelectiveDropParams,
    "fw.selective_drop_stats": FwSelectiveDropStatsParams,
    "fw.isolate_node": FwIsolateNodeParams,
    "fw.unisolate_node": FwUnisolateNodeParams,
    "fw.isolation_stats": FwIsolationStatsParams,
    "fw.apply_country_dpi": FwCountryDpiParams,
    "fw.clear_country_dpi": FwClearCountryDpiParams,
    "route.apply_bgp_hijack": RouteApplyBgpHijackParams,
    "route.clear_bgp_hijack": RouteClearBgpHijackParams,
    "route.list_bgp_hijack": RouteListBgpHijackParams,
    "proc.tor_keygen": ProcTorKeygenParams,
    "proc.spawn": ProcSpawnParams,
    "proc.run_probe": ProcRunProbeParams,
    "proc.signal": ProcSignalParams,
    "proc.stop": ProcStopParams,
    "proc.status": ProcStatusParams,
    "proc.read_tor_artifact": ProcReadTorArtifactParams,
    "proc.set_auth_approved_routers": ProcSetAuthApprovedRoutersParams,
    "cap.validate_filter": CapValidateFilterParams,
    "cap.start": CapStartParams,
    "cap.stop": CapStopParams,
    "cap.status": CapStatusParams,
}
