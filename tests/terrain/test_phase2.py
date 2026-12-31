"""Phase 2 tests: spatial math, 1x2 reachability, terrain formulas, 3D biomes, lighting, and material physics."""

from pathlib import Path

import numpy as np

from mcbuilder_core.coords import BoundingBox
from mcbuilder_core.voxel import VoxelVolume
from mcbuilder_engine.environment.analysis import inspect_biomes_at_y, inspect_lighting, render_biome_map_png, test_structure_in_biome
from mcbuilder_engine.materials.catalog import MaterialCatalog
from mcbuilder_engine.sandbox.mock_adapter import DEFAULT_BLOCK_REGISTRY, MockWorldAdapter
from mcbuilder_engine.spatial.analysis import check_connectivity, detect_symmetry, measure_distance
from mcbuilder_engine.terrain.analysis import (
    analyze_terrain_summary,
    compute_curvature_laplacian,
    compute_slope,
    compute_terrain_profile,
    extract_height_matrix,
    extract_marching_squares_contours,
    preview_terrain_modification,
)
from mcbuilder_engine.terrain.maps import render_contour_svg, render_heightmap_png, render_profile_png, render_slope_heatmap_png


def test_spatial_and_reachability():
    assert measure_distance((0, 0, 0), (3, 4, 0))["euclidean"] == 5.0
    vol = VoxelVolume(9, 6, 5)
    vol.fill_local(0, 0, 0, 8, 0, 4, "minecraft:stone_bricks")
    # Staircase up 1 block at x=4, plus a sealed unreachable room at x=7
    vol.set_local(4, 1, 2, "minecraft:oak_stairs[facing=east,half=bottom,shape=straight]")
    vol.fill_local(6, 1, 0, 6, 4, 4, "minecraft:stone_bricks")
    res = check_connectivity(vol, (1, 1, 2), {"open": (3, 1, 2), "sealed": (7, 1, 2)})
    assert res["targets"]["open"] is True
    assert res["targets"]["sealed"] is False
    assert detect_symmetry(vol)["x_mirror_ratio"] < 1.0


def test_terrain_formulas_and_maps(tmp_path: Path):
    # Linear ramp rising +1 per X -> slope=1.0 -> atan(1) = 45 degrees
    w, d = 10, 10
    hm = [60 + x for _z in range(d) for x in range(w)]
    heights, unloaded = extract_height_matrix(hm, w, d)
    slope, deg = compute_slope(heights, unloaded)
    assert abs(float(deg[5, 5]) - 45.0) < 0.1

    # Peak center -> negative Laplacian curvature (convex)
    peak = heights.copy()
    peak[5, 5] = 100.0
    lap = compute_curvature_laplacian(peak, unloaded)
    assert float(lap[5, 5]) < 0.0

    # Unloaded column excluded from air/stats
    hm[0] = -9999
    summary = analyze_terrain_summary(hm, 0, 0, w, d)
    assert summary["unloaded_columns"] == 1

    contours = extract_marching_squares_contours(heights, unloaded, minor_step=2, major_step=10)
    assert len(contours) > 0

    render_heightmap_png(hm, w, d, tmp_path / "hm.png")
    render_slope_heatmap_png(hm, w, d, tmp_path / "slope.png")
    render_contour_svg(hm, w, d, tmp_path / "contour.svg", footprint=(2, 2, 4, 4))
    assert (tmp_path / "hm.png").is_file()
    assert (tmp_path / "slope.png").is_file()
    assert "stroke=\"#22C55E\"" in (tmp_path / "contour.svg").read_text(encoding="utf-8")

    preview = preview_terrain_modification(heights, unloaded, 0, 0, BoundingBox(x1=1, y1=0, z1=1, x2=4, y2=0, z2=4), target_y=64)
    assert preview["authorized_mutation"] is False and preview["affected_volume"] > 0


def test_terrain_profile_caves_biomes_lighting(tmp_path: Path):
    adapter = MockWorldAdapter()
    box = BoundingBox(x1=-8, y1=38, z1=-8, x2=8, y2=75, z2=8)
    # Without ensure_chunks, read_region MUST return unloaded (zero lazy generation)
    vol_unloaded, meta_u = adapter.read_region(box)
    assert meta_u["unloaded_columns"] > 0
    assert vol_unloaded.get_local(0, 0, 0) is None

    adapter.sandbox_ensure_chunks(box)
    vol, _ = adapter.read_region(box, include_light=True, include_biomes=True)
    prof = compute_terrain_profile(vol, (-8, 0), (8, 0))
    assert any(len(c["cave_ys"]) > 0 for c in prof["columns"])
    render_profile_png(prof, tmp_path / "profile.png")
    assert (tmp_path / "profile.png").is_file()

    b_slice = inspect_biomes_at_y(vol, 4)  # Y=42 underground
    assert "minecraft:sulfur_caves" in b_slice["counts"] and "minecraft:lush_caves" in b_slice["counts"]
    render_biome_map_png(vol, 4, tmp_path / "biome.png")
    assert (tmp_path / "biome.png").is_file()

    b_test = test_structure_in_biome(vol, "minecraft:snowy_taiga")
    assert any(d["test_id"] == "BIOME_WATER_FREEZE" for d in b_test["diagnostics"])

    light_res = inspect_lighting(vol, heatmap_path=tmp_path / "light.png")
    assert light_res["dark_spawn_risk_count"] > 0
    assert (tmp_path / "light.png").is_file()


def test_material_catalog_completeness_and_physics():
    cat = MaterialCatalog(DEFAULT_BLOCK_REGISTRY)
    assert not cat.check_palette_completeness("minecraft:white_concrete")["complete_for_roof_arch"]
    assert cat.check_palette_completeness("minecraft:deepslate_bricks")["complete_for_roof_arch"]

    vol = VoxelVolume(3, 3, 3)
    vol.set_local(1, 2, 1, "minecraft:sand")  # floating gravity block
    vol.set_local(0, 2, 0, "minecraft:torch")  # floating support-dependent block
    vol.set_local(2, 1, 2, "minecraft:lava")
    vol.set_local(2, 1, 1, "minecraft:oak_planks")  # flammable next to lava
    diags = cat.validate_physics(vol)
    ids = {d.test_id for d in diags}
    assert "PHYS_GRAVITY_UNSUPPORTED" in ids
    assert "PHYS_SUPPORT_MISSING" in ids
    assert "PHYS_FIRE_ADJACENT" in ids
