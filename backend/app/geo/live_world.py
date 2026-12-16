"""Phase 18 Explicit Live World Mode (Tor Onionoo Opt-In Aggregated Telemetry).

Guarantees:
- Default on boot is ALWAYS OFF (`enabled=False`, `source="demo"`).
- Zero external HTTP requests are made on boot or while Live World Mode is OFF.
- Only when explicitly toggled ON by the operator does ONYX fetch aggregated relay
  distribution and consensus weights from:
    - https://onionoo.torproject.org/summary?running=true
    - https://onionoo.torproject.org/details?running=true&fields=country,as,as_name,consensus_weight_fraction,flags&limit=2500
- The fetched snapshot is cached locally under the ONYX runtime directory
  (`onionoo_live_snapshot.json`) so repeated toggles or offline retries remain fast
  and reproducible.
- Switching Live World Mode back OFF immediately restores the deterministic Demo
  topology weights (`source="demo"`).
"""

from __future__ import annotations

import asyncio
import http.client
import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import structlog

from app.geo.countries import COUNTRIES_CATALOGUE, resolve_country

logger = structlog.get_logger(__name__)

ONIONOO_HOST = "onionoo.torproject.org"
ONIONOO_SUMMARY_PATH = "/summary?running=true"
ONIONOO_DETAILS_PATH = (
    "/details?running=true&fields=country,as,as_name,consensus_weight_fraction,flags&limit=2500"
)
ONIONOO_SUMMARY_URL = f"https://{ONIONOO_HOST}{ONIONOO_SUMMARY_PATH}"
ONIONOO_DETAILS_URL = f"https://{ONIONOO_HOST}{ONIONOO_DETAILS_PATH}"
ONIONOO_CACHE_FILENAME = "onionoo_live_snapshot.json"

LiveWorldSource = Literal["demo", "onionoo_live", "onionoo_cached", "onionoo_unavailable"]


@dataclass
class LiveWorldState:
    """Authoritative state for the explicit Live World (Tor Onionoo) switch."""

    enabled: bool = False
    source: LiveWorldSource = "demo"
    fetched_at: str | None = None
    cache_path: str | None = None
    total_relays: int = 0
    total_bridges: int = 0
    sampled_details_count: int = 0
    country_weights: dict[str, dict[str, Any]] = field(default_factory=dict)
    asn_shares: list[dict[str, Any]] = field(default_factory=list)
    last_error: str | None = None
    mode: Literal["real", "simulated"] = "simulated"
    updated_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "source": self.source,
            "fetched_at": self.fetched_at,
            "cache_path": self.cache_path,
            "total_relays": self.total_relays,
            "total_bridges": self.total_bridges,
            "sampled_details_count": self.sampled_details_count,
            "country_weights": dict(self.country_weights),
            "asn_shares": list(self.asn_shares),
            "last_error": self.last_error,
            "mode": self.mode,
            "updated_at": self.updated_at,
        }


def _https_get_onionoo_json(path: str, timeout_s: float = 10.0) -> dict[str, Any]:
    """Fetch a JSON payload strictly over HTTPS from onionoo.torproject.org using stdlib http.client."""
    if not path.startswith("/"):
        raise ValueError(f"Invalid Onionoo path: {path}")
    conn = http.client.HTTPSConnection(ONIONOO_HOST, timeout=timeout_s)
    try:
        conn.request(
            "GET",
            path,
            headers={
                "Host": ONIONOO_HOST,
                "User-Agent": "ONYX-Research-Lab/1.0 (+https://localhost/onyx)",
                "Accept": "application/json",
            },
        )
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8", errors="replace")
        if resp.status < 200 or resp.status >= 300:
            raise OSError(f"HTTP {resp.status} from {ONIONOO_HOST}{path}")
        parsed: Any = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValueError(f"Unexpected Onionoo payload shape from {path}")
        return parsed
    finally:
        conn.close()


