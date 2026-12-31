"""2D technical PNG/SVG terrain map renderers (heightmap, slope, curvature, contour, profile)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from mcbuilder_engine.terrain.analysis import (
    compute_hillshade,
    compute_slope,
    extract_height_matrix,
    extract_marching_squares_contours,
    normalize_elevation,
    smooth_height_matrix,
)


def _draw_hatching(draw: ImageDraw.ImageDraw, x0: int, y0: int, x1: int, y1: int) -> None:
    draw.rectangle([(x0, y0), (x1, y1)], fill=(30, 41, 59))
    draw.line([(x0, y1), (x1, y0)], fill=(100, 116, 139), width=1)


def _hypsometric_color(h_norm: float, h_raw: float, sea_level: int = 63) -> tuple[int, int, int]:
    if h_raw < sea_level:
        return (44, 98, 178)
    if h_norm < 0.35:
        t = h_norm / 0.35
        return (int(56 + 60 * t), int(142 + 40 * t), int(72 - 12 * t))
    if h_norm < 0.72:
        t = (h_norm - 0.35) / 0.37
        return (int(116 + 74 * t), int(182 - 42 * t), int(60 + 22 * t))
    t = min(1.0, (h_norm - 0.72) / 0.28)
    return (int(190 + 55 * t), int(140 + 105 * t), int(82 + 163 * t))


def render_heightmap_png(
    height_values: list[int],
    width: int,
    depth: int,
    output_path: Path,
    sea_level: int = 63,
    cell_px: int = 8,
    origin_x: int = 0,
    origin_z: int = 0,
) -> Path:
    heights, unloaded = extract_height_matrix(height_values, width, depth)
    norm, h_min, h_max = normalize_elevation(heights, unloaded)
    hillshade = compute_hillshade(heights, unloaded)

    pad = 36
    img_w = width * cell_px + pad * 2
    img_h = depth * cell_px + pad * 2 + 28
    img = Image.new("RGB", (img_w, img_h), (15, 23, 42))
    draw = ImageDraw.Draw(img)

    for z in range(depth):
        for x in range(width):
            x0, y0 = pad + x * cell_px, pad + z * cell_px
            x1, y1 = x0 + cell_px - 1, y0 + cell_px - 1
            if unloaded[z, x]:
                _draw_hatching(draw, x0, y0, x1, y1)
                continue
            r, g, b = _hypsometric_color(float(norm[z, x]), float(heights[z, x]), sea_level)
            hs = float(hillshade[z, x])
            draw.rectangle([(x0, y0), (x1, y1)], fill=(int(r * hs), int(g * hs), int(b * hs)))

    draw.rectangle([(pad, pad), (pad + width * cell_px, pad + depth * cell_px)], outline=(71, 85, 105), width=1)
    draw.text((pad, 10), f"Elevation + Hillshade (Y {h_min:.0f}..{h_max:.0f}) | N(-Z) ^ E(+X) >", fill=(248, 250, 252))
    draw.text((pad, img_h - 22), f"Origin ({origin_x},{origin_z}) | Hatched = UNLOADED (not air)", fill=(148, 163, 184))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_path, format="PNG")
    return output_path


def render_slope_heatmap_png(
    height_values: list[int],
    width: int,
    depth: int,
    output_path: Path,
    cell_px: int = 8,
    smooth: bool = True,
) -> Path:
    heights, unloaded = extract_height_matrix(height_values, width, depth)
    work_heights = smooth_height_matrix(heights, unloaded) if smooth else heights
    _, theta_deg = compute_slope(work_heights, unloaded)

    pad = 36
    img_w = max(width * cell_px + pad * 2, 460)
    img_h = depth * cell_px + pad * 2 + 28
    img = Image.new("RGB", (img_w, img_h), (15, 23, 42))
    draw = ImageDraw.Draw(img)

    for z in range(depth):
        for x in range(width):
            x0, y0 = pad + x * cell_px, pad + z * cell_px
            x1, y1 = x0 + cell_px - 1, y0 + cell_px - 1
            if unloaded[z, x]:
                _draw_hatching(draw, x0, y0, x1, y1)
                continue
            deg = float(theta_deg[z, x])
            if deg < 10.0:
                col = (34, 197, 94)  # Green: flat
            elif deg <= 25.0:
                col = (245, 158, 11)  # Yellow: mild slope
            else:
                col = (239, 68, 68)  # Orange-Red: steep/cliff warning
            draw.rectangle([(x0, y0), (x1, y1)], fill=col)

    mode_label = " (3x3 smooth)" if smooth else ""
    draw.text((pad, 10), f"Slope Heatmap{mode_label} | Green <10 deg | Yellow 10-25 deg | Red >25 deg | N(-Z) ^ E(+X) >", fill=(248, 250, 252))
    draw.text((pad, img_h - 22), "Hatched = UNLOADED chunk", fill=(148, 163, 184))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_path, format="PNG")
    return output_path


def render_contour_svg(
    height_values: list[int],
    width: int,
    depth: int,
    output_path: Path,
    minor_step: int = 2,
    major_step: int = 10,
    footprint: tuple[int, int, int, int] | None = None,  # (lx1, lz1, lx2, lz2)
    cell_px: int = 12,
) -> Path:
    heights, unloaded = extract_height_matrix(height_values, width, depth)
    contours = extract_marching_squares_contours(heights, unloaded, minor_step=minor_step, major_step=major_step)
    pad = 40
    sw = width * cell_px + pad * 2
    sh = depth * cell_px + pad * 2 + 24

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{sw}" height="{sh}" viewBox="0 0 {sw} {sh}">',
        '<rect width="100%" height="100%" fill="#0F172A"/>',
        f'<text x="{pad}" y="22" fill="#F8FAFC" font-family="JetBrains Mono, monospace" font-size="12">Contour Map (minor={minor_step}, major={major_step}) | N(-Z) ^ E(+X) &gt;</text>',
        f'<rect x="{pad}" y="{pad}" width="{width*cell_px}" height="{depth*cell_px}" fill="#1B2336" stroke="#475569"/>',
    ]
    for grp in contours:
        is_maj = grp["is_major"]
        stroke = "#38BDF8" if is_maj else "#64748B"
        sw_px = "1.8" if is_maj else "0.8"
        for (x1, z1), (x2, z2) in grp["segments"]:
            parts.append(
                f'<line x1="{pad + x1*cell_px:.1f}" y1="{pad + z1*cell_px:.1f}" '
                f'x2="{pad + x2*cell_px:.1f}" y2="{pad + z2*cell_px:.1f}" '
                f'stroke="{stroke}" stroke-width="{sw_px}"/>'
            )
        if is_maj and grp["segments"]:
            lx, lz = grp["segments"][0][0]
            parts.append(
                f'<text x="{pad + lx*cell_px + 3:.1f}" y="{pad + lz*cell_px - 3:.1f}" '
                f'fill="#38BDF8" font-family="JetBrains Mono" font-size="10">Y={grp["level"]}</text>'
            )
    if footprint is not None:
        fx1, fz1, fx2, fz2 = footprint
        parts.append(
            f'<rect x="{pad + fx1*cell_px}" y="{pad + fz1*cell_px}" '
            f'width="{(fx2-fx1+1)*cell_px}" height="{(fz2-fz1+1)*cell_px}" '
            'fill="rgba(34,197,94,0.18)" stroke="#22C55E" stroke-width="2" stroke-dasharray="6,3"/>'
        )
    parts.append("</svg>")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(parts), encoding="utf-8")
    return output_path


def render_profile_png(
    profile: dict[str, Any],
    output_path: Path,
    structure_overlay: tuple[int, int, int, int] | None = None,  # (d0, y0, d1, y1)
) -> Path:
    cols = profile["columns"]
    if not cols:
        raise ValueError("Empty profile")
    ys = [l["y"] for c in cols for l in c["layers"]] or [profile["sea_level"]]
    y_min = min(ys) - 4
    y_max = max(ys) + 8
    cell_x = 12
    cell_y = 8
    pad = 40
    img_w = len(cols) * cell_x + pad * 2
    img_h = (y_max - y_min + 1) * cell_y + pad * 2

    img = Image.new("RGB", (img_w, img_h), (15, 23, 42))
    draw = ImageDraw.Draw(img)

    for c in cols:
        x0 = pad + c["dist"] * cell_x
        if c["unloaded"]:
            _draw_hatching(draw, x0, pad, x0 + cell_x - 1, img_h - pad)
            continue
        for layer in c["layers"]:
            y = layer["y"]
            py = pad + (y_max - y) * cell_y
            col = {"water": (56, 116, 208), "soil": (134, 96, 67), "stone": (122, 124, 128)}[layer["kind"]]
            draw.rectangle([(x0, py), (x0 + cell_x - 1, py + cell_y - 1)], fill=col)
        for cy in c.get("cave_ys", []):
            py = pad + (y_max - cy) * cell_y
            draw.rectangle([(x0, py), (x0 + cell_x - 1, py + cell_y - 1)], fill=(239, 68, 68))

    sea_py = pad + (y_max - profile["sea_level"]) * cell_y
    draw.line([(pad, sea_py), (img_w - pad, sea_py)], fill=(56, 189, 248), width=2)

    if structure_overlay is not None:
        d0, sy0, d1, sy1 = structure_overlay
        draw.rectangle(
            [(pad + d0 * cell_x, pad + (y_max - sy1) * cell_y), (pad + d1 * cell_x, pad + (y_max - sy0) * cell_y)],
            outline=(34, 197, 94),
            width=2,
        )

    draw.text((pad, 10), f"Terrain Profile {profile['start']} -> {profile['end']} | Red=Cave Void | Blue=Sea Level", fill=(248, 250, 252))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_path, format="PNG")
    return output_path
