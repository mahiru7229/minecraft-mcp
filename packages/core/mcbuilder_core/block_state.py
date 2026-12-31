"""Authoritative block state parsing, serialization, and 8-transform rules."""

from __future__ import annotations

from typing import Mapping

from pydantic import BaseModel, ConfigDict, field_validator

from mcbuilder_core.coords import Facing, Mirror, Rotation, mirror_facing, rotate_facing

_STAIR_SHAPE_MIRROR: dict[str, str] = {
    "inner_left": "inner_right",
    "inner_right": "inner_left",
    "outer_left": "outer_right",
    "outer_right": "outer_left",
    "straight": "straight",
}

_HINGE_MIRROR: dict[str, str] = {
    "left": "right",
    "right": "left",
}

_HORIZONTAL_DIRS = ("north", "east", "south", "west")


def normalize_block_id(block_id: str) -> str:
    """Ensure a block ID carries an explicit namespace (default 'minecraft:')."""
    raw = block_id.strip()
    if not raw:
        raise ValueError("Block ID cannot be empty")
    if ":" not in raw:
        return f"minecraft:{raw}"
    return raw


class BlockState(BaseModel):
    """Immutable full Minecraft block state (namespaced ID + sorted string properties)."""

    model_config = ConfigDict(frozen=True)

    id: str
    properties: tuple[tuple[str, str], ...] = ()

    @field_validator("id", mode="before")
    @classmethod
    def _norm_id(cls, value: str) -> str:
        return normalize_block_id(value)

    @property
    def props_dict(self) -> dict[str, str]:
        return dict(self.properties)

    def get_prop(self, key: str, default: str | None = None) -> str | None:
        return self.props_dict.get(key, default)

    def with_props(self, updates: Mapping[str, str]) -> "BlockState":
        merged = self.props_dict
        for k, v in updates.items():
            merged[str(k)] = str(v)
        return BlockState(id=self.id, properties=tuple(sorted(merged.items())))

    @classmethod
    def from_parts(cls, block_id: str, properties: Mapping[str, str | int | bool] | None = None) -> "BlockState":
        props = ()
        if properties:
            props = tuple(sorted((str(k), str(v).lower() if isinstance(v, bool) else str(v)) for k, v in properties.items()))
        return cls(id=block_id, properties=props)

    @classmethod
    def parse(cls, spec: str) -> "BlockState":
        """Parse 'minecraft:oak_stairs[facing=north,half=bottom,shape=straight]'."""
        text = spec.strip()
        if not text:
            raise ValueError("Empty block state specification")
        if "[" not in text:
            return cls(id=text)
        if not text.endswith("]"):
            raise ValueError(f"Malformed block state (missing ']'): {spec}")
        block_id, rest = text.split("[", 1)
        prop_str = rest[:-1].strip()
        if not prop_str:
            return cls(id=block_id)
        props: dict[str, str] = {}
        for item in prop_str.split(","):
            if "=" not in item:
                raise ValueError(f"Malformed property '{item}' in '{spec}'")
            key, value = item.split("=", 1)
            props[key.strip()] = value.strip()
        return cls.from_parts(block_id, props)

    def __str__(self) -> str:
        if not self.properties:
            return self.id
        inner = ",".join(f"{k}={v}" for k, v in self.properties)
        return f"{self.id}[{inner}]"

    @property
    def short_name(self) -> str:
        return self.id.split(":", 1)[1] if ":" in self.id else self.id

    @property
    def is_air(self) -> bool:
        return self.id in ("minecraft:air", "minecraft:cave_air", "minecraft:void_air")

    @property
    def is_structure_void(self) -> bool:
        return self.id == "minecraft:structure_void"

    @property
    def is_fluid(self) -> bool:
        return self.id in ("minecraft:water", "minecraft:lava") or self.get_prop("waterlogged") == "true"


def _transform_orientation(value: str, rotation: Rotation, mirror: Mirror) -> str:
    """Transform Jigsaw 'front_top' orientation string (e.g. 'north_up', 'up_south')."""
    if "_" not in value:
        return value
    front_s, top_s = value.split("_", 1)
    try:
        front = Facing(front_s)
        top = Facing(top_s)
    except ValueError:
        return value
    if mirror != Mirror.NONE:
        front = mirror_facing(front, mirror)
        top = mirror_facing(top, mirror)
    if rotation != Rotation.NONE:
        front = rotate_facing(front, rotation)
        top = rotate_facing(top, rotation)
    return f"{front.value}_{top.value}"


