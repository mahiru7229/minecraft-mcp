"""Clean-room material color palette and optional allowlisted local texture loader."""

from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from mcbuilder_core.block_state import BlockState
from mcbuilder_core.security import resolve_allowed_path

# Default Plains biome tints applied to grayscale tintable textures inside client JAR
_GRASS_TINT = (121, 192, 90)
_FOLIAGE_TINT = (119, 171, 47)
_WATER_TINT = (63, 118, 228)

_GRASS_TINT_STEMS = {"grass_block_top", "short_grass", "tall_grass_top", "tall_grass_bottom", "fern", "sugar_cane"}
_NON_TINTED_LEAVES = {"cherry_leaves", "azalea_leaves", "flowering_azalea_leaves", "pale_oak_leaves"}
_WATER_TINT_STEMS = {"water", "water_still", "water_flow"}

_EXACT_ALIASES: dict[str, tuple[str, ...]] = {
    "grass_block": ("grass_block_top", "grass_block_side"),
    "water": ("water_still", "water_flow"),
    "lava": ("lava_still", "lava_flow"),
    "snow_block": ("snow",),
    "quartz_block": ("quartz_block_side", "quartz_block_top"),
    "smooth_quartz": ("quartz_block_bottom", "quartz_block_top"),
    "sandstone": ("sandstone_side", "sandstone_top"),
    "red_sandstone": ("red_sandstone_side", "red_sandstone_top"),
    "cut_sandstone": ("cut_sandstone", "sandstone_side"),
    "chiseled_quartz_block": ("chiseled_quartz_block", "quartz_block_side"),
    "glass_pane": ("glass",),
    "iron_bars": ("iron_bars",),
    "chain": ("chain", "iron_block"),
}

_DERIVATIVE_SUFFIXES = (
    "_fence_gate",
    "_pressure_plate",
    "_hanging_sign",
    "_trapdoor",
    "_stairs",
    "_button",
    "_fence",
    "_slab",
    "_wall",
    "_door",
    "_sign",
)

