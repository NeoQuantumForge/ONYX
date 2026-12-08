"""Automated Phase 2 deployment configuration, security invariant, VS Code, and labd stub tests."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from app.core.config import Settings
from app.infrastructure.capabilities import inspect_capabilities
from labd import LABD_RPC_IMPLEMENTED
from labd.capabilities import (
    CAP_NET_ADMIN,
    CAP_NET_RAW,
    CAP_SYS_ADMIN,
    CAP_SYS_MODULE,
    inspect_lab_capabilities,
)
from labd.healthcheck import check_health

REPO_ROOT = Path(__file__).resolve().parents[3]


def _docker_bin() -> str | None:
    docker = shutil.which("docker")
    if docker is None:
        return None
    proc = subprocess.run(
        [docker, "compose", "version"],
        capture_output=True,
        text=True,
        check=False,
    )
    return docker if proc.returncode == 0 else None


@pytest.mark.skipif(_docker_bin() is None, reason="SKIPPED: docker compose not available on host")
def test_compose_default_and_netlab_security_invariants() -> None:
    docker = _docker_bin()
    assert docker is not None

    default_proc = subprocess.run(
        [docker, "compose", "config", "--format", "json"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    default_cfg = json.loads(default_proc.stdout)
    assert set(default_cfg["services"].keys()) == {"backend", "frontend"}

    for svc_name in ("backend", "frontend"):
        svc = default_cfg["services"][svc_name]
        assert "ALL" in svc.get("cap_drop", [])
        assert "no-new-privileges:true" in svc.get("security_opt", [])
        assert svc.get("read_only") is True
        assert not svc.get("privileged", False)
        for port in svc.get("ports", []):
            assert port.get("host_ip") == "127.0.0.1", f"{svc_name} port must bind to 127.0.0.1"

    netlab_proc = subprocess.run(
        [docker, "compose", "--profile", "netlab", "config", "--format", "json"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    netlab_cfg = json.loads(netlab_proc.stdout)
    assert "labd" in netlab_cfg["services"]
    labd = netlab_cfg["services"]["labd"]
    assert not labd.get("privileged", False)
    assert labd.get("network_mode") == "none"
    assert "ALL" in labd.get("cap_drop", [])
    assert set(labd.get("cap_add", [])) == {"NET_ADMIN", "NET_RAW", "SYS_ADMIN"}
    assert labd.get("read_only") is True
    assert labd.get("stop_grace_period") in ("30s", 30_000_000_000)


def test_nginx_config_security_and_proxy_invariants() -> None:
    nginx_conf = (REPO_ROOT / "deployment/docker/nginx.conf").read_text(encoding="utf-8")
    lower = nginx_conf.lower()
    # Audit F02: Nginx must never inject API tokens into proxied requests
    assert "proxy_set_header authorization" not in lower
    assert "x-api-key" not in lower
    assert "add_header content-type" not in lower
    assert "default_type text/plain;" in nginx_conf
    assert "proxy_pass http://backend:8000/api/;" in nginx_conf
    assert "proxy_pass http://backend:8000/ws;" in nginx_conf
    assert 'proxy_set_header Connection "upgrade";' in nginx_conf
    assert "proxy_set_header Origin $http_origin;" in nginx_conf


def test_vscode_configurations_are_valid_and_consistent() -> None:
    vscode_dir = REPO_ROOT / ".vscode"
    launch = json.loads((vscode_dir / "launch.json").read_text(encoding="utf-8"))
    tasks = json.loads((vscode_dir / "tasks.json").read_text(encoding="utf-8"))
    settings = json.loads((vscode_dir / "settings.json").read_text(encoding="utf-8"))
    extensions = json.loads((vscode_dir / "extensions.json").read_text(encoding="utf-8"))

    task_labels = {item["label"] for item in tasks["tasks"]}
    config_names = {item["name"] for item in launch["configurations"]}

    for cfg in launch["configurations"]:
        pre_task = cfg.get("preLaunchTask")
        if pre_task is not None:
            assert pre_task in task_labels, f"Missing task '{pre_task}' referenced by launch.json"

    assert len(launch.get("compounds", [])) >= 1
    for compound in launch["compounds"]:
        # VS Code schema does not support preLaunchTask on compound objects directly
        assert "preLaunchTask" not in compound
        for member in compound["configurations"]:
            assert member in config_names, f"Compound references unknown config '{member}'"

    assert settings["python.testing.pytestEnabled"] is True
    assert "ms-python.debugpy" in extensions["recommendations"]


def test_capabilities_schema_parity_between_native_and_docker(tmp_path: Path) -> None:
    rt = tmp_path / "rt"
    data = tmp_path / "data"
    native = inspect_capabilities(Settings(deployment="native", runtime_dir=rt, data_dir=data))
    docker = inspect_capabilities(Settings(deployment="docker", runtime_dir=rt, data_dir=data))

    native_dict = native.model_dump(mode="json")
    docker_dict = docker.model_dump(mode="json")

    assert set(native_dict.keys()) == set(docker_dict.keys())
    assert set(native_dict["tools"].keys()) == set(docker_dict["tools"].keys())
    assert set(native_dict["features"].keys()) == set(docker_dict["features"].keys())
    assert set(native_dict["kernel_modules_present"].keys()) == set(
        docker_dict["kernel_modules_present"].keys()
    )


def test_labd_phase2_stub_capability_decoding_and_healthcheck(tmp_path: Path) -> None:
    assert LABD_RPC_IMPLEMENTED is False

    least_priv_mask = (1 << CAP_NET_ADMIN) | (1 << CAP_NET_RAW) | (1 << CAP_SYS_ADMIN)
    status_ok = tmp_path / "status_ok"
    status_ok.write_text(
        f"CapEff:\t{least_priv_mask:016x}\nCapBnd:\t{least_priv_mask:016x}\n",
        encoding="utf-8",
    )
    res_ok = inspect_lab_capabilities(status_ok)
    assert res_ok["required_present"] is True
    assert res_ok["privileged_detected"] is False

    priv_mask = least_priv_mask | (1 << CAP_SYS_MODULE)
    status_priv = tmp_path / "status_priv"
    status_priv.write_text(f"CapEff:\t{priv_mask:016x}\nCapBnd:\t{priv_mask:016x}\n", encoding="utf-8")
    res_priv = inspect_lab_capabilities(status_priv)
    assert res_priv["privileged_detected"] is True

    sentinel = tmp_path / "stub.json"
    ok_missing, _ = check_health(sentinel)
    assert ok_missing is False

    sentinel.write_text(
        json.dumps({"pid": os.getpid(), "capabilities": res_ok}),
        encoding="utf-8",
    )
    ok_live, reason = check_health(sentinel)
    assert ok_live is True
    assert reason == "ok"

    sentinel.write_text(
        json.dumps({"pid": os.getpid(), "capabilities": res_priv}),
        encoding="utf-8",
    )
    ok_priv, _ = check_health(sentinel)
    assert ok_priv is False
