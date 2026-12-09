"""Unprivileged TShark dissection, size histograms, timing/bursts, and Parquet caching."""

from __future__ import annotations

import json
import math
import re
import shutil
import statistics
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from app.capture.flows import build_flow_table, classify_direction
from app.capture.pcap import read_pcapng_shb_comments
from app.core.errors import CapabilityUnavailableError, OnyxError

TOR_CELL_SIZE_BYTES = 514

_TSHARK_FIELDS: tuple[str, ...] = (
    "frame.number",
    "frame.time_epoch",
    "frame.len",
    "frame.cap_len",
    "frame.protocols",
    "ip.src",
    "ip.dst",
    "ip.proto",
    "ip.len",
    "tcp.srcport",
    "tcp.dstport",
    "udp.srcport",
    "udp.dstport",
    "tcp.len",
    "tcp.flags.str",
    "tcp.analysis.retransmission",
    "tcp.analysis.duplicate_ack",
    "tcp.analysis.zero_window",
    "tcp.analysis.ack_rtt",
    "tls.record.length",
    "tls.record.content_type",
    "_ws.col.Protocol",
    "_ws.col.Info",
)

_PARQUET_SCHEMA = pa.schema(
    [
        ("frame_number", pa.int64()),
        ("time_epoch", pa.float64()),
        ("frame_len", pa.int64()),
        ("cap_len", pa.int64()),
        ("frame_protocols", pa.string()),
        ("ip_src", pa.string()),
        ("ip_dst", pa.string()),
        ("ip_proto", pa.string()),
        ("ip_len", pa.int64()),
        ("tcp_srcport", pa.int64()),
        ("tcp_dstport", pa.int64()),
        ("udp_srcport", pa.int64()),
        ("udp_dstport", pa.int64()),
        ("tcp_len", pa.int64()),
        ("tcp_flags", pa.string()),
        ("tcp_retransmission", pa.bool_()),
        ("tcp_duplicate_ack", pa.bool_()),
        ("tcp_zero_window", pa.bool_()),
        ("tcp_ack_rtt_ms", pa.float64()),
        ("tls_record_lengths_csv", pa.string()),
        ("tls_record_types_csv", pa.string()),
        ("tls_record_count", pa.int64()),
        ("tls_app_data_bytes", pa.int64()),
        ("protocol", pa.string()),
        ("info", pa.string()),
    ]
)

_LAYER_NOTES: dict[str, str] = {
    "frame.len": (
        "On-wire Ethernet frame length (includes L2 Ethernet + IP + TCP/UDP headers; excludes 4-byte FCS)."
    ),
    "ip.len": (
        "IPv4 total packet length (includes IP + TCP/UDP headers + payload; excludes L2 Ethernet header)."
    ),
    "tcp.len": (
        "TCP segment payload length only (depends on MSS, Nagle, and GSO/TSO offloads; "
        "excludes IP/TCP headers)."
    ),
    "tls.record.length": (
        "TLS record payload length from visible TLS record headers (one TCP segment may carry multiple "
        "records, or one record may span multiple segments; Tor batches multiple 514-byte cells inside "
        "TLS records)."
    ),
}


def validate_display_filter(display_filter: str) -> str:
    """Validate a TShark `-Y` display filter string (never executed through a shell)."""
    cleaned = display_filter.strip()
    if len(cleaned) > 512:
        raise OnyxError(
            "INVALID_DISPLAY_FILTER",
            "TShark display filter must be <= 512 characters.",
            http_status=422,
        )
    for ch in cleaned:
        if ord(ch) < 32 or ord(ch) > 126:
            raise OnyxError(
                "INVALID_DISPLAY_FILTER",
                "TShark display filter must contain printable ASCII characters only.",
                http_status=422,
            )
    return cleaned


def _resolve_tshark(tshark_bin: str) -> str:
    resolved = shutil.which(tshark_bin)
    if not resolved:
        raise CapabilityUnavailableError(
            "offline_pcap_analysis",
            f"TShark binary '{tshark_bin}' is not installed.",
            "Install TShark (`sudo apt install tshark`).",
        )
    return resolved


def _decode_as_args(
    node_directory: list[dict[str, Any]],
    pcapng_comments: list[str] | None = None,
) -> list[str]:
    """Provide `-d tcp.port==<or_port>,tls` hints for known Tor ORPorts so mid-stream TLS dissects cleanly."""
    ports: set[int] = set()
    for entry in node_directory:
        or_port = entry.get("or_port")
        if isinstance(or_port, int) and 1 <= or_port <= 65535:
            ports.add(or_port)
    for raw_comment in pcapng_comments or []:
        try:
            obj = json.loads(raw_comment)
            if isinstance(obj, dict):
                for p in obj.get("or_ports") or []:
                    if isinstance(p, int) and 1 <= p <= 65535:
                        ports.add(p)
        except Exception:  # noqa: S112
            continue
    args: list[str] = []
    for port in sorted(ports):
        args.extend(["-d", f"tcp.port=={port},tls"])
    return args


