"""Building operations engine: core primitives, 7 selections, 6 practical extensions, blueprint vs sandbox targets."""

from __future__ import annotations

import math
import random
from typing import Any

from mcbuilder_core.block_state import BlockState, transform_block_state
from mcbuilder_core.coords import BoundingBox, Mirror, Rotation, transform_offset
from mcbuilder_core.models import Revision, VerificationState, WorldAdapter
from mcbuilder_core.voxel import AIR_ID, BlockEntityRecord, EntityRecord, STRUCTURE_VOID_ID, VoxelVolume


def _in_mask(vol: VoxelVolume, lx: int, ly: int, lz: int, mask: dict[str, Any] | None) -> bool:
    if not mask:
        return True
    cur = vol.get_local(lx, ly, lz)
    kind = mask.get("type", "all")
    if kind == "only_air":
        return cur is not None and cur.is_air
    if kind == "only_replace":
        allowed = {b if ":" in b else f"minecraft:{b}" for b in mask.get("blocks", [])}
        return cur is not None and cur.id in allowed
    if kind == "exposed_to_air":
        if cur is None or cur.is_air:
            return False
        for dx, dy, dz in ((1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(0,0,1),(0,0,-1)):
            nb = vol.get_local(lx + dx, ly + dy, lz + dz)
            if nb is None or nb.is_air:
                return True
        return False
    return True


def _iter_selection(vol: VoxelVolume, sel: dict[str, Any]) -> list[tuple[int, int, int]]:
    stype = sel.get("type", "cuboid")
    if stype == "cuboid":
        x1, x2 = sorted([int(sel["x1"]), int(sel["x2"])])
        y1, y2 = sorted([int(sel["y1"]), int(sel["y2"])])
        z1, z2 = sorted([int(sel["z1"]), int(sel["z2"])])
        return [
            (x, y, z)
            for y in range(max(0, y1), min(vol.height, y2 + 1))
            for z in range(max(0, z1), min(vol.depth, z2 + 1))
            for x in range(max(0, x1), min(vol.width, x2 + 1))
        ]
    if stype == "sphere":
        cx, cy, cz = float(sel["cx"]), float(sel["cy"]), float(sel["cz"])
        r = float(sel["radius"])
        r2 = r * r
        out = []
        for y in range(max(0, int(cy - r)), min(vol.height, int(cy + r) + 1)):
            for z in range(max(0, int(cz - r)), min(vol.depth, int(cz + r) + 1)):
                for x in range(max(0, int(cx - r)), min(vol.width, int(cx + r) + 1)):
                    if (x - cx) ** 2 + (y - cy) ** 2 + (z - cz) ** 2 <= r2:
                        out.append((x, y, z))
        return out
    if stype == "cylinder":
        cx, cz = float(sel["cx"]), float(sel["cz"])
        y1, y2 = sorted([int(sel["y1"]), int(sel["y2"])])
        r = float(sel["radius"])
        r2 = r * r
        out = []
        for y in range(max(0, y1), min(vol.height, y2 + 1)):
            for z in range(max(0, int(cz - r)), min(vol.depth, int(cz + r) + 1)):
                for x in range(max(0, int(cx - r)), min(vol.width, int(cx + r) + 1)):
                    if (x - cx) ** 2 + (z - cz) ** 2 <= r2:
                        out.append((x, y, z))
        return out
    if stype == "polygon":
        pts: list[tuple[float, float]] = [(float(p[0]), float(p[1])) for p in sel["points_xz"]]
        y1, y2 = sorted([int(sel["y1"]), int(sel["y2"])])
        out = []
        for y in range(max(0, y1), min(vol.height, y2 + 1)):
            for z in range(vol.depth):
                for x in range(vol.width):
                    if _point_in_poly(x + 0.5, z + 0.5, pts):
                        out.append((x, y, z))
        return out
    if stype in ("component", "floor"):
        b = sel["bounds"]
        return _iter_selection(vol, {"type": "cuboid", **b})
    if stype == "semantic":
        target_id = sel["block"]
        norm = target_id if ":" in target_id else f"minecraft:{target_id}"
        return [(x, y, z) for x, y, z, bs in vol.iter_non_air() if bs.id == norm]
    raise ValueError(f"Unsupported selection type: {stype}")


def _point_in_poly(x: float, z: float, pts: list[tuple[float, float]]) -> bool:
    inside = False
    n = len(pts)
    j = n - 1
    for i in range(n):
        xi, zi = pts[i]
        xj, zj = pts[j]
        if ((zi > z) != (zj > z)) and (x < (xj - xi) * (z - zi) / ((zj - zi) or 1e-9) + xi):
            inside = not inside
        j = i
    return inside


def _bezier_points(p0: tuple[float, float, float], p1: tuple[float, float, float], p2: tuple[float, float, float], steps: int = 24) -> set[tuple[int, int, int]]:
    pts: set[tuple[int, int, float]] = set()
    res: set[tuple[int, int, int]] = set()
    for i in range(steps + 1):
        t = i / max(1, steps)
        u = 1.0 - t
        x = u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0]
        y = u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]
        z = u * u * p0[2] + 2 * u * t * p1[2] + t * t * p2[2]
        res.add((int(round(x)), int(round(y)), int(round(z))))
    return res


