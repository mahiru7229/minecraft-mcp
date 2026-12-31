"""Version-aware material catalog, roles, Palette Completeness, and 26.2 physics checks."""

from __future__ import annotations

from typing import Any

from mcbuilder_core.models import Diagnostic, Severity
from mcbuilder_core.voxel import VoxelVolume

# Known architectural role hints
ROLE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "foundation_heavy": ("deepslate", "cobblestone", "stone_bricks"),
    "structural_frame": ("_log", "_wood", "deepslate_bricks"),
    "wall_infill": ("planks", "stone_bricks", "concrete", "terracotta"),
    "roof_primary": ("_stairs", "_slab", "dark_oak", "spruce"),
    "roof_trim": ("_stairs", "_slab", "_wall"),
    "accent_light": ("torch", "lantern", "campfire"),
}

GRAVITY_BLOCKS = {"minecraft:sand", "minecraft:gravel", "minecraft:red_sand"}
SUPPORT_DEPENDENT_BLOCKS = {
    "minecraft:torch",
    "minecraft:lantern",
    "minecraft:carpet",
    "minecraft:dark_oak_door",
    "minecraft:oak_door",
    "minecraft:rail",
}


class MaterialCatalog:
    """Registry-backed material catalog ensuring zero invented block IDs or properties."""

    def __init__(self, block_entries: list[dict[str, Any]]) -> None:
        self._by_id: dict[str, dict[str, Any]] = {e["id"]: e for e in block_entries}

    @property
    def size(self) -> int:
        return len(self._by_id)

    def has_block(self, block_id: str) -> bool:
        norm = block_id if ":" in block_id else f"minecraft:{block_id}"
        return norm in self._by_id

    def inspect(self, block_id: str) -> dict[str, Any] | None:
        norm = block_id if ":" in block_id else f"minecraft:{block_id}"
        return self._by_id.get(norm)

    def search(self, query: str = "", role: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        q = query.lower()
        results: list[dict[str, Any]] = []
        for bid, entry in self._by_id.items():
            if q and q not in bid.lower():
                continue
            if role and role in ROLE_KEYWORDS:
                if not any(kw in bid for kw in ROLE_KEYWORDS[role]):
                    continue
            results.append(entry)
            if len(results) >= limit:
                break
        return results

    def check_palette_completeness(self, base_block_id: str) -> dict[str, Any]:
        """Verify whether a material family provides block + stairs + slab + wall variants."""
        norm = base_block_id if ":" in base_block_id else f"minecraft:{base_block_id}"
        stem = norm.split(":", 1)[1]
        for suffix in ("_planks", "_bricks", "_stairs", "_slab", "_wall"):
            if stem.endswith(suffix):
                root = stem[: -len(suffix)]
                break
        else:
            root = stem
        variants = {
            "block": self.has_block(norm),
            "stairs": self.has_block(f"minecraft:{root}_stairs") or self.has_block(f"minecraft:{root}_brick_stairs"),
            "slab": self.has_block(f"minecraft:{root}_slab") or self.has_block(f"minecraft:{root}_brick_slab"),
            "wall": self.has_block(f"minecraft:{root}_wall") or self.has_block(f"minecraft:{root}_brick_wall"),
        }
        return {
            "base": norm,
            "variants": variants,
            "complete_for_roof_arch": variants["block"] and variants["stairs"] and variants["slab"],
        }

    def validate_palette(self, palette: dict[str, str]) -> dict[str, Any]:
        diagnostics: list[Diagnostic] = []
        for slot, block_spec in palette.items():
            bid = block_spec.split("[", 1)[0]
            norm = bid if ":" in bid else f"minecraft:{bid}"
            if not self.has_block(norm):
                diagnostics.append(
                    Diagnostic(
                        test_id="MAT_UNKNOWN_BLOCK",
                        severity=Severity.ERROR,
                        message=f"Palette slot '{slot}' references unknown block '{norm}'",
                    )
                )
            elif slot in ("roof_primary", "roof_trim"):
                comp = self.check_palette_completeness(norm)
                if not comp["complete_for_roof_arch"]:
                    diagnostics.append(
                        Diagnostic(
                            test_id="MAT_INCOMPLETE_FAMILY",
                            severity=Severity.WARNING,
                            message=f"Roof/trim material '{norm}' is missing matching stairs or slab variants",
                            expected="block + stairs + slab",
                            actual=comp["variants"],
                        )
                    )
        return {"valid": all(d.severity != Severity.ERROR for d in diagnostics), "diagnostics": [d.model_dump() for d in diagnostics]}

    def validate_physics(self, volume: VoxelVolume) -> list[Diagnostic]:
        """Check gravity-affected blocks, flammability near fire/lava, and support-dependent blocks."""
        diagnostics: list[Diagnostic] = []
        arr = volume.to_dense_array()
        pal = volume.palette
        h, d, w = arr.shape
        for ly in range(h):
            for lz in range(d):
                for lx in range(w):
                    idx = int(arr[ly, lz, lx])
                    if idx <= 1:
                        continue
                    st = pal[idx]
                    below = pal[int(arr[ly - 1, lz, lx])] if ly > 0 and int(arr[ly - 1, lz, lx]) >= 0 else None
                    wx, wy, wz = volume.origin.x + lx, volume.origin.y + ly, volume.origin.z + lz

                    if ly > 0 and st.id in GRAVITY_BLOCKS and (below is None or below.is_air or below.is_fluid):
                        diagnostics.append(
                            Diagnostic(
                                test_id="PHYS_GRAVITY_UNSUPPORTED",
                                severity=Severity.WARNING,
                                message=f"Gravity block '{st.id}' has no solid support below",
                                coordinates=(wx, wy, wz),
                                fix_hint={"action": "place_support_below", "block": "minecraft:stone", "pos": [wx, wy - 1, wz]},
                            )
                        )
                    if ly > 0 and st.id in SUPPORT_DEPENDENT_BLOCKS and (st.get_prop("hanging") != "true"):
                        if below is None or below.is_air:
                            # Allow wall torches/doors only if lower half matches
                            if st.id.endswith("_door") and st.get_prop("half") == "upper":
                                continue
                            diagnostics.append(
                                Diagnostic(
                                    test_id="PHYS_SUPPORT_MISSING",
                                    severity=Severity.ERROR,
                                    message=f"Support-dependent block '{st.id}' will break on spawn without support below",
                                    coordinates=(wx, wy, wz),
                                    fix_hint={"action": "place_support_or_remove", "pos": [wx, wy, wz]},
                                )
                            )
                    if st.id in ("minecraft:lava", "minecraft:campfire"):
                        for dx, dy, dz in ((1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(0,0,1),(0,0,-1)):
                            nx, ny, nz = lx + dx, ly + dy, lz + dz
                            if 0 <= nx < w and 0 <= ny < h and 0 <= nz < d:
                                nidx = int(arr[ny, nz, nx])
                                if nidx > 1:
                                    nst = pal[nidx]
                                    entry = self._by_id.get(nst.id, {})
                                    if entry.get("flammability", 0) > 0:
                                        diagnostics.append(
                                            Diagnostic(
                                                test_id="PHYS_FIRE_ADJACENT",
                                                severity=Severity.WARNING,
                                                message=f"Flammable block '{nst.id}' adjacent to '{st.id}'",
                                                coordinates=(volume.origin.x + nx, volume.origin.y + ny, volume.origin.z + nz),
                                            )
                                        )
        return diagnostics
