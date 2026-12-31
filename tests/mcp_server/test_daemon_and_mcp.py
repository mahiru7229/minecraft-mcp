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


def test_daemon_mcp_streamable_http_lifespan_and_nested_artifacts(tmp_path: Path):
    svc = BuilderService(tmp_path)
    nested_dir = svc.artifacts_dir / "placement_bp"
    nested_dir.mkdir(parents=True, exist_ok=True)
    (nested_dir / "nested.png").write_bytes(b"pngbytes")

    app = create_daemon_app(svc)
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        r_ok = client.get("/api/artifacts/placement_bp/nested.png")
        assert r_ok.status_code == 200
        assert r_ok.content == b"pngbytes"

        r_trav = client.get("/api/artifacts/placement_bp/..%2F..%2Fsecret.txt")
        assert r_trav.status_code in (403, 404)

        r_mcp = client.post(
            "/mcp-server/mcp",
            headers={"Accept": "application/json, text/event-stream"},
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "test", "version": "0.1"},
                },
            },
        )
        assert r_mcp.status_code == 200, f"Expected 200 from /mcp-server/mcp, got {r_mcp.status_code}: {r_mcp.text}"
        assert "minecraft-datapack-builder" in r_mcp.text


async def test_state_exposes_latest_diagnostics_after_test_run(tmp_path: Path):
    from mcbuilder_engine.blueprint.model import BlueprintMBP, BoundsSpec, PrimitiveSpec

    svc = BuilderService(tmp_path)
    mbp = BlueprintMBP(
        id="diag_bp",
        name="Diagnostics BP",
        bounds=BoundsSpec(width=3, height=4, depth=3),
        primitives=[
            PrimitiveSpec(op="fill", x1=0, y1=0, z1=0, x2=2, y2=0, z2=2, block="minecraft:stone_bricks"),
            PrimitiveSpec(op="set", x1=1, y1=2, z1=1, block="minecraft:sand"),  # floating -> diagnostic
        ],
    )
    svc.register_blueprint(mbp)
    mcp = create_mcp_server(svc)
    await mcp.call_tool("test_run", {"blueprint_id": "diag_bp"})

    state = svc.snapshot_state()
    assert len(state["diagnostics"]) >= 1
    app = create_daemon_app(svc)
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        r = client.get("/api/state")
        assert r.status_code == 200
        assert len(r.json()["diagnostics"]) >= 1
