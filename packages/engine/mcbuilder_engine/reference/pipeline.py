"""Phase 6 Reference Image -> Blueprint -> Minecraft workflow (uncertainty-preserving)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from PIL import Image, ImageDraw
from pydantic import BaseModel, Field

from mcbuilder_core.voxel import VoxelVolume
from mcbuilder_engine.blueprint.model import BlueprintMBP, BoundsSpec
from mcbuilder_engine.materials.catalog import MaterialCatalog
from mcbuilder_engine.visualization.renderer3d import CameraSpec, render_volume


class ScaleAnchor(BaseModel):
    feature: str  # e.g. "main_door" or "floor_height"
    blocks: int = Field(ge=1)


class RegionConfidence(BaseModel):
    id: str
    confidence: Literal["observed", "inferred", "synthesized"]
    notes: str = ""


class SemanticMaterialSpec(BaseModel):
    role: str
    description: str  # e.g. "aged dark stone bricks"
    candidate_block_id: str


class ReferenceBrief(BaseModel):
    schema_version: str = "1.0.0"
    id: str
    scale_mode: Literal["gameplay_scale", "monument_scale"] = "gameplay_scale"
    scale_anchor: ScaleAnchor
    estimated_bounds: dict[str, int]  # width, height, depth
    semantic_materials: list[SemanticMaterialSpec] = Field(default_factory=list)
    regions: list[RegionConfidence] = Field(default_factory=list)
    camera_match: dict[str, float] = Field(default_factory=lambda: {"yaw_deg": 35.0, "pitch_deg": 20.0})


def match_semantic_materials(brief: ReferenceBrief, catalog: MaterialCatalog) -> dict[str, Any]:
    """Step 2 of semantic material matching: validate candidates & Palette Completeness against 26.2 registry."""
    matched: dict[str, Any] = {}
    warnings: list[str] = []
    for sm in brief.semantic_materials:
        exists = catalog.has_block(sm.candidate_block_id)
        completeness = catalog.check_palette_completeness(sm.candidate_block_id) if exists else None
        if not exists:
            warnings.append(f"Role '{sm.role}': unknown block '{sm.candidate_block_id}'")
        elif sm.role in ("roof_primary", "roof_trim") and completeness and not completeness["complete_for_roof_arch"]:
            warnings.append(f"Role '{sm.role}': '{sm.candidate_block_id}' missing stairs/slab variants")
        matched[sm.role] = {
            "description": sm.description,
            "block_id": sm.candidate_block_id,
            "exists_in_registry": exists,
            "palette_completeness": completeness,
        }
    return {"matched": matched, "warnings": warnings, "ok": len(warnings) == 0}


def generate_draft_mbp_from_brief(brief: ReferenceBrief, catalog: MaterialCatalog) -> BlueprintMBP:
    """Generate an uncertainty-tagged Draft MBP from a ReferenceBrief (never blind Image -> Voxel)."""
    scale_mult = 1.0 if brief.scale_mode == "gameplay_scale" else 1.5
    w = max(5, min(128, int(round(brief.estimated_bounds.get("width", 11) * scale_mult))))
    h = max(5, min(128, int(round(brief.estimated_bounds.get("height", 12) * scale_mult))))
    d = max(5, min(128, int(round(brief.estimated_bounds.get("depth", 11) * scale_mult))))
    palette: dict[str, str] = {}
    for sm in brief.semantic_materials:
        if catalog.has_block(sm.candidate_block_id):
            palette[sm.role] = sm.candidate_block_id

    confidence_map = {r.id: r.confidence for r in brief.regions}
    # Ensure unseen rear/interior explicitly carry uncertainty unless observed
    confidence_map.setdefault("rear_facade", "synthesized")
    confidence_map.setdefault("interior_layout", "synthesized")

    return BlueprintMBP(
        id=brief.id,
        name=f"Reference Draft: {brief.id}",
        bounds=BoundsSpec(width=w, height=h, depth=d),
        palette=palette,
        confidence=confidence_map,
        reference_brief=brief.model_dump(),
    )


def compose_side_by_side_comparison(
    reference_image_path: Path | None,
    prototype: VoxelVolume,
    brief: ReferenceBrief,
    output_path: Path,
    pass_name: str = "massing",
) -> dict[str, Any]:
    """Render matched free-camera prototype beside reference image with proportion grid overlay."""
    yaw = float(brief.camera_match.get("yaw_deg", 35.0))
    pitch = float(brief.camera_match.get("pitch_deg", 20.0))
    panel_w, panel_h = 480, 360

    proto_res = render_volume(prototype, CameraSpec(view="ref_match", yaw_deg=yaw, pitch_deg=pitch, width=panel_w, height=panel_h))

    if reference_image_path is not None and reference_image_path.is_file():
        ref_img = Image.open(reference_image_path).convert("RGB").resize((panel_w, panel_h))
    else:
        ref_img = Image.new("RGB", (panel_w, panel_h), (27, 35, 54))
        rd = ImageDraw.Draw(ref_img)
        rd.text((24, panel_h // 2), "Reference Placeholder (no image supplied)", fill=(148, 163, 184))

    sheet = Image.new("RGB", (panel_w * 2 + 12, panel_h + 40), (15, 23, 42))
    sheet.paste(ref_img, (0, 32))
    sheet.paste(proto_res.image, (panel_w + 12, 32))
    draw = ImageDraw.Draw(sheet)

    # Proportion grid overlay across both panels
    for frac in (0.25, 0.5, 0.75):
        gy = 32 + int(panel_h * frac)
        draw.line([(0, gy), (panel_w, gy)], fill=(56, 189, 248), width=1)
        draw.line([(panel_w + 12, gy), (panel_w * 2 + 12, gy)], fill=(56, 189, 248), width=1)

    draw.text((12, 8), f"REFERENCE ({brief.scale_mode}) | Pass: {pass_name}", fill=(248, 250, 252))
    draw.text((panel_w + 24, 8), f"PROTOTYPE MATCH (yaw={yaw:.0f}, pitch={pitch:.0f})", fill=(34, 197, 94))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output_path, format="PNG")
    return {
        "output_path": str(output_path),
        "pass_name": pass_name,
        "camera_match": {"yaw_deg": yaw, "pitch_deg": pitch},
        "confidence_regions": {r.id: r.confidence for r in brief.regions},
    }
