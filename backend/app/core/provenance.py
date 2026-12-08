"""Provenance model enforcing technical honesty between real, simulated, and inferred data."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field

from app.core.errors import ProvenanceViolationError


class Mode(StrEnum):
    """Authoritative data provenance classification."""

    REAL = "real"
    SIMULATED = "simulated"
    INFERRED = "inferred"


class ProvenanceTag(BaseModel):
    """Attached to measurements, events, and research artefacts."""

    mode: Mode
    conditions_emulated: bool = False
    source: str = Field(min_length=1, max_length=128)
    method: str = Field(min_length=1, max_length=256)


class ProvenanceWriter:
    """Module-scoped guard preventing simulation/analytics subsystems from emitting 'real' data."""

    def __init__(self, module_name: str, allowed_modes: frozenset[Mode]) -> None:
        if not allowed_modes:
            msg = "allowed_modes must not be empty"
            raise ValueError(msg)
        self.module_name = module_name
        self.allowed_modes = allowed_modes

    def validate(
        self, mode: Mode, *, source: str, method: str, conditions_emulated: bool = False
    ) -> ProvenanceTag:
        if mode not in self.allowed_modes:
            allowed_str = ", ".join(sorted(m.value for m in self.allowed_modes))
            raise ProvenanceViolationError(
                f"Module '{self.module_name}' attempted to record mode='{mode.value}', "
                f"but is restricted to {{{allowed_str}}}."
            )
        return ProvenanceTag(
            mode=mode,
            conditions_emulated=conditions_emulated,
            source=source,
            method=method,
        )


REAL_INFRA_WRITER = ProvenanceWriter("infrastructure", frozenset({Mode.REAL}))
SIMULATION_MODEL_WRITER = ProvenanceWriter("simulation_model", frozenset({Mode.SIMULATED}))
ANALYTICS_WRITER = ProvenanceWriter("research_analytics", frozenset({Mode.INFERRED}))
SYSTEM_EVENT_WRITER = ProvenanceWriter("system", frozenset({Mode.REAL, Mode.SIMULATED, Mode.INFERRED}))
