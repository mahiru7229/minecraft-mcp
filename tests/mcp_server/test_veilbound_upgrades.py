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
