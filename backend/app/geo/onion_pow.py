"""Phase 16 Tor v3 Onion Service Equi-X Proof-of-Work (Proposal 327) & Intro-Point DoS Defense engine."""

from __future__ import annotations

import math
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from app.geo.countries import COUNTRIES_CATALOGUE, resolve_country

OnionPowStatus = Literal["idle", "under_flood", "pow_mitigating", "intro_dos_mitigating", "defended"]

MANAGED_HS_DIRECTIVES = (
    "HiddenServicePoWDefensesEnabled",
    "HiddenServicePoWQueueRate",
    "HiddenServicePoWQueueBurst",
    "HiddenServiceEnableIntroDoSDefense",
    "HiddenServiceEnableIntroDoSRatePerSec",
    "HiddenServiceEnableIntroDoSBurstPerSec",
)

# Curated globally distributed botnet flood origins for 3D globe flood visualization
FLOOD_BOTNET_COUNTRIES = ("RU", "CN", "BR", "US", "IN", "IR", "TR", "KR", "NG", "MX")


@dataclass(frozen=True)
class OnionPowConfig:
    pow_enabled: bool = False
    pow_queue_rate: int = 250
    pow_queue_burst: int = 2500
    intro_dos_enabled: bool = False
    intro_dos_rate_per_sec: int = 25
    intro_dos_burst_per_sec: int = 200

    def normalized(self) -> OnionPowConfig:
        q_rate = max(1, min(50_000, int(self.pow_queue_rate)))
        q_burst = max(q_rate, min(250_000, int(self.pow_queue_burst)))
        i_rate = max(1, min(10_000, int(self.intro_dos_rate_per_sec)))
        i_burst = max(i_rate, min(50_000, int(self.intro_dos_burst_per_sec)))
        return OnionPowConfig(
            pow_enabled=bool(self.pow_enabled),
            pow_queue_rate=q_rate,
            pow_queue_burst=q_burst,
            intro_dos_enabled=bool(self.intro_dos_enabled),
            intro_dos_rate_per_sec=i_rate,
            intro_dos_burst_per_sec=i_burst,
        )

    def torrc_lines(self) -> list[str]:
        cfg = self.normalized()
        lines = [
            f"HiddenServicePoWDefensesEnabled {1 if cfg.pow_enabled else 0}",
            f"HiddenServicePoWQueueRate {cfg.pow_queue_rate}",
            f"HiddenServicePoWQueueBurst {cfg.pow_queue_burst}",
            f"HiddenServiceEnableIntroDoSDefense {1 if cfg.intro_dos_enabled else 0}",
            f"HiddenServiceEnableIntroDoSRatePerSec {cfg.intro_dos_rate_per_sec}",
            f"HiddenServiceEnableIntroDoSBurstPerSec {cfg.intro_dos_burst_per_sec}",
        ]
        return lines

    def to_dict(self) -> dict[str, Any]:
        cfg = self.normalized()
        return {
            "pow_enabled": cfg.pow_enabled,
            "pow_queue_rate": cfg.pow_queue_rate,
            "pow_queue_burst": cfg.pow_queue_burst,
            "intro_dos_enabled": cfg.intro_dos_enabled,
            "intro_dos_rate_per_sec": cfg.intro_dos_rate_per_sec,
            "intro_dos_burst_per_sec": cfg.intro_dos_burst_per_sec,
        }


@dataclass(frozen=True)
class OnionPowTelemetryPoint:
    t_s: int
    suggested_effort: int
    equix_solve_ms: float
    flood_offered_rps: float
    flood_intro_dropped_rps: float
    flood_pqueue_throttled_rps: float
    flood_admitted_rps: float
    legit_offered_rps: float
    legit_admitted_rps: float
    legit_survival_pct: float
    legit_latency_ms: float
    pqueue_depth: int
    pqueue_utilization_pct: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "t_s": self.t_s,
            "suggested_effort": self.suggested_effort,
            "equix_solve_ms": round(self.equix_solve_ms, 1),
            "flood_offered_rps": round(self.flood_offered_rps, 1),
            "flood_intro_dropped_rps": round(self.flood_intro_dropped_rps, 1),
            "flood_pqueue_throttled_rps": round(self.flood_pqueue_throttled_rps, 1),
            "flood_admitted_rps": round(self.flood_admitted_rps, 1),
            "legit_offered_rps": round(self.legit_offered_rps, 1),
            "legit_admitted_rps": round(self.legit_admitted_rps, 1),
            "legit_survival_pct": round(self.legit_survival_pct, 2),
            "legit_latency_ms": round(self.legit_latency_ms, 1),
            "pqueue_depth": self.pqueue_depth,
            "pqueue_utilization_pct": round(self.pqueue_utilization_pct, 1),
        }


