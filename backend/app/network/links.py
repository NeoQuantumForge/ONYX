"""Link and network-condition emulation models (TECHNICAL_DESIGN.md §3)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


LinkMedium = Literal[
    "auto",
    "subsea_fiber",
    "terrestrial_fiber",
    "leo_satellite",
    "meo_satellite",
    "geo_satellite",
    "bridge_relay",
]


class LinkConditions(BaseModel):
    """Maps 1:1 to kernel netem/tbf parameters applied on veth pairs in Namespaced mode."""

    model_config = ConfigDict(extra="forbid")

    delay_ms: float = Field(default=0.0, ge=0.0, le=10_000.0)
    jitter_ms: float = Field(default=0.0, ge=0.0, le=5_000.0)
    jitter_distribution: Literal["uniform", "normal", "pareto", "paretonormal"] = "normal"
    loss_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    loss_correlation_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    duplicate_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    reorder_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    corrupt_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    rate_kbit: int | None = Field(default=None, ge=8)
    direction: Literal["both", "a_to_b", "b_to_a"] = "both"
    medium: LinkMedium = "auto"

    def has_active_conditions(self) -> bool:
        """Return True if any emulation impairment or rate cap is configured."""
        return (
            self.delay_ms > 0.0
            or self.jitter_ms > 0.0
            or self.loss_pct > 0.0
            or self.duplicate_pct > 0.0
            or self.reorder_pct > 0.0
            or self.corrupt_pct > 0.0
            or self.rate_kbit is not None
        )


LinkKind = Literal["lan", "wan", "logical"]


class LinkModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    a: str
    b: str
    kind: LinkKind = "wan"
    conditions: LinkConditions = Field(default_factory=LinkConditions)
