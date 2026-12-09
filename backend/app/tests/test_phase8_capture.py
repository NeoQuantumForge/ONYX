"""Phase 8 Packet Intelligence tests: Scapy/TShark dissection, Parquet cache, labd cap.* fuzz, & REST API."""

from __future__ import annotations

import asyncio
import json
import shutil
import struct
import subprocess
from pathlib import Path
from typing import Any

import httpx
import pytest
from scapy.all import IP, TCP, Ether, Raw, wrpcap  # type: ignore[import-untyped]

from app.capture.pcap import detect_capture_format, read_pcapng_shb_comments, sha256_file
from app.capture.tshark import (
    analyze_capture_file,
    compute_counter_comparison,
    read_packets_parquet,
    validate_display_filter,
)
from app.core.config import Settings
from app.core.errors import OnyxError
from app.main import create_app
from labd.journal import ResourceJournal
from labd.ops.common import LabRuntimeState
from labd.server import dispatch_rpc_sync


def _build_scapy_tor_fixture(path: Path) -> dict[str, Any]:
    """Generate a deterministic Scapy PCAP with multi-record TLS segments and a retransmission."""
    client_ip = "10.66.16.10"
    guard_ip = "10.66.16.11"
    server_ip = "10.66.16.20"
    or_port = 7001

    # Two TLS 1.3 Application Data records (content_type=0x17, legacy_version=0x0303, len=536 each)
    tls_rec_a = b"\x17\x03\x03" + (536).to_bytes(2, "big") + (b"A" * 536)
    tls_rec_b = b"\x17\x03\x03" + (536).to_bytes(2, "big") + (b"B" * 536)
    tls_rec_c = b"\x17\x03\x03" + (1050).to_bytes(2, "big") + (b"C" * 1050)
    t0 = 1_765_000_000.0

    pkts = [
        Ether(src="02:00:00:00:00:01", dst="02:00:00:00:00:02")
        / IP(src=client_ip, dst=guard_ip)
        / TCP(sport=44001, dport=or_port, flags="S", seq=100),
        Ether(src="02:00:00:00:00:02", dst="02:00:00:00:00:01")
        / IP(src=guard_ip, dst=client_ip)
        / TCP(sport=or_port, dport=44001, flags="SA", seq=200, ack=101),
        Ether(src="02:00:00:00:00:01", dst="02:00:00:00:00:02")
        / IP(src=client_ip, dst=guard_ip)
        / TCP(sport=44001, dport=or_port, flags="A", seq=101, ack=201),
        # Segment 1: carries TWO 536-byte TLS records in one TCP segment (tcp.len = 1082)
        Ether(src="02:00:00:00:00:01", dst="02:00:00:00:00:02")
        / IP(src=client_ip, dst=guard_ip)
        / TCP(sport=44001, dport=or_port, flags="PA", seq=101, ack=201)
        / Raw(load=tls_rec_a + tls_rec_b),
        # Retransmission of Segment 1 (identical seq)
        Ether(src="02:00:00:00:00:01", dst="02:00:00:00:00:02")
        / IP(src=client_ip, dst=guard_ip)
        / TCP(sport=44001, dport=or_port, flags="PA", seq=101, ack=201)
        / Raw(load=tls_rec_a + tls_rec_b),
        # Reply segment from Guard carrying one 1050-byte TLS record (tcp.len = 1055)
        Ether(src="02:00:00:00:00:02", dst="02:00:00:00:00:01")
        / IP(src=guard_ip, dst=client_ip)
        / TCP(sport=or_port, dport=44001, flags="PA", seq=201, ack=1183)
        / Raw(load=tls_rec_c),
        # Final ACK from client
        Ether(src="02:00:00:00:00:01", dst="02:00:00:00:00:02")
        / IP(src=client_ip, dst=guard_ip)
        / TCP(sport=44001, dport=or_port, flags="A", seq=1183, ack=1256),
        # Separate small TCP packet to lab HTTP server (for multi-flow testing, 120ms later -> new burst)
        Ether(src="02:00:00:00:00:01", dst="02:00:00:00:00:03")
        / IP(src=client_ip, dst=server_ip)
        / TCP(sport=51000, dport=8080, flags="PA", seq=1, ack=1)
        / Raw(load=b"GET / HTTP/1.1\r\nHost: lab\r\n\r\n"),
    ]
    timestamps = [t0, t0 + 0.002, t0 + 0.004, t0 + 0.010, t0 + 0.020, t0 + 0.035, t0 + 0.038, t0 + 0.250]
    for pkt, ts in zip(pkts, timestamps, strict=True):
        pkt.time = ts

    wrpcap(str(path), pkts)
    return {
        "packet_count": len(pkts),
        "client_ip": client_ip,
        "guard_ip": guard_ip,
        "server_ip": server_ip,
        "or_port": or_port,
        "wire_bytes": sum(len(bytes(p)) for p in pkts),
    }


