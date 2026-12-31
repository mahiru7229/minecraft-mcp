"""Canonical coordinate conventions, rotations, mirrors, and bounding boxes.

Canonical Minecraft axes:
- +X = East,  -X = West
- +Z = South, -Z = North
- +Y = Up,    -Y = Down
"""

from __future__ import annotations

from enum import Enum
from typing import Iterator

from pydantic import BaseModel, ConfigDict, model_validator


class Facing(str, Enum):
    NORTH = "north"
    EAST = "east"
    SOUTH = "south"
    WEST = "west"
    UP = "up"
    DOWN = "down"

    @property
    def vector(self) -> tuple[int, int, int]:
        return _FACING_VECTORS[self]

    @property
    def opposite(self) -> "Facing":
        return _OPPOSITE[self]

    @classmethod
    def horizontal(cls) -> tuple["Facing", ...]:
        return (cls.NORTH, cls.EAST, cls.SOUTH, cls.WEST)


_FACING_VECTORS: dict[Facing, tuple[int, int, int]] = {
    Facing.NORTH: (0, 0, -1),
    Facing.EAST: (1, 0, 0),
    Facing.SOUTH: (0, 0, 1),
    Facing.WEST: (-1, 0, 0),
    Facing.UP: (0, 1, 0),
    Facing.DOWN: (0, -1, 0),
}

_OPPOSITE: dict[Facing, Facing] = {
    Facing.NORTH: Facing.SOUTH,
    Facing.SOUTH: Facing.NORTH,
    Facing.EAST: Facing.WEST,
    Facing.WEST: Facing.EAST,
    Facing.UP: Facing.DOWN,
    Facing.DOWN: Facing.UP,
}

_CW_RING: tuple[Facing, ...] = (Facing.NORTH, Facing.EAST, Facing.SOUTH, Facing.WEST)


class Rotation(str, Enum):
    """Canonical Minecraft clockwise rotations around +Y."""

    NONE = "NONE"
    CLOCKWISE_90 = "CLOCKWISE_90"
    CLOCKWISE_180 = "CLOCKWISE_180"
    COUNTERCLOCKWISE_90 = "COUNTERCLOCKWISE_90"

    @property
    def degrees(self) -> int:
        return {
            Rotation.NONE: 0,
            Rotation.CLOCKWISE_90: 90,
            Rotation.CLOCKWISE_180: 180,
            Rotation.COUNTERCLOCKWISE_90: 270,
        }[self]

    @property
    def steps(self) -> int:
        return self.degrees // 90

    @classmethod
    def from_degrees(cls, degrees: int) -> "Rotation":
        norm = degrees % 360
        for rot in cls:
            if rot.degrees == norm:
                return rot
        raise ValueError(f"Unsupported rotation degrees: {degrees}; expected multiple of 90")


class Mirror(str, Enum):
    """Canonical Minecraft mirror modes matching net.minecraft.world.level.block.Mirror."""

    NONE = "NONE"
    LEFT_RIGHT = "LEFT_RIGHT"  # Mirrors across X axis (flips Z: north <-> south)
    FRONT_BACK = "FRONT_BACK"  # Mirrors across Z axis (flips X: east <-> west)


class Vec3i(BaseModel):
    model_config = ConfigDict(frozen=True)

    x: int
    y: int
    z: int

    def __add__(self, other: "Vec3i") -> "Vec3i":
        return Vec3i(x=self.x + other.x, y=self.y + other.y, z=self.z + other.z)

    def __sub__(self, other: "Vec3i") -> "Vec3i":
        return Vec3i(x=self.x - other.x, y=self.y - other.y, z=self.z - other.z)

    def as_tuple(self) -> tuple[int, int, int]:
        return (self.x, self.y, self.z)

    def manhattan(self, other: "Vec3i") -> int:
        return abs(self.x - other.x) + abs(self.y - other.y) + abs(self.z - other.z)

    def euclidean(self, other: "Vec3i") -> float:
        return ((self.x - other.x) ** 2 + (self.y - other.y) ** 2 + (self.z - other.z) ** 2) ** 0.5


