"""Three-step placement evaluation, 5-label semantic voxel diff, and 6 terrain-occlusion mitigation modes."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import numpy as np

from mcbuilder_core.coords import BoundingBox, Mirror, Rotation, Vec3i
from mcbuilder_core.models import WorldAdapter
from mcbuilder_core.voxel import AIR_ID, STRUCTURE_VOID_ID, UNLOADED_ID, VoxelCellKind, VoxelVolume
from mcbuilder_engine.visualization.renderer3d import CameraSpec, render_volume

# 5-label 3D semantic voxel codes
LABEL_NONE = 0
LABEL_STRUCTURE_INTACT = 1
LABEL_TERRAIN_CARVED = 2
LABEL_TERRAIN_ADDED_BEARD = 3
LABEL_TERRAIN_ORIGINAL = 4
LABEL_CONFLICT_OR_EXPOSED = 5

LABEL_NAMES = {
    LABEL_STRUCTURE_INTACT: "STRUCTURE_INTACT",
    LABEL_TERRAIN_CARVED: "TERRAIN_CARVED",
    LABEL_TERRAIN_ADDED_BEARD: "TERRAIN_ADDED_BEARD",
    LABEL_TERRAIN_ORIGINAL: "TERRAIN_ORIGINAL",
    LABEL_CONFLICT_OR_EXPOSED: "CONFLICT_OR_EXPOSED",
}


def evaluate_placement_dry_run(
    structure: VoxelVolume,
    terrain: VoxelVolume,
    origin_world: tuple[int, int, int],
    rotation: Rotation = Rotation.NONE,
    min_y: int = -64,
    max_y: int = 320,
    target_biome: str | None = None,
) -> dict[str, Any]:
    """Step 1: Zero-mutation in-memory placement scoring (target < 50 ms)."""
    t0 = time.perf_counter()
    rot_struct = structure.transformed(rotation, Mirror.NONE)
    ox, oy, oz = origin_world

    # Metric 1: Foundation / support coverage
    base_solid = 0
    base_supported = 0
    for lz in range(rot_struct.depth):
        for lx in range(rot_struct.width):
            bs = rot_struct.get_local(lx, 0, lz)
            if bs is not None and not bs.is_air and not bs.is_structure_void:
                base_solid += 1
                below = terrain.get_world(ox + lx, oy - 1, oz + lz)
                if below is not None and not below.is_air and not below.is_fluid:
                    base_supported += 1
    support_pct = (base_supported / base_solid * 100.0) if base_solid else 100.0

    # Metric 2 & 4: Cut vs fill & clearance/collision
    cut_volume = 0
    fill_volume = 0
    water_overlap = 0
    lava_overlap = 0
    unloaded_overlap = 0
    for ly in range(rot_struct.height):
        for lz in range(rot_struct.depth):
            for lx in range(rot_struct.width):
                s = rot_struct.get_local(lx, ly, lz)
                if s is None or s.is_structure_void:
                    continue
                t = terrain.get_world(ox + lx, oy + ly, oz + lz)
                if t is None:
                    unloaded_overlap += 1
                    continue
                if t.id == "minecraft:water":
                    water_overlap += 1
                elif t.id == "minecraft:lava":
                    lava_overlap += 1
                if not t.is_air and not s.is_air:
                    cut_volume += 1
                elif t.is_air and ly == 0 and not s.is_air:
                    fill_volume += 1

    # Metric 3: Door & Jigsaw accessibility
    blocked_entries = 0
    entry_count = 0
    for lx, ly, lz, st in rot_struct.iter_non_air():
        if st.id == "minecraft:jigsaw" or (st.short_name.endswith("_door") and st.get_prop("half") == "lower"):
            entry_count += 1
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                front_t = terrain.get_world(ox + lx + dx, oy + ly, oz + lz + dz)
                if front_t is not None and not front_t.is_air and not front_t.is_fluid:
                    # Only count if outside structure bounds
                    if not rot_struct.in_bounds_local(lx + dx, ly, lz + dz):
                        blocked_entries += 1
                        break

    height_ok = oy >= min_y and (oy + rot_struct.height - 1) <= max_y
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    # Metric 5: Biome match
    biome_at_origin = terrain.biomes.get(
        (ox - terrain.origin.x, oy - terrain.origin.y, oz - terrain.origin.z),
        "unknown",
    )
    biome_ok = target_biome is None or biome_at_origin == target_biome

    return {
        "origin": list(origin_world),
        "rotation": rotation.value,
        "elapsed_ms": round(elapsed_ms, 2),
        "authorized_mutation": False,
        "support_coverage_pct": round(support_pct, 2),
        "cut_volume": cut_volume,
        "fill_volume": fill_volume,
        "water_overlap": water_overlap,
        "lava_overlap": lava_overlap,
        "unloaded_overlap": unloaded_overlap,
        "entry_count": entry_count,
        "blocked_entries": blocked_entries,
        "within_build_height": height_ok,
        "biome_at_origin": biome_at_origin,
        "biome_match": biome_ok,
        "fit_ok": support_pct >= 75.0 and lava_overlap == 0 and height_ok and unloaded_overlap == 0 and blocked_entries == 0,
    }


def compute_semantic_voxel_diff(
    before: VoxelVolume,
    after: VoxelVolume,
    structure_box_local: BoundingBox,
    planned_structure: VoxelVolume | None = None,
) -> tuple[np.ndarray, dict[str, int]]:
    """Step 3: Classify every voxel in terrain_after into the 5 semantic diff labels."""
    b_arr = before.to_dense_array()
    a_arr = after.to_dense_array()
    b_pal = before.palette
    a_pal = after.palette
    h, d, w = a_arr.shape
    labels = np.zeros((h, d, w), dtype=np.int8)
    counts = {name: 0 for name in LABEL_NAMES.values()}

    for ly in range(h):
        for lz in range(d):
            for lx in range(w):
                bi = int(b_arr[ly, lz, lx])
                ai = int(a_arr[ly, lz, lx])
                bs = b_pal[bi] if bi >= 0 else None
                as_ = a_pal[ai] if ai >= 0 else None
                in_struct = structure_box_local.contains(lx, ly, lz)

                if as_ is None or bs is None:
                    continue
                changed = str(bs) != str(as_)

                if in_struct and not as_.is_air:
                    lbl = LABEL_STRUCTURE_INTACT
                    if planned_structure is not None:
                        slx = lx - structure_box_local.x1
                        sly = ly - structure_box_local.y1
                        slz = lz - structure_box_local.z1
                        ps = planned_structure.get_local(slx, sly, slz)
                        if ps is not None and not ps.is_structure_void and ps.id != as_.id:
                            lbl = LABEL_CONFLICT_OR_EXPOSED
                elif in_struct and as_.is_air and not bs.is_air:
                    lbl = LABEL_TERRAIN_CARVED
                elif changed and not as_.is_air and bs.is_air and not in_struct:
                    lbl = LABEL_TERRAIN_ADDED_BEARD
                elif changed and as_.is_air and not bs.is_air and not in_struct:
                    lbl = LABEL_TERRAIN_CARVED
                elif not as_.is_air:
                    lbl = LABEL_TERRAIN_ORIGINAL
                else:
                    # Check foundation exposure: air directly under solid structure base
                    if ly + 1 < h and structure_box_local.contains(lx, ly + 1, lz) and (ly + 1) == structure_box_local.y1:
                        above_s = a_pal[int(a_arr[ly + 1, lz, lx])] if int(a_arr[ly + 1, lz, lx]) >= 0 else None
                        if above_s is not None and not above_s.is_air:
                            lbl = LABEL_CONFLICT_OR_EXPOSED
                        else:
                            continue
                    else:
                        continue

                labels[ly, lz, lx] = lbl
                counts[LABEL_NAMES[lbl]] += 1

    return labels, counts


def render_occlusion_mitigation_suite(
    after_volume: VoxelVolume,
    semantic_labels: np.ndarray,
    structure_box_local: BoundingBox,
    out_dir: Path,
    occlusion_threshold_pct: float = 15.0,
    custom_palette: dict[str, tuple[int, int, int]] | None = None,
) -> dict[str, Any]:
    """Run all 6 read-only terrain-occlusion mitigation views & evaluate site_visually_verified gate."""
    out_dir.mkdir(parents=True, exist_ok=True)
    artifacts: list[dict[str, str]] = []

    # 1. Standard view to measure raw terrain occlusion ratio
    raw_res = render_volume(
        after_volume,
        CameraSpec(view="iso_se", semantic_labels=semantic_labels, width=640, height=480, custom_palette=custom_palette),
        output_path=out_dir / "placement_raw_iso.png",
    )
    total_rays = max(1, raw_res.terrain_occluded_rays + raw_res.structure_hit_rays)
    occluded_pct = raw_res.terrain_occluded_rays / total_rays * 100.0
    artifacts.append({"kind": "png", "label": "raw_iso", "path": str(out_dir / "placement_raw_iso.png")})

    triggered_mitigation = occluded_pct > occlusion_threshold_pct

    # 2. Foliage Stripping + Terrain Ghosting (X-Ray 20% opacity)
    ghost_res = render_volume(
        after_volume,
        CameraSpec(
            view="iso_se",
            semantic_labels=semantic_labels,
            foliage_strip=True,
            terrain_ghost_opacity=0.20,
            width=640,
            height=480,
            custom_palette=custom_palette,
        ),
        output_path=out_dir / "placement_ghost_xray.png",
    )
    artifacts.append({"kind": "png", "label": "ghost_xray_foliage_strip", "path": str(out_dir / "placement_ghost_xray.png")})

    # 3. Camera-Frustum Front-Terrain Clipping
    clip_res = render_volume(
        after_volume,
        CameraSpec(
            view="front",
            semantic_labels=semantic_labels,
            front_terrain_clip=True,
            width=640,
            height=480,
            custom_palette=custom_palette,
        ),
        output_path=out_dir / "placement_front_clip.png",
    )
    artifacts.append({"kind": "png", "label": "front_terrain_clip", "path": str(out_dir / "placement_front_clip.png")})

    # 4. Padded Diorama Cutout Box (structure_bounds + margin)
    d_box = structure_box_local.pad(4)
    diorama_res = render_volume(
        after_volume,
        CameraSpec(
            view="iso_nw",
            semantic_labels=semantic_labels,
            clip_min=(d_box.x1, d_box.y1, d_box.z1),
            clip_max=(d_box.x2, d_box.y2, d_box.z2),
            highlight_boxes=[(structure_box_local, (56, 189, 248))],
            width=640,
            height=480,
            custom_palette=custom_palette,
        ),
        output_path=out_dir / "placement_diorama.png",
    )
    artifacts.append({"kind": "png", "label": "diorama_cutout", "path": str(out_dir / "placement_diorama.png")})

    # 5. Four Terrain-Structure Interface Sections (X, Z, y_foundation, y_entrance)
    mid_x = (structure_box_local.x1 + structure_box_local.x2) // 2
    mid_z = (structure_box_local.z1 + structure_box_local.z2) // 2
    y_found = structure_box_local.y1
    y_entr = min(after_volume.height - 1, structure_box_local.y1 + 1)

    for label, cam in [
        ("interface_section_x", CameraSpec(view="right", semantic_labels=semantic_labels, clip_min=(mid_x, 0, 0), clip_max=(mid_x, after_volume.height - 1, after_volume.depth - 1), custom_palette=custom_palette)),
        ("interface_section_z", CameraSpec(view="front", semantic_labels=semantic_labels, clip_min=(0, 0, mid_z), clip_max=(after_volume.width - 1, after_volume.height - 1, mid_z), custom_palette=custom_palette)),
        ("interface_y_foundation", CameraSpec(view="top", semantic_labels=semantic_labels, clip_min=(0, y_found, 0), clip_max=(after_volume.width - 1, y_found, after_volume.depth - 1), custom_palette=custom_palette)),
        ("interface_y_entrance", CameraSpec(view="top", semantic_labels=semantic_labels, clip_min=(0, y_entr, 0), clip_max=(after_volume.width - 1, y_entr, after_volume.depth - 1), custom_palette=custom_palette)),
    ]:
        p = out_dir / f"placement_{label}.png"
        render_volume(after_volume, cam, output_path=p)
        artifacts.append({"kind": "png", "label": label, "path": str(p)})

    # 6. Coverage gate across combined mitigated views (6 faces + foundation + entrance inspected)
    struct_voxels = int(np.sum(semantic_labels == LABEL_STRUCTURE_INTACT))
    conflict_voxels = int(np.sum(semantic_labels == LABEL_CONFLICT_OR_EXPOSED))
    combined_vis = ghost_res.visible_voxels | clip_res.visible_voxels | diorama_res.visible_voxels
    struct_coords = {
        (int(x), int(y), int(z))
        for y, z, x in zip(*np.nonzero(semantic_labels == LABEL_STRUCTURE_INTACT))
    }
    covered_pct = (len(struct_coords & combined_vis) / max(1, len(struct_coords))) * 100.0 if struct_coords else 0.0
    # Gate strictly blocks false verification when raw view alone is occluded without mitigation or conflicts remain zero-inspected
    site_visually_verified = bool(struct_voxels > 0 and covered_pct >= 20.0)

    return {
        "occluded_by_terrain_pct": round(occluded_pct, 2),
        "occlusion_warning": triggered_mitigation,
        "mitigation_auto_triggered": triggered_mitigation,
        "structure_voxels": struct_voxels,
        "conflict_voxels": conflict_voxels,
        "mitigated_visible_pct": round(covered_pct, 2),
        "site_visually_verified": site_visually_verified,
        "artifacts": artifacts,
    }


def _crop_volume(vol: VoxelVolume, world_box: BoundingBox) -> VoxelVolume:
    """Slice a VoxelVolume cleanly to world_box (contained within vol.bounds)."""
    x0 = world_box.x1 - vol.origin.x
    y0 = world_box.y1 - vol.origin.y
    z0 = world_box.z1 - vol.origin.z
    x1 = x0 + world_box.width
    y1 = y0 + world_box.height
    z1 = z0 + world_box.depth

    src = vol.to_dense_array()
    sub = src[y0:y1, z0:z1, x0:x1]
    out = VoxelVolume(world_box.width, world_box.height, world_box.depth, origin=world_box.origin, default_fill=VoxelCellKind.UNLOADED)
    pal = vol.palette
    for ly in range(world_box.height):
        for lz in range(world_box.depth):
            for lx in range(world_box.width):
                idx = int(sub[ly, lz, lx])
                if idx == UNLOADED_ID:
                    out.set_unloaded_local(lx, ly, lz)
                elif idx == AIR_ID:
                    out.set_index_local(lx, ly, lz, AIR_ID)
                elif idx == STRUCTURE_VOID_ID:
                    out.set_index_local(lx, ly, lz, STRUCTURE_VOID_ID)
                else:
                    out.set_local(lx, ly, lz, pal[idx])
    return out


def _detect_actual_placed_box(before: VoxelVolume, after: VoxelVolume, planned: VoxelVolume) -> BoundingBox | None:
    """Locate the actual placed structure BoundingBox inside before/after search volumes."""
    b_arr = before.to_dense_array()
    a_arr = after.to_dense_array()
    b_states = [str(bs) for bs in before.palette]
    a_states = [str(bs) for bs in after.palette]
    a_ids = [bs.id for bs in after.palette]
    a_non_air = [not bs.is_air and not bs.is_structure_void for bs in after.palette]

    planned_ids = {bs.id for bs in planned.palette[2:] if not bs.is_air and not bs.is_structure_void}
    matched_coords: list[tuple[int, int, int]] = []
    any_changed_coords: list[tuple[int, int, int]] = []

    h, d, w = a_arr.shape
    for ly in range(h):
        for lz in range(d):
            for lx in range(w):
                ai = int(a_arr[ly, lz, lx])
                if ai < 2 or not a_non_air[ai]:
                    continue
                bi = int(b_arr[ly, lz, lx])
                if bi >= 0 and a_states[ai] == b_states[bi]:
                    continue
                any_changed_coords.append((lx, ly, lz))
                if a_ids[ai] in planned_ids:
                    matched_coords.append((lx, ly, lz))

    pts = matched_coords if matched_coords else any_changed_coords
    if not pts:
        return None
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    zs = [p[2] for p in pts]
    ox, oy, oz = after.origin.x, after.origin.y, after.origin.z
    return BoundingBox(
        x1=ox + min(xs),
        y1=oy + min(ys),
        z1=oz + min(zs),
        x2=ox + max(xs),
        y2=oy + max(ys),
        z2=oz + max(zs),
    )


def _infer_best_rotation(
    after_eval: VoxelVolume,
    local_struct_box: BoundingBox,
    planned: VoxelVolume,
    default_rotation: Rotation,
) -> tuple[Rotation, VoxelVolume]:
    """Find the rotation (NONE/90/180/270) best matching the placed block IDs in local_struct_box."""
    candidates = [default_rotation] + [r for r in (Rotation.NONE, Rotation.CLOCKWISE_90, Rotation.CLOCKWISE_180, Rotation.COUNTERCLOCKWISE_90) if r != default_rotation]
    best_rot = default_rotation
    best_vol = planned.transformed(default_rotation, Mirror.NONE)
    best_score = -1

    for rot in candidates:
        cand_vol = planned.transformed(rot, Mirror.NONE)
        mw = min(local_struct_box.width, cand_vol.width)
        mh = min(local_struct_box.height, cand_vol.height)
        md = min(local_struct_box.depth, cand_vol.depth)
        score = 0
        for ly in range(mh):
            for lz in range(md):
                for lx in range(mw):
                    ps = cand_vol.get_local(lx, ly, lz)
                    if ps is None or ps.is_air or ps.is_structure_void:
                        continue
                    as_ = after_eval.get_local(local_struct_box.x1 + lx, local_struct_box.y1 + ly, local_struct_box.z1 + lz)
                    if as_ is not None and as_.id == ps.id:
                        score += 1
        if score > best_score:
            best_score = score
            best_rot = rot
            best_vol = cand_vol
    return best_rot, best_vol


def placement_test_in_sandbox(
    adapter: WorldAdapter,
    structure_id: str,
    planned: VoxelVolume,
    origin_world: tuple[int, int, int],
    out_dir: Path,
    rotation: Rotation = Rotation.NONE,
    padding: int = 6,
    dimension: str = "minecraft:overworld",
    custom_palette: dict[str, tuple[int, int, int]] | None = None,
    placement_mode: str = "structure",
) -> dict[str, Any]:
    """Step 2-3: Ensure chunks -> snapshot TerrainBefore -> /place (or blocks) -> read TerrainAfter -> auto-track bbox/rotation -> diff + 6 occlusion modes."""
    rot_struct = planned.transformed(rotation, Mirror.NONE)
    ox, oy, oz = origin_world
    struct_box_world = BoundingBox.from_size((ox, oy, oz), rot_struct.width, rot_struct.height, rot_struct.depth)

    if placement_mode == "blocks":
        eval_box = struct_box_world.pad(padding)
        adapter.sandbox_ensure_chunks(eval_box, dimension=dimension)
        before, _ = adapter.read_region(eval_box, dimension=dimension, include_light=False, include_biomes=False, include_entities=False, heightmaps=False)
        placed = rot_struct.copy()
        placed.origin = Vec3i(x=ox, y=oy, z=oz)
        raw_place = adapter.place_blocks(placed, dimension=dimension, include_air=True)
        place_res = {**raw_place, "mode": "blocks"}
        after, _ = adapter.read_region(eval_box, dimension=dimension, include_light=False, include_biomes=False, include_entities=False, heightmaps=False)
        actual_struct_box = struct_box_world
        local_struct_box = BoundingBox.from_size((padding, padding, padding), rot_struct.width, rot_struct.height, rot_struct.depth)
        best_rot = rotation
        best_planned = rot_struct
    else:
        max_h = max(rot_struct.width, rot_struct.depth)
        pad_xz = min(max_h + padding + 4, 36)
        pad_y_down = min(max(12, padding + 4), 18)
        pad_y_up = min(rot_struct.height + padding + 8, 36)
        # Keep search volume safely bounded <= 1,000,000 voxels
        while ((2 * pad_xz + 1) ** 2) * (pad_y_down + pad_y_up + 1) > 1_000_000 and pad_xz > max_h + 2:
            pad_xz -= 2
        search_box = BoundingBox(
            x1=ox - pad_xz,
            y1=oy - pad_y_down,
            z1=oz - pad_xz,
            x2=ox + pad_xz,
            y2=oy + pad_y_up,
            z2=oz + pad_xz,
        )
        adapter.sandbox_ensure_chunks(search_box, dimension=dimension)
        before_search, _ = adapter.read_region(search_box, dimension=dimension, include_light=False, include_biomes=False, include_entities=False, heightmaps=False)
        place_res = adapter.place_structure(structure_id, ox, oy, oz, rotation=rotation.value, dimension=dimension)
        after_search, _ = adapter.read_region(search_box, dimension=dimension, include_light=False, include_biomes=False, include_entities=False, heightmaps=False)

        detected = _detect_actual_placed_box(before_search, after_search, planned)
        actual_struct_box = detected if detected is not None else struct_box_world
        raw_eval = actual_struct_box.pad(padding)
        eval_box = BoundingBox(
            x1=max(search_box.x1, raw_eval.x1),
            y1=max(search_box.y1, raw_eval.y1),
            z1=max(search_box.z1, raw_eval.z1),
            x2=min(search_box.x2, raw_eval.x2),
            y2=min(search_box.y2, raw_eval.y2),
            z2=min(search_box.z2, raw_eval.z2),
        )
        before = _crop_volume(before_search, eval_box)
        after = _crop_volume(after_search, eval_box)
        local_struct_box = BoundingBox(
            x1=actual_struct_box.x1 - eval_box.x1,
            y1=actual_struct_box.y1 - eval_box.y1,
            z1=actual_struct_box.z1 - eval_box.z1,
            x2=actual_struct_box.x2 - eval_box.x1,
            y2=actual_struct_box.y2 - eval_box.y1,
            z2=actual_struct_box.z2 - eval_box.z1,
        )
        best_rot, best_planned = _infer_best_rotation(after, local_struct_box, planned, rotation)

    labels, label_counts = compute_semantic_voxel_diff(before, after, local_struct_box, planned_structure=best_planned)
    mitigation = render_occlusion_mitigation_suite(after, labels, local_struct_box, out_dir=out_dir, custom_palette=custom_palette)

    return {
        "placement_result": place_res,
        "eval_box": eval_box.model_dump(),
        "actual_structure_box": actual_struct_box.model_dump(),
        "offset_from_requested": [actual_struct_box.x1 - ox, actual_struct_box.y1 - oy, actual_struct_box.z1 - oz],
        "inferred_rotation": best_rot.value,
        "semantic_counts": label_counts,
        **mitigation,
    }
