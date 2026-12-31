---
document_id: builder_intelligence_and_reference_pipeline
title: Builder Intelligence and Reference Image Pipeline
version: 0.1.0
status: draft
category: reference
last_updated: 2026-12-31
---

# Builder Intelligence and Reference Image Pipeline

> **Status notice:** This document is a draft design reference for the planned platform. None of the heuristics, physics validators, structured fix-hint generators, or reference-image conversion workflows described here are implemented yet.

## 1. Purpose and Scope

This document records the symbolic/deterministic Builder Intelligence extensions for Minecraft 26.2+ Datapacks and the planned Phase 6 `Reference Image → Blueprint → Minecraft` pipeline.

It covers:

- Architectural proportion and style heuristics producing `WARNING` and `INFO` diagnostics.
- Architectural material roles and Minecraft 26.2+ registry-backed physics validation.
- Structured repair fix hints paired with bounded iteration budgets.
- The uncertainty-preserving `Reference Image → Blueprint → Minecraft` workflow reserved for Phase 6.

It does not cover:

- Base headless rendering pipelines or terrain math formulas (see [VISUALIZATION_AND_TERRAIN_MATH.md](./VISUALIZATION_AND_TERRAIN_MATH.md)).
- `MBP` Blueprint schemas or architectural drawing formats (see [BLUEPRINT_AND_DRAWINGS.md](./BLUEPRINT_AND_DRAWINGS.md)).
- Placement evaluation workflows or terrain-occlusion mitigation rendering modes (see [PLACEMENT_EVALUATION_AND_OCCLUSION.md](./PLACEMENT_EVALUATION_AND_OCCLUSION.md)).
- MCP tool consolidation or building operations (see [MCP_TOOLS_AND_BUILDING_OPS.md](./MCP_TOOLS_AND_BUILDING_OPS.md)).
- Architectural component definitions (see [ARCHITECTURAL_COMPONENTS.md](./ARCHITECTURAL_COMPONENTS.md)).

## 2. Builder Intelligence Extensions

Builder Intelligence builds on the platform's symbolic/deterministic principles: materials MUST NOT be judged by RGB alone, visual darkness MUST NOT replace authoritative server light levels, connectivity and hitbox rules MUST be computed mathematically, and verification distinguishes all five states from command acceptance to approval.

### 2.1 Architectural Style and Proportion Heuristics

Heuristic checks emit `WARNING` or `INFO` diagnostics rather than hard build blockers:

- **Wall flatness check:** detects oversized flat wall planes lacking depth, pillars, recesses, or window breaks.
- **Proportion and overhang ratios:** checks roof-to-wall and window-to-wall ratios plus roof overhang (`overhang >= 1`).
- **Structural plausibility:** flags unsupported beam or arch spans unless explicitly marked as intentional.

### 2.2 Material Roles and Minecraft 26.2+ Physics Constraints

- Materials are classified by architectural role (`structural_frame`, `wall_infill`, `roof_primary`, `roof_trim`, `foundation_heavy`, `accent_light`) rather than color similarity alone.
- Registry-backed validation for Minecraft 26.2+ checks physical failure risks before and after spawning:
  - Gravity-affected blocks (`sand`, `gravel`, `concrete_powder`).
  - Flammable blocks (`flammability > 0`) placed near fire or lava.
  - Support-dependent blocks (`torch`, `lantern`, `carpet`, `door`, `bed`, `rail`) that break into items if spawned without valid support.

### 2.3 Structured Fix Hints and Iteration Budget

- Validation diagnostics SHOULD attach structured fix hints containing target coordinates and a concrete proposed repair action.
- Automated repair loops MUST operate within a bounded iteration budget to prevent infinite loops or unintended layout drift.

## 3. Reference Image to Blueprint to Minecraft Pipeline

The platform MUST NOT perform direct blind `Image → Voxel` placement. Reference-based construction MUST proceed through a draft `MBP` Blueprint with explicit uncertainty markers, Sandbox prototyping, camera-matched side-by-side comparison, and iterative refinement.

### 3.1 Scale Anchoring and Confidence Tagging

- Establish a concrete scale anchor first (for example, a door of `1×2` or `2×3` blocks, or floor height of `4–6` blocks) to derive overall `W × H × D`.
- Tag regions in `MBP` with explicit confidence provenance:

| Label | Meaning |
|---|---|
| `observed` | Directly visible in the reference image |
| `inferred` | Derived from architectural symmetry or visible continuation |
| `synthesized` | Unseen rear or interior geometry proposed functionally by the agent |

### 3.2 Scale Mode Selection

Select an explicit scale mode before drafting blocks:

- `gameplay_scale`: `1:1` player scale (preferred for playable Datapacks), simplifying fine ornament using `stairs`, `slab`, `wall`, and `trapdoor`.
- `monument_scale`: `1.5×–2×` scale prioritizing monumental massing over tight interior navigation.

### 3.3 Two-Step Semantic Material Matching and Palette Completeness

1. **Semantic recognition:** identify materials semantically (for example, aged gray stone, dark timber, tiled roof) instead of sampling raw RGB pixels distorted by lighting or tint.
2. **Registry matching and Palette Completeness Check:** map semantic materials to the Minecraft 26.2+ registry and verify whether roof or arch materials supply matching `block + stairs + slab + wall` variants (avoiding choices such as `concrete` or `terracotta` where stair/slab variants are missing).

### 3.4 Camera-Matched Side-by-Side Iterative Loop

- Use the AI agent's multimodal vision paired with MCP `free_camera` rendering matched to the reference viewpoint (front, 3/4, or low-angle).
- Compare reference and prototype side by side with proportion and silhouette grid overlays across `2–4` refinement passes: *Massing → Facade & Roof → Interior → Details & Weathering*.

### 3.5 Roadmap Placement

- Full implementation is assigned to **Phase 6** so the pipeline reuses Phase 0–5 tools without training a separate 3D AI model.
- `confidence` and `reference_brief` fields SHOULD be reserved in the `MBP` schema starting in **Phase 3**.

## 4. Change History

| Version | Date | Status | Summary |
|---|---|---|---|
| 0.1.0 | 2026-12-31 | draft | Initial draft capturing Builder Intelligence extensions (proportion heuristics, 26.2+ material roles/physics, structured fix hints/iteration budget) and the Phase 6 Reference Image → Blueprint → Minecraft pipeline. |
