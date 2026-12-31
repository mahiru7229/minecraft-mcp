---
document_id: blueprint_and_drawings
title: Blueprint Data Model and Architectural Drawings
version: 0.1.0
status: draft
category: reference
last_updated: 2026-12-31
---

# Blueprint Data Model and Architectural Drawings

> **Status notice:** This document is a draft design reference for the planned platform. None of the schemas, compilers, decompilers, or drawing generators described here are implemented yet.

## 1. Purpose and Scope

This document defines the planned `MBP` (Minecraft Building Plan) data model as the single source of truth for architectural structures, multi-orientation conventions, CAD-style architectural drawings (`SVG`/`PNG` paired with JSON), 3D interior connectivity verification, and 2-way round-trip conversion with Minecraft 26.2+ Datapacks.

It covers:

- The four-tier `MBP` structure representation and provenance tracking.
- Canonical coordinate axes, viewing directions, and Minecraft Structure/Jigsaw rotations.
- Deterministic architectural drawings generated from structured plan data or decompiled `.nbt` structures.
- Player-hitbox connectivity verification and round-trip Datapack compilation/decompilation.

It does not cover:

- Headless rendering pipeline internals or terrain analysis math (see [VISUALIZATION_AND_TERRAIN_MATH.md](./VISUALIZATION_AND_TERRAIN_MATH.md)).
- Gameplay datapack testing (`mcfunction`, `predicate`, `loot_table`, `advancement`).
- Fabric Dedicated Server Bridge wire protocol details.

## 2. Four-Tier `MBP` Data Model

`MBP` is the authoritative representation for planned structures. All architectural drawings MUST be generated deterministically from `MBP` (or from decompiled `.nbt`/world data) rather than maintained as separate hand-drawn assets.

### 2.1 Tier 1: Metadata and Canonical Orientation Frame

Tier 1 defines structure identity, coordinate orientation, and data provenance:

- Core identity fields: `id`, `schema_version`, `mc_target` (`26.2+`), `dimensions`, and `origin`.
- Canonical coordinate convention:
  - `+X`: East
  - `-X`: West
  - `+Z`: South
  - `-Z`: North
  - `+Y`: Up
- Explicit `front_facing` property (for example, `south`).
- Six canonical views derived automatically from `front_facing`: `Front`, `Back`, `Left`, `Right`, `Top`, and `Bottom`.
- Four canonical Minecraft Structure/Jigsaw clockwise rotations around the `Y` axis:

| Angle | Rotation identifier |
|---|---|
| `0°` | `NONE` |
| `90°` | `CLOCKWISE_90` |
| `180°` | `CLOCKWISE_180` |
| `270°` | `COUNTERCLOCKWISE_90` |

- Explicit source provenance label so planned designs and observed world data MUST NOT be confused:
  - `blueprint_planned`: authored or generated planned design.
  - `nbt_imported`: structure imported from an existing `.nbt` file.
  - `world_actual`: authoritative state read back from the Minecraft server.

### 2.2 Tier 2: Architectural Semantics

Tier 2 models meaningful building structure above raw blocks:

| Collection | Key fields |
|---|---|
| `floors[]` | `id`, `y_min`, `y_floor`, `y_ceiling`, `purpose` |
| `rooms[]` | `id`, `name`, `floor_id`, `bounds`, `purpose`, `min_clearance_y`, `light_policy` |
| `connections[]` | Doors/archways, staircases connecting floors, corridors, and Jigsaw sockets (`name`, `target_pool`, `target_name`, `facing`, `joint`) |
| `components[]` | Reusable architectural modules (such as roofs, pillars, towers, or bridges) with an optional `depends_on` field reserved for future Dependency Graph support |

### 2.3 Tier 3: Material Palette and Block-State Transformation Rules

- Short-symbol palette mapping each symbol to a full Minecraft block ID and complete block-state properties.
- Registry-backed transformation rules for Minecraft 26.2+ to validate and update directional block-state properties when rotating or mirroring structures: `facing`, `axis`, `hinge`, `shape`, `half`, and `waterlogged`.

### 2.4 Tier 4: Block Placement Layers

Tier 4 supports combining three complementary representations, which are compiled into a unified voxel grid prior to validation, rendering, or export:

1. **Parametric primitives:** compact definitions for structural volumes such as walls, floors, frames, and roofs.
2. **Per-`Y` layer grids:** slice-by-slice grids suited for inspecting and editing floor layouts and room interiors.
3. **Explicit overrides, block entities, and entities:** targeted definitions for special blocks, block entities, and entities (such as chests with `LootTable`, spawners, jigsaw block NBT, and armor stands).

## 3. CAD-Style Architectural Drawings

