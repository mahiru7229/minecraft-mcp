"""3D spatial intelligence and 1x2 player-hitbox reachability graph."""

from __future__ import annotations

from collections import deque
from typing import Any

from mcbuilder_core.coords import BoundingBox, Vec3i
from mcbuilder_core.voxel import AIR_ID, STRUCTURE_VOID_ID, UNLOADED_ID, VoxelVolume


def measure_distance(a: Vec3i | tuple[int, int, int], b: Vec3i | tuple[int, int, int]) -> dict[str, float]:
    va = a if isinstance(a, Vec3i) else Vec3i(x=a[0], y=a[1], z=a[2])
    vb = b if isinstance(b, Vec3i) else Vec3i(x=b[0], y=b[1], z=b[2])
    dx, dy, dz = vb.x - va.x, vb.y - va.y, vb.z - va.z
    return {
        "euclidean": round(va.euclidean(vb), 4),
        "manhattan": float(va.manhattan(vb)),
        "horizontal": round((dx * dx + dz * dz) ** 0.5, 4),
        "delta_x": float(dx),
        "delta_y": float(dy),
        "delta_z": float(dz),
    }


def measure_volume(box: BoundingBox) -> dict[str, int]:
    return {
        "width": box.width,
        "height": box.height,
        "depth": box.depth,
        "volume": box.volume,
        "footprint_area": box.width * box.depth,
    }


def get_bounding_box(volume: VoxelVolume) -> BoundingBox | None:
    xs: list[int] = []
    ys: list[int] = []
    zs: list[int] = []
    for lx, ly, lz, _ in volume.iter_non_air():
        xs.append(volume.origin.x + lx)
        ys.append(volume.origin.y + ly)
        zs.append(volume.origin.z + lz)
    if not xs:
        return None
    return BoundingBox(x1=min(xs), y1=min(ys), z1=min(zs), x2=max(xs), y2=max(ys), z2=max(zs))


def check_collision(a: BoundingBox, b: BoundingBox) -> dict[str, Any]:
    intersects = a.intersects(b)
    overlap = None
    if intersects:
        overlap = BoundingBox(
            x1=max(a.x1, b.x1),
            y1=max(a.y1, b.y1),
            z1=max(a.z1, b.z1),
            x2=min(a.x2, b.x2),
            y2=min(a.y2, b.y2),
            z2=min(a.z2, b.z2),
        ).model_dump()
    return {"collides": intersects, "overlap": overlap}


def check_alignment(a: BoundingBox, b: BoundingBox) -> dict[str, Any]:
    ca, cb = a.center, b.center
    return {
        "center_x_aligned": abs(ca[0] - cb[0]) < 0.01,
        "center_z_aligned": abs(ca[2] - cb[2]) < 0.01,
        "base_y_aligned": a.y1 == b.y1,
        "top_y_aligned": a.y2 == b.y2,
        "delta_center": (round(cb[0] - ca[0], 2), round(cb[1] - ca[1], 2), round(cb[2] - ca[2], 2)),
    }


def detect_symmetry(volume: VoxelVolume) -> dict[str, float]:
    """Compute X-axis (left-right) and Z-axis (front-back) voxel symmetry ratios in [0, 1]."""
    arr = volume.to_dense_array()
    h, d, w = arr.shape
    non_empty = int(np.sum(arr > STRUCTURE_VOID_ID)) if (arr is not None) else 0
    if non_empty == 0:
        return {"x_mirror_ratio": 1.0, "z_mirror_ratio": 1.0}
    x_flip = arr[:, :, ::-1]
    z_flip = arr[:, ::-1, :]
    x_match = int(np.sum((arr == x_flip) & (arr > STRUCTURE_VOID_ID)))
    z_match = int(np.sum((arr == z_flip) & (arr > STRUCTURE_VOID_ID)))
    return {
        "x_mirror_ratio": round(x_match / non_empty, 4),
        "z_mirror_ratio": round(z_match / non_empty, 4),
    }


import numpy as np  # noqa: E402


def _is_passable(volume: VoxelVolume, lx: int, ly: int, lz: int) -> bool:
    st = volume.get_local(lx, ly, lz)
    if st is None:
        return False  # UNLOADED is never passable
    if st.is_air or st.is_structure_void:
        return True
    name = st.short_name
    if name in ("torch", "lantern", "carpet", "wall_torch", "water"):
        return True
    if name.endswith("_door") and st.get_prop("open") == "true":
        return True
    if name.endswith("_door"):
        return True  # Players can open doors
    if name.endswith("_stairs") or name.endswith("_slab"):
        return True
    return False


def _is_solid_support(volume: VoxelVolume, lx: int, ly: int, lz: int) -> bool:
    st = volume.get_local(lx, ly, lz)
    if st is None or st.is_air or st.is_structure_void:
        return False
    name = st.short_name
    if name in ("water", "lava", "torch", "carpet"):
        return False
    return True


def is_standable(volume: VoxelVolume, lx: int, ly: int, lz: int) -> bool:
    """True when player (1x2 hitbox) can stand at foot=(lx,ly,lz) with solid support at ly-1."""
    if not (0 <= lx < volume.width and 1 <= ly < volume.height - 1 and 0 <= lz < volume.depth):
        return False
    return (
        _is_solid_support(volume, lx, ly - 1, lz)
        and _is_passable(volume, lx, ly, lz)
        and _is_passable(volume, lx, ly + 1, lz)
    )


def check_connectivity(
    volume: VoxelVolume,
    start: tuple[int, int, int],
    targets: dict[str, tuple[int, int, int]] | None = None,
) -> dict[str, Any]:
    """BFS over 1x2 player-hitbox standable positions including 1-block step-up/down (stairs/slabs)."""
    if not is_standable(volume, *start):
        return {
            "start_standable": False,
            "reachable_count": 0,
            "targets": {k: False for k in (targets or {})},
            "unreachable": list((targets or {}).keys()),
        }

    visited: set[tuple[int, int, int]] = {start}
    queue: deque[tuple[int, int, int]] = deque([start])

    while queue:
        x, y, z = queue.popleft()
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, nz = x + dx, z + dz
            for dy in (0, 1, -1):
                ny = y + dy
                if (nx, ny, nz) in visited:
                    continue
                if is_standable(volume, nx, ny, nz):
                    # Check extra headroom when stepping up
                    if dy == 1 and not _is_passable(volume, x, y + 2, z):
                        continue
                    visited.add((nx, ny, nz))
                    queue.append((nx, ny, nz))

    target_status: dict[str, bool] = {}
    unreachable: list[str] = []
    for name, pos in (targets or {}).items():
        ok = pos in visited
        target_status[name] = ok
        if not ok:
            unreachable.append(name)

    return {
        "start_standable": True,
        "reachable_count": len(visited),
        "targets": target_status,
        "unreachable": unreachable,
        "all_reachable": len(unreachable) == 0,
    }


def inspect_spatial_relationship(a: BoundingBox, b: BoundingBox) -> dict[str, Any]:
    return {
        "distance": measure_distance(Vec3i(x=int(a.center[0]), y=int(a.center[1]), z=int(a.center[2])), Vec3i(x=int(b.center[0]), y=int(b.center[1]), z=int(b.center[2]))),
        "collision": check_collision(a, b),
        "alignment": check_alignment(a, b),
        "a_above_b": a.y1 > b.y2,
        "a_contains_b": (a.x1 <= b.x1 and a.x2 >= b.x2 and a.y1 <= b.y1 and a.y2 >= b.y2 and a.z1 <= b.z1 and a.z2 >= b.z2),
    }
