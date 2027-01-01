"""mcbuilder CLI entrypoint (daemon, mcp stdio, sandbox, validate, render)."""

from __future__ import annotations

import argparse
import atexit
import json
import os
from pathlib import Path

import uvicorn

from mcbuilder_mcp.daemon import create_daemon_app
from mcbuilder_mcp.mcp_app import create_mcp_server
from mcbuilder_mcp.service import BuilderService


def _add_runtime_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--workspace", default=".")
    parser.add_argument("--java", default=os.environ.get("MCBUILDER_JAVA", "java"))
    parser.add_argument("--sandbox-dir", default=os.environ.get("MCBUILDER_SANDBOX_DIR"))
    parser.add_argument("--bridge-jar", default=os.environ.get("MCBUILDER_BRIDGE_JAR"))
    parser.add_argument("--artifacts-dir", default=os.environ.get("MCBUILDER_ARTIFACTS_DIR"))
    parser.add_argument("--texture-jar", default=os.environ.get("MCBUILDER_TEXTURE_JAR"))
    parser.add_argument("--mc-version", default=os.environ.get("MCBUILDER_MC_VERSION"))


def _build_service(args: argparse.Namespace) -> BuilderService:
    svc = BuilderService(
        workspace_root=Path(args.workspace),
        artifacts_dir=Path(args.artifacts_dir) if args.artifacts_dir else None,
        sandbox_dir=Path(args.sandbox_dir) if args.sandbox_dir else None,
        bridge_jar=Path(args.bridge_jar) if args.bridge_jar else None,
        java_bin=args.java,
        texture_jar=Path(args.texture_jar) if args.texture_jar else None,
        mc_version=args.mc_version,
    )
    atexit.register(svc.shutdown)
    return svc


def main() -> None:
    parser = argparse.ArgumentParser(prog="mcbuilder", description="Minecraft 26.2-26.4.1 Datapack Builder MCP CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_daemon = sub.add_parser("daemon", help="Start persistent local loopback daemon + Workspace Event Bus")
    p_daemon.add_argument("--host", default="127.0.0.1")
    p_daemon.add_argument("--port", type=int, default=8765)
    _add_runtime_args(p_daemon)

    p_mcp = sub.add_parser("mcp", help="Run MCP server over stdio")
    _add_runtime_args(p_mcp)

    p_val = sub.add_parser("validate", help="Validate a datapack directory")
    p_val.add_argument("pack_path")

    args = parser.parse_args()
    if args.cmd == "daemon":
        svc = _build_service(args)
        app = create_daemon_app(svc)
        try:
            uvicorn.run(app, host=args.host, port=args.port)
        finally:
            svc.shutdown()
    elif args.cmd == "mcp":
        svc = _build_service(args)
        mcp = create_mcp_server(svc)
        try:
            mcp.run(transport="stdio")
        finally:
            svc.shutdown()
    elif args.cmd == "validate":
        svc = BuilderService(Path.cwd())
        print(json.dumps(svc.adapter.datapack_validate(args.pack_path), indent=2))


if __name__ == "__main__":
    main()