def _parse_int(raw: str) -> int | None:
    s = raw.strip()
    if not s:
        return None
    if "," in s:
        s = s.split(",", 1)[0].strip()
    try:
        return int(s)
    except ValueError:
        return None


def _parse_float(raw: str) -> float | None:
    s = raw.strip()
    if not s:
        return None
    if "," in s:
        s = s.split(",", 1)[0].strip()
    try:
        val = float(s)
        return val if math.isfinite(val) else None
    except ValueError:
        return None


def _parse_int_list(raw: str) -> list[int]:
    if not raw.strip():
        return []
    out: list[int] = []
    for part in raw.split(","):
        s = part.strip()
        if not s:
            continue
        try:
            out.append(int(s))
        except ValueError:
            continue
    return out


def _run_tshark(
    argv: list[str],
    *,
    input_path: Path | None = None,
    timeout_s: float = 90.0,
    has_display_filter: bool = False,
) -> str:
    try:
        if input_path is not None:
            with input_path.open("rb") as handle:
                completed = subprocess.run(
                    argv,
                    stdin=handle,
                    capture_output=True,
                    timeout=timeout_s,
                    check=False,
                )
            stdout_str = completed.stdout.decode("utf-8", errors="replace")
            stderr_str = completed.stderr.decode("utf-8", errors="replace")
        else:
            completed_txt = subprocess.run(
                argv,
                capture_output=True,
                text=True,
                timeout=timeout_s,
                check=False,
            )
            completed = completed_txt  # type: ignore[assignment]
            stdout_str = completed_txt.stdout
            stderr_str = completed_txt.stderr
    except subprocess.TimeoutExpired as exc:
        raise OnyxError(
            "TSHARK_TIMEOUT",
            f"TShark analysis timed out after {timeout_s}s.",
            http_status=504,
        ) from exc
    except OSError as exc:
        raise OnyxError(
            "TSHARK_EXEC_FAILED",
            f"Failed to execute TShark: {exc}",
            http_status=500,
        ) from exc

    if completed.returncode != 0:
        err = (stderr_str or stdout_str).strip()[:400]
        lowered = err.lower()
        if has_display_filter and (
            completed.returncode in (2, 4)
            or "filter" in lowered
            or "unexpected" in lowered
            or "is not a valid" in lowered
            or "neither a field" in lowered
            or "dfilter" in lowered
        ):
            raise OnyxError(
                "INVALID_DISPLAY_FILTER",
                f"Invalid TShark display filter: {err}",
                http_status=422,
            )
        raise OnyxError(
            "TSHARK_FAILED",
            f"TShark exited with code {completed.returncode}: {err}",
            http_status=500,
        )
    return stdout_str


