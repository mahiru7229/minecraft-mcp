"""TDD regression tests for QA report bugs (Tasks 1, 3, and 4)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from mcbuilder_core.security import PathAllowlistError
from mcbuilder_engine.blueprint.model import BlueprintMBP, BoundsSpec, PrimitiveSpec
from mcbuilder_mcp.mcp_app import create_mcp_server
from mcbuilder_mcp.service import BuilderService


def _make_sample_bp(bp_id: str = "qa_hut") -> BlueprintMBP:
    return BlueprintMBP(
        id=bp_id,
        name="QA Hut",
        bounds=BoundsSpec(width=5, height=5, depth=5),
        primitives=[
            PrimitiveSpec(op="fill", x1=0, y1=0, z1=0, x2=4, y2=0, z2=4, block="minecraft:stone_bricks"),
            PrimitiveSpec(op="walls", x1=0, y1=1, z1=0, x2=4, y2=3, z2=4, block="minecraft:spruce_planks"),
            PrimitiveSpec(op="fill", x1=0, y1=4, z1=0, x2=4, y2=4, z2=4, block="minecraft:dark_oak_planks"),
            PrimitiveSpec(op="set", x1=2, y1=1, z1=4, block="minecraft:air"),
            PrimitiveSpec(op="set", x1=2, y1=2, z1=4, block="minecraft:air"),
        ],
    )


def _extract_tool_json(result: Any) -> dict[str, Any]:
    if isinstance(result, dict):
        return result
    if isinstance(result, tuple) and len(result) == 2 and isinstance(result[1], dict):
        return result[1]
    if hasattr(result, "structured_content") and isinstance(result.structured_content, dict):
        return result.structured_content
    items = result[0] if isinstance(result, tuple) else getattr(result, "content", result)
    for item in items:
        text = getattr(item, "text", None)
        if text:
            return json.loads(text)
    raise AssertionError(f"Could not extract JSON payload from tool result: {result!r}")


async def test_mcp_placement_test_in_sandbox_no_shadowing_and_nested_urls(tmp_path: Path):
    svc = BuilderService(workspace_root=tmp_path / "ws", artifacts_dir=tmp_path / "art", sandbox_dir=tmp_path / "sb")
    mbp = _make_sample_bp("qa_hut")
    svc.register_blueprint(mbp)
    svc.adapter.registered_structures["qa:hut"] = svc.get_blueprint_volume("qa_hut")
    mcp = create_mcp_server(svc)

    raw = await mcp.call_tool(
        "placement_test_in_sandbox",
        {"blueprint_id": "qa_hut", "structure_id": "qa:hut", "x": 0, "y": 64, "z": 0},
    )
    data = _extract_tool_json(raw)
    assert "site_visually_verified" in data
    assert data["artifacts"], "Expected occlusion mitigation artifacts"
    for a in data["artifacts"]:
        assert a["url"].startswith("/api/artifacts/placement_qa_hut/"), f"Expected nested URL, got {a['url']}"


async def test_mcp_drawings_nested_artifact_urls(tmp_path: Path):
    svc = BuilderService(workspace_root=tmp_path / "ws", artifacts_dir=tmp_path / "art", sandbox_dir=tmp_path / "sb")
    svc.register_blueprint(_make_sample_bp("qa_hut"))
    mcp = create_mcp_server(svc)

    raw = await mcp.call_tool("blueprint_render_drawings", {"blueprint_id": "qa_hut"})
    data = _extract_tool_json(raw)
    assert data["artifacts"], "Expected CAD drawing artifacts"
    for a in data["artifacts"]:
        assert a["url"].startswith("/api/artifacts/drawings_qa_hut/"), f"Expected nested URL, got {a['url']}"


def test_safe_path_resolves_relative_to_workspace_from_other_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    ws = tmp_path / "ws"
    dp = ws / "datapack-terrain"
    dp.mkdir(parents=True)
    other = tmp_path / "other_cwd"
    other.mkdir()
    monkeypatch.chdir(other)

    svc = BuilderService(workspace_root=ws, artifacts_dir=tmp_path / "art", sandbox_dir=tmp_path / "sb")
    assert svc.safe_path("datapack-terrain") == dp.resolve()
    with pytest.raises(PathAllowlistError):
        svc.safe_path("../outside")
