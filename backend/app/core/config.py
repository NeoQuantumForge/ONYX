"""Environment-driven configuration and filesystem safety validation for ONYX."""

from __future__ import annotations

import ipaddress
import os
import socket
import uuid
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.core.errors import RuntimeDirectoryError

NON_POSIX_FSTYPES: frozenset[str] = frozenset(
    {"ntfs", "ntfs3", "fuseblk", "vfat", "msdos", "exfat", "cifs", "smb3", "vboxsf"}
)

# Unix domain socket sun_path limit is 108 bytes incl. NUL. Reserve >=31 bytes for '/tor/<node_id>/c.sock'.
MAX_RUNTIME_DIR_LENGTH = 76


class ResourceProfile(StrEnum):
    LIGHTWEIGHT = "lightweight"
    RESEARCH = "research"
    ADVANCED = "advanced"


class ProfileGuidance(BaseModel):
    """Dynamic admission parameters calibrated for 16 GB RAM / hybrid CPU laptops."""

    advisory_max_tor_processes: int
    min_free_ram_bytes: int
    min_free_disk_bytes: int
    max_capture_quota_fraction: float
    max_capture_quota_cap_bytes: int
    default_encrypted_snaplen: int
    allow_ml_workloads: bool
    attack_max_connections: int
    attack_max_rate_per_s: float
    attack_max_duration_s: int
    watchdog_cpu_pct: float = 90.0
    watchdog_cpu_sustain_s: float = 30.0
    watchdog_min_ram_bytes: int = 1024**3


PROFILE_GUIDANCE: dict[ResourceProfile, ProfileGuidance] = {
    ResourceProfile.LIGHTWEIGHT: ProfileGuidance(
        advisory_max_tor_processes=12,
        min_free_ram_bytes=int(2.5 * 1024**3),
        min_free_disk_bytes=5 * 1024**3,
        max_capture_quota_fraction=0.25,
        max_capture_quota_cap_bytes=2 * 1024**3,
        default_encrypted_snaplen=128,
        allow_ml_workloads=False,
        attack_max_connections=500,
        attack_max_rate_per_s=50.0,
        attack_max_duration_s=120,
    ),
    ResourceProfile.RESEARCH: ProfileGuidance(
        advisory_max_tor_processes=30,
        min_free_ram_bytes=int(2.0 * 1024**3),
        min_free_disk_bytes=5 * 1024**3,
        max_capture_quota_fraction=0.40,
        max_capture_quota_cap_bytes=10 * 1024**3,
        default_encrypted_snaplen=256,
        allow_ml_workloads=True,
        attack_max_connections=2_000,
        attack_max_rate_per_s=200.0,
        attack_max_duration_s=300,
    ),
    ResourceProfile.ADVANCED: ProfileGuidance(
        advisory_max_tor_processes=45,
        min_free_ram_bytes=int(1.5 * 1024**3),
        min_free_disk_bytes=5 * 1024**3,
        max_capture_quota_fraction=0.50,
        max_capture_quota_cap_bytes=25 * 1024**3,
        default_encrypted_snaplen=256,
        allow_ml_workloads=True,
        attack_max_connections=10_000,
        attack_max_rate_per_s=1_000.0,
        attack_max_duration_s=600,
    ),
}


def _unescape_mount_path(raw: str) -> str:
    return raw.replace("\\040", " ").replace("\\011", "\t").replace("\\012", "\n").replace("\\134", "\\")


def detect_filesystem_type(target: Path, mounts_file: Path = Path("/proc/mounts")) -> str:
    """Determine the Linux filesystem type backing `target` (or its nearest existing ancestor)."""
    probe = target.expanduser()
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    resolved = probe.resolve()
    if not mounts_file.exists():
        return "unknown"

    best_mount = ""
    best_fstype = "unknown"
    resolved_str = str(resolved)
    for line in mounts_file.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        mount_point = _unescape_mount_path(parts[1])
        fstype = parts[2]
        if (
            resolved_str == mount_point
            or resolved_str.startswith(mount_point.rstrip("/") + "/")
            or mount_point == "/"
        ):
            if len(mount_point) > len(best_mount):
                best_mount = mount_point
                best_fstype = fstype
    return best_fstype


