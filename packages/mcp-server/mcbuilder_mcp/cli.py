"""mcbuilder CLI entrypoint (daemon, mcp stdio, sandbox, validate, render)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import uvicorn

from mcbuilder_mcp.daemon import create_daemon_app
from mcbuilder_mcp.mcp_app import create_mcp_server
from mcbuilder_mcp.service import BuilderService


def main() -> None:
    parser = argparse.ArgumentParser(prog="mcbuilder", description="Minecraft 26.2+ Datapack Builder MCP CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_daemon = sub.add_parser("daemon", help="Start persistent local loopback daemon + Workspace Event Bus")
    p_daemon.add_argument("--host", default="127.0.0.1")
    p_daemon.add_argument("--port", type=int, default=8765)
    p_daemon.add_argument("--workspace", default=".")

    p_mcp = sub.add_parser("mcp", help="Run MCP server over stdio")
    p_mcp.add_argument("--workspace", default=".")

    p_val = sub.add_parser("validate", help="Validate a datapack directory")
    p_val.add_argument("pack_path")

    args = parser.parse_args()
    if args.cmd == "daemon":
        svc = BuilderService(Path(args.workspace))
        app = create_daemon_app(svc)
        uvicorn.run(app, host=args.host, port=args.port)
    elif args.cmd == "mcp":
        svc = BuilderService(Path(args.workspace))
        mcp = create_mcp_server(svc)
        mcp.run(transport="stdio")
    elif args.cmd == "validate":
        svc = BuilderService(Path.cwd())
        print(json.dumps(svc.adapter.datapack_validate(args.pack_path), indent=2))


if __name__ == "__main__":
    main()
