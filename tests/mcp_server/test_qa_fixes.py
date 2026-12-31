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


def test_terrain_profile_ignores_tree_canopy_for_cave_voids():
    from mcbuilder_core.voxel import VoxelVolume
    from mcbuilder_engine.terrain.analysis import compute_terrain_profile

    vol = VoxelVolume(3, 12, 3, origin=(0, 60, 0))
    # Fill solid ground y=0..5 (world 60..65) with real underground cave air at ly=2 (world 62)
    for ly in range(5):
        vol.fill_local(0, ly, 0, 2, ly, 2, "minecraft:stone")
    vol.set_local(1, 2, 1, "minecraft:air")
    vol.fill_local(0, 5, 0, 2, 5, 2, "minecraft:grass_block")
    # Tree trunk + leaves canopy above air gap (ly=6..8 air under tree, ly=9..10 canopy)
    vol.set_local(1, 9, 1, "minecraft:oak_log[axis=y]")
    vol.fill_local(0, 10, 0, 2, 10, 2, "minecraft:cherry_leaves[persistent=true]")

    prof = compute_terrain_profile(vol, (1, 1), (1, 1))
    col = prof["columns"][0]
    assert col["surface_y"] == 65
    assert 62 in col["cave_ys"]
    assert not any(y in col["cave_ys"] for y in (66, 67, 68))