def validate_runtime_directory(path: Path, *, mounts_file: Path = Path("/proc/mounts")) -> tuple[Path, str]:
    """Ensure ONYX_RUNTIME_DIR is on a POSIX filesystem, enforces 0700, and supports AF_UNIX sockets."""
    expanded = path.expanduser()
    fstype = detect_filesystem_type(expanded, mounts_file=mounts_file)
    if fstype.lower() in NON_POSIX_FSTYPES:
        raise RuntimeDirectoryError(
            f"ONYX_RUNTIME_DIR ('{expanded}') is on non-POSIX filesystem '{fstype}'. "
            "Tor requires strict 0700 DataDirectory permissions and reliable Unix domain sockets. "
            "Move ONYX_RUNTIME_DIR to a POSIX filesystem (e.g. ~/.local/state/onyx/runtime on ext4).",
            path=str(expanded),
            fstype=fstype,
        )

    expanded.mkdir(parents=True, exist_ok=True, mode=0o700)
    resolved = expanded.resolve()
    if len(str(resolved)) > MAX_RUNTIME_DIR_LENGTH:
        raise RuntimeDirectoryError(
            f"ONYX_RUNTIME_DIR ('{resolved}') is {len(str(resolved))} bytes (max {MAX_RUNTIME_DIR_LENGTH}) "
            "to guarantee child Tor ControlSocket paths remain under the 108-byte AF_UNIX limit.",
            path=str(resolved),
            fstype=fstype,
        )

    os.chmod(resolved, 0o700)
    actual_mode = resolved.stat().st_mode & 0o777
    if actual_mode != 0o700:
        raise RuntimeDirectoryError(
            f"ONYX_RUNTIME_DIR ('{resolved}') failed chmod(0700) verification (got {oct(actual_mode)}).",
            path=str(resolved),
            fstype=fstype,
        )

    sock_probe = resolved / f".probe-{uuid.uuid4().hex[:8]}.sock"
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.bind(str(sock_probe))
    except OSError as exc:
        raise RuntimeDirectoryError(
            f"ONYX_RUNTIME_DIR ('{resolved}') cannot bind AF_UNIX sockets: {exc}",
            path=str(resolved),
            fstype=fstype,
        ) from exc
    finally:
        sock.close()
        sock_probe.unlink(missing_ok=True)

    return resolved, fstype


