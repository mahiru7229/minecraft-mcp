"""Four-tier MBP (Minecraft Building Plan) model and project-level JigsawAssembly graph."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field

from mcbuilder_core.block_state import BlockState
from mcbuilder_core.coords import Facing
from mcbuilder_core.models import Provenance
from mcbuilder_core.versions import DEFAULT_MC_VERSION
from mcbuilder_core.voxel import BlockEntityRecord, EntityRecord, VoxelCellKind, VoxelVolume


class BoundsSpec(BaseModel):
    width: int = Field(ge=1, le=128)
    height: int = Field(ge=1, le=128)
    depth: int = Field(ge=1, le=128)


class OriginSpec(BaseModel):
    x: int = 0
    y: int = 0
    z: int = 0


class FloorSpec(BaseModel):
    id: str
    y_min: int
    y_floor: int
    y_ceiling: int
    purpose: str = ""


class RoomSpec(BaseModel):
    id: str
    name: str
    floor_id: str
    bounds: dict[str, int]  # x1, y1, z1, x2, y2, z2 (local coords)
    purpose: str = ""
    min_clearance_y: int = 2
    light_policy: str = "no_hostile_spawn"


class JigsawSocketSpec(BaseModel):
    name: str
    target_pool: str
    target_name: str
    facing: Facing = Facing.NORTH
    joint: Literal["rollable", "aligned"] = "aligned"
    final_state: str = "minecraft:air"
    pos: tuple[int, int, int]
    selection_priority: int = 0
    placement_priority: int = 0


class ConnectionSpec(BaseModel):
    id: str
    kind: Literal["door", "archway", "staircase", "corridor", "jigsaw"]
    connects: list[str] = Field(default_factory=list)
    pos: tuple[int, int, int] | None = None
    jigsaw: JigsawSocketSpec | None = None


class ComponentRefSpec(BaseModel):
    id: str
    type: str
    required: bool = True
    depends_on: list[str] = Field(default_factory=list)
    bounds: dict[str, int] | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)


class PrimitiveSpec(BaseModel):
    op: Literal["fill", "hollow", "walls", "set"]
    x1: int
    y1: int
    z1: int
    x2: int | None = None
    y2: int | None = None
    z2: int | None = None
    block: str  # palette symbol or full block state


class BlueprintMBP(BaseModel):
    """Four-tier MBP single source of truth for planned, imported, or observed structures."""

    schema_version: str = "1.0.0"
    id: str
    name: str = ""
    mc_target: str = DEFAULT_MC_VERSION
    provenance: Provenance = Provenance.BLUEPRINT_PLANNED
    origin: OriginSpec = Field(default_factory=OriginSpec)
    bounds: BoundsSpec
    front_facing: Facing = Facing.SOUTH

    # Tier 2: Architectural Semantics
    floors: list[FloorSpec] = Field(default_factory=list)
    rooms: list[RoomSpec] = Field(default_factory=list)
    connections: list[ConnectionSpec] = Field(default_factory=list)
    components: list[ComponentRefSpec] = Field(default_factory=list)

    # Tier 3: Palette
    palette: dict[str, str] = Field(default_factory=dict)

    # Tier 4: Placement Layers (3 representations compiled into one VoxelVolume)
    primitives: list[PrimitiveSpec] = Field(default_factory=list)
    layers: dict[int, list[str]] = Field(default_factory=dict)  # local y -> rows along +Z, chars along +X
    overrides: list[dict[str, Any]] = Field(default_factory=list)  # {x, y, z, block}
    block_entities: list[dict[str, Any]] = Field(default_factory=list)  # {x, y, z, id, data}
    entities: list[dict[str, Any]] = Field(default_factory=list)  # {x, y, z, id, rotation, data}

    # Reserved Phase 6 fields (Reference Image pipeline)
    confidence: dict[str, str] = Field(default_factory=dict)  # region_id -> observed|inferred|synthesized
    reference_brief: dict[str, Any] = Field(default_factory=dict)

    def resolve_block(self, spec: str) -> str:
        return self.palette.get(spec, spec)

    def compile_volume(self) -> VoxelVolume:
        """Compile all Tier 4 representations (primitives -> layers -> overrides -> block_entities) into VoxelVolume."""
        vol = VoxelVolume(
            self.bounds.width,
            self.bounds.height,
            self.bounds.depth,
            origin=(self.origin.x, self.origin.y, self.origin.z),
            default_fill=VoxelCellKind.AIR,
        )

        # 1. Parametric primitives
        for prim in self.primitives:
            state = self.resolve_block(prim.block)
            x2 = prim.x1 if prim.x2 is None else prim.x2
            y2 = prim.y1 if prim.y2 is None else prim.y2
            z2 = prim.z1 if prim.z2 is None else prim.z2
            if prim.op == "set":
                if vol.in_bounds_local(prim.x1, prim.y1, prim.z1):
                    vol.set_local(prim.x1, prim.y1, prim.z1, state)
            elif prim.op == "fill":
                vol.fill_local(prim.x1, prim.y1, prim.z1, x2, y2, z2, state)
            elif prim.op in ("hollow", "walls"):
                ax1, ax2 = min(prim.x1, x2), max(prim.x1, x2)
                ay1, ay2 = min(prim.y1, y2), max(prim.y1, y2)
                az1, az2 = min(prim.z1, z2), max(prim.z1, z2)
                for y in range(ay1, ay2 + 1):
                    for z in range(az1, az2 + 1):
                        for x in range(ax1, ax2 + 1):
                            if not vol.in_bounds_local(x, y, z):
                                continue
                            on_xz = x in (ax1, ax2) or z in (az1, az2)
                            on_y = y in (ay1, ay2)
                            if (prim.op == "walls" and on_xz) or (prim.op == "hollow" and (on_xz or on_y)):
                                vol.set_local(x, y, z, state)
                            elif prim.op == "hollow":
                                vol.set_local(x, y, z, "minecraft:air")

        # 2. Per-Y ASCII layer grids ('.' = leave existing, ' ' = air unless mapped, 'V' = structure_void if mapped)
        for y_key, rows in sorted(self.layers.items()):
            ly = int(y_key)
            if not (0 <= ly < vol.height):
                continue
            for lz, row in enumerate(rows):
                if lz >= vol.depth:
                    break
                for lx, ch in enumerate(row):
                    if lx >= vol.width or ch == ".":
                        continue
                    if ch in self.palette:
                        vol.set_local(lx, ly, lz, self.palette[ch])
                    elif ch == " ":
                        vol.set_local(lx, ly, lz, "minecraft:air")

        # 3. Explicit coordinate overrides
        for ov in self.overrides:
            lx, ly, lz = int(ov["x"]), int(ov["y"]), int(ov["z"])
            if vol.in_bounds_local(lx, ly, lz):
                vol.set_local(lx, ly, lz, self.resolve_block(ov["block"]))

        # 4. Jigsaw sockets embedded directly as minecraft:jigsaw blocks + block entities
        for conn in self.connections:
            if conn.kind == "jigsaw" and conn.jigsaw is not None:
                js = conn.jigsaw
                jx, jy, jz = js.pos
                if vol.in_bounds_local(jx, jy, jz):
                    orient = f"{js.facing.value}_up" if js.facing in (Facing.NORTH, Facing.SOUTH, Facing.EAST, Facing.WEST) else f"{js.facing.value}_north"
                    vol.set_local(jx, jy, jz, BlockState.from_parts("minecraft:jigsaw", {"orientation": orient}))
                    vol.block_entities[(jx, jy, jz)] = BlockEntityRecord(
                        pos=(jx, jy, jz),
                        id="minecraft:jigsaw",
                        data={
                            "name": js.name,
                            "pool": js.target_pool,
                            "target": js.target_name,
                            "final_state": js.final_state,
                            "joint": js.joint,
                            "selection_priority": js.selection_priority,
                            "placement_priority": js.placement_priority,
                        },
                    )

        # 5. Block entities & entities
        for be in self.block_entities:
            pos = (int(be["x"]), int(be["y"]), int(be["z"]))
            vol.block_entities[pos] = BlockEntityRecord(pos=pos, id=be["id"], data=dict(be.get("data", {})))
        for ent in self.entities:
            rot = ent.get("rotation", [0.0, 0.0])
            vol.entities.append(
                EntityRecord(
                    pos=(float(ent["x"]), float(ent["y"]), float(ent["z"])),
                    id=ent["id"],
                    rotation=(float(rot[0]), float(rot[1])),
                    data=dict(ent.get("data", {})),
                )
            )
        return vol

    def to_yaml(self) -> str:
        return yaml.safe_dump(self.model_dump(mode="json"), sort_keys=False)

    @classmethod
    def from_yaml(cls, text: str) -> "BlueprintMBP":
        raw = yaml.safe_load(text)
        return cls.model_validate(raw)

    def save(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.to_yaml(), encoding="utf-8")
        return path


# --- Multi-Piece Jigsaw Assembly Graph (Decision 2A) ---

class PoolElementSpec(BaseModel):
    piece_id: str  # maps to <ns>:<piece_id>.nbt
    weight: int = Field(default=1, ge=1)
    projection: Literal["rigid", "terrain_matching"] = "rigid"
    processors: str = "minecraft:empty"


class TemplatePoolSpec(BaseModel):
    id: str  # e.g. "ashen:tower_base"
    fallback_pool: str = "minecraft:empty"
    elements: list[PoolElementSpec] = Field(default_factory=list)


class StructureGenSpec(BaseModel):
    biomes: str | list[str] = "#minecraft:is_overworld"
    step: str = "surface_structures"
    spawn_overrides: dict[str, Any] = Field(default_factory=dict)
    terrain_adaptation: Literal["none", "beard_thin", "beard_box", "bury", "encapsulate"] = "beard_thin"
    start_pool: str
    start_jigsaw_name: str | None = None
    size: int = Field(default=4, ge=0, le=20)
    max_distance_from_center: int = Field(default=80, ge=1, le=128)
    start_height: dict[str, Any] = Field(default_factory=lambda: {"absolute": 0})
    project_start_to_heightmap: str | None = "WORLD_SURFACE_WG"
    liquid_settings: Literal["apply_waterlogging", "ignore_waterlogging"] = "ignore_waterlogging"
    pool_aliases: list[dict[str, Any]] = Field(default_factory=list)
    use_expansion_hack: bool = False


class StructureSetSpec(BaseModel):
    salt: int = 12345678
    spacing: int = 24
    separation: int = 8
    placement_type: Literal["minecraft:random_spread", "minecraft:concentric_rings"] = "minecraft:random_spread"
    weight: int = 1


class ProcessorRuleSpec(BaseModel):
    id: str  # e.g. "ashen:weathering"
    rules: list[dict[str, Any]] = Field(default_factory=list)


class JigsawAssembly(BaseModel):
    """Project-level multi-piece Jigsaw graph wrapping one or more MBP pieces."""

    schema_version: str = "1.0.0"
    namespace: str
    structure_id: str
    pools: list[TemplatePoolSpec]
    structure: StructureGenSpec
    structure_set: StructureSetSpec = Field(default_factory=StructureSetSpec)
    processors: list[ProcessorRuleSpec] = Field(default_factory=list)