@dataclass
class OnionPowState:
    flood_active: bool = False
    status: OnionPowStatus = "idle"
    topology_id: str | None = None
    target_onion_node_id: str | None = None
    target_onion_node_name: str | None = None
    onion_address: str | None = None
    onion_country: str | None = None
    onion_lat: float | None = None
    onion_lon: float | None = None
    intro_point_node_ids: list[str] = field(default_factory=list)
    legit_client_node_ids: list[str] = field(default_factory=list)
    flood_sources: list[dict[str, Any]] = field(default_factory=list)
    flood_rate_rps: int = 1200
    legit_client_rate_rps: int = 15
    botnet_sources: int = 6
    config: OnionPowConfig = field(default_factory=OnionPowConfig)
    pow_supported: bool = False
    pow_support_reason: str = ""
    tor_verify_config_ok: bool | None = None
    tor_verify_message: str | None = None
    tor_reload_sent: bool = False
    torrc_directives: list[str] = field(default_factory=list)
    # Live steady-state metrics (derived from final AIMD tick)
    suggested_effort: int = 0
    equix_solve_ms: float = 0.0
    pqueue_depth: int = 0
    pqueue_utilization_pct: float = 0.0
    flood_throttled_pct: float = 0.0
    legit_survival_pct: float = 100.0
    legit_survival_latency_ms: float = 310.0
    baseline_latency_ms: float = 310.0
    telemetry_series: list[dict[str, Any]] = field(default_factory=list)
    mode: Literal["real", "simulated"] = "simulated"
    telemetry_mode: Literal["real", "simulated"] = "simulated"
    updated_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_dict(self) -> dict[str, Any]:
        cfg = self.config.normalized()
        return {
            "flood_active": self.flood_active,
            "status": self.status,
            "topology_id": self.topology_id,
            "target_onion_node_id": self.target_onion_node_id,
            "target_onion_node_name": self.target_onion_node_name,
            "onion_address": self.onion_address,
            "onion_country": self.onion_country,
            "onion_lat": round(self.onion_lat, 4) if self.onion_lat is not None else None,
            "onion_lon": round(self.onion_lon, 4) if self.onion_lon is not None else None,
            "intro_point_node_ids": list(self.intro_point_node_ids),
            "legit_client_node_ids": list(self.legit_client_node_ids),
            "flood_sources": list(self.flood_sources),
            "flood_rate_rps": self.flood_rate_rps,
            "legit_client_rate_rps": self.legit_client_rate_rps,
            "botnet_sources": self.botnet_sources,
            "pow_enabled": cfg.pow_enabled,
            "pow_queue_rate": cfg.pow_queue_rate,
            "pow_queue_burst": cfg.pow_queue_burst,
            "intro_dos_enabled": cfg.intro_dos_enabled,
            "intro_dos_rate_per_sec": cfg.intro_dos_rate_per_sec,
            "intro_dos_burst_per_sec": cfg.intro_dos_burst_per_sec,
            "pow_supported": self.pow_supported,
            "pow_support_reason": self.pow_support_reason,
            "tor_verify_config_ok": self.tor_verify_config_ok,
            "tor_verify_message": self.tor_verify_message,
            "tor_reload_sent": self.tor_reload_sent,
            "torrc_directives": list(self.torrc_directives or cfg.torrc_lines()),
            "suggested_effort": self.suggested_effort,
            "equix_solve_ms": round(self.equix_solve_ms, 1),
            "pqueue_depth": self.pqueue_depth,
            "pqueue_utilization_pct": round(self.pqueue_utilization_pct, 1),
            "flood_throttled_pct": round(self.flood_throttled_pct, 2),
            "legit_survival_pct": round(self.legit_survival_pct, 2),
            "legit_survival_latency_ms": round(self.legit_survival_latency_ms, 1),
            "baseline_latency_ms": round(self.baseline_latency_ms, 1),
            "telemetry_series": list(self.telemetry_series),
            "mode": self.mode,
            "telemetry_mode": self.telemetry_mode,
            "updated_at": self.updated_at,
        }


