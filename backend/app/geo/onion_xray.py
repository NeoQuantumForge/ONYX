"""Phase 17 Interactive Cryptographic 'Onion-Peel' Layer X-Ray builder for active Tor circuits."""

from __future__ import annotations

import hashlib
from typing import Any, Literal

TOR_CELL_SIZE_BYTES = 512
TOR_LINK_V4_CELL_BYTES = 514

_JURISDICTION_RISK: dict[str, str] = {
    "five_eyes": "high",
    "nine_eyes": "elevated",
    "fourteen_eyes": "moderate",
    "non_aligned": "low",
}


def _ephemeral_circ_id(circuit_id: str, hop_index: int, hop_node_id: str) -> str:
    """Derive a deterministic 32-bit Tor Link Protocol v4 ephemeral CircID (MSB set = initiator)."""
    digest = hashlib.sha256(f"{circuit_id}:{hop_index}:{hop_node_id}".encode()).digest()
    raw = int.from_bytes(digest[:4], "big") | 0x80000000
    return f"0x{raw:08X}"


def _lookup_segment_rtt_ms(
    node_a_id: str,
    node_b_id: str,
    link_physics: dict[str, dict[str, Any]],
) -> float:
    for phys in link_physics.values():
        a = str(phys.get("node_a_id", ""))
        b = str(phys.get("node_b_id", ""))
        if (a == node_a_id and b == node_b_id) or (a == node_b_id and b == node_a_id):
            rtt = phys.get("rtt_ms")
            if isinstance(rtt, (int, float)) and rtt > 0:
                return round(float(rtt), 2)
    return 24.0


def _cipher_for_layer(layer_number: int, is_onion_service: bool) -> tuple[str, str, str]:
    """Return (layer_title, symmetric_cipher_envelope, key_agreement) for Layers 3, 2, 1."""
    if layer_number == 3:
        return (
            "Layer 3 · Outer Guard Peel",
            "TLS 1.3 (ECDHE-X25519 + ChaCha20-Poly1305) + Tor ntor AES-128-CTR",
            "ntor-curve25519-sha256-1",
        )
    if layer_number == 2:
        return (
            "Layer 2 · Middle Relay Peel",
            "Tor ntorv3 AES-128-CTR (Kf_mid/Kb_mid) + SHA3-256 Running Digest",
            "ntorv3-curve25519-sha3",
        )
    if is_onion_service:
        return (
            "Layer 1 · Inner Rendezvous / v3 HS Peel",
            "Tor v3 HS ntor-onion AES-256-CTR (K_hs) + End-to-End .onion Stream",
            "hs-ntor-curve25519-sha3-256",
        )
    return (
        "Layer 1 · Inner Exit Peel",
        "Tor ntorv3 AES-128-CTR (Kf_exit/Kb_exit) + Inner App TLS 1.3",
        "ntorv3-curve25519-sha3",
    )