def apply_single_op(vol: VoxelVolume, op: dict[str, Any]) -> int:
    """Apply a single declarative building operation onto VoxelVolume, returning changed voxel count."""
    kind = op["op"]
    mask = op.get("mask")
    changed = 0

    if kind in ("place", "set_block_state"):
        x, y, z = int(op["x"]), int(op["y"]), int(op["z"])
        if vol.in_bounds_local(x, y, z) and _in_mask(vol, x, y, z, mask):
            vol.set_local(x, y, z, op["block"])
            changed = 1
    elif kind == "remove":
        for x, y, z in _iter_selection(vol, op.get("selection", op)):
            if _in_mask(vol, x, y, z, mask):
                vol.set_local(x, y, z, op.get("replacement", "minecraft:air"))
                changed += 1
    elif kind == "fill":
        state = op["block"]
        for x, y, z in _iter_selection(vol, op.get("selection", op)):
            if _in_mask(vol, x, y, z, mask):
                vol.set_local(x, y, z, state)
                changed += 1
    elif kind == "replace":
        src = op["from_block"]
        src_norm = src if ":" in src else f"minecraft:{src}"
        dst = op["to_block"]
        for x, y, z in _iter_selection(vol, op.get("selection", {"type": "cuboid", "x1": 0, "y1": 0, "z1": 0, "x2": vol.width - 1, "y2": vol.height - 1, "z2": vol.depth - 1})):
            cur = vol.get_local(x, y, z)
            if cur is not None and cur.id == src_norm and _in_mask(vol, x, y, z, mask):
                vol.set_local(x, y, z, dst)
                changed += 1
    elif kind in ("hollow", "walls", "outline"):
        x1, x2 = sorted([int(op["x1"]), int(op["x2"])])
        y1, y2 = sorted([int(op["y1"]), int(op["y2"])])
        z1, z2 = sorted([int(op["z1"]), int(op["z2"])])
        state = op["block"]
        for y in range(max(0, y1), min(vol.height, y2 + 1)):
            for z in range(max(0, z1), min(vol.depth, z2 + 1)):
                for x in range(max(0, x1), min(vol.width, x2 + 1)):
                    on_x = x in (x1, x2)
                    on_y = y in (y1, y2)
                    on_z = z in (z1, z2)
                    if kind == "walls" and (on_x or on_z):
                        if _in_mask(vol, x, y, z, mask):
                            vol.set_local(x, y, z, state)
                            changed += 1
                    elif kind == "outline" and ((int(on_x) + int(on_y) + int(on_z)) >= 2):
                        if _in_mask(vol, x, y, z, mask):
                            vol.set_local(x, y, z, state)
                            changed += 1
                    elif kind == "hollow":
                        if on_x or on_y or on_z:
                            if _in_mask(vol, x, y, z, mask):
                                vol.set_local(x, y, z, state)
                                changed += 1
                        else:
                            vol.set_local(x, y, z, "minecraft:air")
                            changed += 1
    elif kind == "line":
        x1, y1, z1 = int(op["x1"]), int(op["y1"]), int(op["z1"])
        x2, y2, z2 = int(op["x2"]), int(op["y2"]), int(op["z2"])
        steps = max(abs(x2 - x1), abs(y2 - y1), abs(z2 - z1), 1)
        state = op["block"]
        for i in range(steps + 1):
            t = i / steps
            x, y, z = int(round(x1 + (x2 - x1) * t)), int(round(y1 + (y2 - y1) * t)), int(round(z1 + (z2 - z1) * t))
            if vol.in_bounds_local(x, y, z) and _in_mask(vol, x, y, z, mask):
                vol.set_local(x, y, z, state)
                changed += 1
    elif kind == "curve":
        pts = _bezier_points(tuple(op["p0"]), tuple(op["p1"]), tuple(op["p2"]), int(op.get("steps", 24)))
        state = op["block"]
        for x, y, z in pts:
            if vol.in_bounds_local(x, y, z) and _in_mask(vol, x, y, z, mask):
                vol.set_local(x, y, z, state)
                changed += 1
    elif kind == "extend_to_ground":
        state = op["block"]
        x, y, z = int(op["x"]), int(op["y"]), int(op["z"])
        min_y = max(0, int(op.get("min_y", 0)))
        for cy in range(min(vol.height - 1, y), min_y - 1, -1):
            cur = vol.get_local(x, cy, z)
            if cur is not None and not cur.is_air and not cur.is_fluid and cy != y:
                break
            vol.set_local(x, cy, z, state)
            changed += 1
    elif kind == "paint_noise":
        rng = random.Random(int(op.get("seed", 42)))
        weights: list[tuple[str, float]] = [(item["block"], float(item["weight"])) for item in op["palette"]]
        blocks = [b for b, _ in weights]
        w_vals = [w for _, w in weights]
        for x, y, z in _iter_selection(vol, op["selection"]):
            if _in_mask(vol, x, y, z, mask):
                chosen = rng.choices(blocks, weights=w_vals, k=1)[0]
                vol.set_local(x, y, z, chosen)
                changed += 1
    elif kind == "gradient_paint":
        pal_list: list[str] = list(op["gradient"])
        y1, y2 = int(op["selection"]["y1"]), int(op["selection"]["y2"])
        span = max(1, y2 - y1)
        for x, y, z in _iter_selection(vol, op["selection"]):
            if _in_mask(vol, x, y, z, mask):
                t = max(0.0, min(1.0, (y - y1) / span))
                idx = min(len(pal_list) - 1, int(round(t * (len(pal_list) - 1))))
                vol.set_local(x, y, z, pal_list[idx])
                changed += 1
    elif kind == "weather":
        # Weathering / decay with deterministic seed; also compilable to Datapack processor_list
        rng = random.Random(int(op.get("seed", 7)))
        chance = float(op.get("chance", 0.25))
        repl = list(op["replacements"])
        for x, y, z in _iter_selection(vol, op["selection"]):
            if _in_mask(vol, x, y, z, mask) and rng.random() < chance:
                vol.set_local(x, y, z, rng.choice(repl))
                changed += 1
    elif kind == "stack":
        x1, x2 = sorted([int(op["x1"]), int(op["x2"])])
        y1, y2 = sorted([int(op["y1"]), int(op["y2"])])
        z1, z2 = sorted([int(op["z1"]), int(op["z2"])])
        dx, dy, dz = int(op["dx"]), int(op["dy"]), int(op["dz"])
        count = int(op.get("count", 1))
        snapshot = [(x, y, z, vol.get_local(x, y, z)) for y in range(y1, y2 + 1) for z in range(z1, z2 + 1) for x in range(x1, x2 + 1)]
        for c in range(1, count + 1):
            for x, y, z, st in snapshot:
                nx, ny, nz = x + dx * c, y + dy * c, z + dz * c
                if vol.in_bounds_local(nx, ny, nz) and st is not None:
                    vol.set_local(nx, ny, nz, st)
                    changed += 1
    elif kind == "extrude":
        x1, x2 = sorted([int(op["x1"]), int(op["x2"])])
        y1, y2 = sorted([int(op["y1"]), int(op["y2"])])
        z1, z2 = sorted([int(op["z1"]), int(op["z2"])])
        dx, dy, dz = int(op.get("dx", 0)), int(op.get("dy", 1)), int(op.get("dz", 0))
        steps = int(op.get("steps", 1))
        op2 = {"op": "stack", "x1": x1, "y1": y1, "z1": z1, "x2": x2, "y2": y2, "z2": z2, "dx": dx, "dy": dy, "dz": dz, "count": steps}
        return apply_single_op(vol, op2)
    elif kind == "mirror_copy":
        axis = op.get("axis", "x").lower()
        x1, x2 = sorted([int(op["x1"]), int(op["x2"])])
        y1, y2 = sorted([int(op["y1"]), int(op["y2"])])
        z1, z2 = sorted([int(op["z1"]), int(op["z2"])])
        pivot = int(op.get("pivot", (x2 + 1) if axis == "x" else (z2 + 1)))
        mirror = Mirror.FRONT_BACK if axis == "x" else Mirror.LEFT_RIGHT
        snap = [(x, y, z, vol.get_local(x, y, z)) for y in range(y1, y2 + 1) for z in range(z1, z2 + 1) for x in range(x1, x2 + 1)]
        for x, y, z, st in snap:
            if st is None:
                continue
            nx = (2 * pivot - 1 - x) if axis == "x" else x
            nz = (2 * pivot - 1 - z) if axis == "z" else z
            if vol.in_bounds_local(nx, y, nz):
                vol.set_local(nx, y, nz, transform_block_state(st, Rotation.NONE, mirror))
                changed += 1
    elif kind == "array_repeat":
        sx, sy, sz = int(op["dx"]), int(op["dy"]), int(op["dz"])
        count = int(op["count"])
        x1, x2 = sorted([int(op["x1"]), int(op["x2"])])
        y1, y2 = sorted([int(op["y1"]), int(op["y2"])])
        z1, z2 = sorted([int(op["z1"]), int(op["z2"])])
        return apply_single_op(vol, {"op": "stack", "x1": x1, "y1": y1, "z1": z1, "x2": x2, "y2": y2, "z2": z2, "dx": sx, "dy": sy, "dz": sz, "count": count})
    elif kind == "set_block_entity":
        x, y, z = int(op["x"]), int(op["y"]), int(op["z"])
        vol.block_entities[(x, y, z)] = BlockEntityRecord(pos=(x, y, z), id=op["id"], data=dict(op.get("data", {})))
        if "block" in op:
            vol.set_local(x, y, z, op["block"])
        changed = 1
    elif kind == "place_entity":
        rot = op.get("rotation", [0.0, 0.0])
        vol.entities.append(EntityRecord(pos=(float(op["x"]), float(op["y"]), float(op["z"])), id=op["id"], rotation=(float(rot[0]), float(rot[1])), data=dict(op.get("data", {}))))
        changed = 1
    elif kind == "remove_entity":
        eid = op.get("id")
        before = len(vol.entities)
        vol.entities = [e for e in vol.entities if e.id != eid]
        changed = before - len(vol.entities)
    elif kind == "copy_paste":
        x1, x2 = sorted([int(op["x1"]), int(op["x2"])])
        y1, y2 = sorted([int(op["y1"]), int(op["y2"])])
        z1, z2 = sorted([int(op["z1"]), int(op["z2"])])
        tx, ty, tz = int(op["to_x"]), int(op["to_y"]), int(op["to_z"])
        rot = Rotation(op.get("rotation", "NONE"))
        mir = Mirror(op.get("mirror", "NONE"))
        sw, sd = x2 - x1 + 1, z2 - z1 + 1
        snap = [(x - x1, y - y1, z - z1, vol.get_local(x, y, z)) for y in range(y1, y2 + 1) for z in range(z1, z2 + 1) for x in range(x1, x2 + 1)]
        for lx, ly, lz, st in snap:
            if st is None:
                continue
            nx, ny, nz, _, _ = transform_offset(lx, ly, lz, sw, sd, rot, mir)
            dx, dy, dz = tx + nx, ty + ny, tz + nz
            if vol.in_bounds_local(dx, dy, dz):
                vol.set_local(dx, dy, dz, transform_block_state(st, rot, mir))
                changed += 1
    elif kind == "layers":
        y0 = int(op["y"])
        palette = dict(op["palette"])
        for ly_idx, layer_rows in enumerate(op["layers"]):
            wy = y0 + ly_idx
            for lz, row in enumerate(layer_rows):
                for lx, ch in enumerate(row):
                    if ch == ".":
                        continue
                    wx, wz = int(op.get("x", 0)) + lx, int(op.get("z", 0)) + lz
                    if vol.in_bounds_local(wx, wy, wz):
                        if ch in palette:
                            vol.set_local(wx, wy, wz, palette[ch])
                            changed += 1
                        elif ch == " ":
                            vol.set_local(wx, wy, wz, "minecraft:air")
                            changed += 1
    else:
        raise ValueError(f"Unsupported build operation: {kind!r}")

    return changed