def build_flood_sources(
    *,
    count: int,
    exclude_country: str | None = None,
) -> list[dict[str, Any]]:
    """Build deterministic global botnet origin coordinates for the intro-point flood."""
    n = max(1, min(len(FLOOD_BOTNET_COUNTRIES), int(count)))
    sources: list[dict[str, Any]] = []
    for cc in FLOOD_BOTNET_COUNTRIES:
        if exclude_country and cc.upper() == exclude_country.upper():
            continue
        prof = resolve_country(cc)
        if prof is None:
            continue
        sources.append(
            {
                "id": f"flood-src-{prof.code.lower()}",
                "country_code": prof.code,
                "country_name": prof.name,
                "as_number": prof.as_number,
                "lat": prof.lat,
                "lon": prof.lon,
            }
        )
        if len(sources) >= n:
            break
    if not sources:
        prof = COUNTRIES_CATALOGUE[0]
        sources.append(
            {
                "id": f"flood-src-{prof.code.lower()}",
                "country_code": prof.code,
                "country_name": prof.name,
                "as_number": prof.as_number,
                "lat": prof.lat,
                "lon": prof.lon,
            }
        )
    return sources


def compute_onion_pow_telemetry(
    *,
    flood_active: bool,
    config: OnionPowConfig,
    flood_rate_rps: int = 1200,
    legit_client_rate_rps: int = 15,
    baseline_latency_ms: float = 310.0,
    num_intro_points: int = 3,
    steps: int = 20,
    step_seconds: int = 3,
) -> tuple[list[OnionPowTelemetryPoint], OnionPowStatus]:
    """Simulate Tor Proposal 327 (Equi-X PoW) AIMD effort scaling & Proposal 305 Intro-DoS queueing.

    Each step models one Tor HS PoW update interval:
    - Proposal 305 (`HiddenServiceEnableIntroDoSDefense`): per-introduction-point token bucket
      enforces `rate_per_sec` & `burst_per_sec` blindly across both flood and legitimate INTRODUCE2 cells.
    - Proposal 327 (`HiddenServicePoWDefensesEnabled`): priority queue sorted by verified Equi-X effort
      with dequeue rate `HiddenServicePoWQueueRate`, burst capacity `HiddenServicePoWQueueBurst`, and
      AIMD `suggested_effort` scaling proportional to queue backlog & top-trimmed effort.
    """
    cfg = config.normalized()
    n_intro = max(1, num_intro_points)
    service_dequeue_cap = float(cfg.pow_queue_rate) if cfg.pow_enabled else 250.0
    pqueue_burst_cap = float(cfg.pow_queue_burst) if cfg.pow_enabled else 1200.0
    intro_agg_rate = float(cfg.intro_dos_rate_per_sec * n_intro)
    intro_agg_burst = float(cfg.intro_dos_burst_per_sec * n_intro)

    effort = 0.0
    pqueue_depth = 0.0
    intro_tokens = intro_agg_burst
    points: list[OnionPowTelemetryPoint] = []

    for idx in range(steps):
        t_s = idx * step_seconds
        legit_offered = float(max(1, legit_client_rate_rps))
        # Flood ramps up over first two intervals so plots clearly show onset + AIMD response
        if flood_active:
            ramp = 0.45 if idx == 0 else (0.85 if idx == 1 else 1.0)
            flood_raw = float(max(10, flood_rate_rps)) * ramp
        else:
            flood_raw = 0.0

        # Pre-intro Equi-X puzzle attenuation (Proposal 327 clients solve Equi-X before INTRODUCE2)
        if cfg.pow_enabled and effort > 0.0:
            pre_intro_attenuation = 1.0 / ((1.0 + effort / 115.0) ** 1.15)
            flood_offered_to_intro = flood_raw * pre_intro_attenuation
            flood_pre_deterred = max(0.0, flood_raw - flood_offered_to_intro)
        else:
            pre_intro_attenuation = 1.0
            flood_offered_to_intro = flood_raw
            flood_pre_deterred = 0.0

        # Stage 1: Proposal 305 Introduction Point Token-Bucket Rate Limiting (blind to client legitimacy)
        if cfg.intro_dos_enabled and (flood_offered_to_intro + legit_offered) > 0:
            intro_tokens = min(intro_agg_burst, intro_tokens + intro_agg_rate * step_seconds)
            total_demand_cells = (flood_offered_to_intro + legit_offered) * step_seconds
            if total_demand_cells <= intro_tokens:
                intro_pass_ratio = 1.0
                intro_tokens -= total_demand_cells
            else:
                intro_pass_ratio = intro_tokens / max(1.0, total_demand_cells)
                intro_tokens = 0.0
            flood_after_intro = flood_offered_to_intro * intro_pass_ratio
            legit_after_intro = legit_offered * intro_pass_ratio
            flood_intro_dropped = max(0.0, flood_offered_to_intro - flood_after_intro)
        else:
            intro_pass_ratio = 1.0
            flood_after_intro = flood_offered_to_intro
            legit_after_intro = legit_offered
            flood_intro_dropped = 0.0

        intro_retry_ms = (1.0 - intro_pass_ratio) * 850.0

        # Stage 2: Proposal 327 Equi-X Asymmetric Effort Cost & Priority-Queue Admission
        if cfg.pow_enabled:
            # Memory-hard Equi-X puzzle cost:
            # - Legitimate client solves one puzzle per connection: ~0.095 ms/effort unit (bounded)
            # - Botnet flooder CPU budget is split across thousands of cells -> effective flood rate
            #   drops sharply as `suggested_effort` rises (1 / (1 + effort / 115)^1.15)
            equix_solve_ms = 0.0 if effort <= 0.0 else min(1800.0, 22.0 + 0.095 * effort)
            flood_reaching_pqueue = flood_after_intro
            flood_effort_deterred = flood_pre_deterred

            # Priority queue prioritizes verified high-effort legitimate cells ahead of low-effort spam
            legit_admitted = min(legit_after_intro, service_dequeue_cap)
            rem_cap = max(0.0, service_dequeue_cap - legit_admitted)
            flood_admitted = min(flood_reaching_pqueue, rem_cap)
            flood_queue_dropped = max(0.0, flood_reaching_pqueue - flood_admitted)

            # Queue depth evolves with excess offered cells bounded by HiddenServicePoWQueueBurst
            net_inflow = (flood_reaching_pqueue + legit_after_intro - service_dequeue_cap) * step_seconds
            pqueue_depth = max(0.0, min(pqueue_burst_cap, pqueue_depth + net_inflow))
            if flood_active and pqueue_depth < 1.0 and flood_raw > service_dequeue_cap:
                # Residual priority-queue pressure while botnet probes the service
                pqueue_depth = min(pqueue_burst_cap, max(12.0, flood_reaching_pqueue * 0.35))

            pqueue_util = (pqueue_depth / max(1.0, pqueue_burst_cap)) * 100.0
            flood_pqueue_throttled = flood_effort_deterred + flood_queue_dropped

            # Legitimate client waits only behind higher/equal effort legitimate traffic in pqueue
            pqueue_wait_ms = (legit_admitted / max(1.0, service_dequeue_cap)) * 65.0 + (
                pqueue_util * 1.15
            )
            legit_survival_pct = (legit_admitted / max(1e-6, legit_offered)) * 100.0
            legit_latency_ms = baseline_latency_ms + equix_solve_ms + pqueue_wait_ms + intro_retry_ms

            # AIMD update of Tor's suggested_effort for next update period.
            # Accounts for both post-intro queue load AND raw flood saturation / intro-point backpressure
            # so Equi-X effort scales dynamically even when Proposal 305 Intro-DoS is simultaneously ON.
            pressure_ratio = (flood_after_intro + legit_after_intro) / max(1.0, service_dequeue_cap)
            raw_pressure = (flood_raw + legit_offered) / max(1.0, service_dequeue_cap)
            intro_saturation = (1.0 - intro_pass_ratio) * 2.2
            effective_pressure = max(pressure_ratio, raw_pressure * 0.65 + intro_saturation)
            if flood_active and (effective_pressure > 0.75 or pqueue_depth > pqueue_burst_cap * 0.05):
                # Multiplicative increase (Tor starts at min_effort=20, ramps up rapidly under DoS)
                if effort < 20.0:
                    effort = 50.0
                else:
                    rate_scale = 250.0 / max(25.0, service_dequeue_cap)
                    target_effort = min(
                        12_000.0,
                        max(140.0, 260.0 * (effective_pressure ** 1.25) * rate_scale),
                    )
                    effort = effort + (target_effort - effort) * 0.42 + max(35.0, pqueue_util * 4.5)
                    effort = min(12_000.0, effort)
            else:
                # Additive / multiplicative decay back to 0 when load subsides
                effort = max(0.0, effort * 0.55 - 20.0)
        else:
            # No Equi-X PoW: FIFO queue with no effort discrimination
            equix_solve_ms = 0.0
            total_in = flood_after_intro + legit_after_intro
            if total_in <= service_dequeue_cap:
                admit_ratio = 1.0
                pqueue_depth = max(0.0, pqueue_depth - (service_dequeue_cap - total_in) * step_seconds)
            else:
                admit_ratio = service_dequeue_cap / max(1.0, total_in)
                pqueue_depth = min(
                    pqueue_burst_cap,
                    pqueue_depth + (total_in - service_dequeue_cap) * step_seconds,
                )

            pqueue_util = (pqueue_depth / max(1.0, pqueue_burst_cap)) * 100.0
            # Under FIFO saturation, legitimate clients share queue slots blindly with botnet flood
            queue_overflow_penalty = 0.35 if (flood_active and pqueue_util > 70.0) else 1.0
            legit_admitted = legit_after_intro * admit_ratio * queue_overflow_penalty
            flood_admitted = flood_after_intro * admit_ratio
            flood_pqueue_throttled = max(0.0, flood_after_intro - flood_admitted)

            legit_survival_pct = (legit_admitted / max(1e-6, legit_offered)) * 100.0
            if flood_active:
                overload = max(0.0, total_in / max(1.0, service_dequeue_cap) - 1.0)
                # Exponential queueing & retransmission backoff latency collapse
                legit_latency_ms = min(
                    12_000.0,
                    baseline_latency_ms
                    + intro_retry_ms
                    + (pqueue_depth / max(1.0, service_dequeue_cap)) * 1150.0
                    + overload * 920.0
                    + (1800.0 if legit_survival_pct < 35.0 else 0.0),
                )
            else:
                legit_latency_ms = baseline_latency_ms

        points.append(
            OnionPowTelemetryPoint(
                t_s=t_s,
                suggested_effort=round(effort),
                equix_solve_ms=equix_solve_ms,
                flood_offered_rps=flood_raw,
                flood_intro_dropped_rps=flood_intro_dropped,
                flood_pqueue_throttled_rps=flood_pqueue_throttled,
                flood_admitted_rps=flood_admitted,
                legit_offered_rps=legit_offered,
                legit_admitted_rps=legit_admitted,
                legit_survival_pct=max(0.0, min(100.0, legit_survival_pct)),
                legit_latency_ms=legit_latency_ms,
                pqueue_depth=round(pqueue_depth),
                pqueue_utilization_pct=max(0.0, min(100.0, pqueue_util)),
            )
        )

    if flood_active:
        if cfg.pow_enabled:
            status: OnionPowStatus = "pow_mitigating"
        elif cfg.intro_dos_enabled:
            status = "intro_dos_mitigating"
        else:
            status = "under_flood"
    elif cfg.pow_enabled or cfg.intro_dos_enabled:
        status = "defended"
    else:
        status = "idle"

    return points, status


