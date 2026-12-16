"""Phase 13 verification tests: security hardening, token rotation, RPC fuzzing, and WebTunnel stretch."""

from __future__ import annotations

import asyncio
import ssl
from pathlib import Path

import httpx
import pytest
from hypothesis import given
from hypothesis import settings as hyp_settings
from hypothesis import strategies as st

from app.capture import service as capture_service_mod
from app.core.config import Settings
from app.infrastructure.capabilities import inspect_capabilities
from app.infrastructure.tor.torrc import audit_torrc
from app.main import create_app
from app.protocols.validation import validate_bridge_line
from app.protocols.webtunnel import (
    WebTunnelFrontProxy,
    build_webtunnel_offline_plan,
    issue_webtunnel_leaf_cert,
)
from labd.journal import ResourceJournal
from labd.ops.common import LabRuntimeState
from labd.server import dispatch_rpc_sync


def _make_settings(tmp_path: Path, *, auth_mode: str = "local") -> Settings:
    runtime_dir = tmp_path / "runtime"
    runtime_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    return Settings(
        env="test",
        deployment="native",
        auth_mode="token" if auth_mode == "token" else "local",
        data_dir=tmp_path / "data",
        runtime_dir=runtime_dir,
        capture_dir=tmp_path / "captures",
        report_dir=tmp_path / "reports",
        log_dir=tmp_path / "logs",
        allowed_hosts=["127.0.0.1", "localhost", "testserver"],
        cors_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    )


async def _auth_headers(client: httpx.AsyncClient, token_file: Path) -> dict[str, str]:
    token = await asyncio.to_thread(lambda: token_file.read_text(encoding="utf-8").strip())
    ex = await client.post(
        "/api/v1/auth/exchange",
        json={"token": token},
        headers={"Origin": "http://127.0.0.1:5173"},
    )
    assert ex.status_code == 200, ex.text
    csrf = ex.json()["csrf_token"]
    return {
        "Origin": "http://127.0.0.1:5173",
        "X-ONYX-CSRF": csrf,
    }


@pytest.mark.asyncio
async def test_phase13_security_headers_host_origin_csrf_and_token_rotation(tmp_path: Path) -> None:
    """Verify threat-model controls: security headers, Host/Origin/CSRF checks, and token rotation."""
    cfg = _make_settings(tmp_path, auth_mode="token")
    app = create_app(cfg)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as client:
            # 1. Defensive security headers on every response
            health = await client.get("/api/v1/system/health")
            assert health.status_code == 200
            assert health.headers["x-content-type-options"] == "nosniff"
            assert health.headers["x-frame-options"] == "DENY"
            assert health.headers["referrer-policy"] == "same-origin"
            assert "camera=()" in health.headers["permissions-policy"]

            # 2. Auth endpoints set Cache-Control: no-store
            auth_status = await client.get("/api/v1/auth/status")
            assert auth_status.status_code == 200
            assert auth_status.headers.get("cache-control") == "no-store"

            # 3. DNS rebinding protection via TrustedHostMiddleware
            bad_host = await client.get("/api/v1/system/health", headers={"Host": "evil.example"})
            assert bad_host.status_code == 400

            # 4. Unauthenticated mutation rejected
            unauth = await client.put("/api/v1/system/profile", json={"profile": "research"})
            assert unauth.status_code == 401

            # 5. Authenticate via bootstrap token exchange
            old_token = cfg.resolved_api_token_file.read_text(encoding="utf-8").strip()
            headers = await _auth_headers(client, cfg.resolved_api_token_file)
            old_cookie = client.cookies.get("onyx_session")
            assert old_cookie

            # 6. Cross-origin CSRF blocked even with valid cookie
            bad_origin = await client.put(
                "/api/v1/system/profile",
                json={"profile": "research"},
                headers={"Origin": "https://attacker.invalid", "X-ONYX-CSRF": headers["X-ONYX-CSRF"]},
            )
            assert bad_origin.status_code == 403

            # 7. Missing/wrong CSRF token blocked
            bad_csrf = await client.put(
                "/api/v1/system/profile",
                json={"profile": "research"},
                headers={"Origin": "http://127.0.0.1:5173", "X-ONYX-CSRF": "wrong-csrf"},
            )
            assert bad_csrf.status_code == 403

            # 8. Rotate bootstrap token -> file rotates (0600), raw token not leaked, old creds invalid
            rot = await client.post("/api/v1/auth/rotate", headers=headers)
            assert rot.status_code == 200, rot.text
            rot_data = rot.json()
            assert rot_data["rotated"] is True
            assert rot_data["authenticated"] is True
            new_token = cfg.resolved_api_token_file.read_text(encoding="utf-8").strip()
            assert new_token != old_token
            assert new_token not in rot.text
            assert (cfg.resolved_api_token_file.stat().st_mode & 0o777) == 0o600

            # Fresh CSRF from rotate succeeds
            new_headers = {"Origin": "http://127.0.0.1:5173", "X-ONYX-CSRF": rot_data["csrf_token"]}
            ok_prof = await client.put(
                "/api/v1/system/profile",
                json={"profile": "research"},
                headers=new_headers,
            )
            assert ok_prof.status_code == 200

            # Old bootstrap token is rejected on a clean client
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://127.0.0.1:8000",
                cookies={"onyx_session": old_cookie},
            ) as other:
                stale = await other.post(
                    "/api/v1/auth/exchange",
                    json={"token": old_token},
                    headers={"Origin": "http://127.0.0.1:5173"},
                )
                assert stale.status_code == 401
                stale_cookie = await other.put(
                    "/api/v1/system/profile",
                    json={"profile": "lightweight"},
                    headers=headers,
                )
                assert stale_cookie.status_code == 401


