"""Unit tests for v0.2 datapack workflow upgrades: JAR colors/tint/fallbacks, artifacts_dir, max_y cutaway, registry cache, sandbox_lifecycle, and Y=0 physics fix."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from PIL import Image

from mcbuilder_core.block_state import BlockState
from mcbuilder_core.voxel import VoxelVolume
from mcbuilder_engine.blueprint.model import BlueprintMBP, BoundsSpec, PrimitiveSpec
from mcbuilder_engine.materials.catalog import MaterialCatalog
from mcbuilder_engine.sandbox.mock_adapter import MockWorldAdapter, save_registry_cache
from mcbuilder_engine.visualization.palette import get_block_color, load_local_jar_average_colors
from mcbuilder_mcp.mcp_app import create_mcp_server
from mcbuilder_mcp.service import BuilderService


def _make_synthetic_client_jar(path: Path) -> Path:
    textures = {
        "grass_block_top": (200, 200, 200, 255),  # grayscale -> gets grass tint
        "oak_leaves": (180, 180, 180, 255),       # grayscale -> gets foliage tint
        "water_still": (220, 220, 220, 255),      # grayscale -> gets water tint
        "quartz_block_side": (235, 230, 220, 255),
        "spruce_planks": (114, 84, 48, 255),
        "stone_bricks": (122, 122, 122, 255),
    }
    with zipfile.ZipFile(path, "w") as zf:
        for stem, rgba in textures.items():
            img = Image.new("RGBA", (4, 4), rgba)
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            zf.writestr(f"assets/minecraft/textures/block/{stem}.png", buf.getvalue())
    return path


def test_local_jar_average_colors_tint_and_fallbacks(tmp_path: Path):
    jar = _make_synthetic_client_jar(tmp_path / "26.2.jar")
    pal = load_local_jar_average_colors(jar, [tmp_path])

    # Grayscale grass/leaves/water MUST be tinted (not neutral gray)
    grass = get_block_color(BlockState(id="minecraft:grass_block"), pal)
    assert grass[1] > grass[0] and grass[1] > grass[2]
    leaves = get_block_color(BlockState(id="minecraft:oak_leaves"), pal)
    assert leaves[1] > leaves[0] and leaves[1] > leaves[2]
    water = get_block_color(BlockState(id="minecraft:water"), pal)
    assert water[2] > water[0] and water[2] > water[1]

    # Derivative fallbacks
    assert get_block_color(BlockState(id="minecraft:quartz_stairs"), pal) == (235, 230, 220)
    assert get_block_color(BlockState(id="minecraft:spruce_stairs"), pal) == (114, 84, 48)
    assert get_block_color(BlockState(id="minecraft:stone_brick_stairs"), pal) == (122, 122, 122)


def test_artifacts_dir_isolated_from_external_workspace(tmp_path: Path):
    ext_ws = tmp_path / "external_datapacks"
    ext_ws.mkdir()
    art_dir = tmp_path / "mcbuilder_artifacts"
    sb_dir = tmp_path / "mcbuilder_sandbox"
    jar = _make_synthetic_client_jar(tmp_path / "26.2.jar")

    svc = BuilderService(
        workspace_root=ext_ws,
        artifacts_dir=art_dir,
        sandbox_dir=sb_dir,
        texture_jar=jar,
    )
    mbp = BlueprintMBP(
        id="cut_box",
        bounds=BoundsSpec(width=7, height=8, depth=7),
        primitives=[
            PrimitiveSpec(op="fill", x1=0, y1=0, z1=0, x2=6, y2=0, z2=6, block="minecraft:stone_bricks"),
            PrimitiveSpec(op="walls", x1=0, y1=1, z1=0, x2=6, y2=6, z2=6, block="minecraft:spruce_stairs"),
            PrimitiveSpec(op="fill", x1=0, y1=7, z1=0, x2=6, y2=7, z2=6, block="minecraft:quartz_stairs"),
            PrimitiveSpec(op="set", x1=3, y1=2, z1=3, block="minecraft:lantern[hanging=false]"),
        ],
    )
    svc.register_blueprint(mbp)
    res = svc.render_views("cut_box", views=["iso_se", "top"], max_y=3)
    assert res["data"]["texture_palette_active"] is True
    assert res["data"]["cutaway"] == {"min_y": None, "max_y": 3}
    assert len(res["artifacts"]) == 2
    for a in res["artifacts"]:
        assert Path(a["path"]).is_file()
        assert Path(a["path"]).resolve().is_relative_to(art_dir.resolve())
    assert not (ext_ws / ".runtime").exists()


def test_registry_cache_offline_loading_and_y0_physics_fix(tmp_path: Path):
    cache_path = tmp_path / "registry_cache_26.2.json"
    blocks = [
        {"id": "minecraft:sand", "properties": {}},
        {"id": "minecraft:pale_oak_planks", "properties": {}},
        {"id": "minecraft:sulfur_block", "properties": {}},
    ]
    save_registry_cache(cache_path, blocks=blocks, biomes=["minecraft:sulfur_caves"], mc_version="26.2", pack_format="107.1")
    adapter = MockWorldAdapter(registry_cache_path=cache_path)
    reg = adapter.registry_query("blocks")
    assert reg["registry_source"] == "cache"
    assert reg["count"] == 3
    assert any(b["id"] == "minecraft:sulfur_block" for b in reg["items"])

    # Sand at ly=0 MUST NOT emit false-positive PHYS_GRAVITY_UNSUPPORTED; sand floating at ly=2 MUST emit warning
    cat = MaterialCatalog(blocks)
    vol = VoxelVolume(3, 4, 3)
    vol.set_local(0, 0, 0, "minecraft:sand")  # base terrain layer ly=0
    vol.set_local(1, 2, 1, "minecraft:sand")  # truly floating at ly=2
    diags = cat.validate_physics(vol)
    grav = [d for d in diags if d.test_id == "PHYS_GRAVITY_UNSUPPORTED"]
    assert len(grav) == 1
    assert grav[0].coordinates == (1, 2, 1)


async def test_sandbox_lifecycle_tool_status_and_stop(tmp_path: Path):
    svc = BuilderService(workspace_root=tmp_path / "ws", artifacts_dir=tmp_path / "art", sandbox_dir=tmp_path / "sb")
    mcp = create_mcp_server(svc)
    tools = {t.name for t in await mcp.list_tools()}
    assert "sandbox_lifecycle" in tools
    assert len(tools) == 35

    st = svc.sandbox_lifecycle("status")
    assert st["running"] is False and st["adapter"] == "mock"
    stopped = svc.sandbox_lifecycle("stop")
    assert stopped["running"] is False and stopped["adapter"] == "mock"


def test_multi_version_service_auto_detect_from_jar_dir_and_compile(tmp_path: Path):
    import json
    import nbtlib
    from mcbuilder_engine.blueprint.compiler import compile_datapack, read_structure_nbt
    from mcbuilder_engine.blueprint.model import JigsawAssembly, PoolElementSpec, StructureGenSpec, StructureSetSpec, TemplatePoolSpec

    ver_dir = tmp_path / "26.4.1"
    ver_dir.mkdir()
    jar = _make_synthetic_client_jar(ver_dir / "26.4.1.jar")
    with zipfile.ZipFile(jar, "a") as zf:
        zf.writestr(
            "version.json",
            json.dumps(
                {
                    "id": "26.4.1",
                    "world_version": 5141,
                    "pack_version": {"data_major": 129, "data_minor": 0},
                }
            ),
        )

    svc = BuilderService(
        workspace_root=tmp_path / "ws",
        artifacts_dir=tmp_path / "art",
        sandbox_dir=tmp_path / "sb",
        texture_jar=ver_dir,
    )
    assert svc.mc_version == "26.4.1"
    assert svc.registry_cache_path.name == "registry_cache_26.4.1.json"
    status = svc.adapter.server_status()
    assert status["mc_version"] == "26.4.1"
    assert status["data_version"] == 5141
    assert status["pack_format"] == "129.0"

    mbp = BlueprintMBP(
        id="ver_hut",
        bounds=BoundsSpec(width=3, height=3, depth=3),
        primitives=[
            PrimitiveSpec(op="fill", x1=0, y1=0, z1=0, x2=2, y2=0, z2=2, block="minecraft:stone_bricks"),
            PrimitiveSpec(op="set", x1=1, y1=1, z1=1, block="minecraft:lantern[hanging=false]"),
        ],
    )
    asm = JigsawAssembly(
        namespace="demo",
        structure_id="ver_hut",
        pools=[TemplatePoolSpec(id="demo:ver_hut", elements=[PoolElementSpec(piece_id="ver_hut", weight=1)])],
        structure=StructureGenSpec(start_pool="demo:ver_hut"),
        structure_set=StructureSetSpec(spacing=16, separation=6, salt=12345),
    )
    pack_dir_2641 = tmp_path / "pack_2641"
    compile_datapack(asm, {"ver_hut": mbp}, pack_dir_2641, mc_version="26.4.1")
    mcmeta = json.loads((pack_dir_2641 / "pack.mcmeta").read_text(encoding="utf-8"))
    assert mcmeta["pack"]["min_format"] == [129, 0]
    assert mcmeta["pack"]["max_format"] == [129, 0]
    nbt_2641_path = pack_dir_2641 / "data" / "demo" / "structure" / "ver_hut.nbt"
    nbt_doc = nbtlib.load(nbt_2641_path, gzipped=True)
    assert int(nbt_doc["DataVersion"]) == 5141
    for entry in nbt_doc["palette"]:
        assert "id" in entry and "Name" not in entry
        assert "Properties" not in entry
    lantern_entry = next(e for e in nbt_doc["palette"] if str(e["id"]) == "minecraft:lantern")
    assert str(lantern_entry["properties"]["hanging"]) == "false"

    # Also verify 26.2 keeps Name/Properties and read_structure_nbt round-trips both schemas
    pack_dir_262 = tmp_path / "pack_262"
    compile_datapack(asm, {"ver_hut": mbp}, pack_dir_262, mc_version="26.2")
    nbt_262_path = pack_dir_262 / "data" / "demo" / "structure" / "ver_hut.nbt"
    nbt_doc_262 = nbtlib.load(nbt_262_path, gzipped=True)
    assert int(nbt_doc_262["DataVersion"]) == 4903
    for entry in nbt_doc_262["palette"]:
        assert "Name" in entry and "id" not in entry
        assert "properties" not in entry
    v_2641 = read_structure_nbt(nbt_2641_path)
    v_262 = read_structure_nbt(nbt_262_path)
    assert str(v_2641.get_local(1, 1, 1)) == "minecraft:lantern[hanging=false]"
    assert str(v_262.get_local(1, 1, 1)) == "minecraft:lantern[hanging=false]"


def test_sandbox_server_manager_isolates_per_version_dir_and_urls(tmp_path: Path):
    import pytest
    from mcbuilder_engine.sandbox.server_manager import SandboxServerManager

    bridge_jar = tmp_path / "mcbuilder-bridge-0.1.0.jar"
    bridge_jar.write_bytes(b"jar")

    mgr262 = SandboxServerManager(tmp_path / "sb", bridge_jar, mc_version="26.2")
    mgr2641 = SandboxServerManager(tmp_path / "sb", bridge_jar, mc_version="26.4.1")
    assert mgr262.server_dir == (tmp_path / "sb" / "mc-26.2").resolve()
    assert mgr2641.server_dir == (tmp_path / "sb" / "mc-26.4.1").resolve()
    assert "0.161.2+26.2" in mgr262.profile.fabric_api_jar_url
    assert "0.170.1+26.4.1" in mgr2641.profile.fabric_api_jar_url

    with pytest.raises(ValueError, match="Unsupported Minecraft version"):
        SandboxServerManager(tmp_path / "sb", bridge_jar, mc_version="1.20.1")
