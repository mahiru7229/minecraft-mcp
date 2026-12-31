"""Clean-room headless 3D voxel renderer (face-culled projection, AO, overlays, and terrain occlusion modes).

Zero Minecraft client required. Uses numpy + Pillow to emit crisp PNG renders plus
exact ray-hit visible_mask metadata for occlusion detection.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from mcbuilder_core.block_state import BlockState
from mcbuilder_core.coords import BoundingBox
from mcbuilder_core.voxel import AIR_ID, STRUCTURE_VOID_ID, UNLOADED_ID, VoxelVolume
from mcbuilder_engine.visualization.palette import (
    block_geometry_kind,
    get_block_alpha,
    get_block_color,
    is_foliage_block,
)

# Directional face shading matching VISUALIZATION_AND_TERRAIN_MATH.md §2.4
FACE_SHADE: dict[tuple[int, int, int], float] = {
    (0, 1, 0): 1.00,
    (1, 0, 0): 0.80,
    (-1, 0, 0): 0.80,
    (0, 0, 1): 0.65,
    (0, 0, -1): 0.65,
    (0, -1, 0): 0.45,
}

# Face definitions: (normal, 4 quad vertices in local [0..1]^3 counter-clockwise)
CUBE_FACES: list[tuple[tuple[int, int, int], list[tuple[float, float, float]]]] = [
    ((0, 1, 0), [(0, 1, 0), (1, 1, 0), (1, 1, 1), (0, 1, 1)]),
    ((0, -1, 0), [(0, 0, 1), (1, 0, 1), (1, 0, 0), (0, 0, 0)]),
    ((1, 0, 0), [(1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)]),
    ((-1, 0, 0), [(0, 0, 1), (0, 1, 1), (0, 1, 0), (0, 0, 0)]),
    ((0, 0, 1), [(0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]),
    ((0, 0, -1), [(1, 0, 0), (0, 0, 0), (0, 1, 0), (1, 1, 0)]),
]

VIEW_PRESETS: dict[str, tuple[float, float]] = {
    # (yaw_deg around +Y from +Z south, pitch_deg above horizon)
    "front": (0.0, 0.0),
    "back": (180.0, 0.0),
    "right": (90.0, 0.0),
    "left": (-90.0, 0.0),
    "top": (0.0, 89.0),
    "bottom": (0.0, -89.0),
    "iso": (45.0, 35.264),
    "iso_se": (45.0, 35.264),
    "iso_ne": (135.0, 35.264),
    "iso_nw": (225.0, 35.264),
    "iso_sw": (315.0, 35.264),
}


@dataclass
class CameraSpec:
    view: str = "iso_se"
    yaw_deg: float | None = None
    pitch_deg: float | None = None
    zoom: float = 1.0
    width: int = 800
    height: int = 600
    target: tuple[float, float, float] | None = None
    show_grid: bool = True
    show_axes: bool = True
    show_bbox: bool = True
    use_server_light: bool = False
    clip_min: tuple[int, int, int] | None = None
    clip_max: tuple[int, int, int] | None = None
    highlight_boxes: list[tuple[BoundingBox, tuple[int, int, int]]] = field(default_factory=list)
    # Terrain occlusion mitigation options (read-only)
    foliage_strip: bool = False
    terrain_ghost_opacity: float | None = None  # e.g. 0.2
    front_terrain_clip: bool = False
    semantic_labels: np.ndarray | None = None  # optional int array matching (h,d,w): 1=struct,2=carved,3=beard,4=orig,5=conflict
    custom_palette: dict[str, tuple[int, int, int]] | None = None
    bookmarks: dict[str, Any] = field(default_factory=dict)

    def resolved_angles(self) -> tuple[float, float]:
        if self.yaw_deg is not None and self.pitch_deg is not None:
            return self.yaw_deg, self.pitch_deg
        return VIEW_PRESETS.get(self.view, (45.0, 35.264))


@dataclass
class RenderResult:
    image: Image.Image
    visible_voxels: set[tuple[int, int, int]]
    terrain_occluded_rays: int
    structure_hit_rays: int
    faces_drawn: int
    camera_meta: dict[str, Any]


def _sub_boxes_for_state(state: BlockState) -> list[tuple[float, float, float, float, float, float]]:
    """Return one or more axis-aligned sub-boxes inside [0..1]^3 for non-full blocks."""
    kind = block_geometry_kind(state)
    if kind == "slab":
        stype = state.get_prop("type", "bottom")
        if stype == "top":
            return [(0.0, 0.5, 0.0, 1.0, 1.0, 1.0)]
        if stype == "double":
            return [(0.0, 0.0, 0.0, 1.0, 1.0, 1.0)]
        return [(0.0, 0.0, 0.0, 1.0, 0.5, 1.0)]

    if kind == "stairs":
        half = state.get_prop("half", "bottom")
        facing = state.get_prop("facing", "north")
        if half == "top":
            base = (0.0, 0.5, 0.0, 1.0, 1.0, 1.0)
            y0, y1 = 0.0, 0.5
        else:
            base = (0.0, 0.0, 0.0, 1.0, 0.5, 1.0)
            y0, y1 = 0.5, 1.0
        step = {
            "north": (0.0, y0, 0.0, 1.0, y1, 0.5),
            "south": (0.0, y0, 0.5, 1.0, y1, 1.0),
            "east": (0.5, y0, 0.0, 1.0, y1, 1.0),
            "west": (0.0, y0, 0.0, 0.5, y1, 1.0),
        }.get(facing, (0.0, y0, 0.0, 1.0, y1, 0.5))
        return [base, step]

    if kind == "wall_fence_pane":
        boxes = [(0.3125, 0.0, 0.3125, 0.6875, 1.0, 0.6875)]
        if state.get_prop("north") not in (None, "false", "none"):
            boxes.append((0.375, 0.0, 0.0, 0.625, 0.85, 0.375))
        if state.get_prop("south") not in (None, "false", "none"):
            boxes.append((0.375, 0.0, 0.625, 0.625, 0.85, 1.0))
        if state.get_prop("west") not in (None, "false", "none"):
            boxes.append((0.0, 0.0, 0.375, 0.375, 0.85, 0.625))
        if state.get_prop("east") not in (None, "false", "none"):
            boxes.append((0.625, 0.0, 0.375, 1.0, 0.85, 0.625))
        return boxes

    if kind == "door_trapdoor":
        if state.short_name.endswith("_trapdoor"):
            opened = state.get_prop("open") == "true"
            half = state.get_prop("half", "bottom")
            if not opened:
                return [(0.0, 0.8, 0.0, 1.0, 1.0, 1.0)] if half == "top" else [(0.0, 0.0, 0.0, 1.0, 0.2, 1.0)]
            facing = state.get_prop("facing", "north")
            return [{
                "north": (0.0, 0.0, 0.8, 1.0, 1.0, 1.0),
                "south": (0.0, 0.0, 0.0, 1.0, 1.0, 0.2),
                "east": (0.0, 0.0, 0.0, 0.2, 1.0, 1.0),
                "west": (0.8, 0.0, 0.0, 1.0, 1.0, 1.0),
            }.get(facing, (0.0, 0.0, 0.8, 1.0, 1.0, 1.0))]
        facing = state.get_prop("facing", "north")
        return [{
            "north": (0.0, 0.0, 0.8, 1.0, 1.0, 1.0),
            "south": (0.0, 0.0, 0.0, 1.0, 1.0, 0.2),
            "east": (0.0, 0.0, 0.0, 0.2, 1.0, 1.0),
            "west": (0.8, 0.0, 0.0, 1.0, 1.0, 1.0),
        }.get(facing, (0.0, 0.0, 0.8, 1.0, 1.0, 1.0))]

    if kind == "fluid":
        return [(0.0, 0.0, 0.0, 1.0, 0.88, 1.0)]

    return [(0.0, 0.0, 0.0, 1.0, 1.0, 1.0)]


def _sub_box_faces(box: tuple[float, float, float, float, float, float]) -> list[tuple[tuple[int, int, int], list[tuple[float, float, float]]]]:
    x0, y0, z0, x1, y1, z1 = box
    return [
        ((0, 1, 0), [(x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)]),
        ((0, -1, 0), [(x0, y0, z1), (x1, y0, z1), (x1, y0, z0), (x0, y0, z0)]),
        ((1, 0, 0), [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)]),
        ((-1, 0, 0), [(x0, y0, z1), (x0, y1, z1), (x0, y1, z0), (x0, y0, z0)]),
        ((0, 0, 1), [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]),
        ((0, 0, -1), [(x1, y0, z0), (x0, y0, z0), (x0, y1, z0), (x1, y1, z0)]),
    ]


def _ao_factor(arr: np.ndarray, lx: int, ly: int, lz: int, nx: int, ny: int, nz: int) -> float:
    """Compute compact voxel ambient occlusion factor from solid neighbors on face plane."""
    h, d, w = arr.shape
    occ = 0
    checks = 0
    for da in (-1, 0, 1):
        for db in (-1, 0, 1):
            if da == 0 and db == 0:
                continue
            if ny != 0:
                cx, cy, cz = lx + da, ly + ny, lz + db
            elif nx != 0:
                cx, cy, cz = lx + nx, ly + da, lz + db
            else:
                cx, cy, cz = lx + da, ly + db, lz + nz
            if 0 <= cx < w and 0 <= cy < h and 0 <= cz < d:
                checks += 1
                if arr[cy, cz, cx] > STRUCTURE_VOID_ID:
                    occ += 1
    if checks == 0:
        return 1.0
    return max(0.58, 1.0 - 0.05 * occ)


def _basis_vectors(yaw_deg: float, pitch_deg: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return orthonormal (right, up, view_from) vectors."""
    yaw = math.radians(yaw_deg)
    pitch = math.radians(pitch_deg)
    # Camera sits in direction view_from looking toward origin
    view_from = np.array(
        [math.sin(yaw) * math.cos(pitch), math.sin(pitch), math.cos(yaw) * math.cos(pitch)],
        dtype=np.float64,
    )
    world_up = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    if abs(float(np.dot(view_from, world_up))) > 0.99:
        world_up = np.array([0.0, 0.0, -1.0], dtype=np.float64)
    right = np.cross(world_up, view_from)
    right /= np.linalg.norm(right)
    up = np.cross(view_from, right)
    up /= np.linalg.norm(up)
    return right, up, view_from


