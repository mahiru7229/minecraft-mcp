"""Deterministic CAD-style architectural drawings (SVG + PNG + JSON) generated from MBP."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image

from mcbuilder_core.coords import Facing, Rotation
from mcbuilder_core.voxel import AIR_ID, STRUCTURE_VOID_ID, VoxelVolume
from mcbuilder_engine.blueprint.model import BlueprintMBP, FloorSpec
from mcbuilder_engine.visualization.palette import get_block_color
from mcbuilder_engine.visualization.renderer3d import CameraSpec, render_exploded_floors, render_volume

_ROOM_FILLS = ["rgba(56,189,248,0.12)", "rgba(34,197,94,0.12)", "rgba(245,158,11,0.12)", "rgba(168,85,247,0.12)"]


def render_floor_plan_svg(
    mbp: BlueprintMBP,
    floor: FloorSpec,
    output_path: Path,
    cell: int = 24,
    custom_palette: dict[str, tuple[int, int, int]] | None = None,
) -> Path:
    """Render CAD-style SVG floor plan cut at y_floor+1 with underlay, dashed overhead, rooms, and symbols."""
    vol = mbp.compile_volume()
    arr = vol.to_dense_array()
    pal = vol.palette
    w, h, d = vol.width, vol.height, vol.depth
    y_floor = max(0, min(h - 1, floor.y_floor))
    y_cut = max(0, min(h - 1, y_floor + 1))
    y_over = max(0, min(h - 1, y_floor + 2))

    pad = 64
    sw = w * cell + pad * 2 + 120
    sh = d * cell + pad * 2 + 64

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{sw}" height="{sh}" viewBox="0 0 {sw} {sh}">',
        '<defs><pattern id="wallHatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
        '<rect width="6" height="6" fill="#334155"/><line x1="0" y1="0" x2="0" y2="6" stroke="#94A3B8" stroke-width="1.2"/></pattern></defs>',
        '<rect width="100%" height="100%" fill="#0F172A"/>',
        f'<rect x="12" y="12" width="{sw-24}" height="{sh-24}" fill="none" stroke="#475569" stroke-width="1.5"/>',
        # Title block
        f'<text x="{pad}" y="36" fill="#F8FAFC" font-family="JetBrains Mono, monospace" font-size="14" font-weight="600">'
        f'FLOOR PLAN: {mbp.id} / {floor.id} (cut Y={y_cut}, floor Y={y_floor})</text>',
        f'<text x="{sw-220}" y="36" fill="#38BDF8" font-family="JetBrains Mono, monospace" font-size="11">'
        f'Front: {mbp.front_facing.value.upper()} | N(-Z) ↑ E(+X) →</text>',
    ]

    # Coordinate ticks
    for lx in range(w):
        parts.append(f'<text x="{pad + lx*cell + cell/2:.0f}" y="{pad - 8}" text-anchor="middle" fill="#94A3B8" font-family="JetBrains Mono" font-size="9">{lx}</text>')
    for lz in range(d):
        parts.append(f'<text x="{pad - 10}" y="{pad + lz*cell + cell/2 + 3:.0f}" text-anchor="end" fill="#94A3B8" font-family="JetBrains Mono" font-size="9">{lz}</text>')

    # Muted floor underlay (y_floor) + cut geometry (y_cut) + dashed overhead (y_over)
    for lz in range(d):
        for lx in range(w):
            px, py = pad + lx * cell, pad + lz * cell
            f_idx = int(arr[y_floor, lz, lx])
            c_idx = int(arr[y_cut, lz, lx])
            o_idx = int(arr[y_over, lz, lx])

            # Underlay floor
            if f_idx > STRUCTURE_VOID_ID:
                r, g, b = get_block_color(pal[f_idx], custom_palette)
                parts.append(f'<rect x="{px}" y="{py}" width="{cell}" height="{cell}" fill="rgba({r},{g},{b},0.28)" stroke="#1E293B" stroke-width="0.6"/>')
            else:
                parts.append(f'<rect x="{px}" y="{py}" width="{cell}" height="{cell}" fill="#0F172A" stroke="#1E293B" stroke-width="0.5"/>')

            # Overhead dashed beams/stairs
            if o_idx > STRUCTURE_VOID_ID and c_idx <= STRUCTURE_VOID_ID:
                parts.append(f'<rect x="{px+2}" y="{py+2}" width="{cell-4}" height="{cell-4}" fill="none" stroke="#64748B" stroke-dasharray="3,2" stroke-width="0.8"/>')

            # Cut plane symbols
            if c_idx > STRUCTURE_VOID_ID:
                st = pal[c_idx]
                name = st.short_name
                if name.endswith("_door"):
                    parts.append(f'<rect x="{px+2}" y="{py+cell//2-2}" width="{cell-4}" height="4" fill="#F59E0B"/>')
                    parts.append(f'<path d="M {px+2} {py+cell//2} A {cell-4} {cell-4} 0 0 1 {px+cell-2} {py+2}" fill="none" stroke="#F59E0B" stroke-width="1.1"/>')
                elif name.endswith("_stairs"):
                    parts.append(f'<rect x="{px}" y="{py}" width="{cell}" height="{cell}" fill="#334155" stroke="#F8FAFC" stroke-width="0.6"/>')
                    for t in (6, 12, 18):
                        parts.append(f'<line x1="{px+2}" y1="{py+t}" x2="{px+cell-2}" y2="{py+t}" stroke="#94A3B8" stroke-width="0.8"/>')
                    parts.append(f'<text x="{px+cell/2}" y="{py+cell/2+3}" text-anchor="middle" fill="#22C55E" font-family="JetBrains Mono" font-size="8">UP</text>')
                elif name in ("torch", "lantern", "campfire"):
                    parts.append(f'<circle cx="{px+cell/2}" cy="{py+cell/2}" r="5" fill="#F59E0B" stroke="#F8FAFC" stroke-width="0.8"/>')
                elif name == "chest":
                    be = vol.block_entities.get((lx, y_cut, lz))
                    parts.append(f'<rect x="{px+3}" y="{py+5}" width="{cell-6}" height="{cell-10}" fill="#A47630" stroke="#F8FAFC" stroke-width="0.8"/>')
                    if be and "LootTable" in be.data:
                        parts.append(f'<text x="{px+cell/2}" y="{py+cell-1}" text-anchor="middle" fill="#FDE047" font-family="JetBrains Mono" font-size="6">LOOT</text>')
                elif name == "jigsaw":
                    parts.append(f'<rect x="{px+1}" y="{py+1}" width="{cell-2}" height="{cell-2}" fill="#7E22CE" stroke="#38BDF8" stroke-width="1.5"/>')
                    parts.append(f'<text x="{px+cell/2}" y="{py+cell/2+4}" text-anchor="middle" fill="#FFFFFF" font-family="JetBrains Mono" font-size="10">J</text>')
                else:
                    parts.append(f'<rect x="{px}" y="{py}" width="{cell}" height="{cell}" fill="url(#wallHatch)" stroke="#94A3B8" stroke-width="0.7"/>')

    # Room shading + labels + area + clearance H
    for i, rm in enumerate(mbp.rooms):
        if rm.floor_id != floor.id:
            continue
        rb = rm.bounds
        rx, rz = pad + rb["x1"] * cell, pad + rb["z1"] * cell
        rw = (rb["x2"] - rb["x1"] + 1) * cell
        rd = (rb["z2"] - rb["z1"] + 1) * cell
        area = (rb["x2"] - rb["x1"] + 1) * (rb["z2"] - rb["z1"] + 1)
        clr = rb["y2"] - rb["y1"] + 1
        parts.append(f'<rect x="{rx}" y="{rz}" width="{rw}" height="{rd}" fill="{_ROOM_FILLS[i % len(_ROOM_FILLS)]}" stroke="#38BDF8" stroke-width="1.2" stroke-dasharray="4,2"/>')
        parts.append(f'<text x="{rx+rw/2}" y="{rz+rd/2-2}" text-anchor="middle" fill="#F8FAFC" font-family="IBM Plex Sans" font-size="10" font-weight="600">{rm.name}</text>')
        parts.append(f'<text x="{rx+rw/2}" y="{rz+rd/2+11}" text-anchor="middle" fill="#94A3B8" font-family="JetBrains Mono" font-size="8">{area}b | H={clr}</text>')

    # Jigsaw socket callout arrows
    for conn in mbp.connections:
        if conn.kind == "jigsaw" and conn.jigsaw is not None:
            js = conn.jigsaw
            jx, jy, jz = js.pos
            if floor.y_min <= jy <= floor.y_ceiling:
                px, py = pad + jx * cell + cell / 2, pad + jz * cell + cell / 2
                dx, _, dz = js.facing.vector
                parts.append(f'<line x1="{px}" y1="{py}" x2="{px + dx*cell*1.4}" y2="{py + dz*cell*1.4}" stroke="#38BDF8" stroke-width="2"/>')
                parts.append(f'<text x="{px + dx*cell*1.5}" y="{py + dz*cell*1.5}" fill="#38BDF8" font-family="JetBrains Mono" font-size="8">{js.target_pool}</text>')

    # Dimension lines
    dim_y = pad + d * cell + 24
    parts.append(f'<line x1="{pad}" y1="{dim_y}" x2="{pad + w*cell}" y2="{dim_y}" stroke="#94A3B8" stroke-width="1"/>')
    parts.append(f'<text x="{pad + w*cell/2}" y="{dim_y+14}" text-anchor="middle" fill="#F8FAFC" font-family="JetBrains Mono" font-size="10">W = {w} blocks</text>')

    dim_x = pad + w * cell + 20
    parts.append(f'<line x1="{dim_x}" y1="{pad}" x2="{dim_x}" y2="{pad + d*cell}" stroke="#94A3B8" stroke-width="1"/>')
    parts.append(f'<text x="{dim_x + 8}" y="{pad + d*cell/2}" fill="#F8FAFC" font-family="JetBrains Mono" font-size="10">D = {d}</text>')

    parts.append("</svg>")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(parts), encoding="utf-8")
    return output_path


def render_jigsaw_rotation_grid_png(
    mbp: BlueprintMBP,
    output_path: Path,
    custom_palette: dict[str, tuple[int, int, int]] | None = None,
) -> Path:
    """Render a 2x2 Jigsaw rotation preview grid (0°, 90°, 180°, 270°) for orientation inspection."""
    vol = mbp.compile_volume()
    tile_w, tile_h = 420, 320
    sheet = Image.new("RGB", (tile_w * 2, tile_h * 2), (15, 23, 42))
    rotations = [
        (0, 0, Rotation.NONE),
        (1, 0, Rotation.CLOCKWISE_90),
        (0, 1, Rotation.CLOCKWISE_180),
        (1, 1, Rotation.COUNTERCLOCKWISE_90),
    ]
    for col, row, rot in rotations:
        tv = vol.transformed(rot)
        res = render_volume(
            tv,
            CameraSpec(view=f"rot_{rot.degrees}", yaw_deg=45.0, pitch_deg=30.0, width=tile_w, height=tile_h, custom_palette=custom_palette),
        )
        sheet.paste(res.image, (col * tile_w, row * tile_h))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output_path, format="PNG")
    return output_path


def generate_drawing_set(
    mbp: BlueprintMBP,
    out_dir: Path,
    custom_palette: dict[str, tuple[int, int, int]] | None = None,
) -> dict[str, Any]:
    """Generate full CAD drawing set: Floor Plans, 4 Elevations, 2x2 Jigsaw Grid, Sections, Exploded, Material Schedule."""
    out_dir.mkdir(parents=True, exist_ok=True)
    vol = mbp.compile_volume()
    artifacts: list[dict[str, str]] = []

    # 1. Floor plans
    floors = mbp.floors or [FloorSpec(id="ground", y_min=0, y_floor=0, y_ceiling=vol.height - 1, purpose="auto")]
    for fl in floors:
        fp = render_floor_plan_svg(mbp, fl, out_dir / f"{mbp.id}_floor_{fl.id}.svg", custom_palette=custom_palette)
        artifacts.append({"kind": "svg", "label": f"floor_plan_{fl.id}", "path": str(fp)})

    # 2. Four directional elevations
    for view in ("front", "back", "left", "right"):
        ep = out_dir / f"{mbp.id}_elevation_{view}.png"
        render_volume(vol, CameraSpec(view=view, width=640, height=480, custom_palette=custom_palette), output_path=ep)
        artifacts.append({"kind": "png", "label": f"elevation_{view}", "path": str(ep)})

    # 3. 2x2 Jigsaw rotation preview grid
    jp = render_jigsaw_rotation_grid_png(mbp, out_dir / f"{mbp.id}_jigsaw_2x2.png", custom_palette=custom_palette)
    artifacts.append({"kind": "png", "label": "jigsaw_rotation_grid_2x2", "path": str(jp)})

    # 4. Longitudinal & transverse sections
    sx_p = out_dir / f"{mbp.id}_section_x.png"
    render_volume(
        vol,
        CameraSpec(view="right", clip_min=(vol.width // 2, 0, 0), clip_max=(vol.width // 2, vol.height - 1, vol.depth - 1), custom_palette=custom_palette),
        output_path=sx_p,
    )
    artifacts.append({"kind": "png", "label": "section_x", "path": str(sx_p)})

    sz_p = out_dir / f"{mbp.id}_section_z.png"
    render_volume(
        vol,
        CameraSpec(view="front", clip_min=(0, 0, vol.depth // 2), clip_max=(vol.width - 1, vol.height - 1, vol.depth // 2), custom_palette=custom_palette),
        output_path=sz_p,
    )
    artifacts.append({"kind": "png", "label": "section_z", "path": str(sz_p)})

    # 5. Exploded floor view
    exp_p = out_dir / f"{mbp.id}_exploded.png"
    render_exploded_floors(vol, [(f.id, f.y_min, f.y_ceiling) for f in floors], output_path=exp_p, custom_palette=custom_palette)
    artifacts.append({"kind": "png", "label": "exploded_floors", "path": str(exp_p)})

    # 6. Material schedule JSON
    schedule = vol.count_summary()
    schedule["jigsaw_sockets"] = [c.jigsaw.model_dump() for c in mbp.connections if c.kind == "jigsaw" and c.jigsaw]
    schedule["block_entities"] = list(mbp.block_entities)
    return {"blueprint_id": mbp.id, "provenance": mbp.provenance.value, "artifacts": artifacts, "material_schedule": schedule}
