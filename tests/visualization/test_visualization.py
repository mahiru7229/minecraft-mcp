"""Phase 1 tests: headless rendering, non-full blocks, cross-sections, occlusion, and mesh export."""

from pathlib import Path

from mcbuilder_core.coords import BoundingBox
from mcbuilder_core.voxel import VoxelCellKind, VoxelVolume
from mcbuilder_engine.visualization.mesh import export_face_culled_mesh
from mcbuilder_engine.visualization.occlusion import analyze_occlusion
from mcbuilder_engine.visualization.renderer3d import CameraSpec, render_exploded_floors, render_volume
from mcbuilder_engine.visualization.sections import render_cross_section, render_floor_slice_svg


def _build_enclosed_house() -> VoxelVolume:
    vol = VoxelVolume(9, 7, 9)
    vol.fill_local(0, 0, 0, 8, 0, 8, "minecraft:deepslate_bricks")
    for y in range(1, 5):
        for z in range(9):
            for x in range(9):
                if x in (0, 8) or z in (0, 8):
                    vol.set_local(x, y, z, "minecraft:stone_bricks")
    vol.fill_local(0, 5, 0, 8, 5, 8, "minecraft:dark_oak_planks")
    # Non-full blocks: stair, slab, fence, door
    vol.set_local(4, 1, 8, "minecraft:dark_oak_door[facing=south,half=lower,hinge=left,open=false]")
    vol.set_local(4, 2, 8, "minecraft:dark_oak_door[facing=south,half=upper,hinge=left,open=false]")
    vol.set_local(2, 6, 2, "minecraft:dark_oak_stairs[facing=east,half=bottom,shape=straight]")
    vol.set_local(3, 6, 2, "minecraft:dark_oak_slab[type=bottom]")
    vol.set_local(5, 6, 2, "minecraft:dark_oak_fence[north=true,south=false,east=true,west=false]")
    # Completely enclosed hidden interior block
    vol.set_local(4, 2, 4, "minecraft:chest[facing=south]")
    return vol


def test_multiview_and_nonfull_render(tmp_path: Path):
    vol = _build_enclosed_house()
    for view in ("front", "back", "left", "right", "top", "bottom", "iso_se", "iso_nw"):
        out = tmp_path / f"{view}.png"
        res = render_volume(vol, CameraSpec(view=view, width=320, height=240), output_path=out)
        assert out.is_file() and out.stat().st_size > 1000
        assert res.faces_drawn > 0

    exp_out = tmp_path / "exploded.png"
    exp = render_exploded_floors(vol, [("ground", 0, 4), ("roof", 5, 6)], output_path=exp_out)
    assert exp_out.is_file() and exp.faces_drawn > 0


def test_cross_section_and_svg_unloaded(tmp_path: Path):
    vol = _build_enclosed_house()
    vol.set_unloaded_local(0, 2, 0)
    png_p = tmp_path / "sec_y.png"
    res, meta = render_cross_section(vol, "y", 2, output_path=png_p)
    assert png_p.is_file() and meta["read_only"] is True
    assert meta["unloaded"] == 1
    assert meta["air"] > 0

    svg_p = tmp_path / "slice.svg"
    svg = render_floor_slice_svg(vol, 2, output_path=svg_p)
    assert svg_p.is_file() and "unloadedHatch" in svg and "<svg" in svg


def test_occlusion_detects_hidden_interior():
    vol = _build_enclosed_house()
    regions = {"hidden_chest": BoundingBox(x1=4, y1=2, z1=4, x2=4, y2=2, z2=4)}
    occ = analyze_occlusion(vol, views=["iso_se", "iso_nw"], regions=regions)
    assert occ["regions"]["hidden_chest"]["occluded"] is True
    assert "hidden_chest" in occ["hidden_regions"]
    assert not occ["complete_inspection"]
    assert any(r["kind"] == "cross_section" for r in occ["recommendations"])


def test_mesh_export_for_threejs():
    vol = _build_enclosed_house()
    mesh = export_face_culled_mesh(vol)
    assert mesh["vertex_count"] > 0
    assert len(mesh["positions"]) == mesh["vertex_count"] * 3
    assert len(mesh["colors"]) == mesh["vertex_count"] * 3
