---
document_id: placement_evaluation_and_occlusion
title: Placement Evaluation and Terrain-Occlusion Mitigation
version: 0.1.0
status: draft
category: reference
last_updated: 2026-12-31
---

# Placement Evaluation and Terrain-Occlusion Mitigation

> **Status notice:** This document is a draft design reference for the planned platform. None of the dry-run evaluators, server placement hooks, semantic voxel diffing, or occlusion-mitigation rendering modes described here are implemented yet.

## 1. Purpose and Scope

This document defines the planned three-step workflow for testing candidate structure placements `(x, y, z, rotation)` in Minecraft 26.2+ Datapacks, the five-label 3D semantic voxel diff model, and six read-only headless techniques for mitigating terrain occlusion (mountains, dense foliage, caves, and water).

It covers:

- In-memory dry-run placement scoring with zero world mutation.
- Isolated Sandbox server placement verification using authoritative Minecraft 26.2+ `terrain_adaptation` and `processor_list` behavior.
- Semantic voxel classification comparing `TerrainBefore` and `TerrainAfter`.
- Six read-only rendering and camera techniques for inspecting terrain-occluded structures and gating visual verification.

It does not cover:

- Base headless rendering pipelines or terrain math formulas (see [VISUALIZATION_AND_TERRAIN_MATH.md](./VISUALIZATION_AND_TERRAIN_MATH.md)).
- `MBP` Blueprint schemas or architectural drawing symbols (see [BLUEPRINT_AND_DRAWINGS.md](./BLUEPRINT_AND_DRAWINGS.md)).
- Gameplay datapack testing (`mcfunction`, `predicate`, `loot_table`, `advancement`).

## 2. Three-Step Placement Evaluation Workflow

Candidate placement evaluation at `(x, y, z, rotation)` follows three sequential steps.

### 2.1 Step 1: In-Memory Mathematical Dry-Run

Before mutating any Sandbox chunk, the Python engine overlays `StructureVoxel` onto `TerrainBefore` in memory (zero world mutation; target runtime under `50 ms`) and computes five quantitative fit metrics:

| Metric | Measurement |
|---|---|
| Support / Foundation Coverage | Percentage of the footprint base resting on solid ground (detects overhangs) |
| Cut vs. Fill Volume | Count of terrain blocks carved or buried versus empty volume beneath the foundation requiring fill |
| Door and Jigsaw Accessibility | Checks whether main entrances and Jigsaw sockets are blocked by terrain/water or suspended too high above ground |
| Clearance and Collision | Checks intersections with water, lava, cave voids, dimension `min_y`–`max_y` limits, or existing structures |
| Biome and Climate Compatibility | Checks biome match (surface and 3D `Y`-level) and biome environmental constraints |

### 2.2 Step 2: Sandbox Server Placement Verification

The Fabric Dedicated Server Bridge captures a `TerrainBefore` snapshot on an isolated Sandbox chunk, then executes `/place structure` or `/place jigsaw` so Minecraft 26.2+ natively applies `terrain_adaptation` (`none`, `beard_thin`, `beard_box`, `bury`, `encapsulate`) and any configured `processor_list`.

### 2.3 Step 3: Read-Back and 3D Semantic Voxel Diff

The engine reads `TerrainAfter` over `structure_bounds + padding` and assigns every voxel one of five semantic labels:

| Label | Meaning |
|---|---|
| `STRUCTURE_INTACT` | Structure block matching the planned placement |
| `TERRAIN_CARVED` | Original terrain removed by placement or adaptation |
| `TERRAIN_ADDED_BEARD` | Terrain added by server `terrain_adaptation` |
| `TERRAIN_ORIGINAL` | Unchanged surrounding natural terrain |
| `CONFLICT_OR_EXPOSED` | Anomaly such as a floating foundation, blocked entrance, missing structure blocks, or unintended cave/water intrusion |

## 3. Six Read-Only Terrain-Occlusion Mitigation Techniques

All six techniques operate strictly read-only in memory on the semantically labeled voxel volume. They MUST NOT modify the Minecraft world.

### 3.1 Automatic Terrain Occlusion Ratio Detection

- During raycasting, rays intercepted by `TERRAIN_ORIGINAL` before reaching `STRUCTURE_INTACT` are recorded separately as `occluded_by_terrain_pct`.
- If any structure face exceeds the occlusion threshold (for example, `> 15%`), the companion JSON response MUST emit a warning, MUST NOT mark visual inspection as complete, and automatically triggers terrain-penetration modes.

### 3.2 Foliage Stripping and Terrain Ghosting (X-Ray)

- **Foliage Stripping:** Hides `#minecraft:leaves` and `#minecraft:logs` belonging to `TERRAIN_ORIGINAL` along camera rays to expose structures inside dense forests (such as Dark Forest, Jungle, or Taiga).
- **Terrain Ghosting:** Renders `TERRAIN_ORIGINAL` semi-transparently (`15–25%` opacity) while keeping `STRUCTURE_INTACT` at `100%` opacity and highlighting `CONFLICT_OR_EXPOSED` in warning colors to expose underwater, buried, or mountainside structures.

### 3.3 Camera-Frustum Front-Terrain Clipping

- Removes `TERRAIN_ORIGINAL` voxels located between the camera and the front bounding face of the structure.
- Preserves ground contact around the base perimeter and background terrain behind the structure so elevation clarity and terrain seating are visible together.

### 3.4 Padded Diorama Cutout Box

- Extracts an isolated sub-volume of `structure_bounds + margin` (for example, `+6` blocks per side) suspended in empty space.
- Eliminates outer mountains, cliff walls, or cave ceilings blocking exterior viewpoints.

### 3.5 Terrain–Structure Interface Sections

Automatically emits four read-only cross-section drawings:

- Two orthogonal vertical sections (`Section X` and `Section Z`) passing through the primary entrance and the steepest slope point.
- Two horizontal sections at foundation elevation (`y_foundation`) and entrance elevation (`y_entrance`).

### 3.6 Auto-Targeted Interior/Jigsaw Cameras and Visual Coverage Gate

- For buried or cave structures, cameras are automatically positioned inside interior cavities and along entrance or Jigsaw axes.
- `site_visually_verified` MUST ONLY be set to `true` once all six structure bounding faces, foundation contact, and entrance/Jigsaw axes meet required visual coverage across combined Diorama, Ghosting, and Section views.

## 4. Change History

| Version | Date | Status | Summary |
|---|---|---|---|
| 0.1.0 | 2026-12-31 | draft | Initial draft defining the three-step placement evaluation workflow, 5-label 3D semantic voxel diff, and six read-only terrain-occlusion mitigation techniques. |
