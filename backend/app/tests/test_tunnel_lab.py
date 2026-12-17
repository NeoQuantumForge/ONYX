"""Tests for interactive Pluggable Transport controls and full Tunnel Attack & Compromise Suite."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app


@pytest.fixture
async def tunnel_client(tmp_path: Path) -> AsyncIterator[tuple[AsyncClient, str]]:
    runtime = tmp_path / "runtime"
    runtime.mkdir(parents=True, exist_ok=True)
    settings = Settings(
        runtime_dir=runtime,
        data_dir=tmp_path / "data",
        capture_dir=tmp_path / "captures",
        report_dir=tmp_path / "reports",
        log_dir=tmp_path / "logs",
        api_token_file=runtime / "api-token",
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        token = (runtime / "api-token").read_text(encoding="utf-8").strip()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as client:
            ex = await client.post("/api/v1/auth/exchange", json={"token": token})
            assert ex.status_code == 200
            csrf = ex.json()["csrf_token"]
            yield client, csrf


@pytest.mark.asyncio
async def test_all_transports_are_interactive_in_lab(
    tunnel_client: tuple[AsyncClient, str],
) -> None:
    client, _ = tunnel_client
    res = await client.get("/api/v1/protocols/transports")
    assert res.status_code == 200
    body = res.json()
    transports = {t["id"]: t for t in body["transports"]}
    for tid in ("none", "obfs4", "webtunnel", "snowflake", "meek"):
        assert tid in transports
        assert transports[tid]["deployable_in_lab"] is True


@pytest.mark.asyncio
async def test_tunnel_actions_and_all_five_attack_suites(
    tunnel_client: tuple[AsyncClient, str],
) -> None:
    client, csrf = tunnel_client
    headers = {"X-ONYX-CSRF": csrf}

    # Initial state has all 5 sessions and 5 attack vectors
    state_res = await client.get("/api/v1/protocols/tunnels/state")
    assert state_res.status_code == 200
    state = state_res.json()
    assert len(state["sessions"]) == 5
    assert len(state["comparison_matrix"]) == 5
    assert len(state["attack_catalogue"]) == 5

    # Start + probe experimental transport (webtunnel, snowflake, meek)
    for tid in ("webtunnel", "snowflake", "meek"):
        act = await client.post(
            "/api/v1/protocols/tunnels/action",
            headers=headers,
            json={"transport": tid, "action": "start", "role": "proxy", "iat_mode": 1},
        )
        assert act.status_code == 200
        payload = act.json()
        assert payload["session"]["status"] == "running"
        assert payload["measurements_recorded"] == 6

    # Execute all 5 tunnel attack categories across transports & roles
    attack_cases = [
        ("compromised_node", "none", "exit"),
        ("active_probing_dpi", "obfs4", "bridge"),
        ("mitm_replay_downgrade", "webtunnel", "proxy"),
        ("tunnel_disruption_dos", "snowflake", "bridge"),
        ("traffic_correlation_wf", "meek", "client"),
    ]
    attack_ids: list[str] = []
    for atk_type, tid, role in attack_cases:
        res = await client.post(
            "/api/v1/protocols/tunnels/attack",
            headers=headers,
            json={
                "attack_type": atk_type,
                "transport": tid,
                "role": role,
                "intensity": 0.8,
                "iat_mode": 2,
            },
        )
        assert res.status_code == 200
        data = res.json()
        assert data["attack"]["status"] == "active"
        assert data["attack"]["attack_type"] == atk_type
        assert data["measurements_recorded"] == 6
        assert len(data["attack"]["wire_diagnostics"]) == 6
        attack_ids.append(data["attack"]["id"])

    # Verify measurements persisted into /api/v1/traffic/measurements
    msr = await client.get("/api/v1/traffic/measurements?limit=50")
    assert msr.status_code == 200
    assert msr.json()["count"] >= 6

    # Mitigate one attack with a countermeasure and verify recovery
    stop_res = await client.post(
        f"/api/v1/protocols/tunnels/attack/{attack_ids[1]}/stop",
        headers=headers,
        json={"countermeasure": "obfs4_iat2"},
    )
    assert stop_res.status_code == 200
    stopped = stop_res.json()
    assert stopped["attack"]["status"] == "mitigated"
    assert stopped["session"]["active_countermeasure"] == "obfs4_iat2"
