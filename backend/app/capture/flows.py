"""5-tuple flow aggregation and address-level Tor-channel mapping for packet captures."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class FlowAccumulator:
    protocol: str
    src_ip: str
    src_port: int | None
    dst_ip: str
    dst_port: int | None
    direction: str
    packets: int = 0
    wire_bytes: int = 0
    tcp_payload_bytes: int = 0
    tls_record_count: int = 0
    tls_app_data_bytes: int = 0
    retransmissions: int = 0
    start_epoch: float | None = None
    end_epoch: float | None = None
    protocols_seen: set[str] = field(default_factory=set)

    def add_packet(
        self,
        *,
        epoch: float,
        frame_len: int,
        tcp_len: int | None,
        tls_lengths: list[int],
        tls_types: list[int],
        is_retrans: bool,
        ws_proto: str,
    ) -> None:
        self.packets += 1
        self.wire_bytes += frame_len
        if tcp_len is not None and tcp_len > 0:
            self.tcp_payload_bytes += tcp_len
        if tls_lengths:
            self.tls_record_count += len(tls_lengths)
            for idx, rec_len in enumerate(tls_lengths):
                ct = tls_types[idx] if idx < len(tls_types) else None
                if ct == 23:
                    self.tls_app_data_bytes += rec_len
        if is_retrans:
            self.retransmissions += 1
        if self.start_epoch is None or epoch < self.start_epoch:
            self.start_epoch = epoch
        if self.end_epoch is None or epoch > self.end_epoch:
            self.end_epoch = epoch
        if ws_proto:
            self.protocols_seen.add(ws_proto)


def match_tor_endpoint(
    ip: str,
    port: int | None,
    node_directory: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Match an `(ip, port)` endpoint to a known deployment node (address-level, provenance=real)."""
    if not ip or not node_directory:
        return None
    for entry in node_directory:
        entry_ip = str(entry.get("ip") or "")
        if entry_ip != ip:
            continue
        node_id = str(entry.get("node_id") or "")
        node_name = str(entry.get("node_name") or node_id)
        node_kind = str(entry.get("kind") or "")
        if port is not None:
            if entry.get("or_port") == port:
                return {
                    "node_id": node_id,
                    "node_name": node_name,
                    "node_kind": node_kind,
                    "port": port,
                    "port_role": "ORPort",
                    "label": f"Tor OR channel ({node_name}, {node_kind}, ORPort {port})",
                    "mode": "real",
                }
            if entry.get("pt_port") == port:
                return {
                    "node_id": node_id,
                    "node_name": node_name,
                    "node_kind": node_kind,
                    "port": port,
                    "port_role": "PTPort",
                    "label": f"Pluggable Transport channel ({node_name}, obfs4 :{port})",
                    "mode": "real",
                }
            if entry.get("dir_port") == port:
                return {
                    "node_id": node_id,
                    "node_name": node_name,
                    "node_kind": node_kind,
                    "port": port,
                    "port_role": "DirPort",
                    "label": f"Tor Directory channel ({node_name}, DirPort {port})",
                    "mode": "real",
                }
            if entry.get("socks_port") == port:
                return {
                    "node_id": node_id,
                    "node_name": node_name,
                    "node_kind": node_kind,
                    "port": port,
                    "port_role": "SocksPort",
                    "label": f"Tor SOCKS proxy ({node_name}, :{port})",
                    "mode": "real",
                }
            if entry.get("http_port") == port:
                return {
                    "node_id": node_id,
                    "node_name": node_name,
                    "node_kind": node_kind,
                    "port": port,
                    "port_role": "HTTP",
                    "label": f"Lab HTTP service ({node_name}, :{port})",
                    "mode": "real",
                }
        return {
            "node_id": node_id,
            "node_name": node_name,
            "node_kind": node_kind,
            "port": port,
            "port_role": "host",
            "label": f"Lab node {node_name} ({node_kind})",
            "mode": "real",
        }
    return None


def classify_direction(src_ip: str, dst_ip: str, vantage_ip: str | None) -> str:
    """Classify packet/flow direction relative to the capture vantage node's IP."""
    if not vantage_ip:
        return "unknown"
    if src_ip == vantage_ip and dst_ip == vantage_ip:
        return "internal"
    if src_ip == vantage_ip:
        return "egress"
    if dst_ip == vantage_ip:
        return "ingress"
    return "transit"


