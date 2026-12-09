"""Unprivileged PCAP/PCAPNG file format detection, metadata inspection, hashing, and export."""

from __future__ import annotations

import hashlib
import shutil
import struct
import subprocess
from pathlib import Path
from typing import Literal

from app.core.errors import CapabilityUnavailableError, OnyxError

PCAPNG_MAGIC = b"\x0a\x0d\x0d\x0a"
PCAP_MAGICS = frozenset(
    {
        b"\xd4\xc3\xb2\xa1",  # little-endian microsecond
        b"\xa1\xb2\xc3\xd4",  # big-endian microsecond
        b"\x4d\x3c\xb2\xa1",  # little-endian nanosecond
        b"\xa1\xb2\x3c\x4d",  # big-endian nanosecond
    }
)


def detect_capture_format(header: bytes) -> Literal["pcapng", "pcap"] | None:
    """Identify PCAP or PCAPNG from the first 4 bytes of a file."""
    if len(header) < 4:
        return None
    magic = header[:4]
    if magic == PCAPNG_MAGIC:
        return "pcapng"
    if magic in PCAP_MAGICS:
        return "pcap"
    return None


def sha256_file(path: Path) -> str:
    """Compute hex SHA-256 digest of a capture file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_pcapng_shb_comments(path: Path) -> list[str]:
    """Read Section Header Block (SHB) opt_comment (code 1) strings from a PCAPNG file."""
    comments: list[str] = []
    try:
        data = path.read_bytes()
    except OSError:
        return comments
    if len(data) < 28 or data[:4] != PCAPNG_MAGIC:
        return comments

    # Byte-Order Magic at offset 8 determines endianness of the SHB
    bom = data[8:12]
    if bom == b"\x4d\x3c\x2b\x1a":
        endian = "<"
    elif bom == b"\x1a\x2b\x3c\x4d":
        endian = ">"
    else:
        return comments

    block_total_len = struct.unpack(f"{endian}I", data[4:8])[0]
    if block_total_len < 28 or block_total_len > len(data):
        return comments

    # Options begin at offset 24 and end 4 bytes before block_total_len (trailing length)
    pos = 24
    opt_end = block_total_len - 4
    while pos + 4 <= opt_end:
        opt_code, opt_len = struct.unpack(f"{endian}HH", data[pos : pos + 4])
        pos += 4
        if opt_code == 0:  # opt_endofopt
            break
        if pos + opt_len > opt_end:
            break
        raw_val = data[pos : pos + opt_len]
        if opt_code == 1:  # opt_comment
            comments.append(raw_val.decode("utf-8", errors="replace"))
        padded = (opt_len + 3) & ~3
        pos += padded
    return comments


def _run_capture_tool(argv: list[str], *, timeout_s: float = 60.0) -> subprocess.CompletedProcess[str]:
    try:
        completed = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise OnyxError(
            "CAPTURE_TOOL_TIMEOUT",
            f"Capture tool '{argv[0]}' timed out after {timeout_s}s.",
            http_status=504,
        ) from exc
    except OSError as exc:
        raise OnyxError(
            "CAPTURE_TOOL_EXEC_FAILED",
            f"Failed to execute '{argv[0]}': {exc}",
            http_status=500,
        ) from exc

    if completed.returncode != 0:
        err = (completed.stderr or completed.stdout).strip()[:400]
        raise OnyxError(
            "CAPTURE_TOOL_FAILED",
            f"Capture tool '{Path(argv[0]).name}' failed (rc={completed.returncode}): {err}",
            http_status=500,
        )
    return completed


def prepare_combined_capture(
    source_paths: list[Path],
    work_dir: Path,
    capture_id: str,
    *,
    mergecap_bin: str = "mergecap",
) -> Path:
    """Return a single capture file for TShark dissection, merging ring-buffer segments if needed."""
    existing = [p for p in source_paths if p.is_file() and p.stat().st_size > 0]
    if not existing:
        raise OnyxError(
            "CAPTURE_FILE_MISSING",
            f"No readable capture files found for '{capture_id}'.",
            http_status=404,
        )
    if len(existing) == 1:
        return existing[0]

    resolved_mergecap = shutil.which(mergecap_bin)
    if not resolved_mergecap:
        # Fall back to the largest/most recent segment if mergecap is absent
        return existing[-1]

    work_dir.mkdir(parents=True, exist_ok=True)
    merged_path = work_dir / f"{capture_id}_merged.pcapng"
    _run_capture_tool(
        [resolved_mergecap, "-F", "pcapng", "-w", str(merged_path), *[str(p) for p in existing]],
        timeout_s=60.0,
    )
    return merged_path


def export_capture_file(
    source_paths: list[Path],
    target_format: Literal["pcap", "pcapng"],
    dest_path: Path,
    *,
    editcap_bin: str = "editcap",
    mergecap_bin: str = "mergecap",
) -> Path:
    """Convert or merge capture segments into the requested download format (`pcap` or `pcapng`)."""
    existing = [p for p in source_paths if p.is_file() and p.stat().st_size > 0]
    if not existing:
        raise OnyxError(
            "CAPTURE_FILE_MISSING",
            "Capture file is missing or empty on disk.",
            http_status=404,
        )

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    if len(existing) > 1:
        resolved_mergecap = shutil.which(mergecap_bin)
        if not resolved_mergecap:
            raise CapabilityUnavailableError(
                "mergecap",
                "Multiple ring-buffer segments require 'mergecap' to export as a single file.",
                "Install wireshark-common / tshark (`sudo apt install tshark`).",
            )
        fmt_flag = "pcap" if target_format == "pcap" else "pcapng"
        _run_capture_tool(
            [resolved_mergecap, "-F", fmt_flag, "-w", str(dest_path), *[str(p) for p in existing]],
            timeout_s=60.0,
        )
        return dest_path

    src = existing[0]
    src_fmt = detect_capture_format(src.read_bytes()[:4])
    if src_fmt == target_format:
        shutil.copy2(src, dest_path)
        return dest_path

    resolved_editcap = shutil.which(editcap_bin)
    if not resolved_editcap:
        raise CapabilityUnavailableError(
            "editcap",
            f"Converting capture from '{src_fmt}' to '{target_format}' requires 'editcap'.",
            "Install tshark / wireshark-common (`sudo apt install tshark`).",
        )
    fmt_flag = "pcap" if target_format == "pcap" else "pcapng"
    _run_capture_tool([resolved_editcap, "-F", fmt_flag, str(src), str(dest_path)], timeout_s=60.0)
    return dest_path
