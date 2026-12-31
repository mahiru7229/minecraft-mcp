"""Phase 3 tests: MBP + JigsawAssembly, 2-way NBT round-trip, CAD SVG drawings, placement, and 6 occlusion modes."""

from pathlib import Path

from mcbuilder_core.coords import Facing, Rotation
from mcbuilder_core.voxel import VoxelVolume
from mcbuilder_engine.blueprint.compiler import compile_datapack, decompile_nbt_to_mbp, read_structure_nbt, write_structure_nbt
from mcbuilder_engine.blueprint.drawings import generate_drawing_set
from mcbuilder_engine.blueprint.jigsaw import test_jigsaw_four_rotations, validate_jigsaw_assembly
from mcbuilder_engine.blueprint.model import (
    BlueprintMBP,
    BoundsSpec,
    ConnectionSpec,
    FloorSpec,
    JigsawAssembly,
    JigsawSocketSpec,
    PoolElementSpec,
    PrimitiveSpec,
    RoomSpec,
    StructureGenSpec,
    StructureSetSpec,
    TemplatePoolSpec,
)
from mcbuilder_engine.placement.evaluator import evaluate_placement_dry_run, placement_test_in_sandbox
from mcbuilder_engine.sandbox.mock_adapter import MockWorldAdapter


def _sample_watchtower() -> tuple[BlueprintMBP, JigsawAssembly]:
    mbp = BlueprintMBP(
        id="tower_base",
        name="Ashen Watchtower Base",
        bounds=BoundsSpec(width=9, height=10, depth=9),
        front_facing=Facing.SOUTH,
        floors=[
            FloorSpec(id="ground", y_min=0, y_floor=0, y_ceiling=4, purpose="entrance"),
            FloorSpec(id="upper", y_min=5, y_floor=5, y_ceiling=9, purpose="observation"),
        ],
        rooms=[
            RoomSpec(id="entry", name="Entry Hall", floor_id="ground", bounds={"x1": 1, "y1": 1, "z1": 1, "x2": 7, "y2": 4, "z2": 7}),
        ],
        connections=[
            ConnectionSpec(
                id="jig_top",
                kind="jigsaw",
                jigsaw=JigsawSocketSpec(name="ashen:top", target_pool="ashen:tower_cap", target_name="ashen:bottom", facing=Facing.UP, pos=(4, 9, 4)),
            ),
            ConnectionSpec(
                id="jig_north",
                kind="jigsaw",
                jigsaw=JigsawSocketSpec(name="ashen:door_conn", target_pool="minecraft:empty", target_name="minecraft:empty", facing=Facing.NORTH, pos=(4, 1, 0)),
            ),
        ],
        palette={
            "#": "minecraft:deepslate_bricks",
            "W": "minecraft:stone_bricks",
            "F": "minecraft:dark_oak_planks",
            "V": "minecraft:structure_void",
            "L": "minecraft:lantern[hanging=false]",
            "D": "minecraft:dark_oak_door[facing=south,half=lower,hinge=left,open=false]",
        },
        primitives=[
            PrimitiveSpec(op="fill", x1=0, y1=0, z1=0, x2=8, y2=0, z2=8, block="#"),
            PrimitiveSpec(op="walls", x1=0, y1=1, z1=0, x2=8, y2=8, z2=8, block="W"),
            PrimitiveSpec(op="fill", x1=0, y1=5, z1=0, x2=8, y2=5, z2=8, block="F"),
            PrimitiveSpec(op="set", x1=4, y1=1, z1=8, block="D"),
            PrimitiveSpec(op="set", x1=4, y1=1, z1=4, block="L"),
            PrimitiveSpec(op="set", x1=0, y1=9, z1=0, block="V"),  # explicit structure_void
        ],
        block_entities=[{"x": 2, "y": 1, "z": 2, "id": "minecraft:chest", "data": {"LootTable": "ashen:chests/tower"}}],
    )
    asm = JigsawAssembly(
        namespace="ashen",
        structure_id="watchtower",
        pools=[
            TemplatePoolSpec(id="ashen:tower_base", elements=[PoolElementSpec(piece_id="tower_base", weight=1)]),
            TemplatePoolSpec(id="ashen:tower_cap", fallback_pool="minecraft:empty", elements=[PoolElementSpec(piece_id="tower_base", weight=1)]),
        ],
        structure=StructureGenSpec(start_pool="ashen:tower_base", size=2, terrain_adaptation="beard_thin"),
        structure_set=StructureSetSpec(spacing=24, separation=8, salt=999111),
    )
    return mbp, asm


