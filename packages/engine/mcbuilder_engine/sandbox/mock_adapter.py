"""Deterministic in-memory WorldAdapter for fast unit & integration tests."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from mcbuilder_core.block_state import BlockState
from mcbuilder_core.coords import BoundingBox, Mirror, Rotation
from mcbuilder_core.versions import DEFAULT_MC_VERSION, SUPPORTED_MC_VERSIONS, get_version_profile
from mcbuilder_core.voxel import AIR_ID, BlockEntityRecord, EntityRecord, UNLOADED_ID, VoxelCellKind, VoxelVolume

# Clean-room synthetic registry fixture representing key Minecraft 26.2 blocks & biomes
DEFAULT_BLOCK_REGISTRY: list[dict[str, Any]] = [
    {"id": "minecraft:air", "properties": {}, "has_collision": False, "gravity": False, "flammability": 0, "needs_support": False},
    {"id": "minecraft:structure_void", "properties": {}, "has_collision": False, "gravity": False, "flammability": 0, "needs_support": False},
    {"id": "minecraft:stone", "properties": {}, "has_collision": True, "gravity": False, "flammability": 0, "needs_support": False},
    {"id": "minecraft:deepslate", "properties": {"axis": ["x", "y", "z"]}, "has_collision": True, "gravity": False, "flammability": 0, "needs_support": False},
    {"id": "minecraft:deepslate_bricks", "properties": {}, "has_collision": True, "gravity": False, "flammability": 0, "needs_support": False},
    {"id": "minecraft:deepslate_brick_stairs", "properties": {"facing": ["north", "south", "east", "west"], "half": ["top", "bottom"], "shape": ["straight", "inner_left", "inner_right", "outer_left", "outer_right"], "waterlogged": ["true", "false"]}, "has_collision": True, "gravity": False, "flammability": 0, "needs_support": False},
    {"id": "minecraft:deepslate_brick_slab", "properties": {"type": ["top", "bottom", "double"], "waterlogged": ["true", "false"]}, "has_collision": True, "gravity": False, "flammability": 0, "needs_support": False},
    {"id": "minecraft:deepslate_brick_wall", "properties": {"north": ["none", "low", "tall"], "south": ["none", "low", "tall"], "east": ["none", "low", "tall"], "west": ["none", "low", "tall"], "up": ["true", "false"], "waterlogged": ["true", "false"]}, "has_collision": True, "gravity": False, "flammability": 0, "needs_support": False},
    {"id": "minecraft:stone_bricks", "properties": {}, "has_collision": True, "gravity": False, "flammability": 0, "needs_support": False},
    {"id": "minecraft:cracked_stone_bricks", "properties": {}, "has_collision": True, "gravity": False, "flammability": 0, "needs_support": False},
    {"id": "minecraft:mossy_stone_bricks", "properties": {}, "has_collision": True, "gravity": False, "flammability": 0, "needs_support": False},
    {"id": "minecraft:stone_brick_stairs", "properties": {"facing": ["north", "south", "east", "west"], "half": ["top", "bottom"], "shape": ["straight", "inner_left", "inner_right", "outer_left", "outer_right"], "waterlogged": ["true", "false"]}, "has_collision": True, "gravity": False, "flammability": 0, "needs_support": False},
    {"id": "minecraft:stone_brick_slab", "properties": {"type": ["top", "bottom", "double"], "waterlogged": ["true", "false"]}, "has_collision": True, "gravity": False, "flammability": 0, "needs_support": False},
    {"id": "minecraft:stone_brick_wall", "properties": {"north": ["none", "low", "tall"], "south": ["none", "low", "tall"], "east": ["none", "low", "tall"], "west": ["none", "low", "tall"], "up": ["true", "false"], "waterlogged": ["true", "false"]}, "has_collision": True, "gravity": False, "flammability": 0, "needs_support": False},
    {"id": "minecraft:cobblestone", "properties": {}, "has_collision": True, "gravity": False, "flammability": 0, "needs_support": False},
    {"id": "minecraft:mossy_cobblestone", "properties": {}, "has_collision": True, "gravity": False, "flammability": 0, "needs_support": False},
    {"id": "minecraft:dark_oak_planks", "properties": {}, "has_collision": True, "gravity": False, "flammability": 20, "needs_support": False},
    {"id": "minecraft:dark_oak_log", "properties": {"axis": ["x", "y", "z"]}, "has_collision": True, "gravity": False, "flammability": 5, "needs_support": False},
    {"id": "minecraft:dark_oak_stairs", "properties": {"facing": ["north", "south", "east", "west"], "half": ["top", "bottom"], "shape": ["straight", "inner_left", "inner_right", "outer_left", "outer_right"], "waterlogged": ["true", "false"]}, "has_collision": True, "gravity": False, "flammability": 20, "needs_support": False},
    {"id": "minecraft:dark_oak_slab", "properties": {"type": ["top", "bottom", "double"], "waterlogged": ["true", "false"]}, "has_collision": True, "gravity": False, "flammability": 20, "needs_support": False},
    {"id": "minecraft:dark_oak_fence", "properties": {"north": ["true", "false"], "south": ["true", "false"], "east": ["true", "false"], "west": ["true", "false"], "waterlogged": ["true", "false"]}, "has_collision": True, "gravity": False, "flammability": 20, "needs_support": False},
    {"id": "minecraft:dark_oak_door", "properties": {"facing": ["north", "south", "east", "west"], "half": ["upper", "lower"], "hinge": ["left", "right"], "open": ["true", "false"], "powered": ["true", "false"]}, "has_collision": True, "gravity": False, "flammability": 0, "needs_support": True},
    {"id": "minecraft:dark_oak_trapdoor", "properties": {"facing": ["north", "south", "east", "west"], "half": ["top", "bottom"], "open": ["true", "false"], "powered": ["true", "false"], "waterlogged": ["true", "false"]}, "has_collision": True, "gravity": False, "flammability": 0, "needs_support": False},
    {"id": "minecraft:oak_planks", "properties": {}, "has_collision": True, "gravity": False, "flammability": 20, "needs_support": False},
    {"id": "minecraft:oak_log", "properties": {"axis": ["x", "y", "z"]}, "has_collision": True, "gravity": False, "flammability": 5, "needs_support": False},
    {"id": "minecraft:oak_leaves", "properties": {"distance": [str(i) for i in range(1, 8)], "persistent": ["true", "false"], "waterlogged": ["true", "false"]}, "has_collision": True, "gravity": False, "flammability": 60, "needs_support": False},
    {"id": "minecraft:oak_stairs", "properties": {"facing": ["north", "south", "east", "west"], "half": ["top", "bottom"], "shape": ["straight", "inner_left", "inner_right", "outer_left", "outer_right"], "waterlogged": ["true", "false"]}, "has_collision": True, "gravity": False, "flammability": 20, "needs_support": False},
    {"id": "minecraft:oak_slab", "properties": {"type": ["top", "bottom", "double"], "waterlogged": ["true", "false"]}, "has_collision": True, "gravity": False, "flammability": 20, "needs_support": False},
    {"id": "minecraft:oak_door", "properties": {"facing": ["north", "south", "east", "west"], "half": ["upper", "lower"], "hinge": ["left", "right"], "open": ["true", "false"], "powered": ["true", "false"]}, "has_collision": True, "gravity": False, "flammability": 0, "needs_support": True},
    {"id": "minecraft:spruce_planks", "properties": {}, "has_collision": True, "gravity": False, "flammability": 20, "needs_support": False},
    {"id": "minecraft:spruce_stairs", "properties": {"facing": ["north", "south", "east", "west"], "half": ["top", "bottom"], "shape": ["straight", "inner_left", "inner_right", "outer_left", "outer_right"], "waterlogged": ["true", "false"]}, "has_collision": True, "gravity": False, "flammability": 20, "needs_support": False},
    {"id": "minecraft:spruce_slab", "properties": {"type": ["top", "bottom", "double"], "waterlogged": ["true", "false"]}, "has_collision": True, "gravity": False, "flammability": 20, "needs_support": False},
    {"id": "minecraft:grass_block", "properties": {"snowy": ["true", "false"]}, "has_collision": True, "gravity": False, "flammability": 0, "needs_support": False},
    {"id": "minecraft:dirt", "properties": {}, "has_collision": True, "gravity": False, "flammability": 0, "needs_support": False},
    {"id": "minecraft:sand", "properties": {}, "has_collision": True, "gravity": True, "flammability": 0, "needs_support": False},
    {"id": "minecraft:gravel", "properties": {}, "has_collision": True, "gravity": True, "flammability": 0, "needs_support": False},
    {"id": "minecraft:water", "properties": {"level": [str(i) for i in range(16)]}, "has_collision": False, "gravity": False, "flammability": 0, "needs_support": False},
    {"id": "minecraft:lava", "properties": {"level": [str(i) for i in range(16)]}, "has_collision": False, "gravity": False, "flammability": 0, "needs_support": False},
    {"id": "minecraft:glass_pane", "properties": {"north": ["true", "false"], "south": ["true", "false"], "east": ["true", "false"], "west": ["true", "false"], "waterlogged": ["true", "false"]}, "has_collision": True, "gravity": False, "flammability": 0, "needs_support": False},
    {"id": "minecraft:torch", "properties": {}, "has_collision": False, "gravity": False, "flammability": 0, "needs_support": True},
    {"id": "minecraft:lantern", "properties": {"hanging": ["true", "false"], "waterlogged": ["true", "false"]}, "has_collision": True, "gravity": False, "flammability": 0, "needs_support": True},
    {"id": "minecraft:chest", "properties": {"facing": ["north", "south", "east", "west"], "type": ["single", "left", "right"], "waterlogged": ["true", "false"]}, "has_collision": True, "gravity": False, "flammability": 0, "needs_support": False},
    {"id": "minecraft:jigsaw", "properties": {"orientation": ["down_east", "down_north", "down_south", "down_west", "up_east", "up_north", "up_south", "up_west", "west_up", "east_up", "north_up", "south_up"]}, "has_collision": True, "gravity": False, "flammability": 0, "needs_support": False},
    {"id": "minecraft:white_concrete", "properties": {}, "has_collision": True, "gravity": False, "flammability": 0, "needs_support": False},
    {"id": "minecraft:terracotta", "properties": {}, "has_collision": True, "gravity": False, "flammability": 0, "needs_support": False},
    {"id": "minecraft:carpet", "properties": {}, "has_collision": False, "gravity": False, "flammability": 60, "needs_support": True},
    {"id": "minecraft:spawner", "properties": {}, "has_collision": True, "gravity": False, "flammability": 0, "needs_support": False},
    {"id": "minecraft:campfire", "properties": {"facing": ["north", "south", "east", "west"], "lit": ["true", "false"], "signal_fire": ["true", "false"], "waterlogged": ["true", "false"]}, "has_collision": True, "gravity": False, "flammability": 0, "needs_support": False},
]

DEFAULT_BIOMES: list[str] = [
    "minecraft:plains",
    "minecraft:forest",
    "minecraft:dark_forest",
    "minecraft:pale_garden",
    "minecraft:dappled_forest",
    "minecraft:taiga",
    "minecraft:snowy_taiga",
    "minecraft:desert",
    "minecraft:ocean",
    "minecraft:lush_caves",
    "minecraft:sulfur_caves",
    "minecraft:ice_caves",
    "minecraft:deep_dark",
    "minecraft:mushroom_fields",
]

DEFAULT_ENTITIES: list[str] = [
    "minecraft:zombie",
    "minecraft:skeleton",
    "minecraft:villager",
    "minecraft:creaking",
    "minecraft:frostbite",
    "minecraft:parched",
    "minecraft:camel_husk",
    "minecraft:nautilus",
    "minecraft:zombie_nautilus",
    "minecraft:sulfur_cube",
    "minecraft:item_display",
    "minecraft:block_display",
    "minecraft:marker",
    "minecraft:item_frame",
]

DEFAULT_ITEMS: list[dict[str, Any]] = [
    {"id": "minecraft:diamond_sword", "components": ["minecraft:max_damage", "minecraft:attribute_modifiers"]},
    {"id": "minecraft:emerald", "components": []},
    {"id": "minecraft:ice_ball", "components": []},
    {"id": "minecraft:spear", "components": ["minecraft:max_damage"]},
]

DEFAULT_ENCHANTMENTS: list[dict[str, Any]] = [
    {"id": "minecraft:sharpness", "tags": ["#minecraft:in_enchanting_table", "#minecraft:tradeable"]},
    {"id": "minecraft:unbreaking", "tags": ["#minecraft:in_enchanting_table", "#minecraft:tradeable"]},
]

DEFAULT_TAGS: list[dict[str, Any]] = [
    {"registry": "enchantment", "tag": "#minecraft:in_enchanting_table", "entries_count": 2},
    {"registry": "enchantment", "tag": "#minecraft:tradeable", "entries_count": 2},
    {"registry": "structure", "tag": "#minecraft:eye_of_ender_located", "entries_count": 1},
]

DEFAULT_LOOT_TABLES: list[str] = [
    "minecraft:chests/simple_dungeon",
    "minecraft:entities/zombie",
]

DEFAULT_SOUNDS: list[str] = [
    "minecraft:entity.zombie.ambient",
    "minecraft:block.amethyst_block.chime",
]

DEFAULT_PARTICLES: list[str] = [
    "minecraft:snowflake",
    "minecraft:flame",
    "minecraft:pale_oak_leaves",
]


def save_registry_cache(
    cache_path: Path,
    blocks: list[dict[str, Any]],
    biomes: list[str],
    mc_version: str = DEFAULT_MC_VERSION,
    pack_format: str | None = None,
    data_version: int | None = None,
    entities: list[str] | None = None,
    items: list[dict[str, Any]] | None = None,
    enchantments: list[dict[str, Any]] | None = None,
    tags: list[dict[str, Any]] | None = None,
    loot_tables: list[str] | None = None,
    sounds: list[str] | None = None,
    particles: list[str] | None = None,
) -> Path:
    """Persist live server registry snapshot to a gitignored JSON cache file."""
    prof = SUPPORTED_MC_VERSIONS.get(mc_version)
    eff_fmt = pack_format if pack_format is not None else (prof.pack_format if prof else "129.0")
    eff_dv = data_version if data_version is not None else (prof.data_version if prof else 5141)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "mc_version": mc_version,
        "pack_format": eff_fmt,
        "data_version": eff_dv,
        "blocks": blocks,
        "biomes": biomes,
    }
    for k, v in (
        ("entities", entities),
        ("items", items),
        ("enchantments", enchantments),
        ("tags", tags),
        ("loot_tables", loot_tables),
        ("sounds", sounds),
        ("particles", particles),
    ):
        if v is not None:
            payload[k] = v
    cache_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return cache_path


def load_registry_cache(cache_path: Path) -> dict[str, Any] | None:
    """Load cached MC 26.2 block/biome registry snapshot if present and valid."""
    if not cache_path.is_file():
        return None
    try:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("blocks"), list) and data["blocks"]:
            return data
    except Exception:
        return None
    return None


class MockWorldAdapter:
    """Deterministic in-memory Sandbox world modeling terrain, unloaded chunks, caves, biomes, and light."""

    def __init__(
        self,
        seed: int = 4209,
        mc_version: str = DEFAULT_MC_VERSION,
        pack_format: str | None = None,
        data_version: int | None = None,
        registry_cache_path: Path | None = None,
    ) -> None:
        self.seed = seed
        prof = SUPPORTED_MC_VERSIONS.get(mc_version)
        self.mc_version = mc_version
        self.pack_format = pack_format if pack_format is not None else (prof.pack_format if prof else "129.0")
        self.data_version = data_version if data_version is not None else (prof.data_version if prof else 5141)
        self.registry_cache_path = registry_cache_path
        cached = load_registry_cache(registry_cache_path) if registry_cache_path is not None else None
        if cached is not None:
            self._blocks: list[dict[str, Any]] = cached["blocks"]
            self._biomes: list[str] = cached.get("biomes") or DEFAULT_BIOMES
            self._entities: list[str] = cached.get("entities") or DEFAULT_ENTITIES
            self._items: list[dict[str, Any]] = cached.get("items") or DEFAULT_ITEMS
            self._enchantments: list[dict[str, Any]] = cached.get("enchantments") or DEFAULT_ENCHANTMENTS
            self._tags: list[dict[str, Any]] = cached.get("tags") or DEFAULT_TAGS
            self._loot_tables: list[str] = cached.get("loot_tables") or DEFAULT_LOOT_TABLES
            self._sounds: list[str] = cached.get("sounds") or DEFAULT_SOUNDS
            self._particles: list[str] = cached.get("particles") or DEFAULT_PARTICLES
            self.mc_version = str(cached.get("mc_version", self.mc_version))
            self.pack_format = str(cached.get("pack_format", self.pack_format))
            cached_prof = SUPPORTED_MC_VERSIONS.get(self.mc_version)
            self.data_version = int(cached.get("data_version", cached_prof.data_version if cached_prof else self.data_version))
            self._registry_source = "cache"
        else:
            self._blocks = DEFAULT_BLOCK_REGISTRY
            self._biomes = DEFAULT_BIOMES
            self._entities = DEFAULT_ENTITIES
            self._items = DEFAULT_ITEMS
            self._enchantments = DEFAULT_ENCHANTMENTS
            self._tags = DEFAULT_TAGS
            self._loot_tables = DEFAULT_LOOT_TABLES
            self._sounds = DEFAULT_SOUNDS
            self._particles = DEFAULT_PARTICLES
            self._registry_source = "synthetic"
        self.loaded_chunks: set[tuple[int, int]] = set()
        self.overrides: dict[tuple[int, int, int], BlockState] = {}
        self.block_entities: dict[tuple[int, int, int], BlockEntityRecord] = {}
        self.entities: list[EntityRecord] = []
        self.registered_structures: dict[str, VoxelVolume] = {}
        self.registered_pools: dict[str, list[str]] = {}
        self.min_y = -64
        self.max_y = 320
        self.sea_level = 63

    def _terrain_height(self, x: int, z: int) -> int:
        import math
        s = (self.seed % 97) * 0.1
        h = 64 + 6.0 * math.sin((x + s) / 14.0) * math.cos((z - s) / 14.0) + 2.0 * math.sin(x / 6.0)
        return int(round(h))

    def _biome_at(self, x: int, y: int, z: int) -> str:
        if y < 48:
            return "minecraft:sulfur_caves" if x >= 0 else "minecraft:lush_caves"
        if x < -20:
            return "minecraft:snowy_taiga"
        if x > 20 and z > 10:
            return "minecraft:dark_forest"
        if z < -25:
            return "minecraft:desert"
        return "minecraft:plains"

    def health(self) -> dict[str, Any]:
        return {
            "ok": True,
            "mc_version": self.mc_version,
            "data_version": self.data_version,
            "pack_format": self.pack_format,
            "java_version": "mock",
            "allow_chunk_gen": True,
            "adapter": "mock",
        }

    def server_status(self) -> dict[str, Any]:
        out = self.health()
        out.update(
            {
                "seed": self.seed,
                "dimension": "minecraft:overworld",
                "min_y": self.min_y,
                "max_y": self.max_y,
                "sea_level": self.sea_level,
                "loaded_chunks": len(self.loaded_chunks),
                "loaded_blocks": len(self._blocks),
                "registry_source": self._registry_source,
                "dimensions": ["minecraft:overworld", "minecraft:the_nether", "minecraft:the_end"],
            }
        )
        return out

    def registry_query(self, category: str = "summary", query: str = "", limit: int = 2000) -> dict[str, Any]:
        q = query.lower().lstrip("#") if category == "tags" else query.lower()
        if category == "summary":
            return {
                "category": "summary",
                "mc_version": self.mc_version,
                "pack_format": self.pack_format,
                "block_count": len(self._blocks),
                "biome_count": len(self._biomes),
                "structure_count": len(self.registered_structures),
                "entity_count": len(self._entities),
                "item_count": len(self._items),
                "enchantment_count": len(self._enchantments),
                "sound_count": len(self._sounds),
                "particle_count": len(self._particles),
                "loot_table_count": len(self._loot_tables),
                "registry_source": self._registry_source,
            }
        if category == "blocks":
            items = [b for b in self._blocks if not q or q in b["id"].lower()][:limit]
            return {"category": "blocks", "mc_version": self.mc_version, "pack_format": self.pack_format, "items": items, "count": len(items), "registry_source": self._registry_source}
        if category == "biomes":
            items = [b for b in self._biomes if not q or q in b.lower()][:limit]
            return {"category": "biomes", "mc_version": self.mc_version, "pack_format": self.pack_format, "items": items, "count": len(items), "registry_source": self._registry_source}
        if category == "structures":
            items = [s for s in self.registered_structures if not q or q in s.lower()]
            return {"category": "structures", "mc_version": self.mc_version, "pack_format": self.pack_format, "items": items, "count": len(items)}
        if category == "entities":
            items = [e for e in self._entities if not q or q in e.lower()][:limit]
            return {"category": "entities", "mc_version": self.mc_version, "pack_format": self.pack_format, "items": items, "count": len(items)}
        if category == "items":
            items = [it for it in self._items if not q or q in it["id"].lower()][:limit]
            return {"category": "items", "mc_version": self.mc_version, "pack_format": self.pack_format, "items": items, "count": len(items)}
        if category == "enchantments":
            items = [en for en in self._enchantments if not q or q in en["id"].lower()][:limit]
            return {"category": "enchantments", "mc_version": self.mc_version, "pack_format": self.pack_format, "items": items, "count": len(items)}
        if category == "tags":
            items = [tg for tg in self._tags if not q or q in tg["tag"].lower()][:limit]
            return {"category": "tags", "mc_version": self.mc_version, "pack_format": self.pack_format, "items": items, "count": len(items)}
        if category == "loot_tables":
            items = [lt for lt in self._loot_tables if not q or q in lt.lower()][:limit]
            return {"category": "loot_tables", "mc_version": self.mc_version, "pack_format": self.pack_format, "items": items, "count": len(items)}
        if category == "sounds":
            items = [sn for sn in self._sounds if not q or q in sn.lower()][:limit]
            return {"category": "sounds", "mc_version": self.mc_version, "pack_format": self.pack_format, "items": items, "count": len(items)}
        if category == "particles":
            items = [pt for pt in self._particles if not q or q in pt.lower()][:limit]
            return {"category": "particles", "mc_version": self.mc_version, "pack_format": self.pack_format, "items": items, "count": len(items)}
        raise ValueError(f"Unsupported registry category: {category}")

    def datapack_validate(self, pack_path: str) -> dict[str, Any]:
        root = Path(pack_path)
        diagnostics: list[dict[str, Any]] = []
        checked = 0
        if not root.is_dir():
            return {"ok": False, "json_checked": 0, "diagnostics": [{"test_id": "DP_MISSING", "severity": "ERROR", "file": str(root), "message": "Directory does not exist"}]}
        mcmeta = root / "pack.mcmeta"
        if not mcmeta.is_file():
            diagnostics.append({"test_id": "DP_NO_MCMETA", "severity": "ERROR", "file": str(mcmeta), "message": "Missing pack.mcmeta"})
        for p in root.rglob("*.json"):
            checked += 1
            try:
                json.loads(p.read_text(encoding="utf-8"))
            except json.JSONDecodeError as ex:
                diagnostics.append({"test_id": "DP_JSON_SYNTAX", "severity": "ERROR", "file": str(p), "message": f"Line {ex.lineno}: {ex.msg}"})
        if mcmeta.is_file():
            checked += 1
            try:
                meta = json.loads(mcmeta.read_text(encoding="utf-8"))
                if "pack" not in meta:
                    diagnostics.append({"test_id": "DP_META_SCHEMA", "severity": "ERROR", "file": str(mcmeta), "message": "Missing 'pack' object"})
            except json.JSONDecodeError as ex:
                diagnostics.append({"test_id": "DP_JSON_SYNTAX", "severity": "ERROR", "file": str(mcmeta), "message": f"Line {ex.lineno}: {ex.msg}"})
        return {"ok": len(diagnostics) == 0, "json_checked": checked, "diagnostics": diagnostics}

    def sandbox_ensure_chunks(self, bounds: BoundingBox, dimension: str = "minecraft:overworld") -> dict[str, Any]:
        c_count = 0
        for cz in range(bounds.z1 >> 4, (bounds.z2 >> 4) + 1):
            for cx in range(bounds.x1 >> 4, (bounds.x2 >> 4) + 1):
                self.loaded_chunks.add((cx, cz))
                c_count += 1
        return {"ok": True, "chunks_ensured": c_count, "dimension": dimension}

    def _base_block(self, x: int, y: int, z: int) -> BlockState:
        override = self.overrides.get((x, y, z))
        if override is not None:
            return override
        h = self._terrain_height(x, z)
        # Deterministic cave pocket below surface for testing cave detection
        if 42 <= y <= 50 and -4 <= x <= 4 and -4 <= z <= 4:
            return BlockState(id="minecraft:air")
        if y < h - 3:
            return BlockState(id="minecraft:stone")
        if y < h:
            return BlockState(id="minecraft:dirt")
        if y == h:
            return BlockState(id="minecraft:grass_block")
        if y <= self.sea_level:
            return BlockState(id="minecraft:water")
        return BlockState(id="minecraft:air")

    def read_region(
        self,
        bounds: BoundingBox,
        dimension: str = "minecraft:overworld",
        include_light: bool = True,
        include_biomes: bool = True,
        include_entities: bool = True,
        heightmaps: bool = True,
    ) -> tuple[VoxelVolume, dict[str, Any]]:
        vol = VoxelVolume(bounds.width, bounds.height, bounds.depth, origin=bounds.origin, default_fill=VoxelCellKind.UNLOADED)
        hm_motion: list[int] = []
        hm_world: list[int] = []
        hm_ocean: list[int] = []
        unloaded_cols = 0

        for z in range(bounds.z1, bounds.z2 + 1):
            for x in range(bounds.x1, bounds.x2 + 1):
                if (x >> 4, z >> 4) not in self.loaded_chunks:
                    unloaded_cols += 1
                    if heightmaps:
                        hm_motion.append(-9999)
                        hm_world.append(-9999)
                        hm_ocean.append(-9999)
                    continue
                if heightmaps:
                    h = self._terrain_height(x, z)
                    hm_motion.append(h + 1)
                    hm_world.append(max(h, self.sea_level) + 1)
                    hm_ocean.append(h + 1)
                for y in range(bounds.y1, bounds.y2 + 1):
                    lx, ly, lz = x - bounds.x1, y - bounds.y1, z - bounds.z1
                    bs = self._base_block(x, y, z)
                    vol.set_local(lx, ly, lz, bs)
                    if include_biomes:
                        vol.biomes[(lx, ly, lz)] = self._biome_at(x, y, z)
                    if include_light:
                        surf = self._terrain_height(x, z)
                        sky = 15 if y > surf else 0
                        blk = 14 if bs.id in ("minecraft:torch", "minecraft:lantern") else 0
                        vol.block_light[(lx, ly, lz)] = blk
                        vol.sky_light[(lx, ly, lz)] = sky
                    if (x, y, z) in self.block_entities:
                        be = self.block_entities[(x, y, z)]
                        vol.block_entities[(lx, ly, lz)] = BlockEntityRecord(pos=(lx, ly, lz), id=be.id, data=dict(be.data))

        if include_entities:
            for e in self.entities:
                if bounds.contains(int(e.pos[0]), int(e.pos[1]), int(e.pos[2])):
                    vol.entities.append(
                        EntityRecord(
                            pos=(e.pos[0] - bounds.x1, e.pos[1] - bounds.y1, e.pos[2] - bounds.z1),
                            id=e.id,
                            rotation=e.rotation,
                            data=dict(e.data),
                        )
                    )

        meta: dict[str, Any] = {"dimension": dimension, "unloaded_columns": unloaded_cols}
        if heightmaps:
            meta["heightmaps"] = {
                "MOTION_BLOCKING_NO_LEAVES": hm_motion,
                "WORLD_SURFACE": hm_world,
                "OCEAN_FLOOR": hm_ocean,
            }
        return vol, meta

    def place_blocks(
        self,
        volume: VoxelVolume,
        dimension: str = "minecraft:overworld",
        include_air: bool = True,
    ) -> dict[str, Any]:
        placed = 0
        for lx, ly, lz, bs in volume.iter_explicit_cells(include_air=include_air):
            if bs.is_structure_void:
                continue
            wx = volume.origin.x + lx
            wy = volume.origin.y + ly
            wz = volume.origin.z + lz
            self.loaded_chunks.add((wx >> 4, wz >> 4))
            self.overrides[(wx, wy, wz)] = bs
            placed += 1
        for (lx, ly, lz), be in volume.block_entities.items():
            wx, wy, wz = volume.origin.x + lx, volume.origin.y + ly, volume.origin.z + lz
            self.block_entities[(wx, wy, wz)] = BlockEntityRecord(pos=(wx, wy, wz), id=be.id, data=dict(be.data))
        return {"ok": True, "placed": placed, "dimension": dimension}

    def place_structure(
        self,
        structure_id: str,
        x: int,
        y: int,
        z: int,
        rotation: str = "NONE",
        mirror: str = "NONE",
        dimension: str = "minecraft:overworld",
    ) -> dict[str, Any]:
        template = self.registered_structures.get(structure_id)
        if template is None:
            return {"ok": False, "command": f"place structure {structure_id}", "output": f"Unknown structure: {structure_id}"}
        transformed = template.transformed(Rotation(rotation), Mirror(mirror))
        transformed.origin = template.origin.__class__(x=x, y=y, z=z)
        res = self.place_blocks(transformed, dimension=dimension, include_air=True)
        # Simulate beard_thin foundation fill under solid base
        for lz in range(transformed.depth):
            for lx in range(transformed.width):
                base = transformed.get_local(lx, 0, lz)
                if base is not None and not base.is_air and not base.is_structure_void:
                    wx, wz = x + lx, z + lz
                    for fy in range(y - 1, max(self.min_y, y - 4), -1):
                        cur = self._base_block(wx, fy, wz)
                        if cur.is_air or cur.is_fluid:
                            self.overrides[(wx, fy, wz)] = BlockState(id="minecraft:dirt")
                        else:
                            break
        return {"ok": True, "placed": res["placed"], "structure_id": structure_id}

    def place_jigsaw(
        self,
        pool_id: str,
        target: str,
        max_depth: int,
        x: int,
        y: int,
        z: int,
        dimension: str = "minecraft:overworld",
    ) -> dict[str, Any]:
        pieces = self.registered_pools.get(pool_id, [])
        if not pieces:
            return {"ok": False, "output": f"Unknown pool: {pool_id}"}
        return self.place_structure(pieces[0], x, y, z, dimension=dimension)

    def locate(
        self,
        kind: str,
        target_id: str,
        x: int = 0,
        y: int = 64,
        z: int = 0,
        dimension: str = "minecraft:overworld",
    ) -> dict[str, Any]:
        return {
            "ok": True,
            "kind": kind,
            "target_id": target_id,
            "dimension": dimension,
            "coordinates": [x, y, z],
            "x": x,
            "y": y,
            "z": z,
            "distance_blocks": 0,
            "output": f"Located {target_id} at [{x}, {y}, {z}]",
        }

    def run_commands(
        self,
        commands: list[str],
        tick_steps: int = 0,
        dimension: str = "minecraft:overworld",
    ) -> dict[str, Any]:
        results = [
            {"command": c, "ok": True, "result_code": 1, "output": f"mock executed: {c}"}
            for c in commands
            if c.strip()
        ]
        return {
            "ok": True,
            "dimension": dimension,
            "commands_executed": len(results),
            "results": results,
            "ticks_simulated": max(0, int(tick_steps)),
            "mspt_avg_ms": 0.5,
            "mspt_max_ms": 1.0,
            "tps_avg": 20.0,
            "server_avg_mspt_ms": 0.5,
        }

    def inspect_entities(
        self,
        dimension: str = "minecraft:overworld",
        center: tuple[float, float, float] = (0.0, 64.0, 0.0),
        radius: float = 32.0,
        limit: int = 200,
    ) -> dict[str, Any]:
        cx, cy, cz = center
        r2 = radius * radius
        out = []
        for ent in self.entities:
            dx, dy, dz = ent.pos[0] - cx, ent.pos[1] - cy, ent.pos[2] - cz
            if dx * dx + dy * dy + dz * dz <= r2:
                out.append(
                    {
                        "type": ent.id,
                        "pos": list(ent.pos),
                        "motion": [0.0, 0.0, 0.0],
                        "rotation": list(ent.rotation),
                        "tags": list(ent.data.get("Tags", [])),
                        "scoreboard": dict(ent.data.get("scoreboard", {})),
                    }
                )
                if len(out) >= limit:
                    break
        return {
            "dimension": dimension,
            "center": [cx, cy, cz],
            "radius": radius,
            "count": len(out),
            "entities": out,
        }
