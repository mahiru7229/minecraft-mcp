"""Terrain intelligence math strictly matching VISUALIZATION_AND_TERRAIN_MATH.md §3."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from mcbuilder_core.coords import BoundingBox
from mcbuilder_core.voxel import AIR_ID, UNLOADED_ID, VoxelVolume

UNLOADED_HEIGHT = -9999

_NON_GROUND_SUFFIXES = (
    "_leaves",
    "_log",
    "_wood",
    "_stem",
    "_hyphae",
    "_sapling",
    "_flower",
    "_tulip",
    "_orchid",
    "_daisy",
    "_mushroom",
    "_fungus",
    "_vine",
    "_vines",
    "_fern",
    "_bush",
    "_grass",
)

_NON_GROUND_NAMES = {
    "vine",
    "bamboo",
    "azalea",
    "flowering_azalea",
    "moss_carpet",
    "snow",
    "tall_grass",
    "short_grass",
    "fern",
    "large_fern",
    "bush",
    "poppy",
    "dandelion",
    "allium",
    "azure_bluet",
    "cornflower",
    "lily_of_the_valley",
    "pink_petals",
    "leaf_litter",
    "wildflowers",
    "sugar_cane",
    "cactus",
    "dead_bush",
    "seagrass",
    "tall_seagrass",
    "kelp",
    "kelp_plant",
    "hanging_roots",
    "glow_lichen",
    "spore_blossom",
    "sweet_berry_bush",
    "brown_mushroom_block",
    "red_mushroom_block",
    "mushroom_stem",
    "nether_wart_block",
    "warped_wart_block",
    "cave_vines",
    "cave_vines_plant",
    "twisting_vines",
    "twisting_vines_plant",
    "weeping_vines",
    "weeping_vines_plant",
    "pale_hanging_moss",
    "mangrove_propagule",
    "lilac",
    "peony",
    "rose_bush",
    "sunflower",
    "pitcher_plant",
    "torchflower",
    "lily_pad",
    "big_dripleaf",
    "big_dripleaf_stem",
    "small_dripleaf",
    "cocoa",
    "bee_nest",
}


def _is_non_ground_cover(short_name: str) -> bool:
    if short_name in ("muddy_mangrove_roots", "mangrove_roots") or short_name.startswith(("stripped_", "potted_")):
        return False
    if short_name in _NON_GROUND_NAMES:
        return True
    return any(short_name.endswith(sfx) for sfx in _NON_GROUND_SUFFIXES)


def smooth_height_matrix(heights: np.ndarray, unloaded_mask: np.ndarray) -> np.ndarray:
    """Apply a 3x3 Gaussian-weighted filter [[1,2,1],[2,4,2],[1,2,1]]/16 over valid height cells."""
    filled = heights.copy()
    valid = heights[~unloaded_mask]
    fallback = float(np.median(valid)) if valid.size > 0 else 0.0
    filled[unloaded_mask] = fallback

    p = np.pad(filled, ((1, 1), (1, 1)), mode="edge")
    smoothed = (
        p[:-2, :-2] + 2.0 * p[:-2, 1:-1] + p[:-2, 2:]
        + 2.0 * p[1:-1, :-2] + 4.0 * p[1:-1, 1:-1] + 2.0 * p[1:-1, 2:]
        + p[2:, :-2] + 2.0 * p[2:, 1:-1] + p[2:, 2:]
    ) / 16.0
    smoothed[unloaded_mask] = heights[unloaded_mask]
    return smoothed


def extract_height_matrix(
    height_values: list[int],
    width: int,
    depth: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Return (heights float64 [d, w], unloaded_mask bool [d, w])."""
    arr = np.array(height_values, dtype=np.float64).reshape((depth, width))
    unloaded = arr <= UNLOADED_HEIGHT + 1
    return arr, unloaded


def normalize_elevation(heights: np.ndarray, unloaded_mask: np.ndarray) -> tuple[np.ndarray, float, float]:
    valid = heights[~unloaded_mask]
    if valid.size == 0:
        return np.zeros_like(heights), 0.0, 0.0
    h_min = float(np.min(valid))
    h_max = float(np.max(valid))
    span = max(h_max - h_min, 1e-6)
    norm = np.clip((heights - h_min) / span, 0.0, 1.0)
    norm[unloaded_mask] = 0.0
    return norm, h_min, h_max