def rewrite_torrc_with_onion_pow(torrc_text: str, config: OnionPowConfig) -> str:
    """Idempotently rewrite HiddenServicePoW* and HiddenServiceEnableIntroDoS* lines in a torrc."""
    cfg = config.normalized()
    new_directives = cfg.torrc_lines()
    filtered_lines: list[str] = []
    for line in torrc_text.splitlines():
        stripped = line.strip()
        if any(stripped.startswith(f"{key} ") or stripped == key for key in MANAGED_HS_DIRECTIVES):
            continue
        filtered_lines.append(line)

    # Insert right after the last HiddenServicePort or HiddenServiceDir line so options belong
    # to that HiddenServiceDir block (Tor requires HS options immediately under HiddenServiceDir).
    insert_idx: int | None = None
    for idx, line in enumerate(filtered_lines):
        stripped = line.strip()
        if stripped.startswith(("HiddenServicePort ", "HiddenServiceDir ", "HiddenServiceDirGroupReadable ")):
            insert_idx = idx + 1

    if insert_idx is None:
        filtered_lines.extend(new_directives)
    else:
        filtered_lines[insert_idx:insert_idx] = new_directives
    return "\n".join(filtered_lines).rstrip("\n") + "\n"


def verify_torrc_with_tor(tor_binary: str, torrc_path: Path) -> tuple[bool, str]:
    """Run real `tor --verify-config -f <torrc_path>` to validate Equi-X PoW & Intro DoS directives."""
    resolved = shutil.which(tor_binary)
    if resolved is None:
        return False, "Tor binary not found on PATH."
    try:
        proc = subprocess.run(
            [resolved, "--verify-config", "-f", str(torrc_path)],
            capture_output=True,
            text=True,
            timeout=5.0,
            check=False,
        )
        combined = "\n".join(part.strip() for part in (proc.stdout, proc.stderr) if part.strip())
        last_line = combined.splitlines()[-1] if combined else f"exit={proc.returncode}"
        return proc.returncode == 0, last_line[:240]
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"tor --verify-config failed: {exc}"


