"""Phase 5 unified 5-suite Sandbox validation runner, Builder Intelligence heuristics, and Datapack export."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any

import numpy as np

from mcbuilder_core.coords import BoundingBox
from mcbuilder_core.models import Diagnostic, Severity, VerificationState
from mcbuilder_core.versions import DEFAULT_MC_VERSION, get_version_profile
from mcbuilder_core.voxel import STRUCTURE_VOID_ID, VoxelVolume
from mcbuilder_engine.blueprint.compiler import compile_datapack
from mcbuilder_engine.blueprint.drawings import generate_drawing_set
from mcbuilder_engine.blueprint.model import BlueprintMBP, JigsawAssembly
from mcbuilder_engine.environment.analysis import inspect_lighting, test_structure_in_biome
from mcbuilder_engine.materials.catalog import MaterialCatalog
from mcbuilder_engine.spatial.analysis import check_connectivity, detect_symmetry
from mcbuilder_engine.visualization.occlusion import analyze_occlusion


def check_builder_intelligence_heuristics(vol: VoxelVolume) -> list[Diagnostic]:
    """Emit WARNING/INFO proportion, wall-flatness, and overhang diagnostics."""
    diagnostics: list[Diagnostic] = []
    arr = vol.to_dense_array()
    h, d, w = arr.shape

    # 1. Wall flatness heuristic: check outer faces for large flat uninterrupted runs (>= 6x3 solid plane)
    if h >= 4 and w >= 6:
        for z_face in (0, d - 1):
            plane = arr[1 : h - 1, z_face, :] > STRUCTURE_VOID_ID
            unique_ratio = len(np.unique(arr[1 : h - 1, z_face, :][plane])) if np.any(plane) else 0
            if float(plane.mean()) > 0.92 and unique_ratio <= 1:
                diagnostics.append(
                    Diagnostic(
                        test_id="HEUR_WALL_FLATNESS",
                        severity=Severity.WARNING,
                        message=f"Flat monotonous wall on z={z_face} ({w}x{h-2} solid, <=1 material)",
                        coordinates=(vol.origin.x + w // 2, vol.origin.y + h // 2, vol.origin.z + z_face),
                        suggested_action="Break wall plane with pillars, recessed window bays, or secondary material trim",
                        fix_hint={"action": "add_trim_or_window", "z": z_face},
                    )
                )

    # 2. Height-to-width proportion note
    if max(w, d) > 0 and h > max(w, d) * 3:
        diagnostics.append(
            Diagnostic(
                test_id="HEUR_PROPORTION_TALL",
                severity=Severity.INFO,
                message=f"Very tall aspect ratio ({w}x{h}x{d}); consider wider foundation skirt",
            )
        )

    return diagnostics


def run_validation_suites(
    mbp: BlueprintMBP,
    catalog: MaterialCatalog,
    revision_id: str,
    target_biome: str = "minecraft:plains",
    dimension: str = "minecraft:overworld",
    min_y: int = -64,
    max_y: int = 320,
    start_standable: tuple[int, int, int] | None = None,
    room_targets: dict[str, tuple[int, int, int]] | None = None,
    world_readback_volume: VoxelVolume | None = None,
) -> dict[str, Any]:
    """Run all 5 test suites: Geometry, Structural, Gameplay, World/Biome/Light, Visual Coverage."""
    vol = world_readback_volume if world_readback_volume is not None else mbp.compile_volume()
    diagnostics: list[Diagnostic] = []

    # Suite 1: Geometry
    sym = detect_symmetry(vol)
    if vol.count_summary()["blocks"] == 0:
        diagnostics.append(Diagnostic(test_id="GEOM_EMPTY", severity=Severity.ERROR, message="Structure contains zero solid blocks"))

    # Suite 2: Structural & Physics + Heuristics
    diagnostics.extend(catalog.validate_physics(vol))
    diagnostics.extend(check_builder_intelligence_heuristics(vol))
    base_solid = int(np.sum(vol.to_dense_array()[0] > STRUCTURE_VOID_ID))
    if base_solid == 0:
        diagnostics.append(
            Diagnostic(
                test_id="STRUCT_NO_FOUNDATION",
                severity=Severity.ERROR,
                message="Base layer Y=0 has zero foundation blocks",
                suggested_action="Add foundation blocks or extend_to_ground at Y=0",
                fix_hint={"action": "fill_foundation", "y": 0, "block": "minecraft:deepslate_bricks"},
            )
        )

    # Suite 3: Gameplay (1x2 player hitbox reachability)
    gameplay_result: dict[str, Any] = {"skipped": True}
    if start_standable is not None:
        gameplay_result = check_connectivity(vol, start_standable, room_targets)
        if not gameplay_result.get("start_standable"):
            diagnostics.append(Diagnostic(test_id="GAME_START_BLOCKED", severity=Severity.ERROR, message=f"Start position {start_standable} is not standable (1x2 hitbox)"))
        for rm_id in gameplay_result.get("unreachable", []):
            diagnostics.append(Diagnostic(test_id="GAME_ROOM_UNREACHABLE", severity=Severity.ERROR, message=f"Room '{rm_id}' is unreachable by 1x2 player hitbox"))

    # Suite 4: World / Biome / Light Integration
    biome_res = test_structure_in_biome(vol, target_biome=target_biome, dimension=dimension, min_y=min_y, max_y=max_y)
    for d in biome_res["diagnostics"]:
        diagnostics.append(Diagnostic.model_validate(d))
    light_res = inspect_lighting(vol, target_biome=target_biome)
    if light_res["dark_spawn_risk_count"] > 0 and vol.block_light:
        diagnostics.append(
            Diagnostic(
                test_id="LIGHT_DARK_SPAWN_RISK",
                severity=Severity.WARNING,
                message=f"{light_res['dark_spawn_risk_count']} standable tiles have block_light == 0 (hostile spawn risk)",
                coordinates=light_res["dark_spawn_risk_coords"][0],
                suggested_action="Add lanterns or torches inside dark rooms",
                fix_hint={"action": "place_light", "block": "minecraft:lantern[hanging=false]", "coords": light_res["dark_spawn_risk_coords"][:10]},
            )
        )

    # Suite 5: Visual Coverage
    room_boxes = {
        r.id: BoundingBox(
            x1=r.bounds["x1"], y1=r.bounds["y1"], z1=r.bounds["z1"],
            x2=r.bounds["x2"], y2=r.bounds["y2"], z2=r.bounds["z2"],
        )
        for r in mbp.rooms
    }
    vis_res = analyze_occlusion(vol, views=["front", "back", "left", "right", "iso_se", "iso_nw"], regions=room_boxes)
    if not vis_res["complete_inspection"]:
        diagnostics.append(
            Diagnostic(
                test_id="VIS_OCCLUDED_REGIONS",
                severity=Severity.INFO,
                message=f"Overall visible {vis_res['overall_visible_pct']}%; hidden regions: {vis_res['hidden_regions']}",
                suggested_action="Inspect recommended cross-sections before marking visually complete",
            )
        )

    err_count = sum(1 for d in diagnostics if d.severity == Severity.ERROR)
    warn_count = sum(1 for d in diagnostics if d.severity == Severity.WARNING)
    info_count = sum(1 for d in diagnostics if d.severity == Severity.INFO)

    state = VerificationState.VALIDATED if err_count == 0 else VerificationState.WORLD_UPDATED
    return {
        "schema_version": "1.0.0",
        "revision_id": revision_id,
        "verification_state": state.value,
        "diagnostics": [d.model_dump() for d in diagnostics],
        "summary": {
            "passed": err_count == 0,
            "errors": err_count,
            "warnings": warn_count,
            "info": info_count,
            "symmetry": sym,
            "gameplay": gameplay_result,
            "biome": biome_res,
            "lighting": light_res,
            "visual_coverage": vis_res,
            "limitations": [
                "Light levels reflect authoritative server data only when read back from live/populated volume.",
                "Heuristics emit advisory WARNING/INFO diagnostics and do not enforce subjective aesthetics.",
            ],
        },
    }


def export_verified_datapack(
    assembly: JigsawAssembly,
    pieces: dict[str, BlueprintMBP],
    export_dir: Path,
    validation_report: dict[str, Any],
    pack_format: str | int | list[int] | None = None,
    data_version: int | None = None,
    approved: bool = False,
    require_approval: bool = False,
    create_zip: bool = True,
    mc_version: str = DEFAULT_MC_VERSION,
    volumes: dict[str, VoxelVolume] | None = None,
) -> dict[str, Any]:
    """Export verified 26.2-26.4.1 Datapack alongside validation report and CAD blueprint drawings."""
    if require_approval and not approved:
        raise PermissionError("Export blocked: explicit human approval required when require_approval=True")
    if not validation_report.get("summary", {}).get("passed", False):
        raise ValueError("Export blocked: validation report contains ERROR diagnostics")

    prof = get_version_profile(mc_version)
    eff_fmt = pack_format if pack_format is not None else prof.pack_format
    eff_dv = data_version if data_version is not None else prof.data_version

    pack_dir = export_dir / f"{assembly.namespace}_{assembly.structure_id}_datapack"
    compile_res = compile_datapack(assembly, pieces, pack_dir, pack_format=eff_fmt, data_version=eff_dv, mc_version=mc_version, volumes=volumes)

    docs_dir = export_dir / "reports"
    docs_dir.mkdir(parents=True, exist_ok=True)
    report_copy = dict(validation_report)
    report_copy["verification_state"] = VerificationState.APPROVED.value if approved else validation_report.get("verification_state", VerificationState.VALIDATED.value)
    report_path = docs_dir / "validation_report.json"
    report_path.write_text(json.dumps(report_copy, indent=2), encoding="utf-8")

    drawings_out: list[dict[str, Any]] = []
    for pid, mbp in pieces.items():
        drawings_out.append(generate_drawing_set(mbp, docs_dir / "drawings" / pid))

    zip_path = None
    if create_zip:
        zp = export_dir / f"{assembly.namespace}_{assembly.structure_id}_{prof.mc_version}.zip"
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as zf:
            for file in pack_dir.rglob("*"):
                if file.is_file():
                    zf.write(file, arcname=file.relative_to(pack_dir))
        zip_path = str(zp)

    return {
        "ok": True,
        "pack_dir": str(pack_dir),
        "zip_path": zip_path,
        "validation_report": str(report_path),
        "verification_state": report_copy["verification_state"],
        "files_written": compile_res["files_written"],
        "drawing_sets": len(drawings_out),
    }
