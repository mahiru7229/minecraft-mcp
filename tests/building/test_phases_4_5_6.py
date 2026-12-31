"""Phase 4-6 tests: building ops, 10 kernel components (8 transforms), history/rollback, validation, export, reference, DAG, repair."""

from pathlib import Path

from mcbuilder_core.coords import Facing
from mcbuilder_core.voxel import VoxelVolume
from mcbuilder_engine.blueprint.model import (
    BlueprintMBP,
    BoundsSpec,
    ComponentRefSpec,
    JigsawAssembly,
    PoolElementSpec,
    StructureGenSpec,
    TemplatePoolSpec,
)
from mcbuilder_engine.building.ops import apply_single_op, build_apply_ops, weather_to_processor_list
from mcbuilder_engine.components.library import build_kernel_registry, inspect_component, validate_component_8_transforms
from mcbuilder_engine.dependency.graph import BuildDependencyGraph
from mcbuilder_engine.history.store import HistoryStore, compute_build_diff
from mcbuilder_engine.materials.catalog import MaterialCatalog
from mcbuilder_engine.reference.pipeline import ReferenceBrief, RegionConfidence, ScaleAnchor, SemanticMaterialSpec, compose_side_by_side_comparison, generate_draft_mbp_from_brief, match_semantic_materials
from mcbuilder_engine.repair.loop import run_bounded_auto_repair
from mcbuilder_engine.sandbox.mock_adapter import DEFAULT_BLOCK_REGISTRY, MockWorldAdapter
from mcbuilder_engine.validation.suite import export_verified_datapack, run_validation_suites


def test_building_ops_extensions_and_sandbox_readback():
    vol = VoxelVolume(12, 10, 12)
    res = build_apply_ops(
        vol,
        [
            {"op": "walls", "x1": 1, "y1": 1, "z1": 1, "x2": 9, "y2": 5, "z2": 9, "block": "minecraft:stone_bricks"},
            {"op": "outline", "x1": 1, "y1": 1, "z1": 1, "x2": 9, "y2": 5, "z2": 9, "block": "minecraft:deepslate_bricks"},
            {"op": "curve", "p0": [1, 5, 5], "p1": [5, 9, 5], "p2": [9, 5, 5], "block": "minecraft:dark_oak_planks"},
            {"op": "extend_to_ground", "x": 1, "y": 5, "z": 1, "min_y": 0, "block": "minecraft:deepslate_bricks"},
            {"op": "paint_noise", "seed": 7, "selection": {"type": "cuboid", "x1": 2, "y1": 1, "z1": 1, "x2": 8, "y2": 4, "z2": 1}, "mask": {"type": "only_replace", "blocks": ["stone_bricks"]}, "palette": [{"block": "minecraft:stone_bricks", "weight": 0.7}, {"block": "minecraft:cracked_stone_bricks", "weight": 0.3}]},
            {"op": "set_block_entity", "x": 5, "y": 2, "z": 5, "id": "minecraft:chest", "block": "minecraft:chest[facing=south]", "data": {"LootTable": "test:loot"}},
            {"op": "place_entity", "x": 3.5, "y": 2.0, "z": 3.5, "id": "minecraft:armor_stand"},
            {"op": "fill", "x1": 0, "y1": 0, "z1": 0, "x2": 0, "y2": 0, "z2": 0, "block": "minecraft:structure_void"},
        ],
        target="blueprint",
    )
    assert res["verification_state"] == "executed"
    out_vol: VoxelVolume = res["volume"]
    assert out_vol.get_local(0, 0, 0).id == "minecraft:structure_void"
    assert (5, 2, 5) in out_vol.block_entities
    assert len(out_vol.entities) == 1

    adapter = MockWorldAdapter()
    sb = build_apply_ops(out_vol, [{"op": "set_block_state", "x": 2, "y": 0, "z": 2, "block": "minecraft:deepslate_bricks"}], target="sandbox", adapter=adapter)
    assert sb["verification_state"] == "validated" and sb["readback_mismatches"] == 0

    proc = weather_to_processor_list("ashen:decay", "minecraft:stone_bricks", "minecraft:cracked_stone_bricks", 0.2)
    assert proc["rules"][0]["processor_type"] == "minecraft:rule"