def test_nbt_roundtrip_preserves_structure_void_and_jigsaw(tmp_path: Path):
    mbp, asm = _sample_watchtower()
    pack_dir = tmp_path / "ashen_pack"
    res = compile_datapack(asm, {"tower_base": mbp}, pack_dir)
    assert res["ok"] is True
    assert (pack_dir / "pack.mcmeta").is_file()
    assert (pack_dir / "data" / "ashen" / "structure" / "tower_base.nbt").is_file()
    assert (pack_dir / "data" / "ashen" / "worldgen" / "structure_set" / "watchtower.json").is_file()
    assert (pack_dir / "data" / "ashen" / "worldgen" / "template_pool" / "tower_base.json").is_file()

    nbt_path = pack_dir / "data" / "ashen" / "structure" / "tower_base.nbt"
    vol = read_structure_nbt(nbt_path)
    assert vol.get_local(0, 9, 0).id == "minecraft:structure_void"
    assert vol.get_local(4, 9, 4).id == "minecraft:jigsaw"
    assert vol.block_entities[(2, 1, 2)].data["LootTable"] == "ashen:chests/tower"

    re_mbp = decompile_nbt_to_mbp(nbt_path, structure_id="tower_base_re")
    assert len(re_mbp.connections) == 2
    assert len(re_mbp.rooms) >= 1  # Flood-fill detected interior room!

    jv = validate_jigsaw_assembly(asm, {"tower_base": mbp})
    assert jv["valid"] is True
    rot_chk = test_jigsaw_four_rotations(mbp)
    assert rot_chk["all_rotations_ok"] is True


def test_cad_drawing_set_generation(tmp_path: Path):
    mbp, _ = _sample_watchtower()
    out = generate_drawing_set(mbp, tmp_path / "drawings")
    assert len(out["artifacts"]) >= 9
    ground_svg = Path(out["artifacts"][0]["path"]).read_text(encoding="utf-8")
    upper_svg = Path(out["artifacts"][1]["path"]).read_text(encoding="utf-8")
    assert "FLOOR PLAN" in ground_svg and "Entry Hall" in ground_svg and "minecraft:empty" in ground_svg
    assert "FLOOR PLAN" in upper_svg and "ashen:tower_cap" in upper_svg


def test_placement_dry_run_sandbox_and_6_occlusion_modes(tmp_path: Path):
    mbp, _ = _sample_watchtower()
    vol = mbp.compile_volume()
    adapter = MockWorldAdapter()
    adapter.registered_structures["ashen:watchtower"] = vol

    # Populate forested occlusion directly in front of placement site
    from mcbuilder_core.coords import BoundingBox
    adapter.sandbox_ensure_chunks(BoundingBox(x1=-10, y1=58, z1=-10, x2=25, y2=85, z2=25))
    tree_vol = VoxelVolume(12, 12, 12, origin=(0, 65, 11))
    tree_vol.fill_local(0, 0, 0, 11, 11, 5, "minecraft:oak_leaves[persistent=true]")
    adapter.place_blocks(tree_vol)

    terrain_box = BoundingBox(x1=-4, y1=58, z1=-4, x2=20, y2=85, z2=20)
    terrain, _ = adapter.read_region(terrain_box)
    dry = evaluate_placement_dry_run(vol, terrain, (0, 65, 0), Rotation.NONE)
    assert dry["authorized_mutation"] is False
    assert dry["elapsed_ms"] < 500.0

    sb_res = placement_test_in_sandbox(adapter, "ashen:watchtower", vol, (0, 65, 0), out_dir=tmp_path / "placement")
    assert sb_res["semantic_counts"]["STRUCTURE_INTACT"] > 0
    assert len(sb_res["artifacts"]) == 8  # raw, ghost/foliage, front_clip, diorama, 4 interface sections
    assert sb_res["site_visually_verified"] is True