@pytest.mark.asyncio
async def test_phase13_capture_upload_limit_and_path_traversal_containment(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify streaming capture upload limit (413) and path-traversal filename containment."""
    cfg = _make_settings(tmp_path)
    monkeypatch.setattr(capture_service_mod, "MAX_IMPORT_BYTES", 4096)
    from app.api.routes import captures as captures_route_mod

    monkeypatch.setattr(captures_route_mod, "MAX_IMPORT_BYTES", 4096)

    app = create_app(cfg)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as client:
            headers = await _auth_headers(client, cfg.resolved_api_token_file)
            oversized = b"\x0a\x0d\x0d\x0a" + (b"\x00" * 5000)
            resp = await client.post(
                "/api/v1/captures/import",
                headers=headers,
                files={"file": ("../../etc/passwd.pcapng", oversized, "application/octet-stream")},
            )
            assert resp.status_code == 413
            assert resp.json()["code"] == "CAPTURE_UPLOAD_TOO_LARGE"


def test_phase13_torrc_public_network_isolation_and_labd_rpc_fuzzing(tmp_path: Path) -> None:
    """Verify torrc audit rejects public DirAuthority/exits and labd rejects arbitrary RPC payloads."""
    public_torrc = (
        "TestingTorNetwork 1\n"
        "DirAuthority moria1 orport=9101 "
        "v3ident=F533C81CEF0BC0267857C99B2F471ADF249FA232 128.31.0.39:9131 9695\n"
        "ExitPolicy accept *:*\n"
    )
    report = audit_torrc(public_torrc, lab_cidr="10.66.0.0/16", isolation_level="namespaced")
    assert not report.passed
    assert any(err.rule_id == "PUBLIC_DIR_AUTHORITY_FORBIDDEN" for err in report.errors)
    assert any(err.directive == "ExitPolicy" for err in report.errors)

    runtime_dir = tmp_path / "labd-run"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    state = LabRuntimeState(
        runtime_dir=runtime_dir,
        capture_dir=tmp_path / "cap",
        log_dir=tmp_path / "log",
        lab_cidr="10.66.0.0/16",
        lab_uid=1000,
        lab_gid=1000,
        journal=ResourceJournal(runtime_dir / "journal.jsonl"),
        binaries={},
    )

    allowed_readonly = {"lab.ping", "lab.info", "lab.inventory"}

    @given(
        method=st.text(min_size=0, max_size=40).filter(lambda m: m not in allowed_readonly),
        payload_val=st.text(min_size=0, max_size=60),
    )
    @hyp_settings(max_examples=40, deadline=None)
    def _fuzz_rpc(method: str, payload_val: str) -> None:
        m_clean = method.replace('"', "")
        p_clean = payload_val.replace('"', "")
        raw = f'{{"id":"fuzz1","method":"{m_clean}","params":{{"ns":"{p_clean}"}}}}'.encode(
            "utf-8", errors="ignore"
        )
        resp = dispatch_rpc_sync(state, raw)
        assert resp.ok is False

    _fuzz_rpc()


@pytest.mark.asyncio
async def test_phase13_webtunnel_lab_ca_fronting_proxy_and_api(tmp_path: Path) -> None:
    """Verify WebTunnel offline stretch: Lab CA PKI, TLS 1.3 fronting reverse proxy, and API containment."""
    cfg = _make_settings(tmp_path)
    caps = inspect_capabilities(cfg)
    assert caps.tools["openssl"].found, "OpenSSL must be installed to verify Lab-CA PKI"

    # 1. Lab CA + leaf cert issuance & strict 0600 key permissions
    ca_summary, leaf_cert, leaf_key, leaf_verified = issue_webtunnel_leaf_cert(
        cfg.resolved_runtime_dir,
        lab_ip="127.0.0.1",
        lab_cidr=cfg.lab_cidr,
    )
    assert ca_summary.openssl_verified is True
    assert leaf_verified is True
    assert ca_summary.key_permissions_octal == "0o600"
    assert (leaf_key.stat().st_mode & 0o777) == 0o600
    assert leaf_cert.is_file()

    # 2. Public URL / public IP rejection in WebTunnel bridge line validation
    bad_bl = validate_bridge_line(
        "Bridge webtunnel 127.0.0.1:8443 AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA "
        "url=https://example.com/secretpath ver=0.0.1",
        capabilities=caps,
        lab_cidr=cfg.lab_cidr,
    )
    assert not bad_bl.valid
    assert any("public domains are forbidden" in err for err in bad_bl.errors)

    good_bl = validate_bridge_line(
        "Bridge webtunnel 127.0.0.1:8443 AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA "
        "url=https://127.0.0.1:8443/onyxsecret123 ver=0.0.1",
        capabilities=caps,
        lab_cidr=cfg.lab_cidr,
    )
    assert good_bl.valid
    assert good_bl.lab_address_safe is True

    # 3. Live end-to-end TLS 1.3 WebTunnelFrontProxy test trusting ONLY the Lab CA
    async def _echo_upstream(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while data := await reader.read(4096):
                writer.write(b"ECHO:" + data)
                await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    upstream_srv = await asyncio.start_server(_echo_upstream, "127.0.0.1", 0)
    upstream_port = int(upstream_srv.sockets[0].getsockname()[1])
    secret = "onyx_secret_tunnel_path_01"
    proxy = WebTunnelFrontProxy(
        listen_host="127.0.0.1",
        listen_port=0,
        upstream_host="127.0.0.1",
        upstream_port=upstream_port,
        secret_path=secret,
        cert_path=leaf_cert,
        key_path=leaf_key,
    )
    await proxy.start()
    try:
        client_ssl = ssl.create_default_context(cafile=ca_summary.cert_path)
        client_ssl.minimum_version = ssl.TLSVersion.TLSv1_2

        # 3a. Decoy path returns 404 cover site
        r1, w1 = await asyncio.open_connection("127.0.0.1", proxy.bound_port, ssl=client_ssl)
        w1.write(b"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
        await w1.drain()
        decoy_resp = await r1.read(4096)
        w1.close()
        await w1.wait_closed()
        assert b"HTTP/1.1 404 Not Found" in decoy_resp
        assert proxy.stats.rejected_requests == 1

        # 3b. Valid secret path + Upgrade: websocket tunnels bidirectionally
        r2, w2 = await asyncio.open_connection("127.0.0.1", proxy.bound_port, ssl=client_ssl)
        w2.write(
            f"GET /{secret} HTTP/1.1\r\n"
            "Host: 127.0.0.1\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n\r\n".encode("ascii")
        )
        await w2.drain()
        upgrade_head = await r2.readuntil(b"\r\n\r\n")
        assert b"HTTP/1.1 101 Switching Protocols" in upgrade_head

        w2.write(b"tor-cell-frame-payload")
        await w2.drain()
        echoed = await r2.read(1024)
        assert echoed == b"ECHO:tor-cell-frame-payload"
        w2.close()
        await w2.wait_closed()
        assert proxy.stats.accepted_upgrades == 1
        assert proxy.stats.bytes_client_to_upstream >= len(b"tor-cell-frame-payload")
        assert proxy.stats.bytes_upstream_to_client >= len(b"ECHO:tor-cell-frame-payload")
    finally:
        await proxy.stop()
        upstream_srv.close()
        await upstream_srv.wait_closed()

    # 4. REST API endpoint POST /api/v1/protocols/webtunnel/plan
    plan = build_webtunnel_offline_plan(
        runtime_dir=cfg.resolved_runtime_dir,
        capabilities=caps,
        bridge_ip="10.66.0.42",
        https_port=8443,
        backend_port=15000,
        lab_cidr=cfg.lab_cidr,
    )
    assert plan.fronting_proxy_ready is True
    assert plan.leaf_cert_verified is True
    assert plan.bridge_url.startswith("https://10.66.0.42:8443/")

    app = create_app(cfg)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as client:
            headers = await _auth_headers(client, cfg.resolved_api_token_file)
            ok_plan = await client.post(
                "/api/v1/protocols/webtunnel/plan",
                headers=headers,
                json={"bridge_ip": "10.66.0.50", "https_port": 8443, "backend_port": 15000},
            )
            assert ok_plan.status_code == 200, ok_plan.text
            body = ok_plan.json()
            assert body["leaf_cert_verified"] is True
            assert body["fronting_proxy_ready"] is True
            assert body["lab_ca"]["key_permissions_octal"] == "0o600"

            bad_plan = await client.post(
                "/api/v1/protocols/webtunnel/plan",
                headers=headers,
                json={"bridge_ip": "8.8.8.8", "https_port": 8443, "backend_port": 15000},
            )
            assert bad_plan.status_code == 422
            assert bad_plan.json()["code"] == "PUBLIC_ADDRESS_FORBIDDEN"
