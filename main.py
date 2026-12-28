"""Unified CLI entrypoint for NEXUS TOOLX (API, MCP server, worker, DB init, seed, benchmark).

Heavy modules (FastAPI/uvicorn, MCP SDK, storage) are imported lazily inside the
command that needs them, so the installer and status commands stay lightweight.
"""

from __future__ import annotations

import argparse
import json
import sys

from core.config import get_settings
from core.logging_utils import configure_logging
from core.version import __version__


def _cmd_init_db() -> None:
    from execution.permissions.auth import ensure_default_tenant_and_bootstrap_admin
    from models.capability_profiles.defaults import seed_default_providers
    from registry.metadata.native_tools import seed_native_tools
    from registry.metadata.re_tools import seed_re_tools
    from storage.database import init_db, session_scope

    init_db()
    with session_scope() as db:
        tenant = ensure_default_tenant_and_bootstrap_admin(db)
        tools_added = seed_native_tools(db, tenant.id)
        re_seeded = seed_re_tools(db, tenant.id)
        providers_added = seed_default_providers(db, tenant.id)
    print(json.dumps({"status": "initialized", "tenant": tenant.slug, "native_tools_seeded": tools_added, "reverse_engineering_tools": re_seeded, "providers_seeded": providers_added}))


def _print_integration_report(command: str, report: dict) -> None:
    """Human-readable summary of an integration command report."""
    print(f"=== {command} — overall: {report.get('overall')} (correlation {report.get('correlation_id')}) ===")
    if "checks" in report:
        for name, check in report["checks"].items():
            print(f"  [{check.get('status')}] {name}")
        if report.get("failed_checks"):
            print(f"  failed checks: {', '.join(report['failed_checks'])}")
    if "stages" in report:
        for stage in report["stages"]:
            print(f"  [{stage['status']}] {stage['stage']} ({stage['duration_ms']} ms)"
                  + (f" — {stage.get('error') or stage.get('reason', '')}" if stage["status"] != "PASS" else ""))
        if report.get("blocked"):
            print(f"  blocked stages: {', '.join(report['blocked'])}")
        if report.get("failed_mandatory"):
            print(f"  failed mandatory stages: {', '.join(report['failed_mandatory'])}")
    if report.get("failed_checks") or report.get("failed_mandatory"):
        print("NOTE: at least one check/stage failed; run with --json for full evidence.")


def cli(argv: list[str] | None = None) -> int:
    settings = get_settings()
    configure_logging(settings.log_level)

    parser = argparse.ArgumentParser(prog="nexus-toolx", description="NEXUS TOOLX Unified Intelligence Infrastructure CLI")
    parser.add_argument("--version", action="version", version=f"nexus-toolx {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    api_p = sub.add_parser("api", help="Run the FastAPI REST Gateway and Dashboard server")
    api_p.add_argument("--host", default=settings.app_host)
    api_p.add_argument("--port", type=int, default=settings.app_port)
    api_p.add_argument("--reload", action="store_true")

    mcp_p = sub.add_parser("mcp", help="Run the official MCP Python SDK v2 server")
    mcp_p.add_argument("--transport", choices=["stdio", "streamable-http"], default=settings.mcp_transport)
    mcp_p.add_argument("--host", default=settings.mcp_host)
    mcp_p.add_argument("--port", type=int, default=settings.mcp_port)

    sub.add_parser("worker", help="Run the background job worker loop")
    sub.add_parser("init-db", help="Initialize database schema and seed verified native tools/providers")

    # Lightweight local installer, agent configuration and cloud connection commands.
    from nexus_installer.cli import INSTALLER_COMMANDS
    from nexus_installer.cli import add_parsers as add_installer_parsers
    from nexus_installer.cli import dispatch as dispatch_installer

    add_installer_parsers(sub)

    audit_p = sub.add_parser("integration-audit", help="Run the automated architecture consistency audit (mission 21 §19)")
    health_p = sub.add_parser("integration-health", help="Run the unified integration health summary (mission 21 §18)")
    itest_p = sub.add_parser("integration-test", help="Run the end-to-end integration workflow (mission 21 §17)")
    for p in (audit_p, health_p, itest_p):
        p.add_argument("--json", action="store_true", help="Emit the report as raw JSON instead of a summary")

    bench_p = sub.add_parser("benchmark", help="Run 10,000+ tool metadata registry scale benchmark")
    bench_p.add_argument("--count", type=int, default=10_500)
    bench_p.add_argument("--keep", action="store_true", help="Keep benchmark metadata records after timing")

    args = parser.parse_args(argv)

    if args.command == "api":
        import uvicorn

        uvicorn.run("api.app:app", host=args.host, port=args.port, reload=args.reload)
        return 0
    if args.command == "mcp":
        from integrations.mcp_server import run_mcp_server

        run_mcp_server(args.transport, host=args.host, port=args.port)
        return 0
    if args.command == "worker":
        _cmd_init_db()
        from workers.worker import run_worker_loop

        run_worker_loop()
        return 0
    if args.command == "init-db":
        _cmd_init_db()
        return 0
    if args.command in INSTALLER_COMMANDS:
        return dispatch_installer(args)
    if args.command in {"integration-audit", "integration-health", "integration-test"}:
        _cmd_init_db()
        from integrations.audit import (
            run_integration_audit,
            run_integration_health,
            run_integration_test,
        )

        runner = {
            "integration-audit": run_integration_audit,
            "integration-health": run_integration_health,
            "integration-test": run_integration_test,
        }[args.command]
        report = runner()
        if getattr(args, "json", False):
            print(json.dumps(report, indent=2, default=str))
        else:
            _print_integration_report(args.command, report)
        return 0 if report.get("overall") in {"PASS", "OK"} else 1
    if args.command == "benchmark":
        from scripts.benchmark_registry import run_benchmark

        result = run_benchmark(count=args.count, cleanup=not args.keep)
        print(json.dumps(result, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(cli(sys.argv[1:]))
