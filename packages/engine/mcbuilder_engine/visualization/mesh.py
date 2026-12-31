"""Face-culled 3D voxel mesh exporter consumed by Workspace UI Three.js canvas."""

from __future__ import annotations

from typing import Any

import numpy as np

from mcbuilder_core.voxel import STRUCTURE_VOID_ID, VoxelVolume
from mcbuilder_engine.visualization.palette import get_block_alpha, get_block_color, is_foliage_block
from mcbuilder_engine.visualization.renderer3d import CUBE_FACES, FACE_SHADE


def export_face_culled_mesh(
    volume: VoxelVolume,
    max_y: int | None = None,
    semantic_labels: np.ndarray | None = None,
    foliage_strip: bool = False,
    custom_palette: dict[str, tuple[int, int, int]] | None = None,
) -> dict[str, Any]:
    """Export compact face-culled quad buffers for Three.js rendering."""
    arr = volume.to_dense_array()
    pal = volume.palette
    h, d, w = arr.shape
    y_cap = h - 1 if max_y is None else max(0, min(h - 1, max_y))

    positions: list[float] = []
    normals: list[float] = []
    colors: list[float] = []
    alphas: list[float] = []
    meta_labels: list[int] = []

    ys, zs, xs = np.nonzero(arr[: y_cap + 1, :, :] > STRUCTURE_VOID_ID)
    for ly, lz, lx in zip(ys.tolist(), zs.tolist(), xs.tolist()):
        state = pal[int(arr[ly, lz, lx])]
        lbl = int(semantic_labels[ly, lz, lx]) if semantic_labels is not None else 1
        if foliage_strip and lbl == 4 and is_foliage_block(state):
            continue
        rgb = get_block_color(state, custom_palette)
        alpha = get_block_alpha(state)
        if lbl == 5:
            rgb = (239, 68, 68)
        elif lbl == 3:
            rgb = (34, 197, 94)

        for (nx, ny, nz), verts in CUBE_FACES:
            cx, cy, cz = lx + nx, ly + ny, lz + nz
            if 0 <= cx < w and 0 <= cy <= y_cap and 0 <= cz < d:
                nidx = int(arr[cy, cz, cx])
                if nidx > STRUCTURE_VOID_ID:
                    nlbl = int(semantic_labels[cy, cz, cx]) if semantic_labels is not None else 1
                    nstate = pal[nidx]
                    if not (foliage_strip and nlbl == 4 and is_foliage_block(nstate)) and nlbl != 4 and get_block_alpha(nstate) >= 1.0:
                        continue
            shade = FACE_SHADE[(nx, ny, nz)]
            r, g, b = (rgb[0] * shade / 255.0, rgb[1] * shade / 255.0, rgb[2] * shade / 255.0)
            # Two triangles per quad: (0,1,2), (0,2,3)
            for vi in (0, 1, 2, 0, 2, 3):
                vx, vy, vz = verts[vi]
                positions.extend([lx + vx, ly + vy, lz + vz])
                normals.extend([float(nx), float(ny), float(nz)])
                colors.extend([r, g, b])
                alphas.append(alpha)
                meta_labels.append(lbl)

    return {
        "dimensions": {"width": w, "height": h, "depth": d},
        "origin": {"x": volume.origin.x, "y": volume.origin.y, "z": volume.origin.z},
        "positions": positions,
        "normals": normals,
        "colors": colors,
        "alphas": alphas,
        "labels": meta_labels,
        "vertex_count": len(positions) // 3,
    }
