"""Read-only cross-section clipping and SVG/PNG slice exporters."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from mcbuilder_core.voxel import AIR_ID, STRUCTURE_VOID_ID, UNLOADED_ID, VoxelVolume
from mcbuilder_engine.visualization.palette import get_block_color
from mcbuilder_engine.visualization.renderer3d import CameraSpec, RenderResult, render_volume


def render_cross_section(
    volume: VoxelVolume,
    axis: str,
    coordinate: int,
    thickness: int = 1,
    output_path: Path | None = None,
    custom_palette: dict[str, tuple[int, int, int]] | None = None,
) -> tuple[RenderResult, dict[str, Any]]:
    """Render a read-only cross-section along x, y, or z without mutating the source volume."""
    ax = axis.lower()
    t = max(1, thickness)
    if ax == "y":
        c0 = max(0, min(volume.height - 1, coordinate))
        c1 = min(volume.height - 1, c0 + t - 1)
        cam = CameraSpec(view="top", clip_min=(0, c0, 0), clip_max=(volume.width - 1, c1, volume.depth - 1), custom_palette=custom_palette)
    elif ax == "x":
        c0 = max(0, min(volume.width - 1, coordinate))
        c1 = min(volume.width - 1, c0 + t - 1)
        cam = CameraSpec(view="right", clip_min=(c0, 0, 0), clip_max=(c1, volume.height - 1, volume.depth - 1), custom_palette=custom_palette)
    elif ax == "z":
        c0 = max(0, min(volume.depth - 1, coordinate))
        c1 = min(volume.depth - 1, c0 + t - 1)
        cam = CameraSpec(view="front", clip_min=(0, 0, c0), clip_max=(volume.width - 1, volume.height - 1, c1), custom_palette=custom_palette)
    else:
        raise ValueError(f"Unsupported section axis: {axis!r}; expected 'x', 'y', or 'z'")

    res = render_volume(volume, cam, output_path=output_path)

    # Extract exact structured slice metadata distinguishing unloaded/air/void/solid
    arr = volume.to_dense_array()
    pal = volume.palette
    unloaded = 0
    air = 0
    structure_void = 0
    blocks: dict[str, int] = {}
    if ax == "y":
        sl = arr[c0 : c1 + 1, :, :]
    elif ax == "x":
        sl = arr[:, :, c0 : c1 + 1]
    else:
        sl = arr[:, c0 : c1 + 1, :]
    unique, freqs = np.unique(sl, return_counts=True)
    for idx, freq in zip(unique.tolist(), freqs.tolist()):
        if idx == UNLOADED_ID:
            unloaded += freq
        elif idx == AIR_ID:
            air += freq
        elif idx == STRUCTURE_VOID_ID:
            structure_void += freq
        else:
            k = str(pal[idx])
            blocks[k] = blocks.get(k, 0) + freq

    meta = {
        "axis": ax,
        "coordinate": c0,
        "thickness": c1 - c0 + 1,
        "read_only": True,
        "unloaded": unloaded,
        "air": air,
        "structure_void": structure_void,
        "blocks": blocks,
    }
    return res, meta


def render_floor_slice_svg(
    volume: VoxelVolume,
    y_index: int,
    output_path: Path | None = None,
    title: str = "Floor Slice",
    custom_palette: dict[str, tuple[int, int, int]] | None = None,
) -> str:
    """Emit crisp vector SVG for a single Y slice with hatching for unloaded chunks."""
    cell = 20
    pad = 40
    svg_w = volume.width * cell + pad * 2
    svg_h = volume.depth * cell + pad * 2 + 24
    arr = volume.to_dense_array()
    pal = volume.palette
    y = max(0, min(volume.height - 1, y_index))

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{svg_w}" height="{svg_h}" viewBox="0 0 {svg_w} {svg_h}">',
        '<defs><pattern id="unloadedHatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
        '<rect width="8" height="8" fill="#1E293B"/>'
        '<line x1="0" y1="0" x2="0" y2="8" stroke="#64748B" stroke-width="2"/></pattern></defs>',
        '<rect width="100%" height="100%" fill="#0F172A"/>',
        f'<text x="{pad}" y="24" fill="#F8FAFC" font-family="JetBrains Mono, monospace" font-size="13">{title} (Y={volume.origin.y + y}) | N(-Z) ↑ E(+X) →</text>',
    ]
    for lz in range(volume.depth):
        for lx in range(volume.width):
            px = pad + lx * cell
            py = pad + lz * cell
            idx = int(arr[y, lz, lx])
            if idx == UNLOADED_ID:
                parts.append(f'<rect x="{px}" y="{py}" width="{cell}" height="{cell}" fill="url(#unloadedHatch)" stroke="#334155" stroke-width="0.5"/>')
            elif idx == AIR_ID:
                parts.append(f'<rect x="{px}" y="{py}" width="{cell}" height="{cell}" fill="#0F172A" stroke="#1E293B" stroke-width="0.5"/>')
            elif idx == STRUCTURE_VOID_ID:
                parts.append(f'<rect x="{px}" y="{py}" width="{cell}" height="{cell}" fill="#1E293B" stroke="#38BDF8" stroke-dasharray="2,2" stroke-width="0.8"/>')
            else:
                st = pal[idx]
                r, g, b = get_block_color(st, custom_palette)
                parts.append(f'<rect x="{px}" y="{py}" width="{cell}" height="{cell}" fill="rgb({r},{g},{b})" stroke="#0F172A" stroke-width="0.6"/>')
                if st.id == "minecraft:jigsaw":
                    parts.append(f'<text x="{px+5}" y="{py+14}" fill="#FFFFFF" font-family="JetBrains Mono" font-size="11">J</text>')
    parts.append("</svg>")
    svg = "\n".join(parts)
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(svg, encoding="utf-8")
    return svg
