"""TDD tests for Veilbound 26.4.1 upgrades (synthetic palette, NBT BE/entities, multi-pack, codec logs, multi-dim, gameplay tools, full registries)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from mcbuilder_core.block_state import BlockState
from mcbuilder_core.security import PathAllowlistError
from mcbuilder_engine.blueprint.compiler import compile_datapack, decompile_nbt_to_mbp, read_structure_nbt
from mcbuilder_engine.blueprint.model import (
    BlueprintMBP,
    BoundsSpec,
    JigsawAssembly,
    PoolElementSpec,
    PrimitiveSpec,
    StructureGenSpec,
    StructureSetSpec,
    TemplatePoolSpec,
)
from mcbuilder_engine.visualization.palette import BIOME_COLORS, CLEAN_ROOM_COLORS, get_block_color
from mcbuilder_mcp.mcp_app import create_mcp_server
from mcbuilder_mcp.service import BuilderService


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


def test_synthetic_palette_covers_2641_blocks_and_biomes():
    required_blocks = [
        "minecraft:pale_oak_planks",
        "minecraft:pale_oak_log",
        "minecraft:pale_oak_leaves",
        "minecraft:creaking_heart",
        "minecraft:resin_bricks",
        "minecraft:sulfur",
        "minecraft:sulfur_bricks",
        "minecraft:potent_sulfur",
        "minecraft:sulfur_spike",
        "minecraft:cinnabar",
        "minecraft:cinnabar_bricks",
        "minecraft:poplar_planks",
        "minecraft:poplar_log",
        "minecraft:orange_poplar_leaves",
        "minecraft:calcite",
        "minecraft:calcite_pillar",
        "minecraft:polished_calcite",
        "minecraft:polished_calcite_bricks",
        "minecraft:packed_ice_bricks",
        "minecraft:chiseled_packed_ice",
        "minecraft:snow_bricks",
        "minecraft:brittle_ice",
        "minecraft:icicle",
        "minecraft:ice_crystal",
        "minecraft:chiseled_soulshale",
    ]
    for bid in required_blocks:
        assert bid in CLEAN_ROOM_COLORS, f"Missing synthetic color for {bid}"

    # Derivative lookup in synthetic mode must inherit family color
    assert get_block_color(BlockState(id="minecraft:pale_oak_stairs")) == CLEAN_ROOM_COLORS["minecraft:pale_oak_planks"]
    assert get_block_color(BlockState(id="minecraft:sulfur_brick_wall")) == CLEAN_ROOM_COLORS["minecraft:sulfur_bricks"]

    for biome_id in ("minecraft:pale_garden", "minecraft:dappled_forest", "minecraft:ice_caves", "minecraft:sulfur_caves"):
        assert biome_id in BIOME_COLORS, f"Missing synthetic biome color for {biome_id}"


async def test_nbt_roundtrip_and_build_ops_preserve_2641_block_entities_and_entities(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    svc = BuilderService(workspace_root=ws, artifacts_dir=tmp_path / "art", sandbox_dir=tmp_path / "sb", mc_version="26.4.1")
    mbp = BlueprintMBP(
        id="vault_room",
        bounds=BoundsSpec(width=7, height=5, depth=7),
        primitives=[PrimitiveSpec(op="fill", x1=0, y1=0, z1=0, x2=6, y2=0, z2=6, block="minecraft:packed_ice_bricks")],
    )
    svc.register_blueprint(mbp)
    mcp = create_mcp_server(svc)

    ops = [
        {
            "op": "set_block_entity",
            "x": 1, "y": 1, "z": 1,
            "block": "minecraft:vault[facing=north,ominous=false,vault_state=inactive]",
            "id": "minecraft:vault",
            "data": {"config": {"loot_table": "veilbound:chests/ice_vault"}, "shared_data": {"display_item": {"id": "minecraft:diamond"}}},
        },
        {
            "op": "set_block_entity",
            "x": 2, "y": 1, "z": 1,
            "block": "minecraft:trial_spawner[ominous=false,trial_spawner_state=waiting_for_players]",
            "id": "minecraft:trial_spawner",
            "data": {"normal_config": {"spawn_potentials": []}},
        },
        {
            "op": "set_block_entity",
            "x": 3, "y": 1, "z": 0,
            "block": "minecraft:jigsaw[orientation=north_up]",
            "id": "minecraft:jigsaw",
            "data": {
                "name": "veilbound:gate",
                "pool": "veilbound:halls",
                "target": "veilbound:gate",
                "final_state": "minecraft:packed_ice_bricks",
                "joint": "aligned",
                "selection_priority": 5,
                "placement_priority": 3,
            },
        },
        {
            "op": "set_block_entity",
            "x": 4, "y": 1, "z": 1,
            "block": "minecraft:chest[facing=south]",
            "id": "minecraft:chest",
            "data": {"LootTable": "veilbound:chests/supply"},
        },
        {
            "op": "set_block_entity",
            "x": 5, "y": 1, "z": 1,
            "block": "minecraft:barrel[facing=up]",
            "id": "minecraft:barrel",
            "data": {"LootTable": "veilbound:chests/barrel"},
        },
        {"op": "place", "x": 3, "y": 1, "z": 4, "block": "minecraft:end_portal_frame[eye=true,facing=south]"},
        {"op": "place_entity", "x": 1.5, "y": 2.0, "z": 1.5, "id": "minecraft:item_display", "rotation": [90.0, 0.0], "data": {"billboard": "center"}},
        {"op": "place_entity", "x": 2.5, "y": 2.0, "z": 1.5, "id": "minecraft:block_display", "data": {"block_state": {"Name": "minecraft:ice_crystal"}}},
        {"op": "place_entity", "x": 3.5, "y": 2.0, "z": 1.5, "id": "minecraft:marker", "data": {"data": {"role": "boss_spawn"}}},
        {"op": "place_entity", "x": 4.5, "y": 2.0, "z": 1.5, "id": "minecraft:item_frame", "data": {"Facing": 2}},
    ]
    await mcp.call_tool("build_apply_ops_tool", {"blueprint_id": "vault_room", "ops": ops, "target": "blueprint"})

    asm = {
        "namespace": "veilbound",
        "structure_id": "vault_room",
        "pools": [{"id": "veilbound:vault_room", "elements": [{"piece_id": "vault_room", "weight": 1}]}],
        "structure": {"start_pool": "veilbound:vault_room"},
        "structure_set": {"spacing": 24, "separation": 8, "salt": 9991},
    }
    out_dir = ws / "compiled"
    await mcp.call_tool("blueprint_compile_nbt", {"assembly_data": asm, "out_dir": str(out_dir), "mc_version": "26.4.1"})

    nbt_path = out_dir / "data" / "veilbound" / "structure" / "vault_room.nbt"
    vol = read_structure_nbt(nbt_path)
    assert vol.block_entities[(1, 1, 1)].id == "minecraft:vault"
    assert vol.block_entities[(1, 1, 1)].data["config"]["loot_table"] == "veilbound:chests/ice_vault"
    assert vol.block_entities[(2, 1, 1)].id == "minecraft:trial_spawner"
    assert vol.block_entities[(3, 1, 0)].data["selection_priority"] == 5
    assert vol.block_entities[(3, 1, 0)].data["placement_priority"] == 3
    assert vol.block_entities[(4, 1, 1)].data["LootTable"] == "veilbound:chests/supply"
    assert vol.block_entities[(5, 1, 1)].data["LootTable"] == "veilbound:chests/barrel"
    assert str(vol.get_local(3, 1, 4)) == "minecraft:end_portal_frame[eye=true,facing=south]"

    ent_ids = {e.id for e in vol.entities}
    assert {"minecraft:item_display", "minecraft:block_display", "minecraft:marker", "minecraft:item_frame"}.issubset(ent_ids)

    dec = decompile_nbt_to_mbp(nbt_path, structure_id="vault_room_dec")
    jigs = [c.jigsaw for c in dec.connections if c.kind == "jigsaw" and c.jigsaw is not None]
    assert len(jigs) == 1 and jigs[0].selection_priority == 5 and jigs[0].placement_priority == 3
    assert len(dec.entities) == 4


def test_expand_datapack_paths_supports_container_dir_and_globs(tmp_path: Path):
    import pytest

    ws = tmp_path / "ws"
    p1 = ws / "packs" / "veilbound_worldgen"
    p2 = ws / "packs" / "veilbound_mobs"
    other = ws / "packs" / "not_a_pack"
    p1.mkdir(parents=True)
    p2.mkdir(parents=True)
    other.mkdir(parents=True)
    (p1 / "pack.mcmeta").write_text('{"pack":{"description":"wg","min_format":[129,0],"max_format":[129,0]}}', encoding="utf-8")
    (p2 / "pack.mcmeta").write_text('{"pack":{"description":"mobs","min_format":[129,0],"max_format":[129,0]}}', encoding="utf-8")
    (other / "readme.txt").write_text("ignore", encoding="utf-8")

    svc = BuilderService(workspace_root=ws, artifacts_dir=tmp_path / "art", sandbox_dir=tmp_path / "sb", mc_version="26.4.1")
    assert svc.expand_datapack_paths(["packs"]) == [p2.resolve(), p1.resolve()]
    assert svc.expand_datapack_paths(["packs/veilbound_*"]) == [p2.resolve(), p1.resolve()]
    with pytest.raises(PathAllowlistError):
        svc.expand_datapack_paths(["../outside"])


def test_extract_datapack_load_errors_parses_codec_and_file_paths():
    from mcbuilder_engine.sandbox.server_manager import parse_datapack_load_errors

    sample_log = "\n".join(
        [
            "[12:00:01] [main/INFO]: Found new data pack file/veilbound_worldgen, loading it automatically",
            "[12:00:02] [Worker-Main-1/ERROR]: Couldn't parse element veilbound:loot_table/broken_codec",
            "com.google.gson.JsonParseException: No key pools in MapLike[{}]",
            "[12:00:03] [main/ERROR]: Failed to load function veilbound:tick_ai",
            "java.lang.IllegalArgumentException: Whilst parsing command on line 4: Unknown block 'minecraft:nope'",
            "[12:00:04] [main/WARN]: Parsing error loading recipe veilbound:ice_blade: Missing result",
        ]
    )
    errs = parse_datapack_load_errors(sample_log)
    assert len(errs) >= 3
    joined = json.dumps(errs)
    assert "broken_codec" in joined
    assert "No key pools" in joined
    assert "veilbound:tick_ai" in joined
    assert "ice_blade" in joined

    registry_loader_log = "\n".join(
        [
            "[17:16:42] [Worker-Main-7/ERROR]: Registry loading errors:",
            "> Errors in registry minecraft:loot_table:",
            ">> Errors in element veilbound_test:broken_codec:",
            "java.lang.IllegalStateException: Failed to parse veilbound_test:broken_codec from pack file/veilbound_gameplay",
            "\tat knot//net.minecraft.resources.RegistryLoadTask$PendingRegistration.loadFromResource(RegistryLoadTask.java:112)",
            'Caused by: java.lang.IllegalStateException: Not a json array: "not_a_list"',
            "\tat knot//com.mojang.serialization.DataResult$Error.getOrThrow(DataResult.java:287)",
            "",
            "[17:16:42] [main/WARN]: Failed to load datapacks, can't proceed with server load.",
        ]
    )
    reg_errs = parse_datapack_load_errors(registry_loader_log)
    assert reg_errs
    first = reg_errs[0]
    assert first["registry"] == "minecraft:loot_table"
    assert first["file"] == "veilbound_test:broken_codec"
    assert first["pack"] == "file/veilbound_gameplay"
    assert 'Not a json array: "not_a_list"' in first["message"]


async def test_multidim_tools_and_new_gameplay_mcp_tools(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    svc = BuilderService(workspace_root=ws, artifacts_dir=tmp_path / "art", sandbox_dir=tmp_path / "sb", mc_version="26.4.1")
    mcp = create_mcp_server(svc)
    tool_names = {t.name for t in await mcp.list_tools()}
    assert "sandbox_run_command" in tool_names
    assert "sandbox_inspect_entities" in tool_names
    assert len(tool_names) == 37

    run_res = _extract_tool_json(
        await mcp.call_tool("sandbox_run_command", {"commands": ["say hi"], "tick_steps": 20, "dimension": "veilbound:aether"})
    )
    assert run_res["ticks_simulated"] == 20
    assert run_res["tps_avg"] > 0

    ent_res = _extract_tool_json(
        await mcp.call_tool("sandbox_inspect_entities", {"dimension": "veilbound:aether", "center": [0, 64, 0], "radius": 32.0})
    )
    assert ent_res["dimension"] == "veilbound:aether"
    assert "entities" in ent_res

    loc_res = _extract_tool_json(
        await mcp.call_tool("worldgen_locate", {"kind": "biome", "target_id": "minecraft:ice_caves", "dimension": "veilbound:aether"})
    )
    assert loc_res["dimension"] == "veilbound:aether"

    # Ensure chunks & test terrain_analyze + biome_inspect_and_test + live region render_view_set cutaway
    await mcp.call_tool("sandbox_ensure_chunks", {"x1": 0, "z1": 0, "x2": 16, "z2": 16, "dimension": "veilbound:aether"})
    ta_res = _extract_tool_json(
        await mcp.call_tool("terrain_analyze", {"x1": 0, "z1": 0, "x2": 8, "z2": 8, "dimension": "veilbound:aether"})
    )
    assert "summary" in ta_res
    bi_res = _extract_tool_json(
        await mcp.call_tool("biome_inspect_and_test", {"x1": 0, "y1": 60, "z1": 0, "x2": 8, "y2": 72, "z2": 8, "dimension": "veilbound:aether"})
    )
    assert bi_res["artifacts"]
    rv_res = _extract_tool_json(
        await mcp.call_tool(
            "render_view_set",
            {"dimension": "veilbound:aether", "region": [0, 56, 0, 8, 72, 8], "min_y": 60, "max_y": 68, "views": ["iso_se"]},
        )
    )
    assert rv_res["artifacts"] and Path(rv_res["artifacts"][0]["path"]).is_file()

    # Expanded registry categories
    for cat in ("entities", "items", "enchantments", "tags", "loot_tables", "sounds", "particles"):
        reg = _extract_tool_json(await mcp.call_tool("registry_query", {"category": cat}))
        assert reg["count"] >= 1, f"Expected non-empty registry for {cat}"