def mirror_block_state(state: BlockState, mirror: Mirror) -> BlockState:
    """Apply Minecraft Mirror transform to directional block state properties."""
    if mirror == Mirror.NONE or not state.properties:
        return state

    props = state.props_dict
    updates: dict[str, str] = {}

    if "facing" in props:
        try:
            old_facing = Facing(props["facing"])
            new_facing = mirror_facing(old_facing, mirror)
            updates["facing"] = new_facing.value
            # Minecraft flips stair shape when mirrored perpendicular to facing,
            # and flips door hinge when mirrored along either axis if facing flips/stays.
            if old_facing != new_facing:
                if "hinge" in props and props["hinge"] in _HINGE_MIRROR:
                    updates["hinge"] = _HINGE_MIRROR[props["hinge"]]
                if state.id.endswith("_stairs") and "shape" in props and props["shape"] in _STAIR_SHAPE_MIRROR:
                    updates["shape"] = _STAIR_SHAPE_MIRROR[props["shape"]]
            else:
                if "hinge" in props and props["hinge"] in _HINGE_MIRROR:
                    updates["hinge"] = _HINGE_MIRROR[props["hinge"]]
                if state.id.endswith("_stairs") and "shape" in props and props["shape"] in _STAIR_SHAPE_MIRROR:
                    updates["shape"] = _STAIR_SHAPE_MIRROR[props["shape"]]
        except ValueError:
            pass

    if "rotation" in props and props["rotation"].isdigit():
        r = int(props["rotation"])
        if 0 <= r < 16:
            if mirror == Mirror.LEFT_RIGHT:
                updates["rotation"] = str((8 - r) % 16)
            elif mirror == Mirror.FRONT_BACK:
                updates["rotation"] = str((16 - r) % 16)

    if "orientation" in props:
        updates["orientation"] = _transform_orientation(props["orientation"], Rotation.NONE, mirror)

    if any(d in props for d in _HORIZONTAL_DIRS):
        dir_map = (
            {"north": "south", "south": "north"}
            if mirror == Mirror.LEFT_RIGHT
            else {"east": "west", "west": "east"}
        )
        for src, dst in dir_map.items():
            if src in props and dst in props:
                updates[dst] = props[src]

    if not updates:
        return state
    return state.with_props(updates)


def rotate_block_state(state: BlockState, rotation: Rotation) -> BlockState:
    """Apply clockwise rotation around +Y to directional block state properties."""
    if rotation == Rotation.NONE or not state.properties:
        return state

    props = state.props_dict
    updates: dict[str, str] = {}

    if "facing" in props:
        try:
            updates["facing"] = rotate_facing(Facing(props["facing"]), rotation).value
        except ValueError:
            pass

    if "axis" in props and rotation in (Rotation.CLOCKWISE_90, Rotation.COUNTERCLOCKWISE_90):
        if props["axis"] == "x":
            updates["axis"] = "z"
        elif props["axis"] == "z":
            updates["axis"] = "x"

    if "rotation" in props and props["rotation"].isdigit():
        r = int(props["rotation"])
        if 0 <= r < 16:
            updates["rotation"] = str((r + rotation.steps * 4) % 16)

    if "orientation" in props:
        updates["orientation"] = _transform_orientation(props["orientation"], rotation, Mirror.NONE)

    if any(d in props for d in _HORIZONTAL_DIRS):
        for d in _HORIZONTAL_DIRS:
            if d in props:
                dst = rotate_facing(Facing(d), rotation).value
                updates[dst] = props[d]

    if "shape" in props and props["shape"] in ("north_south", "east_west"):
        if rotation in (Rotation.CLOCKWISE_90, Rotation.COUNTERCLOCKWISE_90):
            updates["shape"] = "east_west" if props["shape"] == "north_south" else "north_south"

    if not updates:
        return state
    return state.with_props(updates)


def transform_block_state(
    state: BlockState,
    rotation: Rotation = Rotation.NONE,
    mirror: Mirror = Mirror.NONE,
) -> BlockState:
    """Mirror then rotate a block state matching Minecraft StructureTemplate ordering."""
    return rotate_block_state(mirror_block_state(state, mirror), rotation)
