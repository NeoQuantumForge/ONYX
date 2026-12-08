"""Unit tests for configuration validation, NTFS runtime-dir rejection, and provenance guards."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.config import Settings, detect_filesystem_type, validate_runtime_directory
from app.core.errors import OnyxError, ProvenanceViolationError, RuntimeDirectoryError
from app.core.event_types import validate_event_payload
from app.core.provenance import (
    ANALYTICS_WRITER,
    REAL_INFRA_WRITER,
    SIMULATION_MODEL_WRITER,
    Mode,
)


def test_runtime_directory_accepts_posix_fs(tmp_path: Path) -> None:
    # pytest's tmp_path lives under /tmp (ext4/tmpfs on Linux)
    rt_dir = tmp_path / "rt"
    resolved, fstype = validate_runtime_directory(rt_dir)
    assert resolved.exists()
    assert (resolved.stat().st_mode & 0o777) == 0o700
    assert fstype not in {"ntfs", "ntfs3", "vfat", "exfat"}


def test_runtime_directory_rejects_ntfs_mount(tmp_path: Path) -> None:
    fake_mounts = tmp_path / "mounts"
    mount_root = tmp_path / "ntfs_sim"
    mount_root.mkdir()
    target_dir = mount_root / "runtime"
    fake_mounts.write_text(
        f"/dev/sda1 / ext4 rw 0 0\n/dev/nvme0n1p3 {mount_root.resolve()} ntfs3 rw,uid=1000 0 0\n",
        encoding="utf-8",
    )
    assert detect_filesystem_type(target_dir, mounts_file=fake_mounts) == "ntfs3"
    with pytest.raises(RuntimeDirectoryError) as exc_info:
        validate_runtime_directory(target_dir, mounts_file=fake_mounts)
    assert exc_info.value.code == "INVALID_RUNTIME_DIRECTORY"
    assert "ntfs3" in exc_info.value.detail


def test_runtime_directory_rejects_actual_workspace_ntfs_if_mounted() -> None:
    workspace = Path(__file__).resolve().parents[3]
    fstype = detect_filesystem_type(workspace)
    if fstype in {"ntfs", "ntfs3", "fuseblk"}:
        with pytest.raises(RuntimeDirectoryError):
            validate_runtime_directory(workspace / ".bad_runtime_test")


def test_runtime_directory_rejects_overlong_socket_base(tmp_path: Path) -> None:
    deep = tmp_path / ("a" * 80)
    with pytest.raises(RuntimeDirectoryError) as exc_info:
        validate_runtime_directory(deep)
    assert "108-byte AF_UNIX" in exc_info.value.detail


def test_settings_rejects_remote_bind_without_opt_in() -> None:
    cfg = Settings(host="0.0.0.0", allow_remote=False)  # noqa: S104
    with pytest.raises(ValueError, match="ONYX_ALLOW_REMOTE"):
        cfg.validate_bind_policy()


def test_settings_rejects_public_lab_cidr() -> None:
    with pytest.raises(ValueError, match="RFC 1918"):
        Settings(lab_cidr="8.8.8.0/24")


def test_provenance_writers_enforce_mode_boundaries() -> None:
    tag = REAL_INFRA_WRITER.validate(Mode.REAL, source="tor.control", method="CIRC")
    assert tag.mode == Mode.REAL

    with pytest.raises(ProvenanceViolationError):
        SIMULATION_MODEL_WRITER.validate(Mode.REAL, source="model:sybil", method="monte_carlo")

    with pytest.raises(ProvenanceViolationError):
        ANALYTICS_WRITER.validate(Mode.REAL, source="research:corr", method="pearson")


def test_event_registry_rejects_unknown_event_types() -> None:
    with pytest.raises(OnyxError) as exc_info:
        validate_event_payload("unknown.made_up_event", {})
    assert exc_info.value.code == "UNREGISTERED_EVENT_TYPE"
