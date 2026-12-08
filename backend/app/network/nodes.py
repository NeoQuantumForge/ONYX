"""Topology node and dual-view layout models (TECHNICAL_DESIGN.md §3)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.protocols.registry import Execution, NodeKind


class GeoPosition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lat: float = Field(ge=-90.0, le=90.0)
    lon: float = Field(ge=-180.0, le=180.0)
    basis: Literal["illustrative", "declared"] = "illustrative"


class NodeLayout(BaseModel):
    """Independent coordinates for 2D Architect Mode and 3D Globe Mode."""

    model_config = ConfigDict(extra="forbid")

    architect: tuple[float, float] | None = None
    globe: GeoPosition | None = None


class NodeModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str = Field(min_length=1, max_length=128)
    kind: NodeKind
    execution: Execution
    config: dict[str, Any] = Field(default_factory=dict)
    layout: NodeLayout = Field(default_factory=NodeLayout)
    tags: list[str] = Field(default_factory=list)
    adversary_profile_id: str | None = None
