"""Live failure impact modeling across submarine cables, satellites, links, nodes, and countries."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any

from app.geo.physics import compute_link_physics
from app.network.topology import TopologyModel

if TYPE_CHECKING:
    from app.geo.service import GeoInfrastructureService


def compute_failure_impact_report(
    geo: GeoInfrastructureService,
    topo: TopologyModel | None,
    *,
    circuits: list[dict[str, Any]] | None = None,
    node_statuses: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Compute live per-cable, per-satellite, per-link, per-node, and per-country failure impacts.

    Compares current infrastructure posture (severed cables, offline satellites, censorship blocks,
    BGP hijacks, node outages, link netem shaping) against an all-operational baseline.
    """
    circuits = circuits or []
    node_statuses = node_statuses or {}

    if topo is None:
        return {
            "topology_id": None,
            "topology_name": None,
            "summary": {
                "total_links": 0,
                "degraded_links": 0,
                "rerouted_links": 0,
                "severed_links": 0,
                "affected_countries": 0,
                "affected_circuits": 0,
                "avg_baseline_rtt_ms": 0.0,
                "avg_current_rtt_ms": 0.0,
                "latency_delta_ms": 0.0,
                "avg_loss_pct": 0.0,
                "bandwidth_capacity_pct": 100.0,
                "availability_score_pct": 100.0,
            },
            "cables": [],
            "satellites": [],
            "links": [],
            "nodes": [],
            "countries": [],
        }

    # Build an all-operational reference snapshot for baseline RTT & capacity calculation
    healthy_cables = {
        cid: replace(c, status="operational")
        for cid, c in geo.cables.items()
    }
    healthy_sats = {
        sid: replace(s, status="operational")
        for sid, s in geo.satellites.items()
    }

    meta_by_id = {n.id: geo._resolve_node_country_meta(n) for n in topo.nodes}
    current_physics = geo._compute_topology_link_physics(topo)

    # Track circuits per node and per pair
    circuits_by_node: dict[str, int] = {}
    affected_circuit_ids: set[str] = set()
    for circ in circuits:
        cid = str(circ.get("id") or "")
        for hop in circ.get("path") or []:
            nid = hop.get("node_id")
            if isinstance(nid, str) and nid:
                circuits_by_node[nid] = circuits_by_node.get(nid, 0) + 1

    cable_stats: dict[str, dict[str, Any]] = {}
    for cid, cable in geo.cables.items():
        cable_stats[cid] = {
            "cable_id": cid,
            "name": cable.name,
            "corridor": cable.corridor,
            "status": cable.status,
            "capacity_tbps": cable.capacity_tbps,
            "length_km": cable.length_km,
            "bound_links": 0,
            "rerouted_links": 0,
            "severed_links": 0,
            "latency_delta_sum": 0.0,
            "affected_countries": set(),
            "affected_circuits": 0,
        }

    sat_stats: dict[str, dict[str, Any]] = {}
    for sid, sat in geo.satellites.items():
        sat_stats[sid] = {
            "satellite_id": sid,
            "name": sat.name,
            "shell": sat.shell,
            "status": sat.status,
            "altitude_km": sat.altitude_km,
            "base_rtt_ms": sat.rtt_ms,
            "bound_links": 0,
            "failover_links": 0,
            "affected_countries": set(),
        }

    node_stats: dict[str, dict[str, Any]] = {}
    for node in topo.nodes:
        meta = meta_by_id[node.id]
        cc = str(meta["country_code"])
        censor = geo.censorship.get(cc)
        rt_status = node_statuses.get(node.id, "defined")
        node_stats[node.id] = {
            "node_id": node.id,
            "name": node.name,
            "kind": node.kind.value,
            "country_code": cc,
            "country_name": str(meta["country_name"]),
            "status": rt_status,
            "transport_preference": str(meta["transport_preference"]),
            "incident_links": 0,
            "degraded_links": 0,
            "rtt_sum": 0.0,
            "max_loss_pct": 0.0,
            "active_circuits": circuits_by_node.get(node.id, 0),
            "censorship_mode": censor.mode if censor else "off",
            "bypass_method": censor.bypass_method if censor else "none",
        }

    country_stats: dict[str, dict[str, Any]] = {}
    for node in topo.nodes:
        meta = meta_by_id[node.id]
        cc = str(meta["country_code"])
        censor = geo.censorship.get(cc)
        if cc not in country_stats:
            country_stats[cc] = {
                "country_code": cc,
                "country_name": str(meta["country_name"]),
                "region": str(meta["region"]),
                "node_count": 0,
                "link_count": 0,
                "degraded_links": 0,
                "rerouted_links": 0,
                "severed_links": 0,
                "rtt_sum": 0.0,
                "baseline_rtt_sum": 0.0,
                "loss_sum": 0.0,
                "censorship_mode": censor.mode if censor else "off",
                "bypass_method": censor.bypass_method if censor else "none",
            }
        country_stats[cc]["node_count"] += 1

    link_rows: list[dict[str, Any]] = []
    degraded_links = 0
    rerouted_links = 0
    severed_links = 0
    baseline_rtt_total = 0.0
    current_rtt_total = 0.0
    loss_total = 0.0
    baseline_bw_total = 0.0
    current_bw_total = 0.0
    bgp_affected_links = set(geo.bgp_hijack.affected_link_ids) if geo.bgp_hijack.active else set()
    bgp_detour_ms = float(geo.bgp_hijack.detour_added_rtt_ms) if geo.bgp_hijack.active else 0.0

    for link in topo.links:
        if link.kind == "logical":
            continue
        ma = meta_by_id.get(link.a)
        mb = meta_by_id.get(link.b)
        if ma is None or mb is None:
            continue
        cur = current_physics.get(link.id)
        if cur is None:
            continue

        link_medium = getattr(link.conditions, "medium", "auto")
        pref = (
            link_medium
            if link_medium in ("subsea_fiber", "leo_satellite", "meo_satellite", "geo_satellite")
            else geo._resolve_pair_transport_pref(ma, mb)
        )
        base_phys = compute_link_physics(
            lat_a=float(ma["lat"]),
            lon_a=float(ma["lon"]),
            lat_b=float(mb["lat"]),
            lon_b=float(mb["lon"]),
            cables={} if link_medium == "terrestrial_fiber" else healthy_cables,
            satellites={} if link_medium == "terrestrial_fiber" else healthy_sats,
            transport_pref="auto" if link_medium == "terrestrial_fiber" else pref,  # type: ignore[arg-type]
        )

        node_down = node_statuses.get(link.a) in ("failed", "isolated") or node_statuses.get(link.b) in (
            "failed",
            "isolated",
        )
        base_rtt = round(float(base_phys.rtt_ms), 2)
        cur_rtt = float(cur.get("rtt_ms") or 0.0)
        if link.conditions.delay_ms > 0:
            cur_rtt = max(cur_rtt, float(link.conditions.delay_ms) * 2.0)
        if link.id in bgp_affected_links:
            cur_rtt += bgp_detour_ms
        cur_rtt = round(cur_rtt, 2)

        cur_loss = float(cur.get("loss_pct") or 0.0)
        if link.conditions.loss_pct > cur_loss:
            cur_loss = float(link.conditions.loss_pct)
        if cur.get("censorship_blocked") or node_down:
            cur_loss = 100.0
        cur_loss = round(min(100.0, cur_loss), 2)

        rtt_delta = round(max(0.0, cur_rtt - base_rtt), 2) if cur_loss < 100.0 else 0.0
        is_severed = cur_loss >= 99.9 or cur.get("transport_medium") == "severed"
        is_rerouted = bool(cur.get("failover_active")) or link.id in bgp_affected_links
        is_degraded = is_severed or is_rerouted or cur_loss > 0.5 or rtt_delta > 5.0

        # Effective bandwidth capacity model (default 100 Mbps unshaped lab link unless rate_kbit set)
        base_bw_mbps = 100.0
        if link.conditions.rate_kbit:
            cur_bw_mbps = min(base_bw_mbps, float(link.conditions.rate_kbit) / 1000.0)
        else:
            cur_bw_mbps = base_bw_mbps
        if is_severed:
            cur_bw_mbps = 0.0
        elif str(cur.get("transport_medium", "")).endswith("_satellite"):
            cur_bw_mbps = min(cur_bw_mbps, 45.0 if cur.get("satellite_shell") == "LEO" else 20.0)
        elif cur_loss > 0:
            cur_bw_mbps = cur_bw_mbps * max(0.05, 1.0 - (cur_loss / 100.0) * 1.4)

        baseline_bw_total += base_bw_mbps
        current_bw_total += cur_bw_mbps
        baseline_rtt_total += base_rtt
        current_rtt_total += cur_rtt if not is_severed else base_rtt * 2.5
        loss_total += cur_loss

        if is_severed:
            severed_links += 1
        if is_rerouted:
            rerouted_links += 1
        if is_degraded:
            degraded_links += 1

        cc_a = str(ma["country_code"])
        cc_b = str(mb["country_code"])

        # Attribute impact to primary baseline cable or current cable
        if base_phys.cable_id and base_phys.cable_id in cable_stats:
            cs = cable_stats[base_phys.cable_id]
            cs["bound_links"] += 1
            cs["affected_countries"].update([cc_a, cc_b])
            if is_rerouted:
                cs["rerouted_links"] += 1
                cs["latency_delta_sum"] += rtt_delta
            if is_severed:
                cs["severed_links"] += 1
            if is_degraded:
                cs["affected_circuits"] += circuits_by_node.get(link.a, 0) + circuits_by_node.get(link.b, 0)

        cur_sat_id = cur.get("satellite_id")
        if isinstance(cur_sat_id, str) and cur_sat_id in sat_stats:
            ss = sat_stats[cur_sat_id]
            ss["bound_links"] += 1
            if is_rerouted:
                ss["failover_links"] += 1
            ss["affected_countries"].update([cc_a, cc_b])
        elif base_phys.satellite_id and base_phys.satellite_id in sat_stats:
            ss = sat_stats[base_phys.satellite_id]
            ss["bound_links"] += 1
            ss["affected_countries"].update([cc_a, cc_b])

        for nid in (link.a, link.b):
            ns = node_stats[nid]
            ns["incident_links"] += 1
            ns["rtt_sum"] += cur_rtt
            ns["max_loss_pct"] = max(ns["max_loss_pct"], cur_loss)
            if is_degraded:
                ns["degraded_links"] += 1

        for cc in {cc_a, cc_b}:
            c_rec = country_stats[cc]
            c_rec["link_count"] += 1
            c_rec["rtt_sum"] += cur_rtt
            c_rec["baseline_rtt_sum"] += base_rtt
            c_rec["loss_sum"] += cur_loss
            if is_degraded:
                c_rec["degraded_links"] += 1
            if is_rerouted:
                c_rec["rerouted_links"] += 1
            if is_severed:
                c_rec["severed_links"] += 1

        if is_degraded:
            for circ in circuits:
                hops = {h.get("node_id") for h in (circ.get("path") or []) if h.get("node_id")}
                if link.a in hops or link.b in hops:
                    affected_circuit_ids.add(str(circ.get("id") or ""))

        reason = cur.get("failover_reason")
        if node_down:
            reason = "Endpoint node failed/isolated."
        elif cur.get("censorship_blocked"):
            reason = f"Blocked by country DPI/firewall ({cc_a}/{cc_b})."
        elif link.id in bgp_affected_links:
            reason = f"BGP prefix hijack detour via {geo.bgp_hijack.rogue_as} (+{bgp_detour_ms} ms)."

        link_rows.append(
            {
                "link_id": link.id,
                "a": link.a,
                "b": link.b,
                "a_name": str(ma["name"]),
                "b_name": str(mb["name"]),
                "country_a": cc_a,
                "country_b": cc_b,
                "configured_medium": link_medium,
                "active_medium": str(cur.get("transport_medium") or "terrestrial_fiber"),
                "cable_name": cur.get("cable_name") or base_phys.cable_name,
                "satellite_name": cur.get("satellite_name"),
                "baseline_rtt_ms": base_rtt,
                "current_rtt_ms": cur_rtt,
                "rtt_delta_ms": rtt_delta,
                "loss_pct": cur_loss,
                "bandwidth_mbps": round(cur_bw_mbps, 1),
                "failover_active": is_rerouted,
                "severed": is_severed,
                "degraded": is_degraded,
                "failover_reason": reason,
            }
        )

    total_links = len(link_rows)
    avg_base_rtt = round(baseline_rtt_total / total_links, 2) if total_links else 0.0
    avg_cur_rtt = round(current_rtt_total / total_links, 2) if total_links else 0.0
    avg_loss = round(loss_total / total_links, 2) if total_links else 0.0
    bw_cap_pct = round((current_bw_total / baseline_bw_total) * 100.0, 1) if baseline_bw_total > 0 else 100.0
    avail_pct = (
        round(max(0.0, 100.0 - (severed_links / total_links) * 70.0 - (degraded_links / total_links) * 20.0), 1)
        if total_links
        else 100.0
    )

    cables_out = []
    for cs in cable_stats.values():
        rer = cs["rerouted_links"]
        cables_out.append(
            {
                "cable_id": cs["cable_id"],
                "name": cs["name"],
                "corridor": cs["corridor"],
                "status": cs["status"],
                "capacity_tbps": cs["capacity_tbps"],
                "length_km": cs["length_km"],
                "bound_links": cs["bound_links"],
                "rerouted_links": rer,
                "severed_links": cs["severed_links"],
                "avg_latency_delta_ms": round(cs["latency_delta_sum"] / rer, 2) if rer else 0.0,
                "affected_countries": sorted(cs["affected_countries"]),
                "affected_circuits": cs["affected_circuits"],
            }
        )
    cables_out.sort(key=lambda r: (r["status"] != "severed", -r["bound_links"], r["name"]))

    sats_out = []
    for ss in sat_stats.values():
        sats_out.append(
            {
                "satellite_id": ss["satellite_id"],
                "name": ss["name"],
                "shell": ss["shell"],
                "status": ss["status"],
                "altitude_km": ss["altitude_km"],
                "base_rtt_ms": ss["base_rtt_ms"],
                "bound_links": ss["bound_links"],
                "failover_links": ss["failover_links"],
                "affected_countries": sorted(ss["affected_countries"]),
            }
        )
    sats_out.sort(key=lambda r: (r["status"] != "offline", -r["bound_links"], r["shell"], r["name"]))

    nodes_out = []
    for ns in node_stats.values():
        inc = ns["incident_links"]
        nodes_out.append(
            {
                "node_id": ns["node_id"],
                "name": ns["name"],
                "kind": ns["kind"],
                "country_code": ns["country_code"],
                "country_name": ns["country_name"],
                "status": ns["status"],
                "transport_preference": ns["transport_preference"],
                "incident_links": inc,
                "degraded_links": ns["degraded_links"],
                "avg_rtt_ms": round(ns["rtt_sum"] / inc, 2) if inc else 0.0,
                "max_loss_pct": round(ns["max_loss_pct"], 2),
                "active_circuits": ns["active_circuits"],
                "censorship_mode": ns["censorship_mode"],
                "bypass_method": ns["bypass_method"],
            }
        )

    countries_out = []
    affected_countries = 0
    for c_rec in country_stats.values():
        lc = c_rec["link_count"]
        c_avail = (
            round(
                max(
                    0.0,
                    100.0
                    - (c_rec["severed_links"] / lc) * 80.0
                    - (c_rec["degraded_links"] / lc) * 15.0,
                ),
                1,
            )
            if lc
            else 100.0
        )
        if c_rec["degraded_links"] > 0 or c_rec["censorship_mode"] != "off":
            affected_countries += 1
        countries_out.append(
            {
                "country_code": c_rec["country_code"],
                "country_name": c_rec["country_name"],
                "region": c_rec["region"],
                "node_count": c_rec["node_count"],
                "link_count": lc,
                "degraded_links": c_rec["degraded_links"],
                "rerouted_links": c_rec["rerouted_links"],
                "severed_links": c_rec["severed_links"],
                "avg_baseline_rtt_ms": round(c_rec["baseline_rtt_sum"] / lc, 2) if lc else 0.0,
                "avg_rtt_ms": round(c_rec["rtt_sum"] / lc, 2) if lc else 0.0,
                "avg_loss_pct": round(c_rec["loss_sum"] / lc, 2) if lc else 0.0,
                "censorship_mode": c_rec["censorship_mode"],
                "bypass_method": c_rec["bypass_method"],
                "availability_pct": c_avail,
            }
        )
    countries_out.sort(key=lambda r: (r["availability_pct"], -r["degraded_links"], r["country_code"]))

    return {
        "topology_id": topo.id,
        "topology_name": topo.name,
        "summary": {
            "total_links": total_links,
            "degraded_links": degraded_links,
            "rerouted_links": rerouted_links,
            "severed_links": severed_links,
            "affected_countries": affected_countries,
            "affected_circuits": len(affected_circuit_ids),
            "avg_baseline_rtt_ms": avg_base_rtt,
            "avg_current_rtt_ms": avg_cur_rtt,
            "latency_delta_ms": round(max(0.0, avg_cur_rtt - avg_base_rtt), 2),
            "avg_loss_pct": avg_loss,
            "bandwidth_capacity_pct": bw_cap_pct,
            "availability_score_pct": avail_pct,
        },
        "cables": cables_out,
        "satellites": sats_out,
        "links": link_rows,
        "nodes": nodes_out,
        "countries": countries_out,
    }