def weather_to_processor_list(proc_id: str, input_block: str, output_block: str, probability: float = 0.25) -> dict[str, Any]:
    """Compile weathering/texturing rules directly into a Minecraft 26.2 processor_list JSON."""
    return {
        "id": proc_id,
        "rules": [
            {
                "processor_type": "minecraft:rule",
                "rules": [
                    {
                        "input_predicate": {"predicate_type": "minecraft:random_block_match", "block": input_block, "probability": probability},
                        "location_predicate": {"predicate_type": "minecraft:always_true"},
                        "output_state": {"Name": output_block},
                    }
                ],
            }
        ],
    }


def build_apply_ops(
    volume: VoxelVolume,
    ops: list[dict[str, Any]],
    target: str = "blueprint",
    adapter: WorldAdapter | None = None,
    dimension: str = "minecraft:overworld",
) -> dict[str, Any]:
    """Execute an ordered list of operations as ONE atomic transaction with target boundary."""
    working = volume.copy()
    total_changed = 0
    for op in ops:
        total_changed += apply_single_op(working, op)

    if target == "blueprint":
        return {
            "target": "blueprint",
            "verification_state": VerificationState.EXECUTED.value,
            "changed_voxels": total_changed,
            "volume": working,
        }

    if target == "sandbox":
        if adapter is None:
            raise ValueError("WorldAdapter required for target='sandbox'")
        bounds = working.bounds
        before, _ = adapter.read_region(bounds, dimension=dimension)
        place_res = adapter.place_blocks(working, dimension=dimension, include_air=True)
        after, _ = adapter.read_region(bounds, dimension=dimension)
        # Mandatory read-back verification
        mismatches = 0
        for lx, ly, lz, expected in working.iter_explicit_cells(include_air=False):
            if expected.is_structure_void:
                continue
            actual = after.get_local(lx, ly, lz)
            if actual is None or actual.id != expected.id:
                mismatches += 1
        state = VerificationState.VALIDATED if mismatches == 0 else VerificationState.WORLD_UPDATED
        return {
            "target": "sandbox",
            "verification_state": state.value,
            "changed_voxels": total_changed,
            "placed": place_res.get("placed", 0),
            "readback_mismatches": mismatches,
            "snapshot_before": before,
            "volume": after,
        }

    raise ValueError(f"Unsupported target: {target!r}; expected 'blueprint' or 'sandbox'")
