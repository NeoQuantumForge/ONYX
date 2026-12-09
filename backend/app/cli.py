"""Command-line utilities for checking host capabilities, reading the local token, and triggering panic."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

from app.core.config import get_settings
from app.core.security import TokenManager
from app.infrastructure.capabilities import collect_environment_snapshot, inspect_capabilities
from app.infrastructure.labd_client import sync_labd_rpc


def _cmd_check_env() -> int:
    settings = get_settings()
    report = inspect_capabilities(settings)
    env = collect_environment_snapshot(settings)
    output = {
        "environment": env,
        "capabilities": report.model_dump(mode="json"),
    }
    print(json.dumps(output, indent=2))
    return 0 if report.runtime_posix_ok else 1


def _cmd_token(*, rotate: bool) -> int:
    settings = get_settings()
    settings.ensure_directories()
    mgr = TokenManager(settings.resolved_api_token_file, cors_origins=settings.cors_origins)
    if rotate:
        token = mgr.rotate_token()
    else:
        token = settings.resolved_api_token_file.read_text(encoding="utf-8").strip()
    print(token)
    return 0


def _cmd_panic(reason: str) -> int:
    settings = get_settings()
    token_file = settings.resolved_api_token_file
    if token_file.exists():
        token = token_file.read_text(encoding="utf-8").strip()
        url = f"http://127.0.0.1:{settings.port}/api/v1/system/panic"
        req = urllib.request.Request(
            url,
            data=json.dumps({"reason": reason}).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {token}",
                "Host": "127.0.0.1",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=5.0) as resp:  # noqa: S310
                print(resp.read().decode("utf-8"))
                return 0
        except urllib.error.URLError as exc:
            print(
                f"Backend unreachable at {url} ({exc}); attempting direct onyx-labd panic fallback...",
                file=sys.stderr,
            )

    # SECURITY_MODEL.md §8: CLI talks directly to labd if backend is unresponsive
    labd_resp = sync_labd_rpc(
        settings.resolved_labd_socket,
        "lab.panic",
        {"reason": reason},
        timeout_s=15.0,
    )
    if labd_resp and labd_resp.get("ok"):
        print(json.dumps(labd_resp["result"], indent=2))
        return 0
    print(
        f"Failed to trigger panic via backend or labd socket ({settings.resolved_labd_socket}).",
        file=sys.stderr,
    )
    return 1


def _cmd_openapi(output_path: str | None) -> int:
    from app.main import create_app

    app = create_app()
    schema = app.openapi()
    rendered = json.dumps(schema, indent=2, sort_keys=True) + "\n"
    if output_path:
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="ONYX operator CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("check-env", help="Inspect host binaries, filesystems, and feature availability")

    tok_parser = sub.add_parser("token", help="Print (or rotate) the local 0600 bootstrap token")
    tok_parser.add_argument("--rotate", action="store_true", help="Rotate token and invalidate sessions")

    panic_parser = sub.add_parser("panic", help="Trigger emergency stop on the local backend")
    panic_parser.add_argument("--reason", default="CLI operator emergency stop")

    openapi_parser = sub.add_parser("openapi", help="Export the FastAPI OpenAPI JSON schema")
    openapi_parser.add_argument("--output", default=None, help="Optional output file path")

    args = parser.parse_args(argv)
    if args.command == "check-env":
        return _cmd_check_env()
    if args.command == "token":
        return _cmd_token(rotate=bool(args.rotate))
    if args.command == "panic":
        return _cmd_panic(str(args.reason))
    if args.command == "openapi":
        return _cmd_openapi(args.output)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