Every drawing artifact MUST be generated deterministically from structured data (`MBP`, decompiled `.nbt`, or `world_actual` read-back) and paired with structured JSON metadata.

### 3.1 Architectural Floor Plan

Generated per floor as `SVG` (and/or `PNG`):

- Primary cut plane at `y_floor + 1` (capturing walls, doors, and interior fixtures).
- Muted underlay of `y_floor` beneath the cut plane and dashed overlay of `y_floor + 2` above (capturing beams, ascending stairs, and high windows).
- Shaded `rooms[]` regions labeled with room name, floor area (block count), and clearance height `H`.
- When room labels are absent (such as imported `.nbt` files or world read-backs), 2D/3D flood-fill over enclosed spaces detects rooms automatically and classifies `Interior` versus `Exterior`.
- Standard CAD-style `SVG` symbols:
  - Hatched solid walls.
  - Door swing arcs matching `facing` and `hinge`.
  - Stair treads with directional `UP →` arrows.
  - Light source icons.
  - Block-entity icons annotated with `LootTable` or spawner labels.
  - Prominent Jigsaw socket arrows labeled with `target_pool`.
- Drafting frame elements: title block, dimension lines, coordinate grid, `N/E/S/W` compass, and legend.

### 3.2 Four Directional Elevations

- Generates true 2D orthographic projections (no perspective distortion) for `Front`, `Back`, `Left`, and `Right` (mapped to `N`, `S`, `E`, `W` via `front_facing`).
- Includes horizontal floor `Level Lines`, overall width and height dimensions, and viewing direction labels.
- Provides a `2 × 2` Jigsaw rotation preview grid (`0°`, `90°`, `180°`, `270°`) to detect inverted stairs, doors, or Jigsaw sockets across all placement rotations.

### 3.3 Longitudinal and Transverse Sections

- Slices along `Section X` and `Section Z` planes passing through rooms and stair cores.
- Renders cut geometry with bold or hatched outlines and muted background elevation beyond the cut plane.
- Annotates clear interior headroom and the ground/foundation line (`y < 0`).

### 3.4 Isometric Views and Exploded Floor View

- Renders axonometric/isometric views from 4 angles around the structure.
- Provides an exploded floor view separating floors vertically along `+Y` in preview only, with dashed alignment guides linking stairwells and structural columns across floors.

### 3.5 Material Schedule and Component Layout

- Emits quantitative tables summarizing block counts, block states, loot tables, and Jigsaw sockets.

## 4. Connectivity Verification and 2-Way Datapack Round-Trip

### 4.1 3D Player Reachability Graph

- Builds a walkability graph over the compiled voxel grid simulating a `1 × 2` player hitbox across floors, doors, corridors, and staircases.
- Checks that every room is reachable, headroom clearance is sufficient, and no unintended sealed rooms exist.

### 4.2 Round-Trip Conversion for Minecraft 26.2+ Datapacks

| Direction | Inputs | Outputs |
|---|---|---|
| `MBP + JigsawAssembly → Compile` | Validated `MBP` piece(s), optional project-level `JigsawAssembly` graph, and Datapack metadata | `pack.mcmeta`, `data/<ns>/structure/*.nbt`, `data/<ns>/worldgen/template_pool/*.json`, `data/<ns>/worldgen/structure/*.json`, `data/<ns>/worldgen/structure_set/*.json`, and `data/<ns>/worldgen/processor_list/*.json` |
| `.nbt → Decompile` | Existing structure `.nbt` file | Segmented floors, flood-fill detected rooms, extracted material palette, Jigsaw sockets, and generated architectural drawing set |

### 4.3 Multi-Piece Jigsaw Assembly Graph (Decision `2A`)

A project-level `JigsawAssembly` wraps one or more `MBP` pieces with:

- `pools[]` (`id`, `fallback_pool`, `elements[]` with `piece_id`, `weight`, `projection`, `processors`)
- `structure` (`biomes`, `step`, `terrain_adaptation`, `start_pool`, `start_jigsaw_name`, `size` / `depth`, `max_distance_from_center`, `start_height`, `liquid_settings`, `pool_aliases`)
- `structure_set` (`structures[]` with `weight`, `placement`: `random_spread` spacing/separation/salt or `concentric_rings`)

## 5. Change History

| Version | Date | Status | Summary |
|---|---|---|---|
| 0.1.0 | 2026-12-31 | draft | Initial draft defining the four-tier `MBP` data model, canonical orientation/rotation rules, CAD-style architectural drawings, 3D player reachability check, and 2-way Datapack 26.2+ round-trip. |
| 0.2.0 | 2026-12-31 | approved | Added `worldgen/structure_set/*.json` output and project-level Multi-Piece `JigsawAssembly` graph per approved Decisions `1A` and `2A`. |
