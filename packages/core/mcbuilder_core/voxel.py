"""Shared VoxelVolume with explicit UNLOADED != AIR != STRUCTURE_VOID semantics.

Uses dense numpy int32 storage for volumes <= 64^3 (262,144 voxels) and chunked
16^3 sparse dict-of-arrays storage for larger volumes (up to 128^3+ envelope).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Iterator

import numpy as np

from mcbuilder_core.block_state import BlockState, transform_block_state
from mcbuilder_core.coords import BoundingBox, Mirror, Rotation, Vec3i, transform_offset

UNLOADED_ID = -1
AIR_ID = 0
STRUCTURE_VOID_ID = 1

DENSE_THRESHOLD = 64 * 64 * 64
CHUNK_SIZE = 16


class VoxelCellKind(str, Enum):
    UNLOADED = "unloaded"
    AIR = "air"
    STRUCTURE_VOID = "structure_void"
    BLOCK = "block"


@dataclass
class BlockEntityRecord:
    pos: tuple[int, int, int]
    id: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class EntityRecord:
    pos: tuple[float, float, float]
    id: str
    rotation: tuple[float, float] = (0.0, 0.0)
    data: dict[str, Any] = field(default_factory=dict)


class VoxelVolume:
    """3D voxel container preserving unloaded chunks, air, structure_void, and full block states."""

    def __init__(
        self,
        width: int,
        height: int,
        depth: int,
        origin: Vec3i | tuple[int, int, int] = (0, 0, 0),
        default_fill: VoxelCellKind = VoxelCellKind.AIR,
        force_sparse: bool = False,
    ) -> None:
        if width < 1 or height < 1 or depth < 1:
            raise ValueError(f"VoxelVolume dimensions must be >= 1, got {(width, height, depth)}")
        self.width = width
        self.height = height
        self.depth = depth
        self.origin = origin if isinstance(origin, Vec3i) else Vec3i(x=origin[0], y=origin[1], z=origin[2])
        self._total = width * height * depth
        self._is_sparse = force_sparse or (self._total > DENSE_THRESHOLD)

        # Palette indices: -1 = UNLOADED, 0 = minecraft:air, 1 = minecraft:structure_void
        self._palette: list[BlockState] = [
            BlockState(id="minecraft:air"),
            BlockState(id="minecraft:structure_void"),
        ]
        self._state_to_idx: dict[BlockState, int] = {
            self._palette[0]: AIR_ID,
            self._palette[1]: STRUCTURE_VOID_ID,
        }

        fill_val = {
            VoxelCellKind.UNLOADED: UNLOADED_ID,
            VoxelCellKind.AIR: AIR_ID,
            VoxelCellKind.STRUCTURE_VOID: STRUCTURE_VOID_ID,
        }[default_fill]
        self._default_fill_val = fill_val

        if self._is_sparse:
            self._dense: np.ndarray | None = None
            self._chunks: dict[tuple[int, int, int], np.ndarray] = {}
        else:
            self._dense = np.full((height, depth, width), fill_val, dtype=np.int32)
            self._chunks = {}

        self.block_entities: dict[tuple[int, int, int], BlockEntityRecord] = {}
        self.entities: list[EntityRecord] = []
        # Optional authoritative server light arrays (0..15) or -1 unknown
        self.block_light: dict[tuple[int, int, int], int] = {}
        self.sky_light: dict[tuple[int, int, int], int] = {}
        self.biomes: dict[tuple[int, int, int], str] = {}

    @property
    def is_sparse(self) -> bool:
        return self._is_sparse

    @property
    def bounds(self) -> BoundingBox:
        return BoundingBox.from_size(self.origin, self.width, self.height, self.depth)

    @property
    def palette(self) -> list[BlockState]:
        return list(self._palette)

    def _register_state(self, state: BlockState) -> int:
        idx = self._state_to_idx.get(state)
        if idx is not None:
            return idx
        idx = len(self._palette)
        self._palette.append(state)
        self._state_to_idx[state] = idx
        return idx

    def in_bounds_local(self, lx: int, ly: int, lz: int) -> bool:
        return 0 <= lx < self.width and 0 <= ly < self.height and 0 <= lz < self.depth

    def _to_local(self, x: int, y: int, z: int) -> tuple[int, int, int]:
        return (x - self.origin.x, y - self.origin.y, z - self.origin.z)

    def get_index_local(self, lx: int, ly: int, lz: int) -> int:
        if not self.in_bounds_local(lx, ly, lz):
            return UNLOADED_ID
        if self._dense is not None:
            return int(self._dense[ly, lz, lx])
        ck = (lx // CHUNK_SIZE, ly // CHUNK_SIZE, lz // CHUNK_SIZE)
        chunk = self._chunks.get(ck)
        if chunk is None:
            return self._default_fill_val
        return int(chunk[ly % CHUNK_SIZE, lz % CHUNK_SIZE, lx % CHUNK_SIZE])

    def set_index_local(self, lx: int, ly: int, lz: int, idx: int) -> None:
        if not self.in_bounds_local(lx, ly, lz):
            raise IndexError(f"Local coordinate {(lx, ly, lz)} out of bounds {(self.width, self.height, self.depth)}")
        if self._dense is not None:
            self._dense[ly, lz, lx] = idx
            return
        ck = (lx // CHUNK_SIZE, ly // CHUNK_SIZE, lz // CHUNK_SIZE)
        chunk = self._chunks.get(ck)
        if chunk is None:
            if idx == self._default_fill_val:
                return
            chunk = np.full((CHUNK_SIZE, CHUNK_SIZE, CHUNK_SIZE), self._default_fill_val, dtype=np.int32)
            self._chunks[ck] = chunk
        chunk[ly % CHUNK_SIZE, lz % CHUNK_SIZE, lx % CHUNK_SIZE] = idx

    def cell_kind_local(self, lx: int, ly: int, lz: int) -> VoxelCellKind:
        idx = self.get_index_local(lx, ly, lz)
        if idx == UNLOADED_ID:
            return VoxelCellKind.UNLOADED
        if idx == AIR_ID:
            return VoxelCellKind.AIR
        if idx == STRUCTURE_VOID_ID:
            return VoxelCellKind.STRUCTURE_VOID
        return VoxelCellKind.BLOCK

    def get_local(self, lx: int, ly: int, lz: int) -> BlockState | None:
        """Return BlockState, or None if the voxel is UNLOADED."""
        idx = self.get_index_local(lx, ly, lz)
        if idx == UNLOADED_ID:
            return None
        return self._palette[idx]

    def get_world(self, x: int, y: int, z: int) -> BlockState | None:
        lx, ly, lz = self._to_local(x, y, z)
        return self.get_local(lx, ly, lz)

    def set_local(self, lx: int, ly: int, lz: int, state: BlockState | str | None) -> None:
        """Set block state; None explicitly marks UNLOADED (never silently air)."""
        if state is None:
            self.set_index_local(lx, ly, lz, UNLOADED_ID)
            self.block_entities.pop((lx, ly, lz), None)
            return
        bs = BlockState.parse(state) if isinstance(state, str) else state
        if bs.id == "minecraft:air":
            idx = AIR_ID
        elif bs.id == "minecraft:structure_void":
            idx = STRUCTURE_VOID_ID
        else:
            idx = self._register_state(bs)
        self.set_index_local(lx, ly, lz, idx)

    def set_world(self, x: int, y: int, z: int, state: BlockState | str | None) -> None:
        lx, ly, lz = self._to_local(x, y, z)
        self.set_local(lx, ly, lz, state)

    def set_unloaded_local(self, lx: int, ly: int, lz: int) -> None:
        self.set_index_local(lx, ly, lz, UNLOADED_ID)

    def fill_local(self, x1: int, y1: int, z1: int, x2: int, y2: int, z2: int, state: BlockState | str | None) -> int:
        """Fill inclusive local box, returning count of modified voxels."""
        ax1, ax2 = max(0, min(x1, x2)), min(self.width - 1, max(x1, x2))
        ay1, ay2 = max(0, min(y1, y2)), min(self.height - 1, max(y1, y2))
        az1, az2 = max(0, min(z1, z2)), min(self.depth - 1, max(z1, z2))
        if ax1 > ax2 or ay1 > ay2 or az1 > az2:
            return 0
        if state is None:
            idx = UNLOADED_ID
        else:
            bs = BlockState.parse(state) if isinstance(state, str) else state
            idx = AIR_ID if bs.id == "minecraft:air" else (STRUCTURE_VOID_ID if bs.id == "minecraft:structure_void" else self._register_state(bs))
        if self._dense is not None:
            self._dense[ay1 : ay2 + 1, az1 : az2 + 1, ax1 : ax2 + 1] = idx
            return (ax2 - ax1 + 1) * (ay2 - ay1 + 1) * (az2 - az1 + 1)
        count = 0
        for ly in range(ay1, ay2 + 1):
            for lz in range(az1, az2 + 1):
                for lx in range(ax1, ax2 + 1):
                    self.set_index_local(lx, ly, lz, idx)
                    count += 1
        return count

    def to_dense_array(self) -> np.ndarray:
        """Materialize as (height, depth, width) int32 palette-index array."""
        if self._dense is not None:
            return self._dense.copy()
        arr = np.full((self.height, self.depth, self.width), self._default_fill_val, dtype=np.int32)
        for (cx, cy, cz), chunk in self._chunks.items():
            x0, y0, z0 = cx * CHUNK_SIZE, cy * CHUNK_SIZE, cz * CHUNK_SIZE
            x1 = min(self.width, x0 + CHUNK_SIZE)
            y1 = min(self.height, y0 + CHUNK_SIZE)
            z1 = min(self.depth, z0 + CHUNK_SIZE)
            arr[y0:y1, z0:z1, x0:x1] = chunk[: y1 - y0, : z1 - z0, : x1 - x0]
        return arr

    def iter_non_air(self) -> Iterator[tuple[int, int, int, BlockState]]:
        """Yield (lx, ly, lz, BlockState) for placed blocks excluding UNLOADED and AIR."""
        for lx, ly, lz, idx in self._iter_special(exclude_ids=(UNLOADED_ID, AIR_ID, STRUCTURE_VOID_ID)):
            yield lx, ly, lz, self._palette[idx]

    def iter_explicit_cells(self, include_air: bool = False) -> Iterator[tuple[int, int, int, BlockState]]:
        """Yield cells for structure export (always preserving structure_void)."""
        excluded = (UNLOADED_ID,) if include_air else (UNLOADED_ID, AIR_ID)
        for lx, ly, lz, idx in self._iter_special(exclude_ids=excluded):
            yield lx, ly, lz, self._palette[idx]

    def _iter_special(self, exclude_ids: tuple[int, ...]) -> Iterator[tuple[int, int, int, int]]:
        if self._dense is not None:
            mask = np.ones(self._dense.shape, dtype=bool)
            for eid in exclude_ids:
                mask &= self._dense != eid
            ys, zs, xs = np.nonzero(mask)
            for ly, lz, lx in zip(ys.tolist(), zs.tolist(), xs.tolist()):
                yield lx, ly, lz, int(self._dense[ly, lz, lx])
            return
        for (cx, cy, cz), chunk in self._chunks.items():
            mask = np.ones(chunk.shape, dtype=bool)
            for eid in exclude_ids:
                mask &= chunk != eid
            ys, zs, xs = np.nonzero(mask)
            for dy, dz, dx in zip(ys.tolist(), zs.tolist(), xs.tolist()):
                lx, ly, lz = cx * CHUNK_SIZE + dx, cy * CHUNK_SIZE + dy, cz * CHUNK_SIZE + dz
                if self.in_bounds_local(lx, ly, lz):
                    yield lx, ly, lz, int(chunk[dy, dz, dx])

    def count_summary(self) -> dict[str, Any]:
        counts: dict[str, int] = {}
        unloaded = 0
        air = 0
        structure_void = 0
        blocks = 0
        arr = self.to_dense_array()
        unique, freqs = np.unique(arr, return_counts=True)
        for idx, freq in zip(unique.tolist(), freqs.tolist()):
            if idx == UNLOADED_ID:
                unloaded += freq
            elif idx == AIR_ID:
                air += freq
            elif idx == STRUCTURE_VOID_ID:
                structure_void += freq
            else:
                blocks += freq
                key = str(self._palette[idx])
                counts[key] = counts.get(key, 0) + freq
        return {
            "dimensions": {"width": self.width, "height": self.height, "depth": self.depth},
            "storage": "sparse" if self._is_sparse else "dense",
            "total_voxels": self._total,
            "blocks": blocks,
            "air": air,
            "structure_void": structure_void,
            "unloaded": unloaded,
            "by_state": counts,
        }

    def copy(self) -> "VoxelVolume":
        clone = VoxelVolume(self.width, self.height, self.depth, origin=self.origin, force_sparse=self._is_sparse)
        clone._palette = list(self._palette)
        clone._state_to_idx = dict(self._state_to_idx)
        clone._default_fill_val = self._default_fill_val
        if self._dense is not None:
            clone._dense = self._dense.copy()
        else:
            clone._chunks = {k: v.copy() for k, v in self._chunks.items()}
        clone.block_entities = {
            k: BlockEntityRecord(pos=v.pos, id=v.id, data=dict(v.data))
            for k, v in self.block_entities.items()
        }
        clone.entities = [
            EntityRecord(pos=e.pos, id=e.id, rotation=e.rotation, data=dict(e.data))
            for e in self.entities
        ]
        clone.block_light = dict(self.block_light)
        clone.sky_light = dict(self.sky_light)
        clone.biomes = dict(self.biomes)
        return clone

    def transformed(self, rotation: Rotation = Rotation.NONE, mirror: Mirror = Mirror.NONE) -> "VoxelVolume":
        """Return a new VoxelVolume with mirror + clockwise Y rotation applied to coords and states."""
        if rotation == Rotation.NONE and mirror == Mirror.NONE:
            return self.copy()
        new_w, new_d = (self.depth, self.width) if rotation in (Rotation.CLOCKWISE_90, Rotation.COUNTERCLOCKWISE_90) else (self.width, self.depth)
        default_kind = (
            VoxelCellKind.UNLOADED
            if self._default_fill_val == UNLOADED_ID
            else (VoxelCellKind.STRUCTURE_VOID if self._default_fill_val == STRUCTURE_VOID_ID else VoxelCellKind.AIR)
        )
        out = VoxelVolume(new_w, self.height, new_d, origin=self.origin, default_fill=default_kind, force_sparse=self._is_sparse)
        arr = self.to_dense_array()
        for ly in range(self.height):
            for lz in range(self.depth):
                for lx in range(self.width):
                    idx = int(arr[ly, lz, lx])
                    nx, ny, nz, _, _ = transform_offset(lx, ly, lz, self.width, self.depth, rotation, mirror)
                    if idx == UNLOADED_ID:
                        out.set_unloaded_local(nx, ny, nz)
                    elif idx == AIR_ID:
                        out.set_index_local(nx, ny, nz, AIR_ID)
                    elif idx == STRUCTURE_VOID_ID:
                        out.set_index_local(nx, ny, nz, STRUCTURE_VOID_ID)
                    else:
                        out.set_local(nx, ny, nz, transform_block_state(self._palette[idx], rotation, mirror))
        for (lx, ly, lz), rec in self.block_entities.items():
            nx, ny, nz, _, _ = transform_offset(lx, ly, lz, self.width, self.depth, rotation, mirror)
            out.block_entities[(nx, ny, nz)] = BlockEntityRecord(pos=(nx, ny, nz), id=rec.id, data=dict(rec.data))
        for ent in self.entities:
            ex, ey, ez = ent.pos
            # Continuous transform inside [0..width] x [0..depth]
            cx, cz = ex, ez
            if mirror == Mirror.LEFT_RIGHT:
                cz = self.depth - cz
            elif mirror == Mirror.FRONT_BACK:
                cx = self.width - cx
            if rotation == Rotation.CLOCKWISE_90:
                nx, nz = self.depth - cz, cx
            elif rotation == Rotation.CLOCKWISE_180:
                nx, nz = self.width - cx, self.depth - cz
            elif rotation == Rotation.COUNTERCLOCKWISE_90:
                nx, nz = cz, self.width - cx
            else:
                nx, nz = cx, cz
            yaw = (ent.rotation[0] + rotation.degrees) % 360.0
            out.entities.append(EntityRecord(pos=(nx, ey, nz), id=ent.id, rotation=(yaw, ent.rotation[1]), data=dict(ent.data)))
        return out
