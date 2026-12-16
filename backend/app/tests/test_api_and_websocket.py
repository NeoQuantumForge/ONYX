"""Integration tests for FastAPI endpoints, authentication/CSRF, and WebSocket replay."""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.events import EventBus
from app.core.security import CSRF_HEADER_NAME
from app.main import create_app


@pytest.fixture
def client_and_settings() -> Iterator[tuple[TestClient, Settings]]:
    # Keep runtime dir path short under /tmp so AF_UNIX 76-byte guard passes comfortably.
    short_base = Path(tempfile.mkdtemp(prefix="ox_", dir="/tmp"))
    try:
        settings = Settings(
            env="test",
            runtime_dir=short_base / "rt",
            data_dir=short_base / "data",
            capture_dir=short_base / "cap",
            report_dir=short_base / "rep",
            log_dir=short_base / "log",
            cors_origins=["http://127.0.0.1:5173"],
            allowed_hosts=["127.0.0.1", "localhost", "testserver"],
        )
        application = create_app(settings)
        with TestClient(application) as client:
            yield client, settings
    finally:
        shutil.rmtree(short_base, ignore_errors=True)


@pytest.mark.integration
def test_health_capabilities_resources_and_diagnostics(
    client_and_settings: tuple[TestClient, Settings],
) -> None:
    client, _ = client_and_settings

    health = client.get("/api/v1/system/health")
    assert health.status_code == 200
    h_json = health.json()
    assert h_json["status"] == "ok"
    assert h_json["database"]["ok"] is True
    assert h_json["database"]["journal_mode"] == "wal"
    assert h_json["as_of_seq"] >= 1

    caps = client.get("/api/v1/system/capabilities")
    assert caps.status_code == 200
    c_json = caps.json()
    assert c_json["runtime_posix_ok"] is True
    assert "tor" in c_json["tools"]
    assert "ip" in c_json["tools"]
    assert "loopback_tor" in c_json["features"]
    assert c_json["as_of_seq"] >= 1

    res = client.get("/api/v1/system/resources")
    assert res.status_code == 200
    r_json = res.json()
    assert r_json["mode"] == "real"
    assert r_json["ram_total_bytes"] > 0
    assert r_json["admission"]["profile"] == "lightweight"

    diag = client.get("/api/v1/system/diagnostics")
    assert diag.status_code == 200
    assert diag.json()["event_bus"]["stored_events"] >= 1


@pytest.mark.integration
def test_default_local_auth_auto_session_and_origin_guard(
    client_and_settings: tuple[TestClient, Settings],
) -> None:
    """Default local auth mode auto-authenticates loopback actions while blocking forged origins."""
    client, settings = client_and_settings
    raw_token = settings.resolved_api_token_file.read_text(encoding="utf-8").strip()

    status_res = client.get(
        "/api/v1/auth/status",
        headers={"Origin": "http://127.0.0.1:5173", "Host": "127.0.0.1"},
    )
    assert status_res.status_code == 200
    assert raw_token not in status_res.text
    s_json = status_res.json()
    assert s_json["authenticated"] is True
    assert s_json["auth_mode"] == "local"
    assert s_json["actor"] == "local-operator"
    assert "onyx_session" in status_res.cookies

    # Local mutations succeed seamlessly without manual bootstrap token entry
    ok_put = client.put("/api/v1/system/profile", json={"profile": "research"})
    assert ok_put.status_code == 200
    assert ok_put.json()["profile"] == "research"

    # Stale or arbitrary token exchange in local mode never fails with INVALID_TOKEN
    exch = client.post(
        "/api/v1/auth/exchange",
        json={"token": "stale-token-from-previous-run"},
        headers={"Origin": "http://127.0.0.1:5173"},
    )
    assert exch.status_code == 200
    assert exch.json()["authenticated"] is True

    # Cross-site Origin is STILL strictly blocked in local mode (403)
    evil_origin = client.put(
        "/api/v1/system/profile",
        json={"profile": "lightweight"},
        headers={"Origin": "https://evil.example"},
    )
    assert evil_origin.status_code == 403
    assert evil_origin.json()["code"] == "ORIGIN_FORBIDDEN"