def test_slope_heatmap_smoothing_and_ascii_labels(tmp_path: Path):
    from PIL import Image
    from mcbuilder_engine.terrain.maps import render_slope_heatmap_png

    # Gentle stepped ramp rising +1 every 3 blocks (~18.4 deg avg -> yellow 10-25 deg band when smoothed)
    w, d = 15, 6
    hm = [64 + (x // 3) for _z in range(d) for x in range(w)]
    out_p = tmp_path / "slope_smooth.png"
    render_slope_heatmap_png(hm, w, d, out_p, smooth=True)
    img = Image.open(out_p).convert("RGB")
    assert img.width >= 500, f"Expected slope heatmap width >= 500 to avoid header clip, got {img.width}"
    colors = set(img.get_flattened_data())
    assert (245, 158, 11) in colors, "Expected smoothed yellow (10-25 deg) slope pixels"

    maps_src = Path("packages/engine/mcbuilder_engine/terrain/maps.py").read_text(encoding="utf-8")
    for bad_glyph in ("\u2191", "\u2192", "\u00b0"):
        assert bad_glyph not in maps_src, f"Found non-ASCII glyph {bad_glyph!r} in maps.py"


def test_biome_map_legend_and_lighting_sky_vs_block_distinction(tmp_path: Path):
    from PIL import Image
    from mcbuilder_core.voxel import VoxelVolume
    from mcbuilder_engine.environment.analysis import inspect_lighting, render_biome_map_png

    vol = VoxelVolume(6, 4, 4, origin=(0, 64, 0))
    vol.fill_local(0, 0, 0, 5, 0, 3, "minecraft:stone")
    # 2 custom biomes
    for lz in range(4):
        for lx in range(6):
            biome = "beyond_biomes:ancient_sakura_vale" if lx < 3 else "beyond_biomes:emerald_sea_cliffs"
            vol.biomes[(lx, 1, lz)] = biome
    # 3 distinct lighting tiles on standable y=1:
    # (1,1,1): indoor dark (bl=0, sl=0) -> red
    # (2,1,1): outdoor night risk (bl=0, sl=15) -> amber
    # (4,1,1): block-lit safe (bl=12, sl=0) -> green
    vol.block_light[(1, 1, 1)] = 0
    vol.sky_light[(1, 1, 1)] = 0
    vol.block_light[(2, 1, 1)] = 0
    vol.sky_light[(2, 1, 1)] = 15
    vol.block_light[(4, 1, 1)] = 12
    vol.sky_light[(4, 1, 1)] = 0

    biome_p = tmp_path / "biome.png"
    render_biome_map_png(vol, 1, biome_p, cell_px=10)
    b_img = Image.open(biome_p)
    assert b_img.width >= 6 * 10 + 72 + 180, f"Expected legend sidebar width, got {b_img.width}"

    light_p = tmp_path / "light.png"
    res = inspect_lighting(vol, heatmap_path=light_p)
    assert res["indoor_dark_count"] == 1
    assert res["outdoor_night_risk_count"] == 1
    assert res["dark_spawn_risk_count"] == 2
    l_img = Image.open(light_p).convert("RGB")
    colors = set(l_img.get_flattened_data())
    assert (239, 68, 68) in colors, "Expected red indoor/cave dark pixels"
    assert (245, 158, 11) in colors, "Expected amber outdoor night-risk pixels"
    assert (34, 197, 94) in colors, "Expected green block-lit safe pixels"


async def test_locate_returns_coordinates_and_optional_origin(tmp_path: Path):
    svc = BuilderService(workspace_root=tmp_path / "ws", artifacts_dir=tmp_path / "art", sandbox_dir=tmp_path / "sb")
    direct = svc.adapter.locate("biome", "minecraft:plains", x=10, y=70, z=-20)
    assert direct["coordinates"] == [10, 70, -20]
    assert direct["x"] == 10
    assert direct["y"] == 70
    assert direct["z"] == -20
    assert direct["distance_blocks"] == 0

    mcp = create_mcp_server(svc)
    raw = await mcp.call_tool(
        "worldgen_locate",
        {"kind": "biome", "target_id": "minecraft:plains", "x": 12, "y": 64, "z": -8},
    )
    data = _extract_tool_json(raw)
    assert data["coordinates"] == [12, 64, -8]
    assert data["distance_blocks"] == 0


def test_terrain_profile_canopy_edge_cases():
    from mcbuilder_core.voxel import VoxelVolume
    from mcbuilder_engine.terrain.analysis import compute_terrain_profile

    vol = VoxelVolume(4, 12, 1, origin=(0, 60, 0))
    # col 0: muddy_mangrove_roots (solid ground) must NOT be skipped
    vol.fill_local(0, 0, 0, 0, 4, 0, "minecraft:stone")
    vol.set_local(0, 5, 0, "minecraft:muddy_mangrove_roots")
    # col 1: stripped_spruce_log (structural beam) must NOT be skipped
    vol.fill_local(1, 0, 0, 1, 4, 0, "minecraft:stone")
    vol.set_local(1, 7, 0, "minecraft:stripped_spruce_log[axis=y]")
    # col 2: brown_mushroom_block canopy above air above grass_block MUST be skipped
    vol.fill_local(2, 0, 0, 2, 4, 0, "minecraft:stone")
    vol.set_local(2, 5, 0, "minecraft:grass_block")
    vol.set_local(2, 9, 0, "minecraft:brown_mushroom_block")
    # col 3: pale_hanging_moss above air above grass_block MUST be skipped
    vol.fill_local(3, 0, 0, 3, 4, 0, "minecraft:stone")
    vol.set_local(3, 5, 0, "minecraft:grass_block")
    vol.set_local(3, 8, 0, "minecraft:pale_hanging_moss")

    prof = compute_terrain_profile(vol, (0, 0), (3, 0))
    c0, c1, c2, c3 = prof["columns"]
    assert c0["surface_y"] == 65
    assert c1["surface_y"] == 67
    assert c2["surface_y"] == 65 and not any(y in c2["cave_ys"] for y in (66, 67, 68))
    assert c3["surface_y"] == 65 and not any(y in c3["cave_ys"] for y in (66, 67))


def test_placement_test_tracks_offset_and_rotated_structure(tmp_path: Path):
    from mcbuilder_core.coords import Mirror, Rotation, Vec3i
    from mcbuilder_engine.placement.evaluator import placement_test_in_sandbox
    from mcbuilder_engine.sandbox.mock_adapter import MockWorldAdapter

    class ShiftedVanillaAdapter(MockWorldAdapter):
        def place_structure(
            self,
            structure_id: str,
            x: int,
            y: int,
            z: int,
            rotation: str = "NONE",
            mirror: str = "NONE",
            dimension: str = "minecraft:overworld",
        ) -> dict[str, Any]:
            # Mimic vanilla /place structure: ignore requested rotation, rotate 180 deg, shift west/down/north
            template = self.registered_structures[structure_id]
            rot = template.transformed(Rotation.CLOCKWISE_180, Mirror.NONE)
            rot.origin = Vec3i(x=x - 14, y=y - 2, z=z - 12)
            return self.place_blocks(rot, dimension=dimension, include_air=True)

    # Asymmetric structure so CLOCKWISE_180 is unambiguously distinguishable
    mbp = BlueprintMBP(
        id="asym_tower",
        name="Asymmetric Tower",
        bounds=BoundsSpec(width=7, height=6, depth=7),
        primitives=[
            PrimitiveSpec(op="fill", x1=0, y1=0, z1=0, x2=6, y2=0, z2=6, block="minecraft:stone_bricks"),
            PrimitiveSpec(op="walls", x1=0, y1=1, z1=0, x2=6, y2=4, z2=6, block="minecraft:spruce_planks"),
            PrimitiveSpec(op="fill", x1=0, y1=5, z1=0, x2=6, y2=5, z2=6, block="minecraft:dark_oak_planks"),
            # Unique corner marker at (0, 1..4, 0) using deepslate_bricks + lantern
            PrimitiveSpec(op="fill", x1=0, y1=1, z1=0, x2=1, y2=4, z2=1, block="minecraft:deepslate_bricks"),
            PrimitiveSpec(op="set", x1=0, y1=2, z1=1, block="minecraft:lantern[hanging=false]"),
        ],
    )
    planned = mbp.compile_volume()
    adapter = ShiftedVanillaAdapter()
    adapter.registered_structures["qa:shifted"] = planned

    res = placement_test_in_sandbox(adapter, "qa:shifted", planned, (0, 64, 0), tmp_path / "out", Rotation.NONE)
    assert res["semantic_counts"]["STRUCTURE_INTACT"] >= int(planned.count_summary()["blocks"] * 0.9)
    assert res["site_visually_verified"] is True
    assert res["inferred_rotation"] == "CLOCKWISE_180"
    assert res["actual_structure_box"]["x1"] == -14
    assert res["offset_from_requested"] == [-14, -2, -12]


def test_placement_test_blocks_mode_exact_origin(tmp_path: Path):
    from mcbuilder_core.coords import Rotation
    from mcbuilder_engine.placement.evaluator import placement_test_in_sandbox
    from mcbuilder_engine.sandbox.mock_adapter import MockWorldAdapter

    planned = _make_sample_bp("blocks_hut").compile_volume()
    adapter = MockWorldAdapter()
    # Notice qa:unregistered is intentionally NOT registered — blocks mode stamps directly
    res = placement_test_in_sandbox(
        adapter,
        "qa:unregistered",
        planned,
        (0, 64, 0),
        tmp_path / "out_blocks",
        Rotation.NONE,
        placement_mode="blocks",
    )
    assert res["placement_result"]["mode"] == "blocks"
    assert res["semantic_counts"]["STRUCTURE_INTACT"] > 0
    assert res["site_visually_verified"] is True
    assert res["offset_from_requested"] == [0, 0, 0]