def _make_minimal_pcapng_with_comment(path: Path, comment: str) -> None:
    """Build a valid little-endian PCAPNG Section Header Block containing `opt_comment`."""
    comment_bytes = comment.encode("utf-8")
    pad = (4 - (len(comment_bytes) % 4)) % 4
    opt_comment = struct.pack("<HH", 1, len(comment_bytes)) + comment_bytes + (b"\x00" * pad)
    opt_end = struct.pack("<HH", 0, 0)
    body = struct.pack("<IHHiq", 0x1A2B3C4D, 1, 0, -1, -1)[:16]
    # Standard SHB body: BOM (4B), major (2B), minor (2B), section_length (8B) = 16 bytes
    body = struct.pack("<IHHq", 0x1A2B3C4D, 1, 0, -1) + opt_comment + opt_end
    total_len = 12 + len(body)
    shb = struct.pack("<II", 0x0A0D0D0A, total_len) + body + struct.pack("<I", total_len)
    path.write_bytes(shb)


def _make_test_settings(tmp_path: Path) -> Settings:
    runtime_dir = tmp_path / "rt"
    data_dir = tmp_path / "data"
    capture_dir = tmp_path / "captures"
    report_dir = tmp_path / "reports"
    log_dir = tmp_path / "logs"
    return Settings(
        env="test",
        deployment="native",
        runtime_dir=runtime_dir,
        data_dir=data_dir,
        capture_dir=capture_dir,
        report_dir=report_dir,
        log_dir=log_dir,
        allowed_hosts=["127.0.0.1", "localhost", "testserver"],
    )


@pytest.mark.unit
def test_pcap_magic_and_pcapng_shb_comment_reader(tmp_path: Path) -> None:
    assert detect_capture_format(b"\x0a\x0d\x0d\x0a1234") == "pcapng"
    assert detect_capture_format(b"\xd4\xc3\xb2\xa11234") == "pcap"
    assert detect_capture_format(b"NOT_A_PCAP") is None

    pcapng = tmp_path / "meta.pcapng"
    meta_json = json.dumps({"onyx_capture_id": "cap_test123", "vantage": "client_uplink"})
    _make_minimal_pcapng_with_comment(pcapng, meta_json)
    comments = read_pcapng_shb_comments(pcapng)
    assert comments == [meta_json]