def extract_packets_tshark(
    pcap_path: Path,
    *,
    tshark_bin: str = "tshark",
    display_filter: str = "",
    node_directory: list[dict[str, Any]] | None = None,
    timeout_s: float = 90.0,
) -> list[dict[str, Any]]:
    """Run unprivileged TShark `-T fields` extraction on a stored capture file."""
    resolved = _resolve_tshark(tshark_bin)
    cleaned_filter = validate_display_filter(display_filter) if display_filter else ""
    comments = read_pcapng_shb_comments(pcap_path)

    argv: list[str] = [
        resolved,
        "-n",
        "-r",
        "-",
        "-o",
        "tls.desegment_ssl_records:TRUE",
        *_decode_as_args(node_directory or [], comments),
    ]
    if cleaned_filter:
        argv.extend(["-Y", cleaned_filter])
    argv.extend(["-T", "fields", "-E", "separator=\t", "-E", "occurrence=a", "-E", "aggregator=,"])
    for field in _TSHARK_FIELDS:
        argv.extend(["-e", field])

    stdout = _run_tshark(
        argv,
        input_path=pcap_path,
        timeout_s=timeout_s,
        has_display_filter=bool(cleaned_filter),
    )
    rows: list[dict[str, Any]] = []
    for line in stdout.splitlines():
        if not line:
            continue
        cols = line.split("\t")
        if len(cols) < len(_TSHARK_FIELDS):
            cols.extend([""] * (len(_TSHARK_FIELDS) - len(cols)))

        frame_num = _parse_int(cols[0]) or (len(rows) + 1)
        epoch = _parse_float(cols[1]) or 0.0
        frame_len = _parse_int(cols[2]) or 0
        cap_len = _parse_int(cols[3]) or frame_len
        tls_lengths = _parse_int_list(cols[19])
        tls_types = _parse_int_list(cols[20])
        tls_app_bytes = sum(
            length
            for idx, length in enumerate(tls_lengths)
            if (tls_types[idx] if idx < len(tls_types) else None) == 23
        )
        ack_rtt_s = _parse_float(cols[18])

        rows.append(
            {
                "frame_number": frame_num,
                "time_epoch": epoch,
                "frame_len": frame_len,
                "cap_len": cap_len,
                "frame_protocols": cols[4].strip(),
                "ip_src": cols[5].split(",", 1)[0].strip(),
                "ip_dst": cols[6].split(",", 1)[0].strip(),
                "ip_proto": cols[7].split(",", 1)[0].strip(),
                "ip_len": _parse_int(cols[8]),
                "tcp_srcport": _parse_int(cols[9]),
                "tcp_dstport": _parse_int(cols[10]),
                "udp_srcport": _parse_int(cols[11]),
                "udp_dstport": _parse_int(cols[12]),
                "tcp_len": _parse_int(cols[13]),
                "tcp_flags": cols[14].strip(),
                "tcp_retransmission": bool(cols[15].strip()),
                "tcp_duplicate_ack": bool(cols[16].strip()),
                "tcp_zero_window": bool(cols[17].strip()),
                "tcp_ack_rtt_ms": round(ack_rtt_s * 1000.0, 4) if ack_rtt_s is not None else None,
                "tls_record_lengths": tls_lengths,
                "tls_record_types": tls_types,
                "tls_record_count": len(tls_lengths),
                "tls_app_data_bytes": tls_app_bytes,
                "protocol": cols[21].strip(),
                "info": cols[22].strip()[:240],
            }
        )
    return rows


def write_packets_parquet(rows: list[dict[str, Any]], parquet_path: Path) -> Path:
    """Persist extracted packet rows into an Apache Parquet cache for fast paged queries."""
    parquet_path.parent.mkdir(parents=True, exist_ok=True)
    columns: dict[str, list[Any]] = {
        "frame_number": [],
        "time_epoch": [],
        "frame_len": [],
        "cap_len": [],
        "frame_protocols": [],
        "ip_src": [],
        "ip_dst": [],
        "ip_proto": [],
        "ip_len": [],
        "tcp_srcport": [],
        "tcp_dstport": [],
        "udp_srcport": [],
        "udp_dstport": [],
        "tcp_len": [],
        "tcp_flags": [],
        "tcp_retransmission": [],
        "tcp_duplicate_ack": [],
        "tcp_zero_window": [],
        "tcp_ack_rtt_ms": [],
        "tls_record_lengths_csv": [],
        "tls_record_types_csv": [],
        "tls_record_count": [],
        "tls_app_data_bytes": [],
        "protocol": [],
        "info": [],
    }
    for row in rows:
        columns["frame_number"].append(int(row["frame_number"]))
        columns["time_epoch"].append(float(row["time_epoch"]))
        columns["frame_len"].append(int(row["frame_len"]))
        columns["cap_len"].append(int(row["cap_len"]))
        columns["frame_protocols"].append(str(row["frame_protocols"]))
        columns["ip_src"].append(str(row["ip_src"]))
        columns["ip_dst"].append(str(row["ip_dst"]))
        columns["ip_proto"].append(str(row["ip_proto"]))
        columns["ip_len"].append(row["ip_len"])
        columns["tcp_srcport"].append(row["tcp_srcport"])
        columns["tcp_dstport"].append(row["tcp_dstport"])
        columns["udp_srcport"].append(row["udp_srcport"])
        columns["udp_dstport"].append(row["udp_dstport"])
        columns["tcp_len"].append(row["tcp_len"])
        columns["tcp_flags"].append(str(row["tcp_flags"]))
        columns["tcp_retransmission"].append(bool(row["tcp_retransmission"]))
        columns["tcp_duplicate_ack"].append(bool(row["tcp_duplicate_ack"]))
        columns["tcp_zero_window"].append(bool(row["tcp_zero_window"]))
        columns["tcp_ack_rtt_ms"].append(row["tcp_ack_rtt_ms"])
        columns["tls_record_lengths_csv"].append(
            ",".join(str(x) for x in (row.get("tls_record_lengths") or []))
        )
        columns["tls_record_types_csv"].append(
            ",".join(str(x) for x in (row.get("tls_record_types") or []))
        )
        columns["tls_record_count"].append(int(row["tls_record_count"]))
        columns["tls_app_data_bytes"].append(int(row["tls_app_data_bytes"]))
        columns["protocol"].append(str(row["protocol"]))
        columns["info"].append(str(row["info"]))

    table = pa.table(columns, schema=_PARQUET_SCHEMA)
    pq.write_table(table, str(parquet_path), compression="snappy")
    return parquet_path


