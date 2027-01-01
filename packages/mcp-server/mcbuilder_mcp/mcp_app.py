"""Consolidated ~32 coarse-grained MCP tools + MCP Resources using mcp 2.4.1 MCPServer."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from mcbuilder_core.coords import BoundingBox, Rotation, Vec3i
from mcbuilder_core.versions import get_version_profile
from mcbuilder_engine.blueprint.compiler import compile_datapack, decompile_nbt_to_mbp
from mcbuilder_engine.blueprint.drawings import generate_drawing_set
from mcbuilder_engine.blueprint.jigsaw import test_jigsaw_four_rotations, validate_jigsaw_assembly
from mcbuilder_engine.blueprint.model import BlueprintMBP, JigsawAssembly
from mcbuilder_engine.building.ops import build_apply_ops
from mcbuilder_engine.components.library import inspect_component
from mcbuilder_engine.dependency.graph import BuildDependencyGraph
from mcbuilder_engine.environment.analysis import inspect_biomes_at_y, inspect_lighting, render_biome_map_png, test_structure_in_biome
from mcbuilder_engine.history.store import compute_build_diff
from mcbuilder_engine.placement.evaluator import evaluate_placement_dry_run, placement_test_in_sandbox as run_placement_test_in_sandbox
from mcbuilder_engine.reference.pipeline import ReferenceBrief, compose_side_by_side_comparison, generate_draft_mbp_from_brief, match_semantic_materials
from mcbuilder_engine.repair.loop import run_bounded_auto_repair
from mcbuilder_engine.spatial.analysis import check_connectivity, detect_symmetry, inspect_spatial_relationship, measure_distance, measure_volume
from mcbuilder_engine.terrain.analysis import analyze_terrain_summary, compute_terrain_profile, extract_height_matrix, preview_terrain_modification
from mcbuilder_engine.terrain.maps import render_contour_svg, render_heightmap_png, render_profile_png, render_slope_heatmap_png
from mcbuilder_engine.validation.suite import export_verified_datapack, run_validation_suites
from mcbuilder_engine.visualization.occlusion import analyze_occlusion
from mcbuilder_engine.visualization.sections import render_cross_section, render_floor_slice_svg
from mcbuilder_mcp.service import BuilderService

RO = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
RW = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)
MUT = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=False, open_world_hint=False)


def _artifact_url(artifacts_dir: Path, artifact_path: str | Path) -> str:
    p = Path(artifact_path)
    try:
        rel = p.resolve().relative_to(artifacts_dir.resolve()).as_posix()
        return f"/api/artifacts/{rel}"
    except ValueError:
        return f"/api/artifacts/{p.name}"


def create_mcp_server(service: BuilderService) -> MCPServer:
    mcp = MCPServer("minecraft-datapack-builder")

    # ---- Sandbox & Registry (6 tools) ----
    @mcp.tool(annotations=RW)
    async def sandbox_lifecycle(
        action: str = "status",
        datapack_paths: list[str] | None = None,
        seed: int | None = None,
        level_type: str | None = None,
        wipe_world: bool = False,
        mc_version: str | None = None,
    ) -> dict[str, Any]:
        """Start, stop, restart, or inspect the on-demand live Fabric 26.2-26.4.1 sandbox JVM."""
        return await asyncio.to_thread(
            service.sandbox_lifecycle,
            action=action,
            datapack_paths=datapack_paths,
            seed=seed,
            level_type=level_type,
            wipe_world=wipe_world,
            mc_version=mc_version,
        )

    @mcp.tool(annotations=RO)
    async def sandbox_server_status() -> dict[str, Any]:
        """Return health, MC 26.2-26.4.1 version, pack_format, dimension, and seed."""
        return await service.run_tracked("sandbox_server_status", lambda: service.adapter.server_status())

    @mcp.tool(annotations=RO)
    async def registry_query(category: str = "summary", query: str = "") -> dict[str, Any]:
        """Query live MC 26.2-26.4.1 blocks, block states, biomes, structures, or summary."""
        return await service.run_tracked("registry_query", lambda: service.adapter.registry_query(category, query))

    @mcp.tool(annotations=RW)
    async def sandbox_ensure_chunks(x1: int, z1: int, x2: int, z2: int, dimension: str = "minecraft:overworld") -> dict[str, Any]:
        """Explicitly generate bounded chunks inside isolated Sandbox before terrain/light inspection."""
        box = BoundingBox(x1=min(x1, x2), y1=0, z1=min(z1, z2), x2=max(x1, x2), y2=0, z2=max(z1, z2))
        return await service.run_tracked("sandbox_ensure_chunks", lambda: service.adapter.sandbox_ensure_chunks(box, dimension))

    @mcp.tool(annotations=RO)
    async def worldgen_locate(
        kind: str,
        target_id: str,
        x: int | None = None,
        y: int | None = None,
        z: int | None = None,
        dimension: str = "minecraft:overworld",
    ) -> dict[str, Any]:
        """Locate a biome or structure in the Sandbox world (optionally from origin x, y, z and dimension)."""
        def _run() -> dict[str, Any]:
            if x is not None and z is not None:
                return service.adapter.locate(kind, target_id, x=x, y=64 if y is None else y, z=z, dimension=dimension)
            return service.adapter.locate(kind, target_id, dimension=dimension)
        return await service.run_tracked("worldgen_locate", _run)

    @mcp.tool(annotations=MUT)
    async def worldgen_place(
        structure_id: str,
        x: int,
        y: int,
        z: int,
        rotation: str = "NONE",
        mirror: str = "NONE",
        dimension: str = "minecraft:overworld",
    ) -> dict[str, Any]:
        """Place a registered structure on the Sandbox server in the target dimension."""
        return await service.run_tracked(
            "worldgen_place",
            lambda: service.adapter.place_structure(structure_id, x, y, z, rotation, mirror, dimension=dimension),
        )

    @mcp.tool(annotations=MUT)
    async def sandbox_run_command(
        commands: list[str],
        tick_steps: int = 0,
        dimension: str = "minecraft:overworld",
    ) -> dict[str, Any]:
        """Execute command(s) in the Sandbox server, advance tick_steps ticks, and report output + MSPT/TPS."""
        return await service.run_tracked(
            "sandbox_run_command",
            lambda: service.adapter.run_commands(commands, tick_steps=tick_steps, dimension=dimension),
        )

    @mcp.tool(annotations=RO)
    async def sandbox_inspect_entities(
        dimension: str = "minecraft:overworld",
        center: list[float] | None = None,
        radius: float = 32.0,
        limit: int = 200,
    ) -> dict[str, Any]:
        """Inspect entities within radius (type, pos, motion, health, tags, active_effects, scoreboard, offers)."""
        c = (float(center[0]), float(center[1]), float(center[2])) if (center and len(center) >= 3) else (0.0, 64.0, 0.0)
        return await service.run_tracked(
            "sandbox_inspect_entities",
            lambda: service.adapter.inspect_entities(dimension=dimension, center=c, radius=radius, limit=limit),
        )

    # ---- Observation & Visualization (5 tools) ----
    @mcp.tool(annotations=RO)
    async def world_inspect(x1: int, y1: int, z1: int, x2: int, y2: int, z2: int, dimension: str = "minecraft:overworld") -> dict[str, Any]:
        """Read-only inspection of a world region (never generates chunks; unloaded != air)."""
        box = BoundingBox.from_corners((x1, y1, z1), (x2, y2, z2))
        def _run() -> dict[str, Any]:
            vol, meta = service.adapter.read_region(box, dimension)
            return {"summary": vol.count_summary(), "meta": meta}
        return await service.run_tracked("world_inspect", _run)

    @mcp.tool(annotations=RO)
    async def render_view_set(
        blueprint_id: str | None = None,
        views: list[str] | None = None,
        foliage_strip: bool = False,
        terrain_ghost_opacity: float | None = None,
        max_y: int | None = None,
        min_y: int | None = None,
        dimension: str | None = None,
        region: list[int] | None = None,
    ) -> dict[str, Any]:
        """Render multi-angle headless views of a blueprint or live world region/dimension with optional min_y/max_y cutaway."""
        return await service.run_tracked(
            "render_view_set",
            lambda: service.render_views(
                blueprint_id,
                views,
                foliage_strip,
                terrain_ghost_opacity,
                max_y=max_y,
                min_y=min_y,
                dimension=dimension,
                region=region,
            ),
        )

    @mcp.tool(annotations=RO)
    async def inspect_cross_section(blueprint_id: str, axis: str = "y", coordinate: int = 1, thickness: int = 1) -> dict[str, Any]:
        """Render read-only X/Y/Z cross-section PNG + SVG slice with structured block stats."""
        def _run() -> dict[str, Any]:
            vol = service.get_blueprint_volume(blueprint_id)
            png_p = service._artifact_path(f"{blueprint_id}_sec_{axis}_{coordinate}.png")
            _, meta = render_cross_section(vol, axis, coordinate, thickness, output_path=png_p, custom_palette=service.texture_palette)
            arts = [{"artifact_id": png_p.name, "kind": "png", "label": f"section_{axis}", "path": str(png_p), "url": f"/api/artifacts/{png_p.name}"}]
            if axis.lower() == "y":
                svg_p = service._artifact_path(f"{blueprint_id}_slice_y_{coordinate}.svg")
                render_floor_slice_svg(vol, coordinate, output_path=svg_p, title=blueprint_id, custom_palette=service.texture_palette)
                arts.append({"artifact_id": svg_p.name, "kind": "svg", "label": "slice_svg", "path": str(svg_p), "url": f"/api/artifacts/{svg_p.name}"})
            return {"meta": meta, "artifacts": arts}
        return await service.run_tracked("inspect_cross_section", _run)

    @mcp.tool(annotations=RO)
    async def inspect_occlusion(blueprint_id: str, views: list[str] | None = None) -> dict[str, Any]:
        """Measure per-room visible surface coverage and recommend next viewpoints/sections."""
        def _run() -> dict[str, Any]:
            vol = service.get_blueprint_volume(blueprint_id)
            mbp = service.blueprints.get(blueprint_id)
            regions = {r.id: BoundingBox(x1=r.bounds["x1"], y1=r.bounds["y1"], z1=r.bounds["z1"], x2=r.bounds["x2"], y2=r.bounds["y2"], z2=r.bounds["z2"]) for r in (mbp.rooms if mbp else [])}
            return analyze_occlusion(vol, views=views, regions=regions)
        return await service.run_tracked("inspect_occlusion", _run)

    @mcp.tool(annotations=RO)
    async def inspect_block(blueprint_id: str, x: int, y: int, z: int) -> dict[str, Any]:
        """Inspect exact block state and block entity at local blueprint coordinate."""
        def _run() -> dict[str, Any]:
            vol = service.get_blueprint_volume(blueprint_id)
            st = vol.get_local(x, y, z)
            be = vol.block_entities.get((x, y, z))
            return {"pos": [x, y, z], "state": str(st) if st else "unloaded", "block_entity": be.data if be else None}
        return await service.run_tracked("inspect_block", _run)

    # ---- Spatial, Terrain, Biome, Light & Materials (6 tools) ----
    @mcp.tool(annotations=RO)
    async def spatial_analyze(blueprint_id: str, start_x: int | None = None, start_y: int | None = None, start_z: int | None = None) -> dict[str, Any]:
        """Run symmetry, bounding volume, and optional 1x2 player reachability check."""
        def _run() -> dict[str, Any]:
            vol = service.get_blueprint_volume(blueprint_id)
            out: dict[str, Any] = {"symmetry": detect_symmetry(vol), "volume": measure_volume(vol.bounds)}
            if start_x is not None and start_y is not None and start_z is not None:
                out["connectivity"] = check_connectivity(vol, (start_x, start_y, start_z))
            return out
        return await service.run_tracked("spatial_analyze", _run)

    @mcp.tool(annotations=RO)
    async def terrain_analyze(
        x1: int,
        z1: int,
        x2: int,
        z2: int,
        y1: int = 40,
        y2: int = 100,
        render_maps: bool = True,
        dimension: str = "minecraft:overworld",
    ) -> dict[str, Any]:
        """Analyze terrain elevation, hillshade, slope, curvature, contours, and candidate flat build sites."""
        def _run() -> dict[str, Any]:
            box = BoundingBox(x1=min(x1, x2), y1=y1, z1=min(z1, z2), x2=max(x1, x2), y2=y2, z2=max(z1, z2))
            vol, meta = service.adapter.read_region(box, dimension=dimension, include_light=False, include_biomes=False, include_entities=False, heightmaps=True)
            hm = meta["heightmaps"]["MOTION_BLOCKING_NO_LEAVES"]
            summary = analyze_terrain_summary(hm, box.x1, box.z1, box.width, box.depth)
            arts: list[dict[str, Any]] = []
            if render_maps:
                hp = service._artifact_path("terrain_elevation.png")
                sp = service._artifact_path("terrain_slope.png")
                cp = service._artifact_path("terrain_contour.svg")
                render_heightmap_png(hm, box.width, box.depth, hp, origin_x=box.x1, origin_z=box.z1)
                render_slope_heatmap_png(hm, box.width, box.depth, sp)
                render_contour_svg(hm, box.width, box.depth, cp)
                prof = compute_terrain_profile(vol, (box.x1, (box.z1 + box.z2) // 2), (box.x2, (box.z1 + box.z2) // 2))
                pp = service._artifact_path("terrain_profile.png")
                render_profile_png(prof, pp)
                arts = [
                    {"artifact_id": hp.name, "kind": "png", "label": "elevation", "path": str(hp), "url": f"/api/artifacts/{hp.name}"},
                    {"artifact_id": sp.name, "kind": "png", "label": "slope", "path": str(sp), "url": f"/api/artifacts/{sp.name}"},
                    {"artifact_id": cp.name, "kind": "svg", "label": "contour", "path": str(cp), "url": f"/api/artifacts/{cp.name}"},
                    {"artifact_id": pp.name, "kind": "png", "label": "profile", "path": str(pp), "url": f"/api/artifacts/{pp.name}"},
                ]
            return {"summary": summary, "artifacts": arts}
        return await service.run_tracked("terrain_analyze", _run)

    @mcp.tool(annotations=RO)
    async def terrain_preview_modification(
        x1: int,
        z1: int,
        x2: int,
        z2: int,
        target_y: int,
        dimension: str = "minecraft:overworld",
    ) -> dict[str, Any]:
        """Preview cut/fill volume before any terrain modification (strictly read-only)."""
        def _run() -> dict[str, Any]:
            box = BoundingBox(x1=min(x1, x2), y1=0, z1=min(z1, z2), x2=max(x1, x2), y2=0, z2=max(z1, z2))
            _, meta = service.adapter.read_region(box, dimension=dimension, include_light=False, include_biomes=False, include_entities=False, heightmaps=True)
            heights, unloaded = extract_height_matrix(meta["heightmaps"]["MOTION_BLOCKING_NO_LEAVES"], box.width, box.depth)
            return preview_terrain_modification(heights, unloaded, box.x1, box.z1, box, target_y)
        return await service.run_tracked("terrain_preview_modification", _run)

    @mcp.tool(annotations=RO)
    async def biome_inspect_and_test(
        x1: int,
        y1: int,
        z1: int,
        x2: int,
        y2: int,
        z2: int,
        blueprint_id: str | None = None,
        target_biome: str = "minecraft:plains",
        dimension: str = "minecraft:overworld",
    ) -> dict[str, Any]:
        """Inspect 3D biomes at target Y slice in any dimension and render a 2D biome map PNG."""
        def _run() -> dict[str, Any]:
            box = BoundingBox.from_corners((x1, y1, z1), (x2, y2, z2))
            vol, _ = service.adapter.read_region(box, dimension=dimension, include_light=False, include_biomes=True, include_entities=False, heightmaps=False)
            info = inspect_biomes_at_y(vol, 0)
            bp = service._artifact_path("biome_map.png")
            render_biome_map_png(vol, 0, bp)
            out: dict[str, Any] = {
                "dimension": dimension,
                "biome_slice": info,
                "artifacts": [{"artifact_id": bp.name, "kind": "png", "label": "biome_map", "path": str(bp), "url": f"/api/artifacts/{bp.name}"}],
            }
            if blueprint_id:
                out["structure_test"] = test_structure_in_biome(service.get_blueprint_volume(blueprint_id), target_biome, dimension=dimension)
            return out
        return await service.run_tracked("biome_inspect_and_test", _run)

    @mcp.tool(annotations=RO)
    async def lighting_inspect(
        x1: int,
        y1: int,
        z1: int,
        x2: int,
        y2: int,
        z2: int,
        target_biome: str = "minecraft:plains",
        dimension: str = "minecraft:overworld",
    ) -> dict[str, Any]:
        """Inspect authoritative server block_light/sky_light and render mob-spawn risk heatmap."""
        def _run() -> dict[str, Any]:
            box = BoundingBox.from_corners((x1, y1, z1), (x2, y2, z2))
            vol, _ = service.adapter.read_region(box, dimension=dimension, include_light=True, include_biomes=False, include_entities=False, heightmaps=False)
            lp = service._artifact_path("light_heatmap.png")
            res = inspect_lighting(vol, target_biome=target_biome, heatmap_path=lp)
            res["artifacts"] = [{"artifact_id": lp.name, "kind": "png", "label": "light_heatmap", "path": str(lp), "url": f"/api/artifacts/{lp.name}"}]
            return res
        return await service.run_tracked("lighting_inspect", _run)

    @mcp.tool(annotations=RO)
    async def material_search_and_validate(query: str = "", role: str | None = None, palette: dict[str, str] | None = None) -> dict[str, Any]:
        """Search live MC 26.2-26.4.1 material catalog and validate palette completeness/existence."""
        def _run() -> dict[str, Any]:
            out: dict[str, Any] = {"matches": service.catalog.search(query=query, role=role)}
            if palette:
                out["palette_validation"] = service.catalog.validate_palette(palette)
            return out
        return await service.run_tracked("material_search_and_validate", _run)

    # ---- Blueprint, CAD Drawings, Jigsaw & Datapack (7 tools) ----
    @mcp.tool(annotations=RW)
    async def blueprint_create(blueprint_data: dict[str, Any]) -> dict[str, Any]:
        """Create and register a structured 4-tier MBP Blueprint."""
        mbp = BlueprintMBP.model_validate(blueprint_data)
        return await service.run_tracked("blueprint_create", lambda: service.register_blueprint(mbp), summary=f"Created blueprint {mbp.id}")

    @mcp.tool(annotations=RO)
    async def blueprint_render_drawings(blueprint_id: str) -> dict[str, Any]:
        """Generate full CAD-style drawing set (floor plans SVG, 4 elevations, 2x2 Jigsaw grid, sections, exploded, schedule)."""
        def _run() -> dict[str, Any]:
            mbp = service.blueprints[blueprint_id]
            res = generate_drawing_set(mbp, service.artifacts_dir / f"drawings_{blueprint_id}", custom_palette=service.texture_palette)
            for a in res["artifacts"]:
                a["url"] = _artifact_url(service.artifacts_dir, a["path"])
            return res
        return await service.run_tracked("blueprint_render_drawings", _run)

    @mcp.tool(annotations=RW)
    async def blueprint_compile_nbt(assembly_data: dict[str, Any], out_dir: str, mc_version: str | None = None) -> dict[str, Any]:
        """Compile MBP piece(s) and JigsawAssembly into a Minecraft 26.2-26.4.1 Datapack directory."""
        def _run() -> dict[str, Any]:
            asm = JigsawAssembly.model_validate(assembly_data)
            safe_out = service.safe_path(out_dir)
            service.assemblies[asm.structure_id] = asm
            prof = get_version_profile(mc_version or service.mc_version)
            return compile_datapack(
                asm,
                service.blueprints,
                safe_out,
                pack_format=prof.pack_format,
                data_version=prof.data_version,
                mc_version=prof.mc_version,
                volumes=service.volumes,
            )
        return await service.run_tracked("blueprint_compile_nbt", _run)

    @mcp.tool(annotations=RW)
    async def blueprint_decompile_nbt(nbt_path: str, structure_id: str | None = None) -> dict[str, Any]:
        """Import an existing .nbt structure into MBP with flood-fill room detection and Jigsaw extraction."""
        def _run() -> dict[str, Any]:
            safe_nbt = service.safe_path(nbt_path)
            mbp = decompile_nbt_to_mbp(safe_nbt, structure_id=structure_id)
            return service.register_blueprint(mbp)
        return await service.run_tracked("blueprint_decompile_nbt", _run)

    @mcp.tool(annotations=RO)
    async def jigsaw_validate(assembly_data: dict[str, Any], piece_id: str | None = None) -> dict[str, Any]:
        """Validate JigsawAssembly graph and optionally check socket alignment across all 4 rotations."""
        def _run() -> dict[str, Any]:
            asm = JigsawAssembly.model_validate(assembly_data)
            out = validate_jigsaw_assembly(asm, service.blueprints)
            if piece_id and piece_id in service.blueprints:
                out["rotation_check"] = test_jigsaw_four_rotations(service.blueprints[piece_id])
            return out
        return await service.run_tracked("jigsaw_validate", _run)

    @mcp.tool(annotations=RO)
    async def datapack_validate(pack_path: str) -> dict[str, Any]:
        """Validate Datapack pack.mcmeta and JSON files via the bridge, including live server codec errors."""
        safe = service.safe_path(pack_path)
        def _run() -> dict[str, Any]:
            res = service.adapter.datapack_validate(str(safe))
            if service.server_manager is not None:
                res["server_load_errors"] = service.server_manager.extract_datapack_load_errors()
            return res
        return await service.run_tracked("datapack_validate", _run)

    @mcp.tool(annotations=RW)
    async def datapack_export(
        structure_id: str,
        export_dir: str,
        approved: bool = False,
        require_approval: bool = False,
        mc_version: str | None = None,
    ) -> dict[str, Any]:
        """Export verified 26.2-26.4.1 Datapack zip + validation report + CAD blueprint package."""
        def _run() -> dict[str, Any]:
            asm = service.assemblies[structure_id]
            safe_dir = service.safe_path(export_dir)
            first_piece = next(iter(service.blueprints.values()))
            report = run_validation_suites(first_piece, service.catalog, revision_id=f"exp-{structure_id}")
            prof = get_version_profile(mc_version or service.mc_version)
            return export_verified_datapack(
                asm,
                service.blueprints,
                safe_dir,
                report,
                pack_format=prof.pack_format,
                data_version=prof.data_version,
                approved=approved,
                require_approval=require_approval,
                mc_version=prof.mc_version,
                volumes=service.volumes,
            )
        return await service.run_tracked("datapack_export", _run)

    # ---- Placement Evaluation & Occlusion (2 tools) ----
    @mcp.tool(annotations=RO)
    async def placement_evaluate_dry_run(
        blueprint_id: str,
        x: int,
        y: int,
        z: int,
        rotation: str = "NONE",
        dimension: str = "minecraft:overworld",
    ) -> dict[str, Any]:
        """Step 1 zero-mutation placement scoring (<50ms) against terrain."""
        def _run() -> dict[str, Any]:
            vol = service.get_blueprint_volume(blueprint_id)
            box = BoundingBox.from_size((x, y, z), vol.width, vol.height, vol.depth).pad(4)
            terrain, _ = service.adapter.read_region(box, dimension=dimension, include_light=False, include_biomes=True, include_entities=False, heightmaps=False)
            return evaluate_placement_dry_run(vol, terrain, (x, y, z), Rotation(rotation))
        return await service.run_tracked("placement_evaluate_dry_run", _run)

    @mcp.tool(annotations=MUT)
    async def placement_test_in_sandbox(
        blueprint_id: str,
        structure_id: str,
        x: int,
        y: int,
        z: int,
        rotation: str = "NONE",
        placement_mode: str = "structure",
        dimension: str = "minecraft:overworld",
    ) -> dict[str, Any]:
        """Step 2-3 Sandbox placement + auto-tracked bounds/rotation + 5-label semantic diff + 6 occlusion views."""
        def _run() -> dict[str, Any]:
            vol = service.get_blueprint_volume(blueprint_id)
            res = run_placement_test_in_sandbox(
                service.adapter,
                structure_id,
                vol,
                (x, y, z),
                service.artifacts_dir / f"placement_{blueprint_id}",
                Rotation(rotation),
                dimension=dimension,
                custom_palette=service.texture_palette,
                placement_mode=placement_mode,
            )
            for a in res["artifacts"]:
                a["url"] = _artifact_url(service.artifacts_dir, a["path"])
            return res
        return await service.run_tracked("placement_test_in_sandbox", _run)

    # ---- Building Ops, Components & History (5 tools) ----
    @mcp.tool(annotations=MUT)
    async def build_apply_ops_tool(blueprint_id: str, ops: list[dict[str, Any]], target: str = "blueprint") -> dict[str, Any]:
        """Execute an ordered list of building ops atomically on blueprint or sandbox."""
        def _run() -> dict[str, Any]:
            vol = service.get_blueprint_volume(blueprint_id)
            service.history.push_undo(f"build_apply_ops:{blueprint_id}", vol)
            res = build_apply_ops(vol, ops, target=target, adapter=service.adapter if target == "sandbox" else None)
            diff = compute_build_diff(vol, res["volume"])
            service.volumes[blueprint_id] = res["volume"]
            return {k: v for k, v in res.items() if k not in ("volume", "snapshot_before")} | {"diff": diff}
        return await service.run_tracked("build_apply_ops", _run)

    @mcp.tool(annotations=RW)
    async def build_undo(blueprint_id: str) -> dict[str, Any]:
        """Undo last transactional building op on blueprint."""
        def _run() -> dict[str, Any]:
            cur = service.get_blueprint_volume(blueprint_id)
            popped = service.history.undo(cur)
            if popped is None:
                return {"ok": False, "message": "Nothing to undo"}
            label, prev = popped
            service.volumes[blueprint_id] = prev
            return {"ok": True, "undone": label, "diff": compute_build_diff(cur, prev)}
        return await service.run_tracked("build_undo", _run)

    @mcp.tool(annotations=RW)
    async def build_redo(blueprint_id: str) -> dict[str, Any]:
        """Redo previously undone building op on blueprint."""
        def _run() -> dict[str, Any]:
            cur = service.get_blueprint_volume(blueprint_id)
            popped = service.history.redo(cur)
            if popped is None:
                return {"ok": False, "message": "Nothing to redo"}
            label, nxt = popped
            service.volumes[blueprint_id] = nxt
            return {"ok": True, "redone": label, "diff": compute_build_diff(cur, nxt)}
        return await service.run_tracked("build_redo", _run)

    @mcp.tool(annotations=RO)
    async def component_inspect(component_id: str | None = None) -> dict[str, Any]:
        """List kernel architectural components or inspect one with 8-transform QA + mini preview."""
        def _run() -> dict[str, Any]:
            if component_id is None:
                return {"components": list(service.components.keys())}
            spec = service.components[component_id]
            return inspect_component(spec, out_dir=service.artifacts_dir)
        return await service.run_tracked("component_inspect", _run)

    @mcp.tool(annotations=RW)
    async def snapshot_manage(action: str, blueprint_id: str, snapshot_id: str = "snap") -> dict[str, Any]:
        """Create, list, or restore named structure snapshots."""
        def _run() -> dict[str, Any]:
            if action == "list":
                return {"snapshots": service.history.list_snapshots()}
            if action == "create":
                rev = service.history.create_snapshot(snapshot_id, service.get_blueprint_volume(blueprint_id))
                return {"ok": True, "revision": rev.model_dump()}
            if action == "restore":
                service.volumes[blueprint_id] = service.history.restore_snapshot(snapshot_id)
                return {"ok": True, "restored": snapshot_id}
            raise ValueError(f"Unknown snapshot action: {action}")
        return await service.run_tracked("snapshot_manage", _run)

    # ---- Validation, Dependency, Reference & Auto-Repair (4 tools) ----
    @mcp.tool(annotations=RO)
    async def test_run(blueprint_id: str, target_biome: str = "minecraft:plains") -> dict[str, Any]:
        """Run unified 5-suite automated verification and Builder Intelligence heuristics."""
        def _run() -> dict[str, Any]:
            mbp = service.blueprints[blueprint_id]
            res = run_validation_suites(mbp, service.catalog, revision_id=f"val-{blueprint_id}", target_biome=target_biome)
            service.latest_diagnostics = res.get("diagnostics", [])
            return res
        return await service.run_tracked("test_run", _run)

    @mcp.tool(annotations=RO)
    async def dependency_impact(blueprint_id: str, component_id: str | None = None) -> dict[str, Any]:
        """Inspect topological build order or modification impact in BuildDependencyGraph."""
        def _run() -> dict[str, Any]:
            g = BuildDependencyGraph(service.blueprints[blueprint_id])
            return {"order": g.construction_order(), "impact": g.impact_of_modifying(component_id) if component_id else None}
        return await service.run_tracked("dependency_impact", _run)

    @mcp.tool(annotations=RW)
    async def reference_draft_from_brief(brief_data: dict[str, Any]) -> dict[str, Any]:
        """Create an uncertainty-tagged draft MBP from a structured ReferenceBrief (Phase 6)."""
        def _run() -> dict[str, Any]:
            brief = ReferenceBrief.model_validate(brief_data)
            mat = match_semantic_materials(brief, service.catalog)
            mbp = generate_draft_mbp_from_brief(brief, service.catalog)
            reg = service.register_blueprint(mbp)
            return {"blueprint": reg, "material_match": mat}
        return await service.run_tracked("reference_draft_from_brief", _run)

    @mcp.tool(annotations=RW)
    async def repair_auto_bounded(blueprint_id: str, max_iterations: int = 3) -> dict[str, Any]:
        """Run bounded auto-repair loop using structured fix_hints from validation diagnostics."""
        def _run() -> dict[str, Any]:
            mbp = service.blueprints[blueprint_id]
            res = run_bounded_auto_repair(mbp, service.catalog, max_iterations=max_iterations)
            service.blueprints[blueprint_id] = res["blueprint"]
            service.volumes[blueprint_id] = res["blueprint"].compile_volume()
            return {k: v for k, v in res.items() if k != "blueprint"}
        return await service.run_tracked("repair_auto_bounded", _run)

    # ---- MCP Resources ----
    @mcp.resource("mc://registry/summary")
    def registry_summary_active_res() -> str:
        return json.dumps(service.adapter.registry_query("summary"), indent=2)

    @mcp.resource("mc://registry/{mc_version}/summary")
    def registry_summary_versioned_res(mc_version: str) -> str:
        get_version_profile(mc_version)
        return json.dumps(service.adapter.registry_query("summary"), indent=2)

    @mcp.resource("mc://registry/26.2/summary")
    def registry_summary_res() -> str:
        return json.dumps(service.adapter.registry_query("summary"), indent=2)

    @mcp.resource("mc://sandbox/status")
    def sandbox_status_res() -> str:
        return json.dumps(service.adapter.server_status(), indent=2)

    @mcp.resource("mc://components/kernel")
    def components_res() -> str:
        return json.dumps(
            [{"id": c.id, "category": c.category, "palette_slots": c.palette_slots, "constraints": c.constraints} for c in service.components.values()],
            indent=2,
        )

    @mcp.resource("mc://blueprint/{blueprint_id}")
    def blueprint_res(blueprint_id: str) -> str:
        if blueprint_id not in service.blueprints:
            return json.dumps({"error": f"Unknown blueprint: {blueprint_id}"})
        return service.blueprints[blueprint_id].model_dump_json(indent=2)

    return mcp
