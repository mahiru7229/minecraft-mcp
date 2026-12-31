"""3D biome inspection, biome compatibility testing, and authoritative light/mob-spawn heatmaps."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from mcbuilder_core.models import Diagnostic, Severity
from mcbuilder_core.voxel import VoxelVolume
from mcbuilder_engine.spatial.analysis import is_standable
from mcbuilder_engine.visualization.palette import get_biome_color

COLD_BIOMES = {"minecraft:snowy_taiga", "minecraft:snowy_plains", "minecraft:ice_spikes", "minecraft:frozen_peaks"}
FLAMMABLE_BLOCKS = ("_planks", "_log", "_wood", "_leaves", "_fence", "_stairs", "carpet", "wool")
NO_HOSTILE_SPAWN_BIOMES = {"minecraft:mushroom_fields"}


def inspect_biomes_at_y(volume: VoxelVolume, y_local: int) -> dict[str, Any]:
    """Return 2D biome slice at exact local Y (supporting 3D underground biomes like Sulfur Caves)."""
    y = max(0, min(volume.height - 1, y_local))
    counts: dict[str, int] = {}
    grid: list[list[str]] = []
    for lz in range(volume.depth):
        row: list[str] = []
        for lx in range(volume.width):
            b = volume.biomes.get((lx, y, lz), "unloaded")
            row.append(b)
            counts[b] = counts.get(b, 0) + 1
        grid.append(row)
    return {"y_world": volume.origin.y + y, "counts": counts, "grid": grid}


def render_biome_map_png(volume: VoxelVolume, y_local: int, output_path: Path, cell_px: int = 10) -> Path:
    info = inspect_biomes_at_y(volume, y_local)
    grid = info["grid"]
    pad = 36
    img_w = volume.width * cell_px + pad * 2
    img_h = volume.depth * cell_px + pad * 2 + 24
    img = Image.new("RGB", (img_w, img_h), (15, 23, 42))
    draw = ImageDraw.Draw(img)

    for z, row in enumerate(grid):
        for x, biome in enumerate(row):
            x0, y0 = pad + x * cell_px, pad + z * cell_px
            if biome == "unloaded":
                draw.rectangle([(x0, y0), (x0 + cell_px - 1, y0 + cell_px - 1)], fill=(30, 41, 59))
                draw.line([(x0, y0 + cell_px - 1), (x0 + cell_px - 1, y0)], fill=(100, 116, 139), width=1)
                continue
            col = get_biome_color(biome)
            draw.rectangle([(x0, y0), (x0 + cell_px - 1, y0 + cell_px - 1)], fill=col)
            # Draw boundary outline when neighbor biome differs
            if x + 1 < volume.width and grid[z][x + 1] != biome:
                draw.line([(x0 + cell_px - 1, y0), (x0 + cell_px - 1, y0 + cell_px - 1)], fill=(15, 23, 42), width=1)
            if z + 1 < volume.depth and grid[z + 1][x] != biome:
                draw.line([(x0, y0 + cell_px - 1), (x0 + cell_px - 1, y0 + cell_px - 1)], fill=(15, 23, 42), width=1)

    draw.text((pad, 10), f"3D Biome Map at Y={info['y_world']} | Biomes: {len(info['counts'])}", fill=(248, 250, 252))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_path, format="PNG")
    return output_path


def test_structure_in_biome(
    volume: VoxelVolume,
    target_biome: str,
    dimension: str = "minecraft:overworld",
    min_y: int = -64,
    max_y: int = 320,
) -> dict[str, Any]:
    """Validate structure compatibility against biome climate, dimension rules, and build height."""
    diagnostics: list[Diagnostic] = []

    if volume.origin.y < min_y or volume.origin.y + volume.height - 1 > max_y:
        diagnostics.append(
            Diagnostic(
                test_id="BIOME_BUILD_HEIGHT",
                severity=Severity.ERROR,
                message=f"Structure Y range [{volume.origin.y}, {volume.origin.y + volume.height - 1}] exceeds dimension [{min_y}, {max_y}]",
            )
        )

    water_exposed = 0
    flammable_count = 0
    has_fire = False
    for lx, ly, lz, st in volume.iter_non_air():
        if st.id in ("minecraft:lava", "minecraft:fire", "minecraft:campfire"):
            has_fire = True
        if st.id == "minecraft:water" and target_biome in COLD_BIOMES:
            water_exposed += 1
        if any(s in st.short_name for s in FLAMMABLE_BLOCKS):
            flammable_count += 1
        if dimension == "minecraft:the_nether" and st.id == "minecraft:water":
            diagnostics.append(
                Diagnostic(
                    test_id="DIM_NETHER_WATER",
                    severity=Severity.ERROR,
                    message="Water cannot exist normally in minecraft:the_nether",
                    coordinates=(volume.origin.x + lx, volume.origin.y + ly, volume.origin.z + lz),
                )
            )
            break

    if water_exposed > 0:
        diagnostics.append(
            Diagnostic(
                test_id="BIOME_WATER_FREEZE",
                severity=Severity.WARNING,
                message=f"{water_exposed} water blocks may freeze in cold biome '{target_biome}'",
                suggested_action="Cover exposed water or replace with ice/packed_ice where intended",
            )
        )

    if has_fire and flammable_count > 0:
        diagnostics.append(
            Diagnostic(
                test_id="BIOME_FIRE_RISK",
                severity=Severity.WARNING,
                message=f"Found {flammable_count} flammable blocks alongside fire/lava source",
                suggested_action="Buffer fire/lava with non-flammable stone/deepslate",
            )
        )

    hostile_spawn_allowed = target_biome not in NO_HOSTILE_SPAWN_BIOMES
    return {
        "target_biome": target_biome,
        "dimension": dimension,
        "hostile_spawn_allowed": hostile_spawn_allowed,
        "cold_biome": target_biome in COLD_BIOMES,
        "passed": all(d.severity != Severity.ERROR for d in diagnostics),
        "diagnostics": [d.model_dump() for d in diagnostics],
    }


test_structure_in_biome.__test__ = False  # type: ignore[attr-defined]


def inspect_lighting(
    volume: VoxelVolume,
    target_biome: str = "minecraft:plains",
    heatmap_path: Path | None = None,
) -> dict[str, Any]:
    """Inspect authoritative server (block_light, sky_light) on spawnable tiles."""
    spawnable_total = 0
    dark_spots: list[tuple[int, int, int]] = []
    min_light = 15
    max_light = 0
    hostile_allowed = target_biome not in NO_HOSTILE_SPAWN_BIOMES

    for ly in range(1, volume.height - 1):
        for lz in range(volume.depth):
            for lx in range(volume.width):
                if not is_standable(volume, lx, ly, lz):
                    continue
                if (lx, ly, lz) not in volume.block_light:
                    continue
                spawnable_total += 1
                bl = volume.block_light[(lx, ly, lz)]
                sl = volume.sky_light.get((lx, ly, lz), 0)
                min_light = min(min_light, bl)
                max_light = max(max_light, max(bl, sl))
                if bl == 0 and hostile_allowed:
                    dark_spots.append((volume.origin.x + lx, volume.origin.y + ly, volume.origin.z + lz))

    if heatmap_path is not None:
        cell = 10
        pad = 32
        img = Image.new("RGB", (volume.width * cell + pad * 2, volume.depth * cell + pad * 2 + 20), (15, 23, 42))
        draw = ImageDraw.Draw(img)
        dark_xz = {(x - volume.origin.x, z - volume.origin.z) for x, _, z in dark_spots}
        for lz in range(volume.depth):
            for lx in range(volume.width):
                x0, y0 = pad + lx * cell, pad + lz * cell
                if (lx, lz) in dark_xz:
                    col = (239, 68, 68)  # Red: spawn risk
                else:
                    bl_vals = [v for (vx, _, vz), v in volume.block_light.items() if vx == lx and vz == lz]
                    bmax = max(bl_vals) if bl_vals else 0
                    col = (34, 197, 94) if bmax > 0 else (51, 65, 85)
                draw.rectangle([(x0, y0), (x0 + cell - 1, y0 + cell - 1)], fill=col)
        draw.text((pad, 8), f"Mob-Spawn Light Heatmap | Dark spots (block_light=0): {len(dark_spots)}", fill=(248, 250, 252))
        heatmap_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(heatmap_path, format="PNG")

    return {
        "spawnable_tiles": spawnable_total,
        "dark_spawn_risk_count": len(dark_spots),
        "dark_spawn_risk_coords": dark_spots[:200],
        "hostile_spawn_allowed": hostile_allowed,
        "min_block_light": min_light if spawnable_total else None,
        "max_light": max_light if spawnable_total else None,
        "authoritative_source": "server_light_engine",
    }