def read_packets_parquet(
    parquet_path: Path,
    *,
    offset: int = 0,
    limit: int = 100,
) -> tuple[list[dict[str, Any]], int]:
    """Read a paginated slice of packets directly from the Parquet cache."""
    if not parquet_path.is_file():
        raise OnyxError(
            "PARQUET_CACHE_MISSING",
            f"Parquet packet cache not found at '{parquet_path}'.",
            http_status=404,
        )
    table = pq.read_table(str(parquet_path))
    total = int(table.num_rows)
    if offset >= total or limit <= 0:
        return [], total
    sliced = table.slice(offset, min(limit, total - offset))
    raw_rows = sliced.to_pylist()
    out: list[dict[str, Any]] = []
    for item in raw_rows:
        out.append(
            {
                "frame_number": item["frame_number"],
                "time_epoch": item["time_epoch"],
                "frame_len": item["frame_len"],
                "cap_len": item["cap_len"],
                "frame_protocols": item["frame_protocols"],
                "ip_src": item["ip_src"],
                "ip_dst": item["ip_dst"],
                "ip_proto": item["ip_proto"],
                "ip_len": item["ip_len"],
                "tcp_srcport": item["tcp_srcport"],
                "tcp_dstport": item["tcp_dstport"],
                "udp_srcport": item["udp_srcport"],
                "udp_dstport": item["udp_dstport"],
                "tcp_len": item["tcp_len"],
                "tcp_flags": item["tcp_flags"],
                "tcp_retransmission": bool(item["tcp_retransmission"]),
                "tcp_duplicate_ack": bool(item["tcp_duplicate_ack"]),
                "tcp_zero_window": bool(item["tcp_zero_window"]),
                "tcp_ack_rtt_ms": item["tcp_ack_rtt_ms"],
                "tls_record_lengths": _parse_int_list(item.get("tls_record_lengths_csv") or ""),
                "tls_record_types": _parse_int_list(item.get("tls_record_types_csv") or ""),
                "tls_record_count": item["tls_record_count"],
                "tls_app_data_bytes": item["tls_app_data_bytes"],
                "protocol": item["protocol"],
                "info": item["info"],
            }
        )
    return out, total


_PHS_LINE_RE = re.compile(r"^(\s*)(\S+)\s+frames:(\d+)\s+bytes:(\d+)\s*$")


