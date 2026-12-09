"""Capability-dropping exec trampoline run inside a network namespace after `nsenter`."""

from __future__ import annotations

import ctypes
import os
import resource
import sys

PR_CAPBSET_DROP = 24
PR_SET_NO_NEW_PRIVS = 38
_LINUX_CAPABILITY_VERSION_3 = 0x20080522


class _CapHeader(ctypes.Structure):
    _fields_ = [("version", ctypes.c_uint32), ("pid", ctypes.c_int)]


class _CapData(ctypes.Structure):
    _fields_ = [
        ("effective", ctypes.c_uint32),
        ("permitted", ctypes.c_uint32),
        ("inheritable", ctypes.c_uint32),
    ]


def drop_all_capabilities_and_exec(argv: list[str]) -> None:
    if not argv:
        raise SystemExit("capdrop_exec requires target executable and args")

    try:
        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        target = min(8192, hard) if hard != resource.RLIM_INFINITY else 8192
        if soft != target:
            resource.setrlimit(resource.RLIMIT_NOFILE, (target, hard))
    except (OSError, ValueError):
        pass

    libc = ctypes.CDLL("libc.so.6", use_errno=True)
    for cap in range(64):
        libc.prctl(PR_CAPBSET_DROP, cap, 0, 0, 0)
    hdr = _CapHeader(_LINUX_CAPABILITY_VERSION_3, 0)
    data = (_CapData * 2)()
    rc = libc.capset(ctypes.byref(hdr), ctypes.byref(data))
    if rc != 0:
        raise OSError(ctypes.get_errno(), "capset failed while dropping child capabilities")
    libc.prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)

    os.execv(argv[0], argv)  # noqa: S606


if __name__ == "__main__":
    drop_all_capabilities_and_exec(sys.argv[1:])
