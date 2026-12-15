"""Experiment Catalogue loader & capability matcher for scenarios S01-S30."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.core.errors import OnyxError
from app.experiments.models import ScenarioTemplateModel
from app.infrastructure.capabilities import CapabilityReport

_PREREQ_TO_CAPABILITY: dict[str, str] = {
    "L": "loopback_tor",
    "N": "namespaced_tor",
    "C": "live_capture",
    "PT": "obfs4_bridges",
    "SIM": "simulation_models",
}


def resolve_scenarios_dir() -> Path:
    """Locate `experiments/scenarios` in both native repo layout and Docker `/app/experiments`."""
    candidates = [
        Path(__file__).resolve().parents[3] / "experiments" / "scenarios",
        Path(__file__).resolve().parents[2] / "experiments" / "scenarios",
        Path("/app/experiments/scenarios"),
    ]
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return candidates[0]


@lru_cache(maxsize=4)
def _load_scenarios_cached(dir_str: str) -> tuple[ScenarioTemplateModel, ...]:
    root = Path(dir_str)
    if not root.is_dir():
        return ()
    items: list[ScenarioTemplateModel] = []
    for path in sorted(root.glob("S*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            continue
        items.append(ScenarioTemplateModel.model_validate(raw))
    items.sort(key=lambda item: item.scenario_id)
    return tuple(items)


def load_catalogue_scenarios(scenarios_dir: Path | None = None) -> list[ScenarioTemplateModel]:
    """Return all validated S01-S30 scenario templates sorted by scenario_id."""
    target = scenarios_dir or resolve_scenarios_dir()
    return list(_load_scenarios_cached(str(target.resolve())))


def get_catalogue_scenario(scenario_ref: str, *, scenarios_dir: Path | None = None) -> ScenarioTemplateModel:
    """Find a scenario template by scenario_id (e.g. 'S02') or catalogue_ref ('S02-circuit-construction')."""
    needle = scenario_ref.strip().lower()
    for sc in load_catalogue_scenarios(scenarios_dir):
        if sc.scenario_id.lower() == needle or sc.catalogue_ref.lower() == needle:
            return sc
    raise OnyxError(
        "SCENARIO_TEMPLATE_NOT_FOUND",
        f"Catalogue scenario template '{scenario_ref}' was not found.",
        http_status=404,
    )


def evaluate_template_readiness(
    template: ScenarioTemplateModel,
    capabilities: CapabilityReport | None,
) -> dict[str, Any]:
    """Check whether all prerequisites (L/N/C/PT/SIM) are satisfied on the current host."""
    if capabilities is None:
        return {"ready": True, "missing_prerequisites": [], "reasons": []}

    missing: list[str] = []
    reasons: list[str] = []
    for code in template.prerequisites:
        cap_key = _PREREQ_TO_CAPABILITY.get(code)
        if not cap_key:
            continue
        feat = capabilities.features.get(cap_key)
        if feat is None or not feat.available:
            missing.append(code)
            reason = feat.reason if feat is not None else f"Capability '{cap_key}' unavailable"
            reasons.append(f"{code} ({cap_key}): {reason}")
    return {
        "ready": len(missing) == 0,
        "missing_prerequisites": missing,
        "reasons": reasons,
    }


def serialize_catalogue_scenario(
    template: ScenarioTemplateModel,
    *,
    capabilities: CapabilityReport | None = None,
    include_yaml: bool = False,
) -> dict[str, Any]:
    readiness = evaluate_template_readiness(template, capabilities)
    payload = template.model_dump(mode="json")
    payload["ready"] = readiness["ready"]
    payload["missing_prerequisites"] = readiness["missing_prerequisites"]
    payload["readiness_reasons"] = readiness["reasons"]
    if include_yaml:
        payload["yaml"] = yaml.safe_dump(
            template.model_dump(mode="json"), sort_keys=False, allow_unicode=True
        )
    return payload