def verify_onion_pow_directives_standalone(tor_binary: str, config: OnionPowConfig) -> tuple[bool, str]:
    """Verify the exact generated HiddenServicePoW* & IntroDoS* directives via `tor --verify-config`."""
    resolved = shutil.which(tor_binary)
    if resolved is None:
        return False, "Tor binary not found on PATH."
    with tempfile.TemporaryDirectory(prefix="onyx-pow-verify-") as tmp:
        root = Path(tmp)
        data_dir = root / "data"
        hs_dir = root / "hs"
        data_dir.mkdir(mode=0o700, exist_ok=True)
        hs_dir.mkdir(mode=0o700, exist_ok=True)
        os.chmod(data_dir, 0o700)
        os.chmod(hs_dir, 0o700)
        torrc_path = root / "torrc"
        body = "\n".join(
            [
                f"DataDirectory {data_dir}",
                "SocksPort 0",
                "ORPort 0",
                f"HiddenServiceDir {hs_dir}",
                "HiddenServiceVersion 3",
                "HiddenServicePort 80 127.0.0.1:8080",
                *config.normalized().torrc_lines(),
            ]
        )
        torrc_path.write_text(body + "\n", encoding="utf-8")
        return verify_torrc_with_tor(tor_binary, torrc_path)


def estimate_onion_baseline_latency_ms(
    *,
    onion_lat: float | None,
    onion_lon: float | None,
    client_coords: list[tuple[float, float]],
) -> float:
    """Estimate realistic 6-hop Tor v3 rendezvous baseline latency from geographic separation."""
    if onion_lat is None or onion_lon is None or not client_coords:
        return 310.0
    lat0, lon0 = client_coords[0]
    # Great-circle chord approximation -> 6-hop onion rendezvous adds ~2.6x direct path + crypto overhead
    dlat = math.radians(onion_lat - lat0)
    dlon = math.radians(onion_lon - lon0)
    a = (
        math.sin(dlat / 2.0) ** 2
        + math.cos(math.radians(lat0))
        * math.cos(math.radians(onion_lat))
        * math.sin(dlon / 2.0) ** 2
    )
    km = 2.0 * 6371.0 * math.asin(min(1.0, math.sqrt(a)))
    return round(max(210.0, min(780.0, 185.0 + (km * 2.4) / 100.0)), 1)