@pytest.mark.unit
def test_scapy_fixture_tshark_dissection_histograms_and_parquet(tmp_path: Path) -> None:
    pcap_path = tmp_path / "tor_fixture.pcap"
    parquet_path = tmp_path / "tor_fixture.parquet"
    meta = _build_scapy_tor_fixture(pcap_path)

    node_dir = [
        {
            "node_id": "node_client",
            "node_name": "client-01",
            "kind": "tor_client",
            "ip": meta["client_ip"],
            "or_port": None,
        },
        {
            "node_id": "node_guard",
            "node_name": "guard-01",
            "kind": "guard_relay",
            "ip": meta["guard_ip"],
            "or_port": meta["or_port"],
        },
        {
            "node_id": "node_srv",
            "node_name": "server-01",
            "kind": "server",
            "ip": meta["server_ip"],
            "http_port": 8080,
        },
    ]

    summary = analyze_capture_file(
        pcap_path,
        parquet_path=parquet_path,
        vantage_ip=meta["client_ip"],
        node_directory=node_dir,
        iface_counters_start={"rx_bytes": 1000, "tx_bytes": 2000, "rx_packets": 10, "tx_packets": 20},
        iface_counters_end={
            "rx_bytes": 1000 + meta["wire_bytes"] // 2,
            "tx_bytes": 2000 + (meta["wire_bytes"] - meta["wire_bytes"] // 2),
            "rx_packets": 14,
            "tx_packets": 24,
        },
        burst_gap_ms=50.0,
    )

    assert summary["packet_count"] == meta["packet_count"]
    assert summary["wire_bytes"] == meta["wire_bytes"]
    assert parquet_path.is_file()

    # Verify size histograms strictly separate frame.len, ip.len, tcp.len, tls.record.length
    hists = summary["size_histograms"]
    assert set(hists.keys()) == {"frame.len", "ip.len", "tcp.len", "tls.record.length"}
    assert hists["frame.len"]["count"] == meta["packet_count"]
    assert hists["ip.len"]["count"] == meta["packet_count"]
    assert hists["tcp.len"]["count"] == meta["packet_count"]
    # Two multi-record packets + 1 reply = at least 3 TLS records dissected
    assert hists["tls.record.length"]["count"] >= 3
    assert hists["frame.len"]["max"] > hists["ip.len"]["max"] > hists["tcp.len"]["max"]
    assert hists["tls.record.length"]["min"] == 536

    # Verify TCP retransmission detection
    assert summary["tcp_stats"]["retransmissions"] >= 1

    # Verify Tor-channel mapping (address-level, mode=real)
    channels = summary["tor_channels"]
    assert any(
        ch["node_name"] == "guard-01" and ch["port_role"] == "ORPort" and ch["mode"] == "real"
        for ch in channels
    )
    assert any(ch["node_name"] == "server-01" and ch["port_role"] == "HTTP" for ch in channels)

    # Verify inferred cell-count estimate
    cell_est = summary["cell_count_estimate"]
    assert cell_est["mode"] == "inferred"
    assert cell_est["cell_size_bytes"] == 514
    assert cell_est["tls_app_data_bytes"] >= (536 * 2 + 1050)
    assert cell_est["estimated_cells"] > 3.0
    assert "TLS 1.3" in cell_est["error_discussion"]

    # Verify burst detection separates the +250ms packet into a second burst
    assert summary["timing"]["burst_count"] == 2

    # Verify counter agreement within 2%
    assert summary["counter_comparison"]["within_2pct"] is True
    assert summary["counter_comparison"]["pct_diff"] == 0.0

    # Verify Parquet pagination round-trip
    page1, total = read_packets_parquet(parquet_path, offset=0, limit=3)
    page2, _ = read_packets_parquet(parquet_path, offset=3, limit=10)
    assert total == meta["packet_count"]
    assert len(page1) == 3
    assert len(page2) == meta["packet_count"] - 3
    assert page1[0]["frame_number"] == 1


@pytest.mark.unit
def test_display_filter_and_counter_comparison_bounds() -> None:
    assert validate_display_filter("  tls && ip.dst == 10.66.16.11  ") == "tls && ip.dst == 10.66.16.11"
    with pytest.raises(OnyxError):
        validate_display_filter("tcp\x00bad")
    with pytest.raises(OnyxError):
        validate_display_filter("a" * 600)

    cmp_fail = compute_counter_comparison(
        wire_bytes=1000,
        packets=10,
        iface_counters_start={"rx_bytes": 0, "tx_bytes": 0, "rx_packets": 0, "tx_packets": 0},
        iface_counters_end={"rx_bytes": 600, "tx_bytes": 600, "rx_packets": 6, "tx_packets": 6},
    )
    assert cmp_fail is not None
    assert cmp_fail["within_2pct"] is False
    assert cmp_fail["pct_diff"] > 2.0


@pytest.mark.unit
def test_labd_cap_rpc_validation_and_fuzz(tmp_path: Path) -> None:
    state = LabRuntimeState(
        runtime_dir=tmp_path / "rt",
        log_dir=tmp_path / "logs",
        capture_dir=tmp_path / "captures",
        lab_cidr="10.66.0.0/16",
        lab_uid=1000,
        lab_gid=1000,
        journal=ResourceJournal(tmp_path / "rt" / "labd-journal.jsonl"),
    )

    # Valid BPF filter compiles via tcpdump -y EN10MB -d
    ok_resp = dispatch_rpc_sync(
        state,
        json.dumps(
            {"id": "f1", "method": "cap.validate_filter", "params": {"bpf_filter": "tcp and port 7001"}}
        ).encode(),
    )
    assert ok_resp.ok is True
    assert ok_resp.result is not None
    assert ok_resp.result["valid"] is True
    assert ok_resp.result["instructions"] > 0

    # Invalid BPF syntax rejected cleanly
    bad_bpf = dispatch_rpc_sync(
        state,
        json.dumps(
            {"id": "f2", "method": "cap.validate_filter", "params": {"bpf_filter": "not a valid bpf %%%"}}
        ).encode(),
    )
    assert bad_bpf.ok is False
    assert bad_bpf.error is not None
    assert bad_bpf.error.code == "INVALID_BPF_FILTER"

    # Malformed / path-traversal / out-of-range cap.start payloads rejected strictly
    base = {
        "deployment_id": "dep_1",
        "capture_id": "cap_1234",
        "ns": "onyx-abcdef-n00",
        "iface": "eth0",
        "rel_dir": "cap_1234",
    }
    bad_cases = [
        {**base, "capture_id": "badid"},
        {**base, "ns": "host-ns"},
        {**base, "iface": "wlan0"},
        {**base, "rel_dir": "../escape"},
        {**base, "snaplen": 12},
        {**base, "extra_field": 1},
    ]
    for idx, params in enumerate(bad_cases):
        resp = dispatch_rpc_sync(
            state,
            json.dumps({"id": f"bad-{idx}", "method": "cap.start", "params": params}).encode(),
        )
        assert resp.ok is False, f"Case {idx} unexpectedly succeeded: {params}"
        assert resp.error is not None
        assert resp.error.code == "INVALID_PARAMS"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_capture_import_analysis_packets_export_and_delete_api(tmp_path: Path) -> None:
    cfg = _make_test_settings(tmp_path)
    app = create_app(cfg)

    pcap_src = tmp_path / "upload_tor.pcap"
    meta = _build_scapy_tor_fixture(pcap_src)
    expected_sha = sha256_file(pcap_src)

    async with app.router.lifespan_context(app):
        token = cfg.resolved_api_token_file.read_text(encoding="utf-8").strip()
        auth_headers = {"Authorization": f"Bearer {token}"}
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # Reject invalid non-PCAP upload
            bad_up = await client.post(
                "/api/v1/captures/import",
                headers=auth_headers,
                files={"file": ("notpcap.bin", b"hello world not a pcap", "application/octet-stream")},
            )
            assert bad_up.status_code == 422

            # Import valid PCAP without any active deployment or run
            up = await client.post(
                "/api/v1/captures/import",
                headers=auth_headers,
                files={"file": ("tor_sample.pcap", pcap_src.read_bytes(), "application/vnd.tcpdump.pcap")},
            )
            assert up.status_code == 201, up.text
            cap = up.json()
            cap_id = cap["id"]
            assert cap["source"] == "imported"
            assert cap["deployment_id"] is None
            assert cap["run_id"] is None
            assert cap["status"] == "completed"
            assert cap["packets"] == meta["packet_count"]
            assert cap["wire_bytes"] == meta["wire_bytes"]
            assert cap["sha256"] == expected_sha
            assert cap["parquet_cached"] is True

            # List captures
            lst = await client.get("/api/v1/captures")
            assert lst.status_code == 200
            assert lst.json()["count"] == 1

            # Summary with 4 separated size histograms
            sum_resp = await client.get(f"/api/v1/captures/{cap_id}/summary")
            assert sum_resp.status_code == 200
            summary = sum_resp.json()
            assert set(summary["size_histograms"].keys()) == {
                "frame.len",
                "ip.len",
                "tcp.len",
                "tls.record.length",
            }
            assert summary["cell_count_estimate"]["mode"] == "inferred"

            # Flows
            flows_resp = await client.get(f"/api/v1/captures/{cap_id}/flows")
            assert flows_resp.status_code == 200
            assert flows_resp.json()["flow_count"] >= 2

            # Packets from Parquet cache + filtered via TShark -Y + invalid -Y rejection
            pkt_resp = await client.get(f"/api/v1/captures/{cap_id}/packets?offset=0&limit=3")
            assert pkt_resp.status_code == 200
            pkt_body = pkt_resp.json()
            assert pkt_body["source"] == "parquet_cache"
            assert pkt_body["total"] == meta["packet_count"]
            assert len(pkt_body["packets"]) == 3

            filt_resp = await client.get(f"/api/v1/captures/{cap_id}/packets?filter=tcp.port==7001")
            assert filt_resp.status_code == 200
            filt_body = filt_resp.json()
            assert filt_body["source"] == "tshark_filter"
            assert filt_body["total"] == meta["packet_count"] - 1

            bad_filt = await client.get(f"/api/v1/captures/{cap_id}/packets?filter=not_a_field===")
            assert bad_filt.status_code == 422

            # Timeline endpoint
            tl_resp = await client.get(f"/api/v1/captures/{cap_id}/timeline")
            assert tl_resp.status_code == 200
            assert tl_resp.json()["host_clock_synchronized"] is False
            assert len(tl_resp.json()["volume_bins"]) >= 1

            # Export PCAP & PCAPNG and verify identical packet count in TShark
            tshark_path = shutil.which("tshark")
            assert tshark_path is not None
            for fmt in ("pcap", "pcapng"):
                dl = await client.get(f"/api/v1/captures/{cap_id}/download?format={fmt}")
                assert dl.status_code == 200
                assert "x-onyx-artifact-sha256" in dl.headers
                out_file = tmp_path / f"exported.{fmt}"
                out_file.write_bytes(dl.content)
                assert detect_capture_format(dl.content[:4]) == fmt
                tshark_out = await asyncio.to_thread(
                    subprocess.check_output,
                    [tshark_path, "-n", "-r", str(out_file), "-T", "fields", "-e", "frame.number"],
                    text=True,
                )
                exported_count = len([ln for ln in tshark_out.splitlines() if ln.strip()])
                assert exported_count == meta["packet_count"]

            # Delete capture cleanly
            del_resp = await client.delete(f"/api/v1/captures/{cap_id}", headers=auth_headers)
            assert del_resp.status_code == 200
            assert del_resp.json()["deleted"] is True
            assert (await client.get(f"/api/v1/captures/{cap_id}")).status_code == 404


@pytest.mark.unit
def test_committed_real_tor_pcapng_fixture_integrity_and_dissection(tmp_path: Path) -> None:
    """Verify the real Phase 8 Tor client-uplink PCAPNG fixture matches its SHA-256 and dissects cleanly."""
    fixtures_dir = Path(__file__).parent / "fixtures"
    fixture_path = fixtures_dir / "real_tor_client_uplink.pcapng"
    sha_path = fixtures_dir / "real_tor_client_uplink.pcapng.sha256"
    assert fixture_path.is_file(), "Committed real Tor PCAPNG fixture missing"
    assert sha_path.is_file(), "Committed real Tor PCAPNG SHA-256 manifest missing"

    expected_sha = sha_path.read_text(encoding="utf-8").strip().split()[0]
    assert sha256_file(fixture_path) == expected_sha
    assert detect_capture_format(fixture_path.read_bytes()[:4]) == "pcapng"
    comments = read_pcapng_shb_comments(fixture_path)
    assert len(comments) >= 1 and "client_uplink" in comments[0] and "or_ports" in comments[0]

    parquet_path = tmp_path / "real_tor.parquet"
    summary = analyze_capture_file(fixture_path, parquet_path=parquet_path)
    assert summary["packet_count"] == 248
    assert summary["wire_bytes"] == 242474
    hists = summary["size_histograms"]
    assert (
        hists["frame.len"]["total_bytes"]
        > hists["ip.len"]["total_bytes"]
        > hists["tcp.len"]["total_bytes"]
    )
    assert hists["tls.record.length"]["count"] == 91
    assert summary["cell_count_estimate"]["mode"] == "inferred"
    assert summary["cell_count_estimate"]["estimated_cells"] > 400.0
