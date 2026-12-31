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
    sorted_biomes = sorted(info["counts"].items(), key=lambda kv: (-kv[1], kv[0]))
    legend_items = sorted_biomes[:12]

    pad = 36
    legend_w = 240
    map_w = volume.width * cell_px
    img_w = map_w + pad * 2 + legend_w
    min_legend_h = pad + 24 + len(legend_items) * 16 + 20
    img_h = max(volume.depth * cell_px + pad * 2 + 24, min_legend_h)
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

    lx0 = pad + map_w + 18
    ly0 = pad
    draw.text((lx0, ly0), "Legend (Top Biomes)", fill=(248, 250, 252))
    for i, (biome, count) in enumerate(legend_items):
        ry = ly0 + 18 + i * 16
        if biome == "unloaded":
            draw.rectangle([(lx0, ry), (lx0 + 10, ry + 10)], fill=(30, 41, 59), outline=(100, 116, 139))
        else:
            draw.rectangle([(lx0, ry), (lx0 + 10, ry + 10)], fill=get_biome_color(biome), outline=(71, 85, 105))
        short_name = biome.split(":", 1)[-1]
        if len(short_name) > 22:
            short_name = short_name[:20] + ".."
        draw.text((lx0 + 16, ry), f"{short_name} ({count})", fill=(203, 213, 225))
    if len(sorted_biomes) > len(legend_items):
        draw.text((lx0, ly0 + 18 + len(legend_items) * 16), f"+{len(sorted_biomes) - len(legend_items)} more", fill=(148, 163, 184))

    draw.text((pad, 10), f"3D Biome Map at Y={info['y_world']} | Biomes: {len(info['counts'])} | N(-Z) ^ E(+X) >", fill=(248, 250, 252))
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
    indoor_dark_spots: list[tuple[int, int, int]] = []
    outdoor_night_spots: list[tuple[int, int, int]] = []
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
                    coord = (volume.origin.x + lx, volume.origin.y + ly, volume.origin.z + lz)
                    if sl == 0:
                        indoor_dark_spots.append(coord)
                    else:
                        outdoor_night_spots.append(coord)

    dark_spots = indoor_dark_spots + outdoor_night_spots

    if heatmap_path is not None:
        cell = 10
        pad = 32
        legend_h = 44
        img_w = max(volume.width * cell + pad * 2, 420)
        img_h = volume.depth * cell + pad * 2 + legend_h
        img = Image.new("RGB", (img_w, img_h), (15, 23, 42))
        draw = ImageDraw.Draw(img)
        indoor_xz = {(x - volume.origin.x, z - volume.origin.z) for x, _, z in indoor_dark_spots}
        outdoor_xz = {(x - volume.origin.x, z - volume.origin.z) for x, _, z in outdoor_night_spots}
        for lz in range(volume.depth):
            for lx in range(volume.width):
                x0, y0 = pad + lx * cell, pad + lz * cell
                if (lx, lz) in indoor_xz:
                    col = (239, 68, 68)  # Red: indoor/cave dark (bl=0, sl=0)
                elif (lx, lz) in outdoor_xz:
                    col = (245, 158, 11)  # Amber: outdoor night risk (bl=0, sl>0)
                else:
                    bl_vals = [v for (vx, _, vz), v in volume.block_light.items() if vx == lx and vz == lz]
                    bmax = max(bl_vals) if bl_vals else 0
                    col = (34, 197, 94) if bmax > 0 else (51, 65, 85)
                draw.rectangle([(x0, y0), (x0 + cell - 1, y0 + cell - 1)], fill=col)

        draw.text(
            (pad, 8),
            f"Light Heatmap | Indoor: {len(indoor_dark_spots)} | Outdoor Night: {len(outdoor_night_spots)}",
            fill=(248, 250, 252),
        )
        ly_bot = pad + volume.depth * cell + 10
        items = [
            ((239, 68, 68), "Indoor/Cave Dark (bl=0, sl=0)"),
            ((245, 158, 11), "Outdoor Night Risk (bl=0, sl>0)"),
            ((34, 197, 94), "Block-Lit Safe (bl>0)"),
            ((51, 65, 85), "Non-Spawnable"),
        ]
        for idx, (sw, lbl) in enumerate(items):
            col_x = pad + (idx % 2) * 195
            row_y = ly_bot + (idx // 2) * 16
            draw.rectangle([(col_x, row_y), (col_x + 10, row_y + 10)], fill=sw, outline=(71, 85, 105))
            draw.text((col_x + 15, row_y), lbl, fill=(203, 213, 225))
        heatmap_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(heatmap_path, format="PNG")

    return {
        "spawnable_tiles": spawnable_total,
        "indoor_dark_count": len(indoor_dark_spots),
        "outdoor_night_risk_count": len(outdoor_night_spots),
        "dark_spawn_risk_count": len(dark_spots),
        "dark_spawn_risk_coords": dark_spots[:200],
        "hostile_spawn_allowed": hostile_allowed,
        "min_block_light": min_light if spawnable_total else None,
        "max_light": max_light if spawnable_total else None,
        "authoritative_source": "server_light_engine",
    }