class BoundingBox(BaseModel):
    """Inclusive integer axis-aligned bounding box."""

    model_config = ConfigDict(frozen=True)

    x1: int
    y1: int
    z1: int
    x2: int
    y2: int
    z2: int

    @model_validator(mode="after")
    def _check_order(self) -> "BoundingBox":
        if self.x1 > self.x2 or self.y1 > self.y2 or self.z1 > self.z2:
            raise ValueError(
                f"BoundingBox min must be <= max, got ({self.x1},{self.y1},{self.z1})..({self.x2},{self.y2},{self.z2})"
            )
        return self

    @classmethod
    def from_corners(cls, a: Vec3i | tuple[int, int, int], b: Vec3i | tuple[int, int, int]) -> "BoundingBox":
        ax, ay, az = a.as_tuple() if isinstance(a, Vec3i) else a
        bx, by, bz = b.as_tuple() if isinstance(b, Vec3i) else b
        return cls(
            x1=min(ax, bx),
            y1=min(ay, by),
            z1=min(az, bz),
            x2=max(ax, bx),
            y2=max(ay, by),
            z2=max(az, bz),
        )

    @classmethod
    def from_size(cls, origin: Vec3i | tuple[int, int, int], width: int, height: int, depth: int) -> "BoundingBox":
        if width < 1 or height < 1 or depth < 1:
            raise ValueError("Dimensions must be >= 1")
        ox, oy, oz = origin.as_tuple() if isinstance(origin, Vec3i) else origin
        return cls(x1=ox, y1=oy, z1=oz, x2=ox + width - 1, y2=oy + height - 1, z2=oz + depth - 1)

    @property
    def width(self) -> int:
        return self.x2 - self.x1 + 1

    @property
    def height(self) -> int:
        return self.y2 - self.y1 + 1

    @property
    def depth(self) -> int:
        return self.z2 - self.z1 + 1

    @property
    def volume(self) -> int:
        return self.width * self.height * self.depth

    @property
    def origin(self) -> Vec3i:
        return Vec3i(x=self.x1, y=self.y1, z=self.z1)

    @property
    def center(self) -> tuple[float, float, float]:
        return ((self.x1 + self.x2) / 2.0, (self.y1 + self.y2) / 2.0, (self.z1 + self.z2) / 2.0)

    def contains(self, x: int, y: int, z: int) -> bool:
        return self.x1 <= x <= self.x2 and self.y1 <= y <= self.y2 and self.z1 <= z <= self.z2

    def intersects(self, other: "BoundingBox") -> bool:
        return not (
            self.x2 < other.x1
            or self.x1 > other.x2
            or self.y2 < other.y1
            or self.y1 > other.y2
            or self.z2 < other.z1
            or self.z1 > other.z2
        )

    def pad(self, margin: int) -> "BoundingBox":
        return BoundingBox(
            x1=self.x1 - margin,
            y1=self.y1 - margin,
            z1=self.z1 - margin,
            x2=self.x2 + margin,
            y2=self.y2 + margin,
            z2=self.z2 + margin,
        )

    def iter_coords(self) -> Iterator[tuple[int, int, int]]:
        for y in range(self.y1, self.y2 + 1):
            for z in range(self.z1, self.z2 + 1):
                for x in range(self.x1, self.x2 + 1):
                    yield (x, y, z)


def rotate_facing(facing: Facing, rotation: Rotation) -> Facing:
    """Rotate a facing clockwise around +Y (UP/DOWN are unchanged)."""
    if facing in (Facing.UP, Facing.DOWN) or rotation == Rotation.NONE:
        return facing
    idx = _CW_RING.index(facing)
    return _CW_RING[(idx + rotation.steps) % 4]


def mirror_facing(facing: Facing, mirror: Mirror) -> Facing:
    """Mirror a facing matching Minecraft Mirror enum semantics."""
    if mirror == Mirror.LEFT_RIGHT:
        if facing == Facing.NORTH:
            return Facing.SOUTH
        if facing == Facing.SOUTH:
            return Facing.NORTH
    elif mirror == Mirror.FRONT_BACK:
        if facing == Facing.EAST:
            return Facing.WEST
        if facing == Facing.WEST:
            return Facing.EAST
    return facing


def transform_offset(
    x: int,
    y: int,
    z: int,
    width: int,
    depth: int,
    rotation: Rotation = Rotation.NONE,
    mirror: Mirror = Mirror.NONE,
) -> tuple[int, int, int, int, int]:
    """Transform local coordinate (x, y, z) inside [0..width-1] x [0..depth-1].

    Applies mirror first, then clockwise rotation around +Y, matching Minecraft
    StructureTemplate transform order. Returns (nx, ny, nz, new_width, new_depth).
    """
    cx, cz = x, z
    if mirror == Mirror.LEFT_RIGHT:
        cz = depth - 1 - cz
    elif mirror == Mirror.FRONT_BACK:
        cx = width - 1 - cx

    if rotation == Rotation.NONE:
        return cx, y, cz, width, depth
    if rotation == Rotation.CLOCKWISE_90:
        return depth - 1 - cz, y, cx, depth, width
    if rotation == Rotation.CLOCKWISE_180:
        return width - 1 - cx, y, depth - 1 - cz, width, depth
    if rotation == Rotation.COUNTERCLOCKWISE_90:
        return cz, y, width - 1 - cx, depth, width
    raise ValueError(f"Unsupported rotation: {rotation}")


def canonical_views_for_front(front_facing: Facing) -> dict[str, Facing]:
    """Return cardinal directions corresponding to canonical building viewpoints."""
    if front_facing in (Facing.UP, Facing.DOWN):
        raise ValueError("front_facing must be horizontal (north/south/east/west)")
    idx = _CW_RING.index(front_facing)
    return {
        "front": front_facing,
        "right": _CW_RING[(idx + 3) % 4],  # Looking at front from outside, viewer's right
        "back": _CW_RING[(idx + 2) % 4],
        "left": _CW_RING[(idx + 1) % 4],
        "top": Facing.UP,
        "bottom": Facing.DOWN,
    }