def compute_slope(heights: np.ndarray, unloaded_mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Central-difference slope magnitude and angle in degrees.

    gx = (H(x+1,z) - H(x-1,z)) / 2
    gz = (H(x,z+1) - H(x,z-1)) / 2
    slope = sqrt(gx^2 + gz^2), theta = arctan(slope)
    """
    filled = heights.copy()
    valid = heights[~unloaded_mask]
    fallback = float(np.median(valid)) if valid.size > 0 else 0.0
    filled[unloaded_mask] = fallback

    padded = np.pad(filled, ((1, 1), (1, 1)), mode="edge")
    gx = (padded[1:-1, 2:] - padded[1:-1, :-2]) / 2.0
    gz = (padded[2:, 1:-1] - padded[:-2, 1:-1]) / 2.0
    slope = np.sqrt(gx * gx + gz * gz)
    theta_deg = np.degrees(np.arctan(slope))
    theta_deg[unloaded_mask] = np.nan
    return slope, theta_deg


def compute_hillshade(heights: np.ndarray, unloaded_mask: np.ndarray, azimuth_deg: float = 315.0, altitude_deg: float = 45.0) -> np.ndarray:
    """Compute directional hillshade [0..1] using azimuth 315 deg, altitude 45 deg."""
    filled = heights.copy()
    valid = heights[~unloaded_mask]
    filled[unloaded_mask] = float(np.median(valid)) if valid.size > 0 else 0.0
    padded = np.pad(filled, ((1, 1), (1, 1)), mode="edge")
    gx = (padded[1:-1, 2:] - padded[1:-1, :-2]) / 2.0
    gz = (padded[2:, 1:-1] - padded[:-2, 1:-1]) / 2.0
    nx, ny, nz = -gx, np.ones_like(gx), -gz
    mag = np.sqrt(nx * nx + ny * ny + nz * nz)
    nx, ny, nz = nx / mag, ny / mag, nz / mag

    az = math.radians(azimuth_deg)
    alt = math.radians(altitude_deg)
    lx = math.sin(az) * math.cos(alt)
    ly = math.sin(alt)
    lz = -math.cos(az) * math.cos(alt)
    hs = np.clip(nx * lx + ny * ly + nz * lz, 0.15, 1.0)
    hs[unloaded_mask] = 0.0
    return hs


def compute_curvature_laplacian(heights: np.ndarray, unloaded_mask: np.ndarray) -> np.ndarray:
    """Discrete Laplacian: < 0 convex ridge/hilltop, > 0 concave basin/valley."""
    filled = heights.copy()
    valid = heights[~unloaded_mask]
    filled[unloaded_mask] = float(np.median(valid)) if valid.size > 0 else 0.0
    p = np.pad(filled, ((1, 1), (1, 1)), mode="edge")
    lap = p[1:-1, 2:] + p[1:-1, :-2] + p[2:, 1:-1] + p[:-2, 1:-1] - 4.0 * filled
    lap[unloaded_mask] = np.nan
    return lap


def extract_marching_squares_contours(
    heights: np.ndarray,
    unloaded_mask: np.ndarray,
    minor_step: int = 2,
    major_step: int = 10,
) -> list[dict[str, Any]]:
    """Extract contour line segments via Marching Squares on H(x, z)."""
    valid = heights[~unloaded_mask]
    if valid.size == 0:
        return []
    h_min = int(math.floor(float(np.min(valid))))
    h_max = int(math.ceil(float(np.max(valid))))
    d, w = heights.shape
    contours: list[dict[str, Any]] = []

    start_lvl = (h_min // minor_step) * minor_step
    for level in range(start_lvl, h_max + 1, minor_step):
        segments: list[tuple[tuple[float, float], tuple[float, float]]] = []
        for z in range(d - 1):
            for x in range(w - 1):
                if unloaded_mask[z, x] or unloaded_mask[z, x + 1] or unloaded_mask[z + 1, x] or unloaded_mask[z + 1, x + 1]:
                    continue
                tl = heights[z, x] - level
                tr = heights[z, x + 1] - level
                br = heights[z + 1, x + 1] - level
                bl = heights[z + 1, x] - level
                code = (8 if tl >= 0 else 0) | (4 if tr >= 0 else 0) | (2 if br >= 0 else 0) | (1 if bl >= 0 else 0)
                if code == 0 or code == 15:
                    continue

                def interp(v1: float, v2: float) -> float:
                    denom = v2 - v1
                    return 0.5 if abs(denom) < 1e-6 else max(0.0, min(1.0, -v1 / denom))

                top = (x + interp(tl, tr), float(z))
                right = (float(x + 1), z + interp(tr, br))
                bottom = (x + interp(bl, br), float(z + 1))
                left = (float(x), z + interp(tl, bl))
                case_map = {
                    1: [(left, bottom)],
                    2: [(bottom, right)],
                    3: [(left, right)],
                    4: [(top, right)],
                    5: [(left, top), (bottom, right)],
                    6: [(top, bottom)],
                    7: [(left, top)],
                    8: [(left, top)],
                    9: [(top, bottom)],
                    10: [(left, bottom), (top, right)],
                    11: [(top, right)],
                    12: [(left, right)],
                    13: [(bottom, right)],
                    14: [(left, bottom)],
                }
                segments.extend(case_map.get(code, []))
        if segments:
            contours.append({"level": level, "is_major": (level % major_step == 0), "segments": segments})
    return contours


def dda_line_2d(x1: int, z1: int, x2: int, z2: int) -> list[tuple[int, int]]:
    """2D Bresenham/DDA grid traversal from A(x1, z1) to B(x2, z2)."""
    pts: list[tuple[int, int]] = []
    dx, dz = abs(x2 - x1), abs(z2 - z1)
    sx = 1 if x1 < x2 else -1
    sz = 1 if z1 < z2 else -1
    err = dx - dz
    x, z = x1, z1
    while True:
        pts.append((x, z))
        if x == x2 and z == z2:
            break
        e2 = 2 * err
        if e2 > -dz:
            err -= dz
            x += sx
        if e2 < dx:
            err += dx
            z += sz
    return pts


def compute_terrain_profile(volume: VoxelVolume, start_xz: tuple[int, int], end_xz: tuple[int, int], sea_level: int = 63) -> dict[str, Any]:
    """Slice terrain columns along A->B identifying water, soil, stone, and underground cave voids."""
    pts = dda_line_2d(start_xz[0], start_xz[1], end_xz[0], end_xz[1])
    columns: list[dict[str, Any]] = []
    for dist, (wx, wz) in enumerate(pts):
        lx, lz = wx - volume.origin.x, wz - volume.origin.z
        if not (0 <= lx < volume.width and 0 <= lz < volume.depth):
            columns.append({"dist": dist, "x": wx, "z": wz, "unloaded": True, "layers": []})
            continue
        layers: list[dict[str, Any]] = []
        caves: list[int] = []
        saw_solid_from_top = False
        unloaded_any = False
        surface_y = None
        for ly in range(volume.height - 1, -1, -1):
            wy = volume.origin.y + ly
            st = volume.get_local(lx, ly, lz)
            if st is None:
                unloaded_any = True
                continue
            if st.is_air:
                if saw_solid_from_top:
                    caves.append(wy)
                continue
            if st.id == "minecraft:water":
                layers.append({"y": wy, "kind": "water"})
                continue
            if not saw_solid_from_top and _is_non_ground_cover(st.short_name):
                continue
            if not saw_solid_from_top:
                surface_y = wy
                saw_solid_from_top = True
            kind = "soil" if st.short_name in ("grass_block", "dirt", "sand", "gravel") else "stone"
            layers.append({"y": wy, "kind": kind})
        columns.append(
            {
                "dist": dist,
                "x": wx,
                "z": wz,
                "unloaded": unloaded_any and surface_y is None,
                "surface_y": surface_y,
                "cave_ys": caves,
                "layers": layers,
            }
        )
    return {"sea_level": sea_level, "start": start_xz, "end": end_xz, "columns": columns}


def find_flat_build_sites(
    heights: np.ndarray,
    unloaded_mask: np.ndarray,
    origin_x: int,
    origin_z: int,
    footprint_w: int,
    footprint_d: int,
    max_slope_deg: float = 10.0,
    top_k: int = 5,
) -> list[dict[str, Any]]:
    """Find top-K flat build site candidates excluding any region touching unloaded chunks."""
    _, slope_deg = compute_slope(heights, unloaded_mask)
    d, w = heights.shape
    candidates: list[dict[str, Any]] = []
    step = max(1, min(footprint_w, footprint_d) // 4)
    for z in range(0, max(0, d - footprint_d + 1), step):
        for x in range(0, max(0, w - footprint_w + 1), step):
            if np.any(unloaded_mask[z : z + footprint_d, x : x + footprint_w]):
                continue
            patch_h = heights[z : z + footprint_d, x : x + footprint_w]
            patch_s = slope_deg[z : z + footprint_d, x : x + footprint_w]
            mean_s = float(np.nanmean(patch_s))
            max_s = float(np.nanmax(patch_s))
            elev_diff = float(np.max(patch_h) - np.min(patch_h))
            if mean_s <= max_slope_deg * 1.5:
                candidates.append(
                    {
                        "x": origin_x + x,
                        "z": origin_z + z,
                        "target_y": int(round(float(np.median(patch_h)))),
                        "mean_slope_deg": round(mean_s, 2),
                        "max_slope_deg": round(max_s, 2),
                        "height_diff": round(elev_diff, 2),
                        "score": round(mean_s + elev_diff * 1.5, 3),
                    }
                )
    candidates.sort(key=lambda c: c["score"])
    return candidates[:top_k]


def preview_terrain_modification(
    heights: np.ndarray,
    unloaded_mask: np.ndarray,
    origin_x: int,
    origin_z: int,
    target_box: BoundingBox,
    target_y: int,
) -> dict[str, Any]:
    """Read-only cut/fill preview before modifying terrain."""
    removed = 0
    added = 0
    d, w = heights.shape
    unloaded_overlap = 0
    for wz in range(target_box.z1, target_box.z2 + 1):
        for wx in range(target_box.x1, target_box.x2 + 1):
            lx, lz = wx - origin_x, wz - origin_z
            if not (0 <= lx < w and 0 <= lz < d) or unloaded_mask[lz, lx]:
                unloaded_overlap += 1
                continue
            h = int(round(float(heights[lz, lx])))
            if h > target_y:
                removed += h - target_y
            elif h < target_y:
                added += target_y - h
    return {
        "blocks_removed": removed,
        "blocks_added": added,
        "blocks_replaced": 0,
        "affected_volume": removed + added,
        "final_elevation": target_y,
        "unloaded_columns_overlap": unloaded_overlap,
        "authorized_mutation": False,
    }


def analyze_terrain_summary(
    height_values: list[int],
    origin_x: int,
    origin_z: int,
    width: int,
    depth: int,
    sea_level: int = 63,
    footprint: tuple[int, int] = (11, 11),
) -> dict[str, Any]:
    heights, unloaded = extract_height_matrix(height_values, width, depth)
    _, h_min, h_max = normalize_elevation(heights, unloaded)
    _, slope_deg = compute_slope(heights, unloaded)
    curvature = compute_curvature_laplacian(heights, unloaded)
    valid_h = heights[~unloaded]
    valid_s = slope_deg[~unloaded]
    valid_c = curvature[~unloaded]
    sites = find_flat_build_sites(heights, unloaded, origin_x, origin_z, footprint[0], footprint[1])
    return {
        "origin": {"x": origin_x, "z": origin_z},
        "size": {"width": width, "depth": depth},
        "unloaded_columns": int(np.sum(unloaded)),
        "min_elevation": round(h_min, 2),
        "max_elevation": round(h_max, 2),
        "avg_elevation": round(float(np.mean(valid_h)), 2) if valid_h.size else 0.0,
        "height_diff": round(h_max - h_min, 2),
        "avg_slope_deg": round(float(np.nanmean(valid_s)), 2) if valid_s.size else 0.0,
        "max_slope_deg": round(float(np.nanmax(valid_s)), 2) if valid_s.size else 0.0,
        "flat_pct": round(float(np.mean(valid_s < 10.0) * 100.0), 2) if valid_s.size else 0.0,
        "convex_pct": round(float(np.mean(valid_c < -0.5) * 100.0), 2) if valid_c.size else 0.0,
        "concave_pct": round(float(np.mean(valid_c > 0.5) * 100.0), 2) if valid_c.size else 0.0,
        "sea_level": sea_level,
        "candidate_sites": sites,
    }