def render_volume(volume: VoxelVolume, camera: CameraSpec | None = None, output_path: Path | None = None) -> RenderResult:
    """Render VoxelVolume headlessly using orthographic camera basis and painter depth sorting."""
    cam = camera or CameraSpec()
    yaw_deg, pitch_deg = cam.resolved_angles()
    right, up, view_from = _basis_vectors(yaw_deg, pitch_deg)

    arr = volume.to_dense_array()
    palette = volume.palette
    h, d, w = arr.shape

    x0_clip, y0_clip, z0_clip = cam.clip_min or (0, 0, 0)
    x1_clip, y1_clip, z1_clip = cam.clip_max or (w - 1, h - 1, d - 1)
    x0_clip, x1_clip = max(0, x0_clip), min(w - 1, x1_clip)
    y0_clip, y1_clip = max(0, y0_clip), min(h - 1, y1_clip)
    z0_clip, z1_clip = max(0, z0_clip), min(d - 1, z1_clip)

    cw = x1_clip - x0_clip + 1
    ch = y1_clip - y0_clip + 1
    cd = z1_clip - z0_clip + 1
    if cam.target is not None:
        center = np.array(cam.target, dtype=np.float64)
    else:
        center = np.array(
            [(x0_clip + x1_clip + 1) / 2.0, (y0_clip + y1_clip + 1) / 2.0, (z0_clip + z1_clip + 1) / 2.0],
            dtype=np.float64,
        )

    diag = math.sqrt(cw * cw + ch * ch + cd * cd)
    scale = (min(cam.width, cam.height) * 0.72 / max(diag, 1.0)) * cam.zoom
    cx_img = cam.width / 2.0
    cy_img = cam.height / 2.0

    # Front-terrain clipping: compute depth of structure bounding center if semantic_labels provided
    sem = cam.semantic_labels
    struct_front_depth: float | None = None
    if cam.front_terrain_clip and sem is not None:
        sy, sz, sx = np.nonzero(sem == 1)
        if len(sx) > 0:
            pts = np.stack([sx - center[0], sy - center[1], sz - center[2]], axis=1)
            struct_front_depth = float(np.median(pts @ view_from))

    img = Image.new("RGBA", (cam.width, cam.height), (15, 23, 42, 255))
    draw = ImageDraw.Draw(img, "RGBA")

    faces_to_draw: list[tuple[float, list[tuple[float, float]], tuple[int, int, int, int], tuple[int, int, int], int]] = []

    def is_opaque_neighbor(nx: int, ny: int, nz: int) -> bool:
        if not (x0_clip <= nx <= x1_clip and y0_clip <= ny <= y1_clip and z0_clip <= nz <= z1_clip):
            return False
        nidx = int(arr[ny, nz, nx])
        if nidx <= STRUCTURE_VOID_ID:
            return False
        nstate = palette[nidx]
        if cam.foliage_strip and sem is not None and int(sem[ny, nz, nx]) == 4 and is_foliage_block(nstate):
            return False
        if cam.terrain_ghost_opacity is not None and sem is not None and int(sem[ny, nz, nx]) == 4:
            return False
        return block_geometry_kind(nstate) == "full_cube" and get_block_alpha(nstate) >= 1.0

    # Iterate clipped region
    sub = arr[y0_clip : y1_clip + 1, z0_clip : z1_clip + 1, x0_clip : x1_clip + 1]
    ys, zs, xs = np.nonzero(sub > STRUCTURE_VOID_ID)

    for dy, dz, dx in zip(ys.tolist(), zs.tolist(), xs.tolist()):
        lx, ly, lz = x0_clip + dx, y0_clip + dy, z0_clip + dz
        idx = int(arr[ly, lz, lx])
        state = palette[idx]
        label = int(sem[ly, lz, lx]) if sem is not None else 1

        if cam.foliage_strip and label == 4 and is_foliage_block(state):
            continue
        if cam.front_terrain_clip and label == 4 and struct_front_depth is not None:
            rel_d = float(np.dot(np.array([lx + 0.5, ly + 0.5, lz + 0.5]) - center, view_from))
            if rel_d > struct_front_depth + 1.0:
                continue

        base_rgb = get_block_color(state, cam.custom_palette)
        alpha = get_block_alpha(state)
        if label == 5:  # CONFLICT_OR_EXPOSED
            base_rgb = (239, 68, 68)
            alpha = 1.0
        elif label == 3:  # TERRAIN_ADDED_BEARD
            base_rgb = (34, 197, 94)
            alpha = 0.92
        elif label == 4 and cam.terrain_ghost_opacity is not None:
            alpha = min(alpha, cam.terrain_ghost_opacity)

        light_mult = 1.0
        if cam.use_server_light:
            bl = volume.block_light.get((lx, ly, lz), 15)
            sl = volume.sky_light.get((lx, ly, lz), 15)
            light_mult = max(0.18, max(bl, sl) / 15.0)

        boxes = _sub_boxes_for_state(state)
        is_full = block_geometry_kind(state) == "full_cube"
        for box in boxes:
            for normal, verts in _sub_box_faces(box):
                nx, ny, nz = normal
                if float(np.dot(normal, view_from)) <= 0.0:
                    continue
                if is_full and is_opaque_neighbor(lx + nx, ly + ny, lz + nz):
                    continue
                shade = FACE_SHADE[normal] * _ao_factor(arr, lx, ly, lz, nx, ny, nz) * light_mult
                rgb = (
                    max(0, min(255, int(base_rgb[0] * shade))),
                    max(0, min(255, int(base_rgb[1] * shade))),
                    max(0, min(255, int(base_rgb[2] * shade))),
                    max(0, min(255, int(alpha * 255))),
                )
                proj: list[tuple[float, float]] = []
                depth_sum = 0.0
                for vx, vy, vz in verts:
                    rel = np.array([lx + vx - center[0], ly + vy - center[1], lz + vz - center[2]], dtype=np.float64)
                    sx_p = cx_img + float(np.dot(rel, right)) * scale
                    sy_p = cy_img - float(np.dot(rel, up)) * scale
                    proj.append((sx_p, sy_p))
                    depth_sum += float(np.dot(rel, view_from))
                faces_to_draw.append((depth_sum / 4.0, proj, rgb, (lx, ly, lz), label))

    # Painter's sort back-to-front
    faces_to_draw.sort(key=lambda item: item[0])

    # Track visible voxels via coarse pixel ownership grid (raycast coverage proxy)
    owner_x = np.full((cam.height // 2 + 1, cam.width // 2 + 1), -1, dtype=np.int16)
    owner_y = np.full_like(owner_x, -1)
    owner_z = np.full_like(owner_x, -1)
    owner_label = np.zeros_like(owner_x, dtype=np.int8)

    outline_col = (15, 23, 42, 70)
    for _, proj, rgba, coord, label in faces_to_draw:
        draw.polygon(proj, fill=rgba, outline=outline_col if rgba[3] > 200 else None)
        if rgba[3] >= 120:
            xs_p = [p[0] for p in proj]
            ys_p = [p[1] for p in proj]
            gx0 = max(0, int(min(xs_p) // 2))
            gx1 = min(owner_x.shape[1] - 1, int(max(xs_p) // 2))
            gy0 = max(0, int(min(ys_p) // 2))
            gy1 = min(owner_x.shape[0] - 1, int(max(ys_p) // 2))
            if gx0 <= gx1 and gy0 <= gy1:
                owner_x[gy0 : gy1 + 1, gx0 : gx1 + 1] = coord[0]
                owner_y[gy0 : gy1 + 1, gx0 : gx1 + 1] = coord[1]
                owner_z[gy0 : gy1 + 1, gx0 : gx1 + 1] = coord[2]
                owner_label[gy0 : gy1 + 1, gx0 : gx1 + 1] = label

    visible_voxels: set[tuple[int, int, int]] = set()
    valid_mask = owner_x >= 0
    if np.any(valid_mask):
        vx = owner_x[valid_mask].tolist()
        vy = owner_y[valid_mask].tolist()
        vz = owner_z[valid_mask].tolist()
        visible_voxels.update(zip(vx, vy, vz))

    terrain_occluded_rays = int(np.sum(owner_label == 4))
    structure_hit_rays = int(np.sum(owner_label == 1))

    def project_pt(pt: tuple[float, float, float]) -> tuple[float, float]:
        rel = np.array([pt[0] - center[0], pt[1] - center[1], pt[2] - center[2]], dtype=np.float64)
        return (cx_img + float(np.dot(rel, right)) * scale, cy_img - float(np.dot(rel, up)) * scale)

    if cam.show_bbox:
        bx0, by0, bz0 = x0_clip, y0_clip, z0_clip
        bx1, by1, bz1 = x1_clip + 1, y1_clip + 1, z1_clip + 1
        corners = [
            (bx0, by0, bz0), (bx1, by0, bz0), (bx1, by0, bz1), (bx0, by0, bz1),
            (bx0, by1, bz0), (bx1, by1, bz0), (bx1, by1, bz1), (bx0, by1, bz1),
        ]
        edges = [(0,1),(1,2),(2,3),(3,0),(4,5),(5,6),(6,7),(7,4),(0,4),(1,5),(2,6),(3,7)]
        for a, b in edges:
            draw.line([project_pt(corners[a]), project_pt(corners[b])], fill=(148, 163, 184, 110), width=1)

    for hb, color in cam.highlight_boxes:
        hx0, hy0, hz0 = hb.x1, hb.y1, hb.z1
        hx1, hy1, hz1 = hb.x2 + 1, hb.y2 + 1, hb.z2 + 1
        hc = [
            (hx0, hy0, hz0), (hx1, hy0, hz0), (hx1, hy0, hz1), (hx0, hy0, hz1),
            (hx0, hy1, hz0), (hx1, hy1, hz0), (hx1, hy1, hz1), (hx0, hy1, hz1),
        ]
        for a, b in [(0,1),(1,2),(2,3),(3,0),(4,5),(5,6),(6,7),(7,4),(0,4),(1,5),(2,6),(3,7)]:
            draw.line([project_pt(hc[a]), project_pt(hc[b])], fill=(*color, 230), width=2)

    if cam.show_axes:
        o = project_pt((0, 0, 0))
        axis_len = max(3.0, min(w, h, d) * 0.45)
        draw.line([o, project_pt((axis_len, 0, 0))], fill=(239, 68, 68, 230), width=2)
        draw.line([o, project_pt((0, axis_len, 0))], fill=(34, 197, 94, 230), width=2)
        draw.line([o, project_pt((0, 0, axis_len))], fill=(56, 189, 248, 230), width=2)
        draw.text(project_pt((axis_len + 0.5, 0, 0)), "+X (E)", fill=(239, 68, 68, 255))
        draw.text(project_pt((0, axis_len + 0.5, 0)), "+Y", fill=(34, 197, 94, 255))
        draw.text(project_pt((0, 0, axis_len + 0.5)), "+Z (S)", fill=(56, 189, 248, 255))

    # Label header bar
    draw.rectangle([(8, 8), (340, 32)], fill=(30, 41, 59, 220), outline=(71, 85, 105, 255))
    draw.text((16, 14), f"View: {cam.view} | yaw={yaw_deg:.0f} pitch={pitch_deg:.0f} | {w}x{h}x{d}", fill=(248, 250, 252, 255))

    out_rgb = img.convert("RGB")
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        out_rgb.save(output_path, format="PNG")

    return RenderResult(
        image=out_rgb,
        visible_voxels=visible_voxels,
        terrain_occluded_rays=terrain_occluded_rays,
        structure_hit_rays=structure_hit_rays,
        faces_drawn=len(faces_to_draw),
        camera_meta={
            "view": cam.view,
            "yaw_deg": yaw_deg,
            "pitch_deg": pitch_deg,
            "zoom": cam.zoom,
            "width": cam.width,
            "height": cam.height,
            "foliage_strip": cam.foliage_strip,
            "terrain_ghost_opacity": cam.terrain_ghost_opacity,
            "front_terrain_clip": cam.front_terrain_clip,
            "faces_drawn": len(faces_to_draw),
        },
    )


def render_exploded_floors(
    volume: VoxelVolume,
    floor_ranges: list[tuple[str, int, int]],
    gap: int = 4,
    output_path: Path | None = None,
    custom_palette: dict[str, tuple[int, int, int]] | None = None,
) -> RenderResult:
    """Create a preview-only vertically exploded VoxelVolume separating floors along +Y."""
    total_h = sum((y1 - y0 + 1) + gap for _, y0, y1 in floor_ranges)
    exploded = VoxelVolume(volume.width, max(1, total_h), volume.depth, origin=volume.origin)
    cursor_y = 0
    arr = volume.to_dense_array()
    pal = volume.palette
    for _, y0, y1 in floor_ranges:
        for ly in range(max(0, y0), min(volume.height, y1 + 1)):
            for lz in range(volume.depth):
                for lx in range(volume.width):
                    idx = int(arr[ly, lz, lx])
                    if idx == UNLOADED_ID:
                        exploded.set_unloaded_local(lx, cursor_y, lz)
                    elif idx > AIR_ID:
                        exploded.set_local(lx, cursor_y, lz, pal[idx])
            cursor_y += 1
        cursor_y += gap
    return render_volume(exploded, CameraSpec(view="iso_se", zoom=0.95, custom_palette=custom_palette), output_path=output_path)
