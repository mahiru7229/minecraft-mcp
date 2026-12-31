"""Raycast visible_mask occlusion analysis and camera recommendation."""

from __future__ import annotations

from typing import Any

import numpy as np

from mcbuilder_core.coords import BoundingBox
from mcbuilder_core.voxel import AIR_ID, STRUCTURE_VOID_ID, VoxelVolume
from mcbuilder_engine.visualization.renderer3d import CameraSpec, render_volume


def _surface_voxels(volume: VoxelVolume, box: BoundingBox | None = None) -> set[tuple[int, int, int]]:
    arr = volume.to_dense_array()
    h, d, w = arr.shape
    x0, y0, z0 = (0, 0, 0) if box is None else (max(0, box.x1), max(0, box.y1), max(0, box.z1))
    x1, y1, z1 = (w - 1, h - 1, d - 1) if box is None else (min(w - 1, box.x2), min(h - 1, box.y2), min(d - 1, box.z2))
    surf: set[tuple[int, int, int]] = set()
    for ly in range(y0, y1 + 1):
        for lz in range(z0, z1 + 1):
            for lx in range(x0, x1 + 1):
                if arr[ly, lz, lx] <= STRUCTURE_VOID_ID:
                    continue
                for dx, dy, dz in ((1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(0,0,1),(0,0,-1)):
                    nx, ny, nz = lx + dx, ly + dy, lz + dz
                    if not (0 <= nx < w and 0 <= ny < h and 0 <= nz < d) or arr[ny, nz, nx] <= STRUCTURE_VOID_ID:
                        surf.add((lx, ly, lz))
                        break
    return surf


def analyze_occlusion(
    volume: VoxelVolume,
    views: list[str] | None = None,
    regions: dict[str, BoundingBox] | None = None,
    clip_min: tuple[int, int, int] | None = None,
    clip_max: tuple[int, int, int] | None = None,
) -> dict[str, Any]:
    """Compute per-region visible surface coverage across the requested viewpoints."""
    view_list = views or ["iso_se", "iso_nw"]
    visible_union: set[tuple[int, int, int]] = set()
    rendered_views: list[str] = []
    for v in view_list:
        res = render_volume(
            volume,
            CameraSpec(view=v, show_grid=False, show_axes=False, show_bbox=False, clip_min=clip_min, clip_max=clip_max),
        )
        visible_union.update(res.visible_voxels)
        rendered_views.append(v)

    overall_box = None
    if clip_min is not None or clip_max is not None:
        x0, y0, z0 = clip_min or (0, 0, 0)
        x1, y1, z1 = clip_max or (volume.width - 1, volume.height - 1, volume.depth - 1)
        overall_box = BoundingBox(
            x1=max(0, x0), y1=max(0, y0), z1=max(0, z0),
            x2=min(volume.width - 1, x1), y2=min(volume.height - 1, y1), z2=min(volume.depth - 1, z1),
        )
    overall_surface = _surface_voxels(volume, overall_box)
    overall_pct = (len(overall_surface & visible_union) / len(overall_surface) * 100.0) if overall_surface else 100.0

    region_stats: dict[str, Any] = {}
    hidden_regions: list[str] = []
    recommendations: list[dict[str, Any]] = []

    for name, box in (regions or {}).items():
        rsurf = _surface_voxels(volume, box)
        vis_count = len(rsurf & visible_union)
        pct = (vis_count / len(rsurf) * 100.0) if rsurf else 0.0
        region_stats[name] = {
            "surface_voxels": len(rsurf),
            "visible_voxels": vis_count,
            "visible_pct": round(pct, 2),
            "occluded": pct < 1.0,
        }
        if pct < 10.0:
            hidden_regions.append(name)
            cy = (box.y1 + box.y2) // 2
            recommendations.append({"kind": "cross_section", "axis": "y", "coordinate": cy, "reason": f"Region '{name}' only {pct:.1f}% visible"})

    if overall_pct < 75.0:
        for candidate in ("front", "back", "left", "right", "top", "bottom"):
            if candidate not in rendered_views:
                recommendations.append({"kind": "camera_view", "view": candidate, "reason": "Increase exterior coverage"})

    return {
        "rendered_views": rendered_views,
        "overall_surface_voxels": len(overall_surface),
        "overall_visible_voxels": len(overall_surface & visible_union),
        "overall_visible_pct": round(overall_pct, 2),
        "regions": region_stats,
        "hidden_regions": hidden_regions,
        "complete_inspection": len(hidden_regions) == 0 and overall_pct >= 75.0,
        "recommendations": recommendations,
    }
