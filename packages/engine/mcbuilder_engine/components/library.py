"""Hybrid Architectural Component Library (clean-room parametric kernel + 8-transform QA)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from mcbuilder_core.block_state import BlockState
from mcbuilder_core.coords import Mirror, Rotation
from mcbuilder_core.voxel import VoxelVolume
from mcbuilder_engine.visualization.renderer3d import CameraSpec, render_volume

DEFAULT_PALETTE_SLOTS: dict[str, str] = {
    "primary": "minecraft:deepslate_bricks",
    "secondary": "minecraft:stone_bricks",
    "trim": "minecraft:dark_oak_log[axis=y]",
    "plank": "minecraft:dark_oak_planks",
    "stair": "minecraft:deepslate_brick_stairs[facing=north,half=bottom,shape=straight]",
    "slab": "minecraft:deepslate_brick_slab[type=bottom]",
    "wall": "minecraft:deepslate_brick_wall",
    "glass": "minecraft:glass_pane",
    "door": "minecraft:dark_oak_door[facing=south,half=lower,hinge=left,open=false]",
    "light": "minecraft:lantern[hanging=false]",
}


@dataclass
class ComponentSpec:
    id: str
    version: str
    kind: str  # "parametric" | "template"
    category: str
    palette_slots: list[str]
    constraints: list[str]
    generator: Callable[[dict[str, Any], dict[str, str]], VoxelVolume]
    jigsaw_sockets: list[dict[str, Any]] = field(default_factory=list)


def _wall_bay(params: dict[str, Any], pal: dict[str, str]) -> VoxelVolume:
    w = int(params.get("width", 5))
    h = int(params.get("height", 4))
    vol = VoxelVolume(w, h, 1)
    for y in range(h):
        for x in range(w):
            blk = pal["trim"] if x in (0, w - 1) else (pal["primary"] if y == 0 else pal["secondary"])
            vol.set_local(x, y, 0, blk)
    return vol


def _arch(params: dict[str, Any], pal: dict[str, str]) -> VoxelVolume:
    w = int(params.get("width", 5))
    h = int(params.get("height", 4))
    if w < 3 or w % 2 == 0:
        raise ValueError("arch constraint: width must be odd and >= 3")
    vol = VoxelVolume(w, h, 1)
    mid = w // 2
    for y in range(h):
        for x in range(w):
            vol.set_local(x, y, 0, pal["primary"])
    for x in range(1, w - 1):
        arch_h = h - 2 if x == mid else max(1, h - 3)
        for y in range(arch_h):
            vol.set_local(x, y, 0, "minecraft:air")
    return vol


def _pillar(params: dict[str, Any], pal: dict[str, str]) -> VoxelVolume:
    h = int(params.get("height", 5))
    vol = VoxelVolume(1, h, 1)
    for y in range(h):
        vol.set_local(0, y, 0, pal["primary"] if y in (0, h - 1) else pal["trim"])
    return vol


def _window_bay(params: dict[str, Any], pal: dict[str, str]) -> VoxelVolume:
    w = int(params.get("width", 5))
    h = int(params.get("height", 4))
    vol = _wall_bay({"width": w, "height": h}, pal)
    for x in range(1, w - 1):
        if h >= 3:
            vol.set_local(x, 1, 0, pal["glass"])
            vol.set_local(x, 2, 0, pal["glass"])
    return vol


def _door_frame(params: dict[str, Any], pal: dict[str, str]) -> VoxelVolume:
    h = max(4, int(params.get("height", 4)))
    vol = VoxelVolume(3, h, 1)
    for y in range(h):
        vol.set_local(0, y, 0, pal["trim"])
        vol.set_local(2, y, 0, pal["trim"])
    vol.set_local(1, h - 1, 0, pal["primary"])
    vol.set_local(1, 0, 0, pal["secondary"])
    door_lower = BlockState.parse(pal["door"]).with_props({"half": "lower"})
    door_upper = door_lower.with_props({"half": "upper"})
    vol.set_local(1, 1, 0, door_lower)
    vol.set_local(1, 2, 0, door_upper)
    return vol


def _straight_stair(params: dict[str, Any], pal: dict[str, str]) -> VoxelVolume:
    steps = max(2, int(params.get("steps", 4)))
    vol = VoxelVolume(1, steps + 3, steps)
    stair_bs = BlockState.parse(pal["stair"]).with_props({"facing": "south", "half": "bottom", "shape": "straight"})
    for i in range(steps):
        vol.set_local(0, i, i, stair_bs)
    return vol


def _spiral_stair(params: dict[str, Any], pal: dict[str, str]) -> VoxelVolume:
    h = max(4, int(params.get("height", 6)))
    vol = VoxelVolume(3, h, 3)
    for y in range(h):
        vol.set_local(1, y, 1, pal["trim"])
    ring = [(1, 0), (2, 0), (2, 1), (2, 2), (1, 2), (0, 2), (0, 1), (0, 0)]
    for y in range(h):
        rx, rz = ring[y % len(ring)]
        vol.set_local(rx, y, rz, pal["slab"])
    return vol


def _gable_roof(params: dict[str, Any], pal: dict[str, str]) -> VoxelVolume:
    w = max(3, int(params.get("width", 7)))
    d = max(3, int(params.get("depth", 7)))
    half = (w + 1) // 2
    vol = VoxelVolume(w, half, d)
    for y in range(half):
        for z in range(d):
            lx = y
            rx = w - 1 - y
            st_l = BlockState.parse(pal["stair"]).with_props({"facing": "east", "half": "bottom", "shape": "straight"})
            st_r = BlockState.parse(pal["stair"]).with_props({"facing": "west", "half": "bottom", "shape": "straight"})
            vol.set_local(lx, y, z, st_l)
            vol.set_local(rx, y, z, st_r)
            if lx == rx:
                vol.set_local(lx, y, z, pal["slab"])
    return vol


def _foundation_skirt(params: dict[str, Any], pal: dict[str, str]) -> VoxelVolume:
    w = max(3, int(params.get("width", 7)))
    d = max(3, int(params.get("depth", 7)))
    h = max(2, int(params.get("height", 3)))
    vol = VoxelVolume(w, h, d)
    for y in range(h):
        for z in range(d):
            for x in range(w):
                if x in (0, w - 1) or z in (0, d - 1) or y == h - 1:
                    vol.set_local(x, y, z, pal["primary"])
    return vol


def _watchtower_floor(params: dict[str, Any], pal: dict[str, str]) -> VoxelVolume:
    size = max(7, int(params.get("size", 9)))
    h = max(5, int(params.get("height", 5)))
    vol = VoxelVolume(size, h, size)
    for z in range(size):
        for x in range(size):
            vol.set_local(x, 0, z, pal["plank"])
            if x in (0, size - 1) or z in (0, size - 1):
                for y in range(1, h):
                    corner = x in (0, size - 1) and z in (0, size - 1)
                    vol.set_local(x, y, z, pal["trim"] if corner else pal["secondary"])
    mid = size // 2
    # Add entrance opening + lantern
    vol.set_local(mid, 1, size - 1, "minecraft:air")
    vol.set_local(mid, 2, size - 1, "minecraft:air")
    vol.set_local(mid, 1, mid, pal["light"])
    return vol


def build_kernel_registry() -> dict[str, ComponentSpec]:
    items = [
        ComponentSpec("wall_bay", "1.0.0", "parametric", "walls", ["primary", "secondary", "trim"], ["width>=1", "height>=1"], _wall_bay),
        ComponentSpec("arch", "1.0.0", "parametric", "arches", ["primary"], ["width odd >=3"], _arch),
        ComponentSpec("pillar", "1.0.0", "parametric", "pillars", ["primary", "trim"], ["height>=1"], _pillar),
        ComponentSpec("window_bay", "1.0.0", "parametric", "windows", ["primary", "secondary", "trim", "glass"], ["height>=3"], _window_bay),
        ComponentSpec("door_frame", "1.0.0", "parametric", "doors", ["primary", "secondary", "trim", "door"], ["height>=4"], _door_frame),
        ComponentSpec("straight_stair", "1.0.0", "parametric", "stairs", ["stair"], ["steps>=2", "clearance_y>=3"], _straight_stair),
        ComponentSpec("spiral_stair", "1.0.0", "parametric", "stairs", ["trim", "slab"], ["height>=4"], _spiral_stair),
        ComponentSpec("gable_roof", "1.0.0", "parametric", "roofs", ["stair", "slab"], ["width>=3", "depth>=3"], _gable_roof),
        ComponentSpec("foundation_skirt", "1.0.0", "parametric", "foundations", ["primary"], ["width>=3", "depth>=3"], _foundation_skirt),
        ComponentSpec("watchtower_floor", "1.0.0", "parametric", "towers", ["primary", "secondary", "trim", "plank", "light"], ["size>=7", "height>=5"], _watchtower_floor),
    ]
    return {c.id: c for c in items}


def validate_component_8_transforms(spec: ComponentSpec, params: dict[str, Any] | None = None, palette_overrides: dict[str, str] | None = None) -> dict[str, Any]:
    """Validate component generation across all 4 rotations x 2 mirror states."""
    pal = {**DEFAULT_PALETTE_SLOTS, **(palette_overrides or {})}
    base = spec.generator(params or {}, pal)
    base_blocks = base.count_summary()["blocks"]
    results: list[dict[str, Any]] = []
    all_ok = True
    for mir in (Mirror.NONE, Mirror.LEFT_RIGHT):
        for rot in (Rotation.NONE, Rotation.CLOCKWISE_90, Rotation.CLOCKWISE_180, Rotation.COUNTERCLOCKWISE_90):
            tv = base.transformed(rot, mir)
            cnt = tv.count_summary()["blocks"]
            ok = cnt == base_blocks
            if not ok:
                all_ok = False
            results.append({"mirror": mir.value, "rotation": rot.value, "blocks": cnt, "ok": ok})
    return {"component_id": spec.id, "all_8_transforms_ok": all_ok, "transforms": results}


def inspect_component(spec: ComponentSpec, out_dir: Path | None = None, params: dict[str, Any] | None = None) -> dict[str, Any]:
    pal = dict(DEFAULT_PALETTE_SLOTS)
    vol = spec.generator(params or {}, pal)
    preview_path = None
    if out_dir is not None:
        preview_path = out_dir / f"component_{spec.id}.png"
        render_volume(vol, CameraSpec(view="iso_se", width=420, height=320), output_path=preview_path)
    return {
        "id": spec.id,
        "version": spec.version,
        "kind": spec.kind,
        "category": spec.category,
        "palette_slots": spec.palette_slots,
        "constraints": spec.constraints,
        "dimensions": {"width": vol.width, "height": vol.height, "depth": vol.depth},
        "preview_path": str(preview_path) if preview_path else None,
        "validation": validate_component_8_transforms(spec, params=params),
    }