def build_flow_table(
    rows: list[dict[str, Any]],
    *,
    vantage_ip: str | None,
    node_directory: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Build 5-tuple directional flows and aggregated Tor-channel summaries."""
    accumulators: dict[tuple[str, str, int | None, str, int | None], FlowAccumulator] = {}

    for row in rows:
        src_ip = str(row.get("ip_src") or "")
        dst_ip = str(row.get("ip_dst") or "")
        if not src_ip and not dst_ip:
            continue

        tcp_sport = row.get("tcp_srcport")
        tcp_dport = row.get("tcp_dstport")
        udp_sport = row.get("udp_srcport")
        udp_dport = row.get("udp_dstport")

        if tcp_sport is not None or tcp_dport is not None:
            proto = "TCP"
            sport = tcp_sport
            dport = tcp_dport
        elif udp_sport is not None or udp_dport is not None:
            proto = "UDP"
            sport = udp_sport
            dport = udp_dport
        else:
            proto = str(row.get("protocol") or "IP")
            sport = None
            dport = None

        key = (proto, src_ip, sport, dst_ip, dport)
        acc = accumulators.get(key)
        if acc is None:
            acc = FlowAccumulator(
                protocol=proto,
                src_ip=src_ip,
                src_port=sport,
                dst_ip=dst_ip,
                dst_port=dport,
                direction=classify_direction(src_ip, dst_ip, vantage_ip),
            )
            accumulators[key] = acc

        acc.add_packet(
            epoch=float(row.get("time_epoch") or 0.0),
            frame_len=int(row.get("frame_len") or 0),
            tcp_len=row.get("tcp_len"),
            tls_lengths=list(row.get("tls_record_lengths") or []),
            tls_types=list(row.get("tls_record_types") or []),
            is_retrans=bool(row.get("tcp_retransmission")),
            ws_proto=str(row.get("protocol") or ""),
        )

    flows: list[dict[str, Any]] = []
    channel_agg: dict[str, dict[str, Any]] = {}

    sorted_accs = sorted(accumulators.values(), key=lambda a: a.wire_bytes, reverse=True)
    for idx, acc in enumerate(sorted_accs, start=1):
        # Match remote peer first (non-vantage side), then fallback to either side
        src_match = match_tor_endpoint(acc.src_ip, acc.src_port, node_directory)
        dst_match = match_tor_endpoint(acc.dst_ip, acc.dst_port, node_directory)

        channel_match: dict[str, Any] | None = None
        if vantage_ip:
            if acc.src_ip == vantage_ip and dst_match is not None:
                channel_match = dst_match
            elif acc.dst_ip == vantage_ip and src_match is not None:
                channel_match = src_match
        if channel_match is None:
            for cand in (dst_match, src_match):
                if cand is not None and cand["port_role"] in ("ORPort", "PTPort", "DirPort", "HTTP"):
                    channel_match = cand
                    break
            if channel_match is None:
                channel_match = dst_match or src_match

        start_e = acc.start_epoch or 0.0
        end_e = acc.end_epoch or start_e
        duration_s = max(0.0, end_e - start_e)

        flow_dict: dict[str, Any] = {
            "flow_id": f"flow_{idx:04d}",
            "protocol": acc.protocol,
            "src_ip": acc.src_ip,
            "src_port": acc.src_port,
            "dst_ip": acc.dst_ip,
            "dst_port": acc.dst_port,
            "direction": acc.direction,
            "packets": acc.packets,
            "bytes": acc.wire_bytes,
            "tcp_payload_bytes": acc.tcp_payload_bytes,
            "tls_record_count": acc.tls_record_count,
            "tls_app_data_bytes": acc.tls_app_data_bytes,
            "retransmissions": acc.retransmissions,
            "start_epoch": round(start_e, 6),
            "end_epoch": round(end_e, 6),
            "duration_s": round(duration_s, 6),
            "ws_protocols": sorted(acc.protocols_seen),
            "tor_channel": channel_match,
        }
        flows.append(flow_dict)

        if channel_match is not None and channel_match.get("port_role") != "host":
            ckey = f"{channel_match['node_id']}:{channel_match['port_role']}:{channel_match['port']}"
            existing_ch = channel_agg.get(ckey)
            if existing_ch is None:
                channel_agg[ckey] = {
                    "node_id": channel_match["node_id"],
                    "node_name": channel_match["node_name"],
                    "node_kind": channel_match["node_kind"],
                    "port": channel_match["port"],
                    "port_role": channel_match["port_role"],
                    "label": channel_match["label"],
                    "mode": "real",
                    "packets": acc.packets,
                    "bytes": acc.wire_bytes,
                    "tls_record_count": acc.tls_record_count,
                    "tls_app_data_bytes": acc.tls_app_data_bytes,
                }
            else:
                existing_ch["packets"] += acc.packets
                existing_ch["bytes"] += acc.wire_bytes
                existing_ch["tls_record_count"] += acc.tls_record_count
                existing_ch["tls_app_data_bytes"] += acc.tls_app_data_bytes

    channels = sorted(channel_agg.values(), key=lambda c: int(c["bytes"]), reverse=True)
    return flows, channels