@pytest.mark.integration
def test_auth_csrf_and_forged_origin_protection() -> None:
    """Opt-in token mode enforces bootstrap token, HttpOnly cookie, X-ONYX-CSRF, and Origin checks."""
    short_base = Path(tempfile.mkdtemp(prefix="ox_tok_", dir="/tmp"))
    try:
        settings = Settings(
            env="test",
            auth_mode="token",
            runtime_dir=short_base / "rt",
            data_dir=short_base / "data",
            capture_dir=short_base / "cap",
            report_dir=short_base / "rep",
            log_dir=short_base / "log",
            cors_origins=["http://127.0.0.1:5173"],
            allowed_hosts=["127.0.0.1", "localhost", "testserver"],
        )
        application = create_app(settings)
        with TestClient(application) as client:
            raw_token = settings.resolved_api_token_file.read_text(encoding="utf-8").strip()

            # 1. Forged Origin/Host GET must NEVER leak the bootstrap token
            status_res = client.get(
                "/api/v1/auth/status",
                headers={"Origin": "http://127.0.0.1:5173", "Host": "127.0.0.1"},
            )
            assert status_res.status_code == 200
            assert raw_token not in status_res.text
            assert status_res.json()["authenticated"] is False
            assert status_res.json()["auth_mode"] == "token"

            # 2. Unauthenticated mutation is rejected with 401 problem+json
            unauth = client.put("/api/v1/system/profile", json={"profile": "research"})
            assert unauth.status_code == 401
            assert unauth.json()["code"] == "AUTHENTICATION_REQUIRED"

            # 3. Exchange bootstrap token for HttpOnly session cookie + CSRF token
            exch = client.post(
                "/api/v1/auth/exchange",
                json={"token": raw_token},
                headers={"Origin": "http://127.0.0.1:5173"},
            )
            assert exch.status_code == 200
            csrf_token = exch.json()["csrf_token"]
            assert len(csrf_token) >= 20
            assert "onyx_session" in exch.cookies

            # 4. Cookie-only mutation WITHOUT X-ONYX-CSRF header is blocked (403)
            no_csrf = client.put("/api/v1/system/profile", json={"profile": "research"})
            assert no_csrf.status_code == 403
            assert no_csrf.json()["code"] == "CSRF_VALIDATION_FAILED"

            # 5. Cross-site Origin is blocked even if cookie + CSRF are present (403)
            evil_origin = client.put(
                "/api/v1/system/profile",
                json={"profile": "research"},
                headers={CSRF_HEADER_NAME: csrf_token, "Origin": "https://evil.example"},
            )
            assert evil_origin.status_code == 403
            assert evil_origin.json()["code"] == "ORIGIN_FORBIDDEN"

            # 6. Legitimate cookie + CSRF mutation succeeds and emits ordered event
            ok_put = client.put(
                "/api/v1/system/profile",
                json={"profile": "research"},
                headers={CSRF_HEADER_NAME: csrf_token, "Origin": "http://127.0.0.1:5173"},
            )
            assert ok_put.status_code == 200
            assert ok_put.json()["profile"] == "research"

            # 7. CLI Bearer token works for emergency stop
            panic = client.post(
                "/api/v1/system/panic",
                json={"reason": "integration test panic"},
                headers={"Authorization": f"Bearer {raw_token}"},
            )
            assert panic.status_code == 200
            assert panic.json()["status"] == "halted"
    finally:
        shutil.rmtree(short_base, ignore_errors=True)


@pytest.mark.integration
def test_websocket_subscribe_and_since_seq_replay(
    client_and_settings: tuple[TestClient, Settings],
) -> None:
    client, settings = client_and_settings
    raw_token = settings.resolved_api_token_file.read_text(encoding="utf-8").strip()

    with client.websocket_connect("/ws", headers={"Origin": "http://127.0.0.1:5173"}) as ws:
        ws.send_json({"op": "ping"})
        pong = ws.receive_json()
        assert pong["op"] == "pong"

        ws.send_json({"op": "subscribe", "topics": ["events"], "since_seq": 0})
        replayed_seqs: list[int] = []
        while True:
            frame = ws.receive_json()
            if frame["op"] == "event":
                replayed_seqs.append(frame["event"]["seq"])
            elif frame["op"] == "subscribed":
                last_seq = frame["as_of_seq"]
                break
        assert len(replayed_seqs) >= 1
        assert replayed_seqs[-1] == last_seq

    # Publish 3 events while WebSocket client is disconnected
    for target_profile in ("research", "advanced", "lightweight"):
        resp = client.put(
            "/api/v1/system/profile",
            json={"profile": target_profile},
            headers={"Authorization": f"Bearer {raw_token}"},
        )
        assert resp.status_code == 200

    # Reconnect with since_seq = last_seq and verify lossless, duplicate-free replay
    with client.websocket_connect("/ws", headers={"Origin": "http://127.0.0.1:5173"}) as ws2:
        ws2.send_json({"op": "subscribe", "topics": ["events"], "since_seq": last_seq})
        missed_seqs: list[int] = []
        while True:
            frame = ws2.receive_json()
            if frame["op"] == "event":
                missed_seqs.append(frame["event"]["seq"])
            elif frame["op"] == "subscribed":
                break
        assert missed_seqs == [last_seq + 1, last_seq + 2, last_seq + 3]

        # Out-of-range since_seq triggers snapshot_required
        ws2.send_json({"op": "subscribe", "topics": ["events"], "since_seq": 999_999})
        snap_msg = ws2.receive_json()
        assert snap_msg["op"] == "snapshot_required"


@pytest.mark.integration
def test_websocket_rejects_disallowed_origin(
    client_and_settings: tuple[TestClient, Settings],
) -> None:
    client, _ = client_and_settings
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect("/ws", headers={"Origin": "https://attacker.example"}):
            pass
    assert exc_info.value.code == 4403


@pytest.mark.integration
def test_events_endpoint_filtering(
    client_and_settings: tuple[TestClient, Settings],
) -> None:
    client, _ = client_and_settings
    bus: EventBus = client.app.state.bus  # type: ignore[attr-defined]
    # Trigger a panic via Bearer so we have both 'system' and 'infra' categories
    settings_obj: Settings = client.app.state.settings  # type: ignore[attr-defined]
    raw_token = settings_obj.resolved_api_token_file.read_text(encoding="utf-8").strip()
    client.post("/api/v1/system/panic", headers={"Authorization": f"Bearer {raw_token}"})

    all_ev = client.get("/api/v1/events").json()
    assert all_ev["count"] >= 2
    assert bus.published_count >= 2

    infra_only = client.get("/api/v1/events?category=infra").json()
    assert infra_only["count"] == 1
    assert infra_only["events"][0]["event_type"] == "infra.panic"