def test_all_10_kernel_components_pass_8_transforms(tmp_path: Path):
    reg = build_kernel_registry()
    assert len(reg) == 10
    for cid, spec in reg.items():
        info = inspect_component(spec, out_dir=tmp_path)
        assert info["validation"]["all_8_transforms_ok"] is True, f"Component {cid} failed 8-transform QA"
        assert Path(info["preview_path"]).is_file()


def test_history_diff_undo_redo_snapshot():
    store = HistoryStore()
    v0 = VoxelVolume(5, 5, 5)
    store.create_snapshot("base", v0)
    v1 = v0.copy()
    apply_single_op(v1, {"op": "fill", "x1": 0, "y1": 0, "z1": 0, "x2": 2, "y2": 0, "z2": 2, "block": "minecraft:stone_bricks"})
    store.push_undo("floor", v0)
    assert compute_build_diff(v0, v1)["added"] == 9
    _, undone = store.undo(v1)
    assert compute_build_diff(v0, undone)["total_changed"] == 0
    _, redone = store.redo(undone)
    assert compute_build_diff(v0, redone)["added"] == 9


def test_phase5_validation_export_and_phase6_reference_dag_repair(tmp_path: Path):
    cat = MaterialCatalog(DEFAULT_BLOCK_REGISTRY)
    mbp = BlueprintMBP(
        id="empty_found",
        bounds=BoundsSpec(width=7, height=6, depth=7),
        components=[
            ComponentRefSpec(id="foundation", type="foundation", required=True),
            ComponentRefSpec(id="walls", type="walls", depends_on=["foundation"]),
            ComponentRefSpec(id="roof", type="roof", depends_on=["walls"]),
        ],
    )
    # Missing foundation at Y=0 -> bounded auto-repair fixes it cleanly!
    rep = run_bounded_auto_repair(mbp, cat, max_iterations=3)
    assert rep["converged"] is True and rep["iterations_run"] >= 1
    fixed: BlueprintMBP = rep["blueprint"]

    asm = JigsawAssembly(
        namespace="demo",
        structure_id="demo_hut",
        pools=[TemplatePoolSpec(id="demo:hut", elements=[PoolElementSpec(piece_id="empty_found")])],
        structure=StructureGenSpec(start_pool="demo:hut"),
    )
    exp = export_verified_datapack(asm, {"empty_found": fixed}, tmp_path / "export", rep["final_report"], approved=True, require_approval=True)
    assert exp["ok"] is True and Path(exp["zip_path"]).is_file()

    # Dependency graph blocks deleting foundation without authorization
    dag = BuildDependencyGraph(fixed)
    assert dag.construction_order() == ["foundation", "walls", "roof"]
    assert not dag.can_delete("foundation", authorized=False)
    assert dag.can_delete("foundation", authorized=True)

    # Phase 6 Reference Image pipeline
    brief = ReferenceBrief(
        id="ref_tower",
        scale_mode="gameplay_scale",
        scale_anchor=ScaleAnchor(feature="main_door", blocks=2),
        estimated_bounds={"width": 9, "height": 14, "depth": 9},
        semantic_materials=[SemanticMaterialSpec(role="roof_primary", description="dark wood", candidate_block_id="minecraft:white_concrete")],
        regions=[RegionConfidence(id="front_facade", confidence="observed")],
    )
    mat = match_semantic_materials(brief, cat)
    assert len(mat["warnings"]) == 1  # concrete missing stairs/slab!
    draft = generate_draft_mbp_from_brief(brief, cat)
    assert draft.confidence["rear_facade"] == "synthesized"
    comp = compose_side_by_side_comparison(None, draft.compile_volume(), brief, tmp_path / "ref_compare.png")
    assert Path(comp["output_path"]).is_file()
