"""Clean-room material color palette and optional allowlisted local texture loader."""

from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path
from typing import Any

from PIL import Image

from mcbuilder_core.block_state import BlockState
from mcbuilder_core.security import resolve_allowed_path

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
    "unloaded": (51, 65, 85),
}


def deterministic_color(identifier: str) -> tuple[int, int, int]:
    digest = hashlib.sha256(identifier.encode("utf-8")).digest()
    return (80 + digest[0] % 150, 80 + digest[1] % 150, 80 + digest[2] % 150)


def get_block_color(state: BlockState, custom_palette: dict[str, tuple[int, int, int]] | None = None) -> tuple[int, int, int]:
    if custom_palette and state.id in custom_palette:
        return custom_palette[state.id]
    if state.id in CLEAN_ROOM_COLORS:
        return CLEAN_ROOM_COLORS[state.id]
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


def load_local_jar_average_colors(jar_path: str | Path, allowed_roots: list[Path]) -> dict[str, tuple[int, int, int]]:
    """Optional runtime-only texture color extractor from user-supplied local client JAR.

    Enforces path allowlisting and never persists extracted textures into the repository.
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
                img = Image.open(fh).convert("RGBA")
                pixels = [p[:3] for p in img.getdata() if p[3] > 32]
                if pixels:
                    r = sum(p[0] for p in pixels) // len(pixels)
                    g = sum(p[1] for p in pixels) // len(pixels)
                    b = sum(p[2] for p in pixels) // len(pixels)
                    colors[f"minecraft:{stem}"] = (r, g, b)
    return colors