def extract_protocol_hierarchy(
    pcap_path: Path,
    *,
    tshark_bin: str = "tshark",
    node_directory: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Run `tshark -n -r <file> -q -z io,phs` and parse the protocol hierarchy tree."""
    resolved = _resolve_tshark(tshark_bin)
    comments = read_pcapng_shb_comments(pcap_path)
    argv = [
        resolved,
        "-n",
        "-r",
        "-",
        "-o",
        "tls.desegment_ssl_records:TRUE",
        *_decode_as_args(node_directory or [], comments),
        "-q",
        "-z",
        "io,phs",
    ]
    stdout = _run_tshark(argv, input_path=pcap_path, timeout_s=45.0)
    nodes: list[dict[str, Any]] = []
    total_frames = 0
    total_bytes = 0
    for line in stdout.splitlines():
        m = _PHS_LINE_RE.match(line)
        if not m:
            continue
        indent = len(m.group(1))
        proto = m.group(2)
        frames = int(m.group(3))
        nbytes = int(m.group(4))
        depth = indent // 2
        if depth == 0 and total_frames == 0:
            total_frames = max(1, frames)
            total_bytes = max(1, nbytes)
        nodes.append(
            {
                "protocol": proto,
                "depth": depth,
                "frames": frames,
                "bytes": nbytes,
                "pct_frames": round((frames / max(1, total_frames)) * 100.0, 2),
                "pct_bytes": round((nbytes / max(1, total_bytes)) * 100.0, 2),
            }
        )
    return nodes


_CONV_LINE_RE = re.compile(
    r"^(\S+):(\d+)\s+<->\s+(\S+):(\d+)\s+"
    r"(\d+)\s+(\d+)\s+\S+\s+"
    r"(\d+)\s+(\d+)\s+\S+\s+"
    r"(\d+)\s+(\d+)\s+\S+\s+"
    r"([0-9.]+)\s+([0-9.]+)\s*$"
)


def _size_to_bytes(value: float, unit: str) -> int:
    u = unit.lower().strip()
    if u in ("bytes", "byte", "b"):
        return round(value)
    if u in ("kb", "kib"):
        return round(value * 1000.0)
    if u in ("mb", "mib"):
        return round(value * 1_000_000.0)
    if u in ("gb", "gib"):
        return round(value * 1_000_000_000.0)
    return round(value)


_CONV_FLEX_RE = re.compile(
    r"^(\S+):(\d+)\s+<->\s+(\S+):(\d+)\s+"
    r"(\d+)\s+([0-9.,]+)\s*(\w+)\s+"
    r"(\d+)\s+([0-9.,]+)\s*(\w+)\s+"
    r"(\d+)\s+([0-9.,]+)\s*(\w+)\s+"
    r"([0-9.]+)\s+([0-9.]+)\s*$"
)


def extract_tcp_conversations(
    pcap_path: Path,
    *,
    tshark_bin: str = "tshark",
) -> list[dict[str, Any]]:
    """Run `tshark -n -r <file> -q -z conv,tcp` and parse bidirectional TCP conversations."""
    resolved = _resolve_tshark(tshark_bin)
    stdout = _run_tshark(
        [resolved, "-n", "-r", "-", "-q", "-z", "conv,tcp"],
        input_path=pcap_path,
        timeout_s=45.0,
    )
    convs: list[dict[str, Any]] = []
    for line in stdout.splitlines():
        s = line.strip()
        m = _CONV_FLEX_RE.match(s)
        if not m:
            continue
        convs.append(
            {
                "endpoint_a": f"{m.group(1)}:{m.group(2)}",
                "endpoint_b": f"{m.group(3)}:{m.group(4)}",
                "frames_b_to_a": int(m.group(5)),
                "bytes_b_to_a": _size_to_bytes(float(m.group(6).replace(",", "")), m.group(7)),
                "frames_a_to_b": int(m.group(8)),
                "bytes_a_to_b": _size_to_bytes(float(m.group(9).replace(",", "")), m.group(10)),
                "total_frames": int(m.group(11)),
                "total_bytes": _size_to_bytes(float(m.group(12).replace(",", "")), m.group(13)),
                "rel_start_s": float(m.group(14)),
                "duration_s": float(m.group(15)),
            }
        )
    return convs


def _percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = (len(sorted_vals) - 1) * (p / 100.0)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (idx - lo)


def build_size_histogram(layer: str, values: list[int]) -> dict[str, Any]:
    """Compute a separate packet/segment/record length histogram for one protocol layer."""
    note = _LAYER_NOTES.get(layer, "")
    if not values:
        return {
            "layer": layer,
            "count": 0,
            "min": None,
            "max": None,
            "mean": None,
            "median": None,
            "p95": None,
            "total_bytes": 0,
            "bins": [],
            "layer_note": note,
        }

    sorted_ints = sorted(values)
    sorted_floats = [float(v) for v in sorted_ints]

    # Standard networking size buckets highlighting small control/ACK frames, 514B Tor cell scale, and MTU
    edges = [0, 64, 128, 256, 512, 600, 1024, 1518, 4096, 16384, 65536]
    max_v = sorted_ints[-1]
    bins: list[dict[str, Any]] = []
    for idx in range(len(edges) - 1):
        lo = edges[idx]
        hi = edges[idx + 1]
        if idx == 0:
            cnt = sum(1 for v in sorted_ints if lo <= v <= hi)
            label = f"{lo}-{hi} B"
        else:
            cnt = sum(1 for v in sorted_ints if lo < v <= hi)
            label = f"{lo + 1}-{hi} B"
        if cnt > 0:
            bins.append(
                {
                    "range_label": label,
                    "min_bytes": lo if idx == 0 else lo + 1,
                    "max_bytes": hi,
                    "count": cnt,
                }
            )
    if max_v > edges[-1]:
        cnt = sum(1 for v in sorted_ints if v > edges[-1])
        if cnt > 0:
            bins.append(
                {
                    "range_label": f">{edges[-1]} B",
                    "min_bytes": edges[-1] + 1,
                    "max_bytes": max_v,
                    "count": cnt,
                }
            )

    return {
        "layer": layer,
        "count": len(sorted_ints),
        "min": sorted_ints[0],
        "max": sorted_ints[-1],
        "mean": round(statistics.fmean(sorted_floats), 2),
        "median": round(statistics.median(sorted_floats), 2),
        "p95": round(_percentile(sorted_floats, 95.0), 2),
        "total_bytes": int(sum(sorted_ints)),
        "bins": bins,
        "layer_note": note,
    }


def _compute_volume_bins(
    rows: list[dict[str, Any]],
    *,
    vantage_ip: str | None,
) -> tuple[float, list[dict[str, Any]]]:
    if not rows:
        return 1.0, []
    epochs = [float(r["time_epoch"]) for r in rows]
    t0 = min(epochs)
    t1 = max(epochs)
    span = max(0.0, t1 - t0)
    if span <= 5.0:
        bin_s = 0.25
    elif span <= 30.0:
        bin_s = 0.5
    elif span <= 300.0:
        bin_s = 1.0
    else:
        bin_s = max(1.0, math.ceil(span / 240.0))

    buckets: dict[int, dict[str, Any]] = {}
    for row in rows:
        ep = float(row["time_epoch"])
        b_idx = int((ep - t0) // bin_s) if bin_s > 0 else 0
        bucket = buckets.get(b_idx)
        if bucket is None:
            b_start = t0 + b_idx * bin_s
            b_end = b_start + bin_s
            bucket = {
                "bin_index": b_idx,
                "start_epoch": round(b_start, 6),
                "end_epoch": round(b_end, 6),
                "timestamp": datetime.fromtimestamp(b_start, tz=UTC).isoformat(),
                "total_bytes": 0,
                "ingress_bytes": 0,
                "egress_bytes": 0,
                "packets": 0,
            }
            buckets[b_idx] = bucket

        flen = int(row["frame_len"])
        bucket["total_bytes"] += flen
        bucket["packets"] += 1
        direction = classify_direction(str(row.get("ip_src") or ""), str(row.get("ip_dst") or ""), vantage_ip)
        if direction == "ingress":
            bucket["ingress_bytes"] += flen
        elif direction == "egress":
            bucket["egress_bytes"] += flen

    ordered: list[dict[str, Any]] = []
    for idx in sorted(buckets.keys()):
        b = buckets[idx]
        b["bps"] = round((b["total_bytes"] * 8.0) / bin_s, 2)
        ordered.append(b)
    return bin_s, ordered


def _compute_timing_and_bursts(
    rows: list[dict[str, Any]],
    *,
    burst_gap_ms: float = 50.0,
) -> dict[str, Any]:
    if not rows:
        return {
            "duration_s": 0.0,
            "iat_ms": {"count": 0, "min": None, "median": None, "mean": None, "p95": None, "max": None},
            "burst_gap_ms": burst_gap_ms,
            "burst_count": 0,
            "mean_burst_packets": 0.0,
            "mean_burst_bytes": 0.0,
            "mean_burst_duration_ms": 0.0,
            "max_burst_bytes": 0,
            "bursts": [],
        }

    ordered = sorted(rows, key=lambda r: float(r["time_epoch"]))
    epochs = [float(r["time_epoch"]) for r in ordered]
    duration_s = max(0.0, epochs[-1] - epochs[0])

    iats_ms = [max(0.0, (epochs[i] - epochs[i - 1]) * 1000.0) for i in range(1, len(epochs))]
    if iats_ms:
        s_iats = sorted(iats_ms)
        iat_summary: dict[str, Any] = {
            "count": len(s_iats),
            "min": round(s_iats[0], 4),
            "median": round(statistics.median(s_iats), 4),
            "mean": round(statistics.fmean(s_iats), 4),
            "p95": round(_percentile(s_iats, 95.0), 4),
            "max": round(s_iats[-1], 4),
        }
    else:
        iat_summary = {"count": 0, "min": None, "median": None, "mean": None, "p95": None, "max": None}

    gap_s = burst_gap_ms / 1000.0
    bursts: list[dict[str, Any]] = []
    cur_start = epochs[0]
    cur_end = epochs[0]
    cur_pkts = 1
    cur_bytes = int(ordered[0]["frame_len"])

    for idx in range(1, len(ordered)):
        ep = epochs[idx]
        flen = int(ordered[idx]["frame_len"])
        if ep - cur_end <= gap_s:
            cur_end = ep
            cur_pkts += 1
            cur_bytes += flen
        else:
            bursts.append(
                {
                    "start_epoch": round(cur_start, 6),
                    "end_epoch": round(cur_end, 6),
                    "duration_ms": round(max(0.0, (cur_end - cur_start) * 1000.0), 3),
                    "packets": cur_pkts,
                    "bytes": cur_bytes,
                }
            )
            cur_start = ep
            cur_end = ep
            cur_pkts = 1
            cur_bytes = flen
    bursts.append(
        {
            "start_epoch": round(cur_start, 6),
            "end_epoch": round(cur_end, 6),
            "duration_ms": round(max(0.0, (cur_end - cur_start) * 1000.0), 3),
            "packets": cur_pkts,
            "bytes": cur_bytes,
        }
    )

    return {
        "duration_s": round(duration_s, 6),
        "iat_ms": iat_summary,
        "burst_gap_ms": burst_gap_ms,
        "burst_count": len(bursts),
        "mean_burst_packets": round(statistics.fmean([float(b["packets"]) for b in bursts]), 2),
        "mean_burst_bytes": round(statistics.fmean([float(b["bytes"]) for b in bursts]), 2),
        "mean_burst_duration_ms": round(statistics.fmean([float(b["duration_ms"]) for b in bursts]), 3),
        "max_burst_bytes": max(int(b["bytes"]) for b in bursts),
        "bursts": bursts[:50],
    }


def compute_counter_comparison(
    wire_bytes: int,
    packets: int,
    iface_counters_start: dict[str, Any] | None,
    iface_counters_end: dict[str, Any] | None,
    *,
    bpf_filter: str = "",
) -> dict[str, Any] | None:
    """Compare captured wire bytes (`sum(frame.len)`) against kernel interface counters."""
    if not iface_counters_start or not iface_counters_end:
        return None
    rx_delta = max(
        0, int(iface_counters_end.get("rx_bytes", 0)) - int(iface_counters_start.get("rx_bytes", 0))
    )
    tx_delta = max(
        0, int(iface_counters_end.get("tx_bytes", 0)) - int(iface_counters_start.get("tx_bytes", 0))
    )
    pkt_rx_delta = max(
        0, int(iface_counters_end.get("rx_packets", 0)) - int(iface_counters_start.get("rx_packets", 0))
    )
    pkt_tx_delta = max(
        0, int(iface_counters_end.get("tx_packets", 0)) - int(iface_counters_start.get("tx_packets", 0))
    )
    iface_total_bytes = rx_delta + tx_delta
    iface_total_packets = pkt_rx_delta + pkt_tx_delta
    abs_diff = abs(wire_bytes - iface_total_bytes)
    pct_diff = (abs_diff / iface_total_bytes * 100.0) if iface_total_bytes > 0 else 0.0

    note = (
        "BPF filter active — captured bytes reflect filtered subset of total interface traffic."
        if bpf_filter.strip()
        else "Unfiltered capture wire bytes (sum of frame.len) compared against kernel rx_bytes + tx_bytes."
    )
    return {
        "captured_wire_bytes": wire_bytes,
        "captured_packets": packets,
        "iface_rx_bytes_delta": rx_delta,
        "iface_tx_bytes_delta": tx_delta,
        "iface_total_bytes_delta": iface_total_bytes,
        "iface_total_packets_delta": iface_total_packets,
        "abs_diff_bytes": abs_diff,
        "pct_diff": round(pct_diff, 3),
        "within_2pct": bool((not bpf_filter.strip()) and pct_diff <= 2.0),
        "bpf_filtered": bool(bpf_filter.strip()),
        "note": note,
    }


def analyze_capture_file(
    pcap_path: Path,
    *,
    parquet_path: Path,
    tshark_bin: str = "tshark",
    vantage_ip: str | None = None,
    node_directory: list[dict[str, Any]] | None = None,
    iface_counters_start: dict[str, Any] | None = None,
    iface_counters_end: dict[str, Any] | None = None,
    bpf_filter: str = "",
    input_hashes: list[dict[str, Any]] | None = None,
    burst_gap_ms: float = 50.0,
) -> dict[str, Any]:
    """Run full unprivileged TShark analysis, build Parquet cache, and return structured summary."""
    nodes = node_directory or []
    rows = extract_packets_tshark(
        pcap_path,
        tshark_bin=tshark_bin,
        node_directory=nodes,
    )
    write_packets_parquet(rows, parquet_path)

    protocol_hierarchy = extract_protocol_hierarchy(
        pcap_path,
        tshark_bin=tshark_bin,
        node_directory=nodes,
    )
    tcp_conversations = extract_tcp_conversations(pcap_path, tshark_bin=tshark_bin)
    flows, tor_channels = build_flow_table(rows, vantage_ip=vantage_ip, node_directory=nodes)

    frame_lens = [int(r["frame_len"]) for r in rows]
    ip_lens = [int(r["ip_len"]) for r in rows if r["ip_len"] is not None]
    tcp_lens = [int(r["tcp_len"]) for r in rows if r["tcp_len"] is not None]
    tls_record_lens: list[int] = []
    tls_app_data_bytes = 0
    tls_app_data_records = 0
    tls_handshake_records = 0
    for r in rows:
        lengths = list(r.get("tls_record_lengths") or [])
        types = list(r.get("tls_record_types") or [])
        tls_record_lens.extend(lengths)
        for idx, length in enumerate(lengths):
            ct = types[idx] if idx < len(types) else None
            if ct == 23:
                tls_app_data_bytes += length
                tls_app_data_records += 1
            elif ct == 22:
                tls_handshake_records += 1

    size_histograms = {
        "frame.len": build_size_histogram("frame.len", frame_lens),
        "ip.len": build_size_histogram("ip.len", ip_lens),
        "tcp.len": build_size_histogram("tcp.len", tcp_lens),
        "tls.record.length": build_size_histogram("tls.record.length", tls_record_lens),
    }

    ack_rtts = sorted(float(r["tcp_ack_rtt_ms"]) for r in rows if r["tcp_ack_rtt_ms"] is not None)
    tcp_stats = {
        "retransmissions": sum(1 for r in rows if r["tcp_retransmission"]),
        "duplicate_acks": sum(1 for r in rows if r["tcp_duplicate_ack"]),
        "zero_windows": sum(1 for r in rows if r["tcp_zero_window"]),
        "ack_rtt_ms": {
            "count": len(ack_rtts),
            "min": round(ack_rtts[0], 4) if ack_rtts else None,
            "median": round(statistics.median(ack_rtts), 4) if ack_rtts else None,
            "mean": round(statistics.fmean(ack_rtts), 4) if ack_rtts else None,
            "p95": round(_percentile(ack_rtts, 95.0), 4) if ack_rtts else None,
            "max": round(ack_rtts[-1], 4) if ack_rtts else None,
        },
    }

    bin_width_s, volume_bins = _compute_volume_bins(rows, vantage_ip=vantage_ip)
    timing = _compute_timing_and_bursts(rows, burst_gap_ms=burst_gap_ms)

    wire_bytes = int(sum(frame_lens))
    packet_count = len(rows)
    first_epoch = min((float(r["time_epoch"]) for r in rows), default=None)
    last_epoch = max((float(r["time_epoch"]) for r in rows), default=None)

    cell_estimate = {
        "mode": "inferred",
        "cell_size_bytes": TOR_CELL_SIZE_BYTES,
        "tls_app_data_bytes": tls_app_data_bytes,
        "tls_app_data_records": tls_app_data_records,
        "tls_handshake_records": tls_handshake_records,
        "estimated_cells": round(tls_app_data_bytes / float(TOR_CELL_SIZE_BYTES), 2),
        "estimated_cells_floor": tls_app_data_bytes // TOR_CELL_SIZE_BYTES,
        "error_discussion": (
            "Inferred heuristic (Sigma TLS application_data record length / 514 bytes). "
            "Exact cell counts cannot be observed because Tor link traffic is TLS 1.3 encrypted: "
            "each TLS record adds a 16-byte AEAD tag plus inner content-type/padding overhead, "
            "Tor batches multiple 514-byte fixed cells or variable-length cells into one TLS record, "
            "and multiple circuits are multiplexed over a single OR channel."
        ),
    }

    counter_comparison = compute_counter_comparison(
        wire_bytes,
        packet_count,
        iface_counters_start,
        iface_counters_end,
        bpf_filter=bpf_filter,
    )
    pcapng_comments = read_pcapng_shb_comments(pcap_path)

    return {
        "packet_count": packet_count,
        "wire_bytes": wire_bytes,
        "first_epoch": first_epoch,
        "last_epoch": last_epoch,
        "duration_s": timing["duration_s"],
        "parquet_path": str(parquet_path),
        "parquet_rows": packet_count,
        "pcapng_comments": pcapng_comments,
        "input_hashes": input_hashes or [],
        "protocol_hierarchy": protocol_hierarchy,
        "tcp_conversations": tcp_conversations,
        "flows": flows,
        "tor_channels": tor_channels,
        "size_histograms": size_histograms,
        "tcp_stats": tcp_stats,
        "volume_bin_width_s": bin_width_s,
        "volume_bins": volume_bins,
        "timing": timing,
        "cell_count_estimate": cell_estimate,
        "counter_comparison": counter_comparison,
        "observability_note": (
            "Packets != TCP segments != TLS records != Tor cells. "
            "Captures at lab vantage points observe IP/TCP/TLS record metadata only; "
            "Tor cells, circuit IDs, stream IDs, and relay payloads remain encrypted inside TLS."
        ),
    }