# Clean-room synthetic RGB palette (zero Mojang textures bundled in repository)
CLEAN_ROOM_COLORS: dict[str, tuple[int, int, int]] = {
    "minecraft:stone": (128, 130, 134),
    "minecraft:cobblestone": (118, 118, 118),
    "minecraft:mossy_cobblestone": (94, 116, 86),
    "minecraft:stone_bricks": (122, 124, 128),
    "minecraft:cracked_stone_bricks": (108, 110, 114),
    "minecraft:mossy_stone_bricks": (96, 118, 88),
    "minecraft:stone_brick_stairs": (122, 124, 128),
    "minecraft:stone_brick_slab": (126, 128, 132),
    "minecraft:stone_brick_wall": (116, 118, 122),
    "minecraft:deepslate": (78, 80, 88),
    "minecraft:deepslate_bricks": (66, 68, 76),
    "minecraft:deepslate_brick_stairs": (66, 68, 76),
    "minecraft:deepslate_brick_slab": (70, 72, 80),
    "minecraft:deepslate_brick_wall": (62, 64, 72),
    "minecraft:dark_oak_planks": (74, 48, 28),
    "minecraft:dark_oak_log": (56, 42, 26),
    "minecraft:dark_oak_stairs": (74, 48, 28),
    "minecraft:dark_oak_slab": (78, 52, 30),
    "minecraft:dark_oak_fence": (72, 46, 26),
    "minecraft:dark_oak_door": (82, 54, 32),
    "minecraft:dark_oak_trapdoor": (78, 50, 30),
    "minecraft:oak_planks": (162, 130, 78),
    "minecraft:oak_log": (104, 82, 52),
    "minecraft:oak_leaves": (74, 124, 52),
    "minecraft:oak_stairs": (162, 130, 78),
    "minecraft:oak_slab": (166, 134, 82),
    "minecraft:oak_door": (150, 118, 68),
    "minecraft:oak_fence": (156, 124, 72),
    "minecraft:spruce_planks": (116, 86, 52),
    "minecraft:spruce_stairs": (116, 86, 52),
    "minecraft:spruce_slab": (120, 90, 56),
    "minecraft:grass_block": (94, 146, 68),
    "minecraft:dirt": (134, 96, 67),
    "minecraft:sand": (219, 207, 163),
    "minecraft:gravel": (132, 128, 126),
    "minecraft:water": (56, 116, 208),
    "minecraft:lava": (228, 102, 28),
    "minecraft:glass_pane": (182, 224, 240),
    "minecraft:glass": (182, 224, 240),
    "minecraft:torch": (245, 208, 92),
    "minecraft:lantern": (236, 184, 76),
    "minecraft:campfire": (216, 116, 44),
    "minecraft:chest": (164, 118, 48),
    "minecraft:spawner": (56, 78, 102),
    "minecraft:jigsaw": (176, 68, 214),
    "minecraft:white_concrete": (214, 218, 220),
    "minecraft:terracotta": (152, 94, 68),
    "minecraft:carpet": (172, 68, 68),
    # 1.21.4 - 26.4.1 clean-room synthetic palette additions
    "minecraft:pale_oak_planks": (227, 217, 215),
    "minecraft:pale_oak_log": (90, 82, 82),
    "minecraft:stripped_pale_oak_log": (218, 208, 206),
    "minecraft:pale_oak_wood": (90, 82, 82),
    "minecraft:stripped_pale_oak_wood": (218, 208, 206),
    "minecraft:pale_oak_leaves": (124, 134, 128),
    "minecraft:creaking_heart": (158, 76, 48),
    "minecraft:resin_block": (214, 112, 34),
    "minecraft:resin_bricks": (204, 102, 28),
    "minecraft:chiseled_resin_bricks": (196, 94, 24),
    "minecraft:resin_clump": (218, 122, 42),
    "minecraft:sulfur": (204, 194, 72),
    "minecraft:potent_sulfur": (228, 214, 52),
    "minecraft:polished_sulfur": (212, 202, 84),
    "minecraft:chiseled_sulfur": (196, 186, 68),
    "minecraft:sulfur_bricks": (188, 178, 66),
    "minecraft:sulfur_spike": (224, 216, 108),
    "minecraft:cinnabar": (178, 68, 56),
    "minecraft:polished_cinnabar": (188, 78, 64),
    "minecraft:chiseled_cinnabar": (168, 58, 48),
    "minecraft:cinnabar_bricks": (162, 56, 46),
    "minecraft:poplar_planks": (194, 168, 122),
    "minecraft:poplar_log": (118, 108, 92),
    "minecraft:stripped_poplar_log": (198, 174, 128),
    "minecraft:poplar_wood": (118, 108, 92),
    "minecraft:stripped_poplar_wood": (198, 174, 128),
    "minecraft:orange_poplar_leaves": (218, 124, 48),
    "minecraft:yellow_poplar_leaves": (228, 196, 62),
    "minecraft:red_poplar_leaves": (184, 58, 48),
    "minecraft:calcite": (224, 224, 220),
    "minecraft:calcite_pillar": (218, 218, 214),
    "minecraft:polished_calcite": (232, 232, 228),
    "minecraft:polished_calcite_bricks": (220, 220, 216),
    "minecraft:packed_ice": (142, 180, 236),
    "minecraft:packed_ice_bricks": (132, 172, 232),
    "minecraft:chiseled_packed_ice": (124, 164, 224),
    "minecraft:snow_block": (244, 248, 250),
    "minecraft:snow_bricks": (232, 238, 242),
    "minecraft:brittle_ice": (176, 214, 246),
    "minecraft:icicle": (198, 228, 250),
    "minecraft:ice_crystal": (138, 230, 248),
    "minecraft:chiseled_soulshale": (78, 86, 98),
}

# Semantic overlay colors for 5-label placement diff
SEMANTIC_LABEL_COLORS: dict[str, tuple[int, int, int, float]] = {
    "STRUCTURE_INTACT": (56, 189, 248, 1.0),
    "TERRAIN_CARVED": (148, 163, 184, 0.25),
    "TERRAIN_ADDED_BEARD": (34, 197, 94, 0.9),
    "TERRAIN_ORIGINAL": (100, 116, 139, 0.2),
    "CONFLICT_OR_EXPOSED": (239, 68, 68, 1.0),
}

BIOME_COLORS: dict[str, tuple[int, int, int]] = {
    "minecraft:plains": (118, 184, 92),
    "minecraft:forest": (68, 138, 62),
    "minecraft:dark_forest": (42, 86, 46),
    "minecraft:taiga": (58, 112, 96),
    "minecraft:snowy_taiga": (206, 224, 232),
    "minecraft:desert": (228, 204, 132),
    "minecraft:ocean": (44, 98, 178),
    "minecraft:lush_caves": (88, 168, 84),
    "minecraft:sulfur_caves": (208, 198, 68),
    "minecraft:deep_dark": (28, 42, 56),
    "minecraft:mushroom_fields": (154, 112, 164),
    "minecraft:pale_garden": (132, 134, 140),
    "minecraft:dappled_forest": (208, 146, 62),
    "minecraft:ice_caves": (148, 212, 244),
    "unloaded": (51, 65, 85),
}


def deterministic_color(identifier: str) -> tuple[int, int, int]:
    digest = hashlib.sha256(identifier.encode("utf-8")).digest()
    return (80 + digest[0] % 150, 80 + digest[1] % 150, 80 + digest[2] % 150)