def aggregate_onionoo_payloads(
    summary_payload: dict[str, Any],
    details_payload: dict[str, Any],
) -> dict[str, Any]:
    """Aggregate Onionoo /summary and /details into per-country relay weights & top ASN shares."""
    summary_relays = summary_payload.get("relays", [])
    summary_bridges = summary_payload.get("bridges", [])
    detail_relays = details_payload.get("relays", [])

    total_relays = len(summary_relays) if isinstance(summary_relays, list) else 0
    total_bridges = len(summary_bridges) if isinstance(summary_bridges, list) else 0
    if total_relays == 0 and isinstance(detail_relays, list):
        total_relays = len(detail_relays)

    country_relays: Counter[str] = Counter()
    country_guards: Counter[str] = Counter()
    country_exits: Counter[str] = Counter()
    country_cwf: defaultdict[str, float] = defaultdict(float)
    country_asns: defaultdict[str, Counter[str]] = defaultdict(Counter)

    asn_relays: Counter[str] = Counter()
    asn_cwf: defaultdict[str, float] = defaultdict(float)
    asn_names: dict[str, str] = {}
    asn_countries: defaultdict[str, Counter[str]] = defaultdict(Counter)

    total_cwf = 0.0
    sampled = 0
    if isinstance(detail_relays, list):
        for relay in detail_relays:
            if not isinstance(relay, dict):
                continue
            sampled += 1
            cc_raw = str(relay.get("country") or "").strip().upper()
            if not cc_raw or len(cc_raw) != 2:
                continue
            flags = relay.get("flags") or []
            flags_set = {str(f) for f in flags} if isinstance(flags, list) else set()
            cwf_val = float(relay.get("consensus_weight_fraction") or 0.0)
            cwf = max(0.0, cwf_val)
            total_cwf += cwf

            country_relays[cc_raw] += 1
            if "Guard" in flags_set:
                country_guards[cc_raw] += 1
            if "Exit" in flags_set:
                country_exits[cc_raw] += 1
            country_cwf[cc_raw] += cwf

            as_num = str(relay.get("as") or "").strip().upper()
            if as_num and not as_num.startswith("AS"):
                as_num = f"AS{as_num}"
            as_name = str(relay.get("as_name") or "").strip()
            if as_num:
                country_asns[cc_raw][as_num] += 1
                asn_relays[as_num] += 1
                asn_cwf[as_num] += cwf
                asn_countries[as_num][cc_raw] += 1
                if as_name and as_num not in asn_names:
                    asn_names[as_num] = as_name

    # Normalize consensus weight fractions cleanly against sampled sum if > 0
    norm_denom = total_cwf if total_cwf > 0.0 else float(max(1, sampled))
    scale_factor = (float(total_relays) / float(sampled)) if sampled > 0 and total_relays >= sampled else 1.0

    country_weights: dict[str, dict[str, Any]] = {}
    for cc, count in sorted(country_relays.items(), key=lambda kv: (-country_cwf[kv[0]], -kv[1])):
        prof = resolve_country(cc)
        weight_pct = round(
            ((country_cwf[cc] / norm_denom) if total_cwf > 0.0 else (count / norm_denom)) * 100.0,
            2,
        )
        top_asn_pairs = country_asns[cc].most_common(3)
        top_asns = [
            {
                "as_number": asn,
                "as_name": asn_names.get(asn, prof.as_org if prof else asn),
                "relay_count": cnt,
                "share_pct": round((cnt / max(1, count)) * 100.0, 1),
            }
            for asn, cnt in top_asn_pairs
        ]
        country_weights[cc] = {
            "country_code": cc,
            "country_name": prof.name if prof else cc,
            "lat": prof.lat if prof else 0.0,
            "lon": prof.lon if prof else 0.0,
            "relay_count": count,
            "estimated_total_relays": round(count * scale_factor),
            "guard_count": country_guards[cc],
            "exit_count": country_exits[cc],
            "consensus_weight_pct": weight_pct,
            "top_asns": top_asns,
            "top_as_share_pct": top_asns[0]["share_pct"] if top_asns else 0.0,
        }

    asn_shares: list[dict[str, Any]] = []
    for asn, count in sorted(asn_relays.items(), key=lambda kv: (-asn_cwf[kv[0]], -kv[1]))[:15]:
        c_pct = round(
            ((asn_cwf[asn] / norm_denom) if total_cwf > 0.0 else (count / norm_denom)) * 100.0,
            2,
        )
        primary_cc = asn_countries[asn].most_common(1)[0][0] if asn_countries[asn] else "—"
        asn_shares.append(
            {
                "as_number": asn,
                "as_name": asn_names.get(asn, asn),
                "primary_country": primary_cc,
                "relay_count": count,
                "consensus_weight_pct": c_pct,
            }
        )

    return {
        "fetched_at": datetime.now(UTC).isoformat(),
        "total_relays": total_relays,
        "total_bridges": total_bridges,
        "sampled_details_count": sampled,
        "country_weights": country_weights,
        "asn_shares": asn_shares,
        "endpoints": [ONIONOO_SUMMARY_URL, ONIONOO_DETAILS_URL],
    }