def build_circuit_xrays(
    *,
    topology_nodes: list[dict[str, Any]],
    node_meta: dict[str, dict[str, Any]],
    link_physics: dict[str, dict[str, Any]],
    live_circuits: list[dict[str, Any]] | None = None,
    padding_enabled: bool = False,
    bgp_hijack_active: bool = False,
    bgp_target_node_id: str | None = None,
) -> list[dict[str, Any]]:
    """Build 3-Layer Cryptographic Onion-Peel X-Ray models for live or topology-preview circuits."""
    xrays: list[dict[str, Any]] = []
    node_by_id = {str(n["id"]): n for n in topology_nodes}

    def _node_info(nid: str) -> dict[str, Any]:
        meta = node_meta.get(nid, {})
        topo_n = node_by_id.get(nid, {})
        bloc = str(meta.get("jurisdiction_bloc", "non_aligned"))
        risk = _JURISDICTION_RISK.get(bloc, "low")
        if bgp_hijack_active and bgp_target_node_id == nid:
            risk = "critical"
        return {
            "node_id": nid,
            "name": str(meta.get("name") or topo_n.get("name") or nid[:10]),
            "kind": str(meta.get("kind") or topo_n.get("kind") or "tor_relay"),
            "country_code": str(meta.get("country_code", "DE")),
            "country_name": str(meta.get("country_name", "Germany")),
            "as_number": str(meta.get("as_number", "AS3320")),
            "as_org": str(meta.get("as_org", "Transit AS")),
            "jurisdiction_bloc": bloc,
            "jurisdiction_risk_level": risk,
        }

    def _assemble_xray(
        *,
        circuit_id: str,
        tor_circ_id: str,
        purpose: str,
        status: str,
        mode: Literal["real", "simulated"],
        client_id: str,
        hop_ids: list[str],
        base_bps: float,
    ) -> dict[str, Any]:
        client_info = _node_info(client_id)
        is_hs = purpose.startswith("HS_") or any(
            _node_info(hid)["kind"] == "onion_service" for hid in hop_ids
        )
        # Ensure up to 3 peel layers: Guard (Layer 3), Middle (Layer 2), Exit/HS (Layer 1)
        three_hops = hop_ids[:3]
        layers: list[dict[str, Any]] = []
        prev_id = client_id
        cum_rtt = 0.0
        role_names = ["Guard", "Middle", "Rendezvous / .onion" if is_hs else "Exit"]

        for idx, hid in enumerate(three_hops):
            layer_num = 3 - idx
            info = _node_info(hid)
            seg_rtt = _lookup_segment_rtt_ms(prev_id, hid, link_physics)
            cum_rtt = round(cum_rtt + seg_rtt, 2)
            layer_title, cipher_env, key_agr = _cipher_for_layer(layer_num, is_hs)

            # Adjust effective cell rate with CIRCPAD overhead when padding machine is ON
            hop_bps = base_bps * (1.28 if padding_enabled else 1.0) * (1.0 - idx * 0.04)
            cell_rate_cps = round((hop_bps / 8.0) / TOR_CELL_SIZE_BYTES, 1)
            layers.append(
                {
                    "layer_index": layer_num,
                    "hop_index": idx + 1,
                    "role": role_names[idx] if idx < len(role_names) else f"Hop {idx + 1}",
                    "layer_title": layer_title,
                    "hop_node_id": hid,
                    "hop_name": info["name"],
                    "country_code": info["country_code"],
                    "country_name": info["country_name"],
                    "as_number": info["as_number"],
                    "as_org": info["as_org"],
                    "jurisdiction_bloc": info["jurisdiction_bloc"],
                    "jurisdiction_risk_level": info["jurisdiction_risk_level"],
                    "ephemeral_circ_id": _ephemeral_circ_id(circuit_id, idx + 1, hid),
                    "symmetric_cipher_envelope": cipher_env,
                    "key_agreement": key_agr,
                    "propagation_rtt_ms": seg_rtt,
                    "cumulative_rtt_ms": cum_rtt,
                    "cell_size_bytes": TOR_CELL_SIZE_BYTES,
                    "link_v4_cell_bytes": TOR_LINK_V4_CELL_BYTES,
                    "cell_throughput_cps": cell_rate_cps,
                    "throughput_kbps": round(hop_bps / 1000.0, 1),
                    "padding_machine_active": padding_enabled,
                }
            )
            prev_id = hid

        total_cps = layers[0]["cell_throughput_cps"] if layers else 0.0
        return {
            "circuit_id": circuit_id,
            "tor_circ_id": tor_circ_id,
            "purpose": purpose,
            "status": status,
            "mode": mode,
            "client": client_info,
            "hop_node_ids": [client_id, *three_hops],
            "total_rtt_ms": cum_rtt,
            "total_cell_rate_cps": total_cps,
            "throughput_kbps": round(base_bps / 1000.0, 1),
            "padding_machine_active": padding_enabled,
            "layers": layers,
        }

    # 1. Include genuine live Tor circuits when deployed
    if live_circuits:
        for idx, circ in enumerate(live_circuits[:8]):
            status = str(circ.get("status", "built")).lower()
            if status in ("closed", "failed"):
                continue
            hops = [str(h) for h in circ.get("hop_node_ids", []) if h]
            if len(hops) < 2:
                continue
            client_id = str(circ.get("controller_node_id") or hops[0])
            relay_hops = [h for h in hops if h != client_id]
            if len(relay_hops) < 2:
                relay_hops = hops
            xrays.append(
                _assemble_xray(
                    circuit_id=str(circ.get("circuit_id", f"circ-{idx + 1}")),
                    tor_circ_id=str(circ.get("tor_circ_id", str(idx + 1))),
                    purpose=str(circ.get("purpose") or "GENERAL"),
                    status=status.upper(),
                    mode="real",
                    client_id=client_id,
                    hop_ids=relay_hops,
                    base_bps=245_000.0 + idx * 32_000.0,
                )
            )

    # 2. If no live Tor circuits exist yet, synthesize honest topology-preview circuits
    if not xrays and topology_nodes:
        clients = [n for n in topology_nodes if n.get("kind") == "tor_client"]
        guards = [n for n in topology_nodes if n.get("kind") in ("guard_relay", "tor_guard")]
        middles = [n for n in topology_nodes if n.get("kind") in ("middle_relay", "tor_relay")]
        exits = [n for n in topology_nodes if n.get("kind") in ("exit_relay", "tor_exit")]
        onions = [n for n in topology_nodes if n.get("kind") == "onion_service"]

        if clients and guards and middles and exits:
            c0 = str(clients[0]["id"])
            xrays.append(
                _assemble_xray(
                    circuit_id="preview-circ-general-01",
                    tor_circ_id="101",
                    purpose="GENERAL",
                    status="BUILT",
                    mode="simulated",
                    client_id=c0,
                    hop_ids=[str(guards[0]["id"]), str(middles[0]["id"]), str(exits[0]["id"])],
                    base_bps=312_000.0,
                )
            )
            if len(guards) > 1 or len(exits) > 1:
                g_alt = str(guards[-1]["id"])
                m_alt = str(middles[-1]["id"])
                e_alt = str(exits[-1]["id"])
                xrays.append(
                    _assemble_xray(
                        circuit_id="preview-circ-conflux-02",
                        tor_circ_id="102",
                        purpose="CONFLUX_LINKED",
                        status="BUILT",
                        mode="simulated",
                        client_id=c0,
                        hop_ids=[g_alt, m_alt, e_alt],
                        base_bps=286_000.0,
                    )
                )
            if onions:
                xrays.append(
                    _assemble_xray(
                        circuit_id="preview-circ-hs-rend-03",
                        tor_circ_id="103",
                        purpose="HS_CLIENT_REND",
                        status="BUILT",
                        mode="simulated",
                        client_id=c0,
                        hop_ids=[str(guards[0]["id"]), str(middles[-1]["id"]), str(onions[0]["id"])],
                        base_bps=198_000.0,
                    )
                )

    return xrays
