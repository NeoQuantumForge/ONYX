"""Protocol and node-kind configuration registry for ONYX topologies.

Validates kind-specific configuration dictionaries (NETWORK_MODEL.md §2.2 & §2.3)
and enforces execution-mode constraints (e.g. introduction_point/rendezvous_point
are strictly simulated teaching annotations, never standalone daemons).
"""

from __future__ import annotations

import ipaddress
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.core.errors import OnyxError


class NodeKind(StrEnum):
    TOR_CLIENT = "tor_client"
    GUARD = "guard_relay"
    MIDDLE = "middle_relay"
    EXIT = "exit_relay"
    BRIDGE = "bridge"
    DIR_AUTH = "directory_authority"
    ONION_SERVICE = "onion_service"
    INTRO_POINT = "introduction_point"
    REND_POINT = "rendezvous_point"
    ADVERSARY = "adversary"
    ROUTER = "router"
    SERVER = "server"
    OBSERVER = "observer"
    SIMULATED_INFRA = "simulated_infrastructure"


class Execution(StrEnum):
    TOR_PROCESS = "tor_process"
    LAB_HOST = "lab_host"
    SIMULATED = "simulated"


class _NodeConfigBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    address: str | None = Field(
        default=None,
        description="Optional pinned IPv4 address within the topology lab CIDR.",
    )
    country_code: str | None = Field(
        default=None,
        pattern=r"^[A-Z]{2}$",
        description="Optional ISO-3166 alpha-2 country code pinned to this node (Phase 14).",
    )
    as_number: str | None = Field(
        default=None,
        max_length=24,
        description="Optional Autonomous System Number (e.g. AS24940) for AS-risk evaluation.",
    )
    as_org: str | None = Field(
        default=None,
        max_length=96,
        description="Optional Autonomous System organization name.",
    )
    jurisdiction_bloc: Literal["five_eyes", "nine_eyes", "fourteen_eyes", "non_aligned"] | None = Field(
        default=None,
        description="Optional intelligence-sharing bloc tag for correlation-risk warnings.",
    )
    transport_preference: (
        Literal[
            "auto",
            "subsea_fiber",
            "leo_satellite",
            "meo_satellite",
            "geo_satellite",
        ]
        | None
    ) = Field(
        default=None,
        description="Optional transport preference (fiber vs orbital shell) for Phase 14 physics.",
    )

    @field_validator("address")
    @classmethod
    def _validate_ipv4_syntax(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            return None
        try:
            # Accept plain IPv4 address or IPv4 interface notation (e.g. 10.66.1.11 or 10.66.1.11/24)
            if "/" in stripped:
                ipaddress.IPv4Interface(stripped)
            else:
                ipaddress.IPv4Address(stripped)
        except ValueError as exc:
            msg = f"Invalid IPv4 address '{value}'"
            raise ValueError(msg) from exc
        return stripped


class TorRelayConfig(_NodeConfigBase):
    nickname: str | None = Field(default=None, max_length=19)
    or_port: int = Field(default=9001, ge=1024, le=65535)
    dir_port: int | None = Field(default=None, ge=1024, le=65535)
    requested_role: Literal["guard", "middle", "exit"] = "middle"
    hsdir: bool = False
    exit_policy: Literal["lab_only", "reject_all"] = "reject_all"
    bandwidth_rate_kbit: int | None = Field(default=None, ge=64, le=10_000_000)
    bandwidth_burst_kbit: int | None = Field(default=None, ge=64, le=10_000_000)
    my_family: str | None = Field(default=None, max_length=64)
    dos_mitigation: bool = False


class DirectoryAuthorityConfig(_NodeConfigBase):
    nickname: str | None = Field(default=None, max_length=19)
    or_port: int = Field(default=5000, ge=1024, le=65535)
    dir_port: int = Field(default=7000, ge=1024, le=65535)
    v3_auth_voting_interval_s: int = Field(default=20, ge=10, le=300)
    v3_auth_vote_delay_s: int = Field(default=2, ge=1, le=60)
    v3_auth_dist_delay_s: int = Field(default=2, ge=1, le=60)


class TorClientConfig(_NodeConfigBase):
    socks_port: int = Field(default=9050, ge=1024, le=65535)
    entry_nodes: list[str] = Field(default_factory=list)
    exit_nodes: list[str] = Field(default_factory=list)
    use_bridges: bool = False
    bridge_transport: Literal["none", "obfs4", "webtunnel", "snowflake"] = "none"
    padding_mode: Literal["default", "reduced", "disabled"] = "default"
    requires_exit_traffic: bool = True


class BridgeConfig(_NodeConfigBase):
    nickname: str | None = Field(default=None, max_length=19)
    or_port: int = Field(default=9001, ge=1024, le=65535)
    transport: Literal["none", "obfs4", "webtunnel", "snowflake"] = "obfs4"
    ext_or_port: int | None = Field(default=None, ge=1024, le=65535)


class OnionServiceConfig(_NodeConfigBase):
    target_server_node: str | None = Field(default=None, max_length=128)
    target_port: int = Field(default=8080, ge=1, le=65535)
    virtual_port: int = Field(default=80, ge=1, le=65535)
    version: Literal[3] = 3
    pow_defense_enabled: bool = False


class ServerConfig(_NodeConfigBase):
    service_type: Literal["http", "https", "tcp_echo", "udp_echo", "tcp_sink", "site_profile"] = "http"
    listen_port: int = Field(default=8080, ge=1, le=65535)


class RouterConfig(_NodeConfigBase):
    segment_name: str | None = Field(default=None, max_length=64)
    forwarding_enabled: bool = True


class ObserverConfig(_NodeConfigBase):
    vantage_label: str | None = Field(default=None, max_length=64)
    capture_default_snaplen: int = Field(default=256, ge=64, le=262144)


class AdversaryConfig(_NodeConfigBase):
    intent_label: str = Field(default="SIMULATED INTENT", max_length=64)
    vantage_scope: Literal["local_passive", "relay_vantage", "correlating_observer"] = "local_passive"


class SimulatedAnnotationConfig(_NodeConfigBase):
    annotation: str = Field(default="", max_length=256)
    population_size: int = Field(default=1, ge=1, le=100_000)


NODE_KIND_CONFIG_MODELS: dict[NodeKind, type[_NodeConfigBase]] = {
    NodeKind.TOR_CLIENT: TorClientConfig,
    NodeKind.GUARD: TorRelayConfig,
    NodeKind.MIDDLE: TorRelayConfig,
    NodeKind.EXIT: TorRelayConfig,
    NodeKind.BRIDGE: BridgeConfig,
    NodeKind.DIR_AUTH: DirectoryAuthorityConfig,
    NodeKind.ONION_SERVICE: OnionServiceConfig,
    NodeKind.INTRO_POINT: SimulatedAnnotationConfig,
    NodeKind.REND_POINT: SimulatedAnnotationConfig,
    NodeKind.ADVERSARY: AdversaryConfig,
    NodeKind.ROUTER: RouterConfig,
    NodeKind.SERVER: ServerConfig,
    NodeKind.OBSERVER: ObserverConfig,
    NodeKind.SIMULATED_INFRA: SimulatedAnnotationConfig,
}

DEFAULT_EXECUTION_BY_KIND: dict[NodeKind, Execution] = {
    NodeKind.TOR_CLIENT: Execution.TOR_PROCESS,
    NodeKind.GUARD: Execution.TOR_PROCESS,
    NodeKind.MIDDLE: Execution.TOR_PROCESS,
    NodeKind.EXIT: Execution.TOR_PROCESS,
    NodeKind.BRIDGE: Execution.TOR_PROCESS,
    NodeKind.DIR_AUTH: Execution.TOR_PROCESS,
    NodeKind.ONION_SERVICE: Execution.TOR_PROCESS,
    NodeKind.INTRO_POINT: Execution.SIMULATED,
    NodeKind.REND_POINT: Execution.SIMULATED,
    NodeKind.ADVERSARY: Execution.LAB_HOST,
    NodeKind.ROUTER: Execution.LAB_HOST,
    NodeKind.SERVER: Execution.LAB_HOST,
    NodeKind.OBSERVER: Execution.LAB_HOST,
    NodeKind.SIMULATED_INFRA: Execution.SIMULATED,
}

ALLOWED_EXECUTIONS_BY_KIND: dict[NodeKind, frozenset[Execution]] = {
    NodeKind.TOR_CLIENT: frozenset({Execution.TOR_PROCESS, Execution.SIMULATED}),
    NodeKind.GUARD: frozenset({Execution.TOR_PROCESS, Execution.SIMULATED}),
    NodeKind.MIDDLE: frozenset({Execution.TOR_PROCESS, Execution.SIMULATED}),
    NodeKind.EXIT: frozenset({Execution.TOR_PROCESS, Execution.SIMULATED}),
    NodeKind.BRIDGE: frozenset({Execution.TOR_PROCESS, Execution.SIMULATED}),
    NodeKind.DIR_AUTH: frozenset({Execution.TOR_PROCESS, Execution.SIMULATED}),
    NodeKind.ONION_SERVICE: frozenset({Execution.TOR_PROCESS, Execution.SIMULATED}),
    NodeKind.INTRO_POINT: frozenset({Execution.SIMULATED}),
    NodeKind.REND_POINT: frozenset({Execution.SIMULATED}),
    NodeKind.ADVERSARY: frozenset({Execution.LAB_HOST, Execution.SIMULATED}),
    NodeKind.ROUTER: frozenset({Execution.LAB_HOST, Execution.SIMULATED}),
    NodeKind.SERVER: frozenset({Execution.LAB_HOST, Execution.SIMULATED}),
    NodeKind.OBSERVER: frozenset({Execution.LAB_HOST, Execution.SIMULATED}),
    NodeKind.SIMULATED_INFRA: frozenset({Execution.SIMULATED}),
}


def default_config_for_kind(kind: NodeKind) -> dict[str, Any]:
    """Return a normalized default config dict for a given `NodeKind`."""
    defaults: dict[str, Any] = {}
    if kind == NodeKind.GUARD:
        defaults["requested_role"] = "guard"
        defaults["exit_policy"] = "reject_all"
    elif kind == NodeKind.MIDDLE:
        defaults["requested_role"] = "middle"
        defaults["exit_policy"] = "reject_all"
    elif kind == NodeKind.EXIT:
        defaults["requested_role"] = "exit"
        defaults["exit_policy"] = "lab_only"
    elif kind in (NodeKind.INTRO_POINT, NodeKind.REND_POINT):
        defaults["annotation"] = (
            "Runtime Tor role (teaching annotation only; real relays adopt this role dynamically)."
        )
    model = NODE_KIND_CONFIG_MODELS[kind].model_validate(defaults)
    return model.model_dump(mode="json")


def validate_execution_for_kind(kind: NodeKind, execution: Execution) -> None:
    """Enforce allowed execution modes per kind (e.g. intro/rend points cannot be daemons)."""
    allowed = ALLOWED_EXECUTIONS_BY_KIND[kind]
    if execution not in allowed:
        allowed_str = ", ".join(sorted(item.value for item in allowed))
        raise OnyxError(
            "INVALID_NODE_EXECUTION",
            f"Node kind '{kind.value}' does not support execution '{execution.value}'. "
            f"Allowed execution modes: {allowed_str}.",
            http_status=422,
        )


def validate_node_config(kind: NodeKind, raw_config: dict[str, Any] | None) -> dict[str, Any]:
    """Validate and normalize kind-specific configuration against the protocol registry."""
    merged = default_config_for_kind(kind)
    if raw_config:
        merged.update(raw_config)
    schema = NODE_KIND_CONFIG_MODELS[kind]
    try:
        parsed = schema.model_validate(merged)
    except ValidationError as exc:
        raise OnyxError(
            "INVALID_NODE_CONFIG",
            f"Invalid configuration for node kind '{kind.value}': {exc.errors()[0]['msg']}",
            http_status=422,
            extra={"kind": kind.value, "errors": exc.errors()},
        ) from exc
    return parsed.model_dump(mode="json")