def _resolve_custom_color(state_id: str, custom_palette: dict[str, tuple[int, int, int]]) -> tuple[int, int, int] | None:
    if state_id in custom_palette:
        return custom_palette[state_id]
    if not state_id.startswith("minecraft:"):
        return None
    stem = state_id.split(":", 1)[1]
    candidates: list[str] = []

    if stem in _EXACT_ALIASES:
        candidates.extend(_EXACT_ALIASES[stem])

    for suffix in _DERIVATIVE_SUFFIXES:
        if stem.endswith(suffix):
            base = stem[: -len(suffix)]
            candidates.extend(
                [
                    base,
                    f"{base}s",
                    f"{base}_planks",
                    f"{base}_block_side",
                    f"{base}_block_top",
                    f"{base}_block",
                    f"{base}_side",
                    f"{base}_top",
                    f"{base}_bottom",
                    f"{base}_door_bottom",
                ]
            )
            break

    candidates.extend([f"{stem}_top", f"{stem}_side", f"{stem}_front"])
    for cand in candidates:
        key = f"minecraft:{cand}"
        if key in custom_palette:
            return custom_palette[key]
    return None


def get_block_color(state: BlockState, custom_palette: dict[str, tuple[int, int, int]] | None = None) -> tuple[int, int, int]:
    if custom_palette:
        resolved = _resolve_custom_color(state.id, custom_palette)
        if resolved is not None:
            return resolved
    if state.id in CLEAN_ROOM_COLORS:
        return CLEAN_ROOM_COLORS[state.id]
    synth_resolved = _resolve_custom_color(state.id, CLEAN_ROOM_COLORS)
    if synth_resolved is not None:
        return synth_resolved
    return deterministic_color(state.id)


def get_biome_color(biome_id: str) -> tuple[int, int, int]:
    return BIOME_COLORS.get(biome_id, deterministic_color(biome_id))


def get_block_alpha(state: BlockState) -> float:
    if state.id in ("minecraft:water", "minecraft:glass", "minecraft:glass_pane"):
        return 0.55
    if state.id == "minecraft:lava":
        return 0.85
    return 1.0


def is_foliage_block(state: BlockState) -> bool:
    name = state.short_name
    return name.endswith("_leaves") or name.endswith("_log") or name.endswith("_wood")


def block_geometry_kind(state: BlockState) -> str:
    """Classify block state into render primitive matching VISUALIZATION_AND_TERRAIN_MATH.md."""
    name = state.short_name
    if name in ("water", "lava"):
        return "fluid"
    if name.endswith("_stairs"):
        return "stairs"
    if name.endswith("_slab"):
        return "slab"
    if name.endswith("_wall") or name.endswith("_fence") or name.endswith("_pane"):
        return "wall_fence_pane"
    if name.endswith("_door") or name.endswith("_trapdoor"):
        return "door_trapdoor"
    return "full_cube"


def _apply_tint(rgb: tuple[int, int, int], tint: tuple[int, int, int]) -> tuple[int, int, int]:
    return (
        max(0, min(255, int(rgb[0] * tint[0] / 255.0))),
        max(0, min(255, int(rgb[1] * tint[1] / 255.0))),
        max(0, min(255, int(rgb[2] * tint[2] / 255.0))),
    )


def load_local_jar_average_colors(jar_path: str | Path, allowed_roots: list[Path]) -> dict[str, tuple[int, int, int]]:
    """Optional runtime-only texture color extractor from user-supplied local client JAR.

    Uses numpy for fast extraction, applies default Plains biome tint to grayscale
    grass/foliage/water textures, enforces path allowlisting, and never persists
    extracted textures into the repository.
    """
    resolved = resolve_allowed_path(jar_path, allowed_roots)
    if not resolved.is_file():
        raise FileNotFoundError(f"Local texture archive not found: {resolved}")
    colors: dict[str, tuple[int, int, int]] = {}
    prefix = "assets/minecraft/textures/block/"
    with zipfile.ZipFile(resolved, "r") as zf:
        for info in zf.infolist():
            if not (info.filename.startswith(prefix) and info.filename.endswith(".png")):
                continue
            stem = info.filename[len(prefix) : -4]
            with zf.open(info) as fh:
                arr = np.asarray(Image.open(fh).convert("RGBA"))
            mask = arr[:, :, 3] > 32
            if not np.any(mask):
                continue
            mean_rgb = arr[mask, :3].mean(axis=0)
            rgb = (int(round(float(mean_rgb[0]))), int(round(float(mean_rgb[1]))), int(round(float(mean_rgb[2]))))
            if stem in _GRASS_TINT_STEMS:
                rgb = _apply_tint(rgb, _GRASS_TINT)
            elif (stem.endswith("_leaves") or stem == "vine") and stem not in _NON_TINTED_LEAVES:
                rgb = _apply_tint(rgb, _FOLIAGE_TINT)
            elif stem in _WATER_TINT_STEMS:
                rgb = _apply_tint(rgb, _WATER_TINT)
            colors[f"minecraft:{stem}"] = rgb
    return colors
