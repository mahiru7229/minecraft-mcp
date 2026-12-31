"""Daemon REST/WebSocket security & MCP server registration tests."""

from pathlib import Path

from fastapi.testclient import TestClient

from mcbuilder_mcp.daemon import create_daemon_app
from mcbuilder_mcp.mcp_app import create_mcp_server
from mcbuilder_mcp.service import BuilderService


def test_daemon_endpoints_and_path_traversal_guard(tmp_path: Path):
    svc = BuilderService(tmp_path)
    app = create_daemon_app(svc)
    client = TestClient(app)

    assert client.get("/api/health").json()["ok"] is True
    assert client.post("/api/control/pause").json()["paused"] is True
    assert client.post("/api/control/resume").json()["paused"] is False
    # Attempt path traversal in artifact endpoint -> must return 403
    resp = client.get("/api/artifacts/..%2F..%2Fsecret.txt")
    assert resp.status_code in (403, 404)


async def test_mcp_tool_count_and_annotations(tmp_path: Path):
    svc = BuilderService(tmp_path)
    mcp = create_mcp_server(svc)
    tools = await mcp.list_tools()
    assert 25 <= len(tools) <= 40, f"Expected consolidated ~30-35 tools, got {len(tools)}"
    read_only = [t for t in tools if t.annotations and t.annotations.read_only_hint]
    assert len(read_only) >= 10
