"""Live headless Minecraft 26.2 & 26.4.1 + Fabric 0.20.1 + mcbuilder-bridge E2E integration tests + benchmarks."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from mcbuilder_core.coords import BoundingBox, Facing, Rotation
from mcbuilder_core.versions import get_version_profile
from mcbuilder_core.voxel import VoxelVolume
from mcbuilder_engine.blueprint.compiler import compile_datapack
from mcbuilder_engine.blueprint.drawings import generate_drawing_set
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
from mcbuilder_engine.environment.analysis import inspect_biomes_at_y, inspect_lighting
from mcbuilder_engine.materials.catalog import MaterialCatalog
from mcbuilder_engine.placement.evaluator import compute_semantic_voxel_diff, evaluate_placement_dry_run, placement_test_in_sandbox, render_occlusion_mitigation_suite
from mcbuilder_engine.sandbox.mock_adapter import save_registry_cache
from mcbuilder_engine.sandbox.server_manager import SandboxServerManager
from mcbuilder_engine.terrain.analysis import analyze_terrain_summary
from mcbuilder_engine.validation.suite import export_verified_datapack, run_validation_suites

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNTIME_SANDBOX = REPO_ROOT / ".runtime" / "sandbox"
BRIDGE_JAR = REPO_ROOT / "packages" / "fabric-bridge" / "build" / "libs" / "mcbuilder-bridge-0.1.0.jar"


def _build_watchtower_project() -> tuple[BlueprintMBP, JigsawAssembly]:
    mbp = BlueprintMBP(
        id="watchtower_base",
        name="Ashen Watchtower Live Test",
        bounds=BoundsSpec(width=9, height=11, depth=9),
        front_facing=Facing.SOUTH,
        floors=[
            FloorSpec(id="ground", y_min=0, y_floor=0, y_ceiling=4, purpose="entrance"),
            FloorSpec(id="upper", y_min=5, y_floor=5, y_ceiling=10, purpose="observation"),
        ],
        rooms=[
            RoomSpec(id="hall", name="Guard Hall", floor_id="ground", bounds={"x1": 1, "y1": 1, "z1": 1, "x2": 7, "y2": 4, "z2": 7}),
        ],
        connections=[
            ConnectionSpec(
                id="jig_north",
                kind="jigsaw",
                jigsaw=JigsawSocketSpec(
                    name="ashen:entry",
                    target_pool="minecraft:empty",
                    target_name="minecraft:empty",
                    facing=Facing.NORTH,
                    pos=(4, 1, 0),
                ),
            )
        ],
        palette={
            "#": "minecraft:deepslate_bricks",
            "W": "minecraft:stone_bricks",
            "F": "minecraft:dark_oak_planks",
            "L": "minecraft:lantern[hanging=false]",
            "S": "minecraft:deepslate_brick_stairs[facing=north,half=bottom,shape=straight]",
        },
        primitives=[
            PrimitiveSpec(op="fill", x1=0, y1=0, z1=0, x2=8, y2=0, z2=8, block="#"),
            PrimitiveSpec(op="walls", x1=0, y1=1, z1=0, x2=8, y2=9, z2=8, block="W"),
            PrimitiveSpec(op="fill", x1=0, y1=5, z1=0, x2=8, y2=5, z2=8, block="F"),
            PrimitiveSpec(op="set", x1=4, y1=1, z1=8, block="minecraft:air"),
            PrimitiveSpec(op="set", x1=4, y1=2, z1=8, block="minecraft:air"),
            PrimitiveSpec(op="set", x1=4, y1=1, z1=4, block="L"),
            PrimitiveSpec(op="set", x1=2, y1=1, z1=6, block="S"),
        ],
    )
    asm = JigsawAssembly(
        namespace="ashen",
        structure_id="watchtower",
        pools=[TemplatePoolSpec(id="ashen:tower_base", elements=[PoolElementSpec(piece_id="watchtower_base", weight=1)])],
        structure=StructureGenSpec(start_pool="ashen:tower_base", size=2, terrain_adaptation="beard_thin"),
        structure_set=StructureSetSpec(spacing=24, separation=8, salt=771234),
    )
    return mbp, asm


def _run_live_mc_e2e(tmp_path: Path, mc_version: str, bridge_port: int, mc_port: int) -> None:
    assert BRIDGE_JAR.is_file(), f"Missing built bridge jar: {BRIDGE_JAR}"
    profile = get_version_profile(mc_version)
    java_bin = os.environ.get("MCBUILDER_JAVA", "java")
    tag = f"LIVE MC {mc_version}"
    mgr = SandboxServerManager(
        runtime_dir=RUNTIME_SANDBOX,
        bridge_jar=BRIDGE_JAR,
        port=bridge_port,
        mc_port=mc_port,
        seed=4209,
        java_bin=java_bin,
        mc_version=mc_version,
    )
    try:
        # 1. Start from a clean world, compile datapack, and install before starting JVM
        import shutil
        wdir = mgr.server_dir / "world"
        if wdir.exists():
            shutil.rmtree(wdir)
        mbp, asm = _build_watchtower_project()
        pack_dir = tmp_path / f"ashen_watchtower_pack_{mc_version}"
        compile_datapack(
            asm,
            {"watchtower_base": mbp},
            pack_dir,
            pack_format=profile.pack_format,
            data_version=profile.data_version,
            mc_version=mc_version,
        )
        mgr.install_datapack(pack_dir)

        mgr.start(wait_seconds=240)
        adapter = mgr.adapter

        # 2. Live health & server status
        health = adapter.health()
        assert health["ok"] is True
        assert health["mc_version"] == mc_version
        assert health["data_version"] == profile.data_version
        status = adapter.server_status()
        assert status["loaded_blocks"] > 800
        print(f"\n[{tag}] health={health} status={status}")

        # 3. Live registry query (full snapshot cached offline per version)
        all_blocks = adapter.registry_query("blocks")
        assert all_blocks["count"] > 1000
        blocks_reg = adapter.registry_query("blocks", query="deepslate_brick")
        assert blocks_reg["count"] >= 3
        biomes_reg = adapter.registry_query("biomes")
        assert biomes_reg["count"] >= 50
        cache_path = save_registry_cache(
            RUNTIME_SANDBOX / f"registry_cache_{mc_version}.json",
            blocks=all_blocks["items"],
            biomes=biomes_reg["items"],
            mc_version=health["mc_version"],
            pack_format=health["pack_format"],
            data_version=health["data_version"],
        )
        assert cache_path.is_file()
        dp_val = adapter.datapack_validate(str(pack_dir))
        assert dp_val["ok"] is True

        # 4. Read unloaded chunks BEFORE ensuring -> MUST report unloaded, NOT air
        probe_box = BoundingBox(x1=512, y1=60, z1=512, x2=520, y2=70, z2=520)
        vol_u, meta_u = adapter.read_region(probe_box, include_light=False, include_biomes=False, include_entities=False, heightmaps=True)
        assert meta_u["unloaded_columns"] > 0
        assert vol_u.get_local(0, 0, 0) is None

        # Ensure bounded chunks explicitly in Sandbox
        ens = adapter.sandbox_ensure_chunks(BoundingBox(x1=-8, y1=0, z1=-8, x2=32, y2=0, z2=32))
        assert ens["ok"] is True and ens["chunks_ensured"] >= 4

        hm_box = BoundingBox(x1=0, y1=64, z1=0, x2=20, y2=64, z2=20)
        _, hm_meta = adapter.read_region(hm_box, include_light=False, include_biomes=False, include_entities=False, heightmaps=True)
        hm = hm_meta["heightmaps"]["MOTION_BLOCKING_NO_LEAVES"]
        t_sum = analyze_terrain_summary(hm, hm_box.x1, hm_box.z1, hm_box.width, hm_box.depth)
        target_y = max(63, int(round(t_sum["avg_elevation"])))

        eval_box = BoundingBox(x1=0, y1=target_y - 4, z1=0, x2=20, y2=target_y + 14, z2=20)
        before, _ = adapter.read_region(eval_box, include_light=True, include_biomes=True, include_entities=True, heightmaps=True)
        b_slice = inspect_biomes_at_y(before, 4)
        l_res = inspect_lighting(before)
        print(f"[{tag}] blocks={all_blocks['count']} biomes_total={biomes_reg['count']} terrain={t_sum['min_elevation']}..{t_sum['max_elevation']} target_y={target_y} biomes={b_slice['counts']} dark={l_res['dark_spawn_risk_count']}")

        # 5. Dry-run placement, place blocks live, read back, and compute semantic diff + occlusion views
        planned_vol = mbp.compile_volume()
        dry = evaluate_placement_dry_run(planned_vol, before, (6, target_y, 6), Rotation.NONE)
        placed_vol = planned_vol.copy()
        placed_vol.origin = planned_vol.origin.__class__(x=6, y=target_y, z=6)
        place_res = adapter.place_blocks(placed_vol, include_air=True)
        assert place_res["ok"] is True

        # Read back authoritative world state
        after, _ = adapter.read_region(eval_box, include_light=True, include_biomes=True, include_entities=True, heightmaps=True)
        local_sb = BoundingBox.from_size((6, target_y - eval_box.y1, 6), planned_vol.width, planned_vol.height, planned_vol.depth)
        labels, counts = compute_semantic_voxel_diff(before, after, local_sb, planned_structure=planned_vol)
        assert counts["STRUCTURE_INTACT"] > 100
        occ = render_occlusion_mitigation_suite(after, labels, local_sb, out_dir=REPO_ROOT / ".runtime" / "e2e_artifacts" / f"placement_{mc_version}")
        assert occ["site_visually_verified"] is True

        # Verify /place structure command against live loaded datapack registry!
        structs_reg = adapter.registry_query("structures", query="ashen:")
        print(f"[{tag}] loaded custom structures={structs_reg}")
        assert "ashen:watchtower" in structs_reg["items"]

        # Verify live locate captures real output, coordinates, and preserves distance_blocks=0
        present_biome = next((b for b in b_slice["counts"] if b != "unloaded"), None)
        assert present_biome is not None
        loc_b = adapter.locate("biome", present_biome, x=0, y=target_y, z=0)
        print(f"[{tag}] locate biome={loc_b}")
        assert loc_b["ok"] is True
        assert loc_b["output"] != "executed"
        assert isinstance(loc_b.get("coordinates"), list) and len(loc_b["coordinates"]) == 3
        assert loc_b["distance_blocks"] == 0

        loc_s = adapter.locate("structure", "ashen:watchtower", x=0, y=target_y, z=0)
        print(f"[{tag}] locate structure={loc_s}")
        assert loc_s["output"] != "executed"
        if loc_s["ok"]:
            assert isinstance(loc_s.get("coordinates"), list) and len(loc_s["coordinates"]) == 3

        live_pt = placement_test_in_sandbox(
            adapter,
            "ashen:watchtower",
            planned_vol,
            (16, target_y, 16),
            REPO_ROOT / ".runtime" / "e2e_artifacts" / f"live_placement_tool_{mc_version}",
        )
        print(
            f"[{tag}] placement_test_in_sandbox ok={live_pt['placement_result']['ok']} "
            f"actual_box={live_pt['actual_structure_box']} offset={live_pt['offset_from_requested']} "
            f"rot={live_pt['inferred_rotation']} semantic={live_pt['semantic_counts']} "
            f"verified={live_pt['site_visually_verified']}"
        )
        assert live_pt["placement_result"]["ok"] is True
        assert live_pt["semantic_counts"]["STRUCTURE_INTACT"] > 100
        assert live_pt["site_visually_verified"] is True

        # Verify live rollback: restore `before` snapshot and confirm read-back matches
        rollback_res = adapter.place_blocks(before, include_air=True)
        assert rollback_res["ok"] is True
        restored, _ = adapter.read_region(eval_box, include_light=False, include_biomes=False, include_entities=False, heightmaps=False)
        from mcbuilder_engine.history.store import compute_build_diff
        rb_diff = compute_build_diff(before, restored)
        print(f"[{tag}] rollback diff={rb_diff}")
        assert rb_diff["added"] == 0 and rb_diff["removed"] == 0 and rb_diff["replaced"] == 0

        # 6. Validate & export verified datapack + CAD drawings
        cat = MaterialCatalog(blocks_reg["items"] + [{"id": "minecraft:dark_oak_planks"}, {"id": "minecraft:stone_bricks"}, {"id": "minecraft:lantern"}])
        report = run_validation_suites(mbp, cat, revision_id=f"live-e2e-{mc_version}")
        assert report["summary"]["passed"] is True
        exp = export_verified_datapack(
            asm,
            {"watchtower_base": mbp},
            REPO_ROOT / ".runtime" / "e2e_artifacts" / f"export_{mc_version}",
            report,
            pack_format=health["pack_format"],
            data_version=health["data_version"],
            mc_version=mc_version,
            approved=True,
            require_approval=True,
        )
        assert exp["ok"] is True and Path(exp["zip_path"]).is_file()
        draw = generate_drawing_set(mbp, REPO_ROOT / ".runtime" / "e2e_artifacts" / f"drawings_{mc_version}")
        assert len(draw["artifacts"]) >= 9
        print(f"[{tag}] EXPORT OK: {exp['zip_path']} | drawings={len(draw['artifacts'])} | semantic={counts}")
    finally:
        mgr.stop()


@pytest.mark.live_mc
def test_live_minecraft_26_2_e2e(tmp_path: Path):
    _run_live_mc_e2e(tmp_path, mc_version="26.2", bridge_port=18766, mc_port=25576)


@pytest.mark.live_mc
def test_live_minecraft_26_4_1_e2e(tmp_path: Path):
    _run_live_mc_e2e(tmp_path, mc_version="26.4.1", bridge_port=18767, mc_port=25577)


def test_size_envelope_benchmarks():
    """Benchmark Small (24^3 dense), Medium (64^3 dense), Large (96^3 sparse) VoxelVolume operations."""
    timings = {}
    for label, dim in [("small_24", 24), ("medium_64", 64), ("large_96_sparse", 96)]:
        t0 = time.perf_counter()
        vol = VoxelVolume(dim, dim, dim)
        vol.fill_local(1, 1, 1, dim - 2, 2, dim - 2, "minecraft:deepslate_bricks")
        summary = vol.count_summary()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        timings[label] = {"storage": summary["storage"], "blocks": summary["blocks"], "ms": round(elapsed_ms, 2)}
        if dim > 64:
            assert summary["storage"] == "sparse"
        else:
            assert summary["storage"] == "dense"
    print(f"\n[BENCHMARKS] {timings}")
    assert timings["small_24"]["blocks"] > 0