def load_cached_onionoo_snapshot(cache_path: Path) -> dict[str, Any] | None:
    if not cache_path.exists():
        return None
    try:
        parsed = json.loads(cache_path.read_text(encoding="utf-8"))
        if isinstance(parsed, dict) and isinstance(parsed.get("country_weights"), dict):
            return parsed
    except Exception as exc:
        logger.warning("onionoo_cache_read_failed", path=str(cache_path), error=str(exc))
    return None


def save_cached_onionoo_snapshot(cache_path: Path, snapshot: dict[str, Any]) -> None:
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
    except Exception as exc:
        logger.warning("onionoo_cache_write_failed", path=str(cache_path), error=str(exc))


async def fetch_live_onionoo_snapshot(
    cache_path: Path,
    *,
    force_refresh: bool = False,
    timeout_s: float = 10.0,
) -> tuple[dict[str, Any] | None, LiveWorldSource, str | None]:
    """Fetch live Tor Onionoo summary+details or return local cached snapshot.

    Never called on boot; invoked only when the user switches Live World Mode ON.
    """
    cached = load_cached_onionoo_snapshot(cache_path)
    if cached is not None and not force_refresh:
        # Use fresh cache if < 30 minutes old to avoid hammering Tor Project servers
        fetched_at_raw = cached.get("fetched_at")
        if isinstance(fetched_at_raw, str):
            try:
                fetched_dt = datetime.fromisoformat(fetched_at_raw)
                age_s = (datetime.now(UTC) - fetched_dt).total_seconds()
                if age_s < 1800:
                    return cached, "onionoo_cached", None
            except ValueError:
                pass

    try:
        summary_payload, details_payload = await asyncio.gather(
            asyncio.to_thread(_https_get_onionoo_json, ONIONOO_SUMMARY_PATH, timeout_s),
            asyncio.to_thread(_https_get_onionoo_json, ONIONOO_DETAILS_PATH, timeout_s),
        )
        snapshot = aggregate_onionoo_payloads(summary_payload, details_payload)
        save_cached_onionoo_snapshot(cache_path, snapshot)
        return snapshot, "onionoo_live", None
    except (http.client.HTTPException, TimeoutError, ValueError, OSError) as exc:
        err_msg = f"Live Tor Onionoo fetch failed ({exc.__class__.__name__}: {exc})"
        logger.warning("onionoo_live_fetch_failed", error=err_msg)
        if cached is not None:
            return cached, "onionoo_cached", f"{err_msg}; serving last cached Onionoo snapshot."
        return None, "onionoo_unavailable", err_msg


def build_demo_country_weights() -> dict[str, dict[str, Any]]:
    """Return clean empty/baseline map when Live World Mode is OFF (Default Demo)."""
    # In demo mode, country weights come purely from the active local topology nodes.
    return {
        c.code: {
            "country_code": c.code,
            "country_name": c.name,
            "lat": c.lat,
            "lon": c.lon,
            "relay_count": 0,
            "estimated_total_relays": 0,
            "guard_count": 0,
            "exit_count": 0,
            "consensus_weight_pct": 0.0,
            "top_asns": [
                {
                    "as_number": c.as_number,
                    "as_name": c.as_org,
                    "relay_count": 0,
                    "share_pct": 100.0,
                }
            ],
            "top_as_share_pct": 100.0,
        }
        for c in COUNTRIES_CATALOGUE
        if c.code in {"RU", "CN", "AU", "BR", "AR", "DE", "SG", "US"}
    }