def _repo_root() -> Path:
    # backend/app/core/config.py -> repo root is 3 levels up from app/
    return Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Unified ONYX settings loaded from environment variables (prefix `ONYX_`) and `.env`."""

    model_config = SettingsConfigDict(
        env_prefix="ONYX_",
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    env: Literal["development", "production", "test"] = "development"
    deployment: Literal["native", "docker"] = "native"
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    allow_remote: bool = False
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_format: Literal["json", "console"] = "json"
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: [
            "http://127.0.0.1:5173",
            "http://localhost:5173",
            "http://127.0.0.1:8080",
            "http://localhost:8080",
        ]
    )
    allowed_hosts: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["127.0.0.1", "localhost", "testserver"]
    )

    # Directories
    runtime_dir: Path = Field(default_factory=lambda: Path("~/.local/state/onyx/runtime"))
    data_dir: Path = Field(default_factory=lambda: Path("~/.local/state/onyx/data"))
    capture_dir: Path = Field(default_factory=lambda: _repo_root() / "captures")
    report_dir: Path = Field(default_factory=lambda: _repo_root() / "reports")
    log_dir: Path = Field(default_factory=lambda: _repo_root() / "logs")

    # Database
    database_url: str | None = None

    # Tor & Pluggable Transports
    tor_binary: str = "tor"
    chutney_path: Path | None = None
    pt_obfs4_binary: str = "obfs4proxy"
    tor_bootstrap_timeout_s: int = Field(default=180, ge=15, le=1800)

    # Lab Daemon & Network Emulation
    lab_runtime_dir: Path | None = None
    labd_socket: Path | None = None
    lab_cidr: str = "10.66.0.0/16"

    # Packet Capture
    dumpcap_binary: str = "dumpcap"
    tshark_binary: str = "tshark"
    tcpdump_binary: str = "tcpdump"
    capture_snaplen: int = Field(default=256, ge=64, le=262144)
    capture_max_bytes: int = Field(default=2 * 1024**3, ge=1024 * 1024)
    capture_max_seconds: int = Field(default=3600, ge=10, le=86400)

    # Security
    auth_mode: Literal["local", "token"] = "local"
    api_token_file: Path | None = None
    ws_require_auth: bool = False
    event_retention_max_rows: int = Field(default=100_000, ge=1000)

    # Resource Management
    profile: ResourceProfile = ResourceProfile.LIGHTWEIGHT
    analysis_workers: int = Field(default=1, ge=1, le=4)
    analysis_threads: int = Field(default=4, ge=1, le=16)

    @field_validator("cors_origins", "allowed_hosts", mode="before")
    @classmethod
    def _split_csv(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("lab_cidr")
    @classmethod
    def _validate_private_cidr(cls, value: str) -> str:
        net = ipaddress.ip_network(value, strict=False)
        if not isinstance(net, ipaddress.IPv4Network) or not net.is_private or net.prefixlen > 24:
            msg = "ONYX_LAB_CIDR must be an RFC 1918 private IPv4 network with prefix <= /24"
            raise ValueError(msg)
        return str(net)

    @property
    def resolved_runtime_dir(self) -> Path:
        return self.runtime_dir.expanduser().resolve()

    @property
    def resolved_data_dir(self) -> Path:
        return self.data_dir.expanduser().resolve()

    @property
    def resolved_capture_dir(self) -> Path:
        return self.capture_dir.expanduser().resolve()

    @property
    def resolved_report_dir(self) -> Path:
        return self.report_dir.expanduser().resolve()

    @property
    def resolved_log_dir(self) -> Path:
        return self.log_dir.expanduser().resolve()

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        db_file = self.resolved_data_dir / "onyx.db"
        return f"sqlite+aiosqlite:///{db_file}"

    @property
    def resolved_lab_runtime_dir(self) -> Path:
        if self.lab_runtime_dir is not None:
            return self.lab_runtime_dir.expanduser().resolve()
        return self.resolved_runtime_dir

    @property
    def resolved_labd_socket(self) -> Path:
        if self.labd_socket is not None:
            return self.labd_socket.expanduser()
        return self.resolved_lab_runtime_dir / "labd.sock"

    @property
    def resolved_api_token_file(self) -> Path:
        if self.api_token_file is not None:
            return self.api_token_file.expanduser()
        return self.resolved_runtime_dir / "api-token"

    def validate_bind_policy(self) -> None:
        loopback_hosts = {"127.0.0.1", "::1", "localhost"}
        if self.host not in loopback_hosts and not self.allow_remote:
            msg = (
                f"Refusing non-loopback bind host '{self.host}' without ONYX_ALLOW_REMOTE=true. "
                "ONYX is a local-first security laboratory."
            )
            raise ValueError(msg)

    def ensure_directories(self) -> str:
        """Validate runtime directory on POSIX FS and create data/artefact dirs. Returns runtime fstype."""
        self.validate_bind_policy()
        _, runtime_fstype = validate_runtime_directory(self.runtime_dir)

        data_expanded = self.data_dir.expanduser()
        if self.resolved_database_url.startswith("sqlite"):
            data_fstype = detect_filesystem_type(data_expanded)
            if data_fstype.lower() in NON_POSIX_FSTYPES:
                raise RuntimeDirectoryError(
                    f"SQLite data directory ('{data_expanded}') is on non-POSIX filesystem '{data_fstype}'. "
                    "SQLite WAL mode requires POSIX file locking; set ONYX_DATA_DIR to ext4/xfs/tmpfs.",
                    path=str(data_expanded),
                    fstype=data_fstype,
                )

        for directory in (data_expanded, self.capture_dir, self.report_dir, self.log_dir):
            directory.expanduser().mkdir(parents=True, exist_ok=True)
        return runtime_fstype


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached process-wide Settings instance."""
    return Settings()
