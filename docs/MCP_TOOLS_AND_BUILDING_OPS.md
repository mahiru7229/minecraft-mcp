---
document_id: mcp_tools_and_building_ops
title: MCP Tools and Building Operations Specification
version: 0.1.0
status: draft
category: reference
last_updated: 2026-12-31
---

# MCP Tools and Building Operations Specification

> **Status notice:** This document is a draft design reference for the planned platform. None of the MCP tools, resources, annotations, or building operations described here are implemented yet.

## 1. Purpose and Scope

This document defines the standardized MCP tool and resource surface for V1 (Minecraft 26.2+ Datapack Worldgen, Structures, and Biomes) and the building operation extensions required for practical AI agent construction.

It covers:

- MCP tool ergonomics, resource separation, and read-only versus mutation safety annotations.
- Five added tool groups required beyond the initial engineering rules for Datapack 26.2+ authoring and verification.
- Core building primitives plus six practical extension groups, including explicit `target: blueprint` versus `target: sandbox` execution boundaries.

It does not cover:

- Headless rendering pipelines or terrain math formulas (see [VISUALIZATION_AND_TERRAIN_MATH.md](./VISUALIZATION_AND_TERRAIN_MATH.md)).
- `MBP` Blueprint schemas or architectural drawing definitions (see [BLUEPRINT_AND_DRAWINGS.md](./BLUEPRINT_AND_DRAWINGS.md)).
- Placement evaluation workflows or terrain-occlusion mitigation rendering modes (see [PLACEMENT_EVALUATION_AND_OCCLUSION.md](./PLACEMENT_EVALUATION_AND_OCCLUSION.md)).
- Architectural component definitions and 8-transform testing (see [ARCHITECTURAL_COMPONENTS.md](./ARCHITECTURAL_COMPONENTS.md)).

## 2. MCP Tool Ergonomics and Safety Boundaries

To keep the MCP surface efficient and safe for AI agents:

- **Consolidate to prevent tool bloat:** Group roughly `65–75` granular operations into approximately `30–35` coarse-grained core MCP tools with explicit structured parameters (for example, `terrain_analyze(region, metrics, render_maps)` and `blueprint_render_drawings(id, views=[...])`).
- **Use MCP Resources for static data and long reports:** Expose read-only reference datasets and large reports through MCP Resources rather than bloating tool outputs (for example, `mc://registry/26.2/...`, `mc://blueprint/{id}`, and `mc://sandbox/{id}/report`).
- **Separate read-only and mutation tools explicitly:** Every MCP tool MUST declare safety annotations (`readOnlyHint`, `destructiveHint`, `idempotentHint`). Inspection tools MUST NOT perform hidden world mutations.

## 3. Five Added Tool Groups for Datapack 26.2+ Verification

Beyond the core observation, spatial, terrain, blueprint, building, and sandbox groups, V1 adds five tool groups tailored to Minecraft 26.2+ Datapack workflows:

### 3.1 Datapack 26.2+ and Registry

- `registry_query()`: queries authoritative blocks, valid block states, biomes, tags, and `pack_format` directly from the Fabric Dedicated Server Bridge for 26.2+.
- `datapack_init()`: scaffolds a clean Minecraft 26.2+ Datapack layout.
- `datapack_validate()` / `datapack_reload()`: loads or reloads the Datapack on the test server and returns exact line-level JSON/codec diagnostics.
- `datapack_export()`: packages the verified Datapack for external use.

### 3.2 Two-Way `MBP ↔ .nbt` and Jigsaw/Worldgen

- `blueprint_compile_nbt()`: compiles an `MBP` structure into `.nbt` and associated Worldgen JSON files.
- `blueprint_decompile_nbt()`: imports an existing `.nbt` structure into `MBP` semantics and drawings.
- `jigsaw_validate()` / `jigsaw_test_assembly()`: verifies socket alignment and collisions across all 4 rotations (`0°`, `90°`, `180°`, `270°`).
- `worldgen_locate()` and `worldgen_place()`: locates biomes/features and triggers real server placement in Sandbox chunks.

### 3.3 Placement Evaluation and Terrain-Occlusion Mitigation

- `placement_evaluate_dry_run()`: executes Step 1 zero-mutation placement scoring in memory.
- `placement_test_in_sandbox()`: executes Sandbox server placement and read-back diffing, returning the 5-label 3D semantic voxel diff.
- Rendering and inspection tools expose occlusion-mitigation parameters (`foliage_strip`, `terrain_ghost`, `front_terrain_clip`, `diorama_cutout`, `interface_sections`) and report the `site_visually_verified` coverage gate.

### 3.4 Lighting and Biome Testing

- `lighting_inspect()`: reads authoritative `block_light` and `sky_light` from `LevelLightEngine` and returns exact dark spawnable coordinates.
- `biome_inspect()` / `biome_test_structure()`: inspects 3D `Y`-level biomes, checks climate hazards (snow/ice/fire), and verifies `min_y`–`max_y` bounds.

### 3.5 Sandbox Server Lifecycle and Snapshots

- `sandbox_server_status()`: reports the running state and metadata of the self-managed headless test server.
- `sandbox_load_seed()`: creates or resets an isolated Sandbox world using a specified seed, superflat preset, and dimension.
- `snapshot_create()`, `snapshot_list()`, and `snapshot_restore()`: manage explicit pre- and post-mutation world snapshots.

## 4. Building Operations Specification

### 4.1 Core Primitives and Selection Modes

Building operations build upon the core primitives and selections:

- **Core primitives:** `Fill`, `Hollow`, `Copy`, `Paste`, `Rotate`, `Mirror`, `Stack`, `Extrude`, `Smooth`, and `Set Block State`.
- **Selection modes:** `Cuboid`, `Sphere`, `Cylinder`, `Polygon`, `Component`, `Floor`, and `Semantic`.

### 4.2 Six Practical Extensions

V1 adds six extension groups to support multi-step architectural construction and Datapack 26.2+ authoring:

1. **Architectural Geometry:**
   - `walls` / `outline`: generates four perimeter walls (without floor/ceiling) or edge-only framing.
   - `line` / `curve`: draws straight segments, arches, and Bezier curves.
   - `extend_to_ground`: extends foundation columns or walls downward until contacting solid terrain below.
2. **Masking, Texturing, and Weathering:**
   - Operation `mask` filters: `only_air`, `only_replace`, and `exposed_to_air`.
   - Seeded `paint_noise` and `gradient_paint` for multi-block variation and vertical gradients.
   - `weather` / `decay` operations designed to compile cleanly into Minecraft 26.2+ `processor_list` definitions.
3. **Declarative Transaction Batch and Layer Patch:**
   - `build_apply_ops(target, ops=[...])`: executes an ordered list of operations as a single transaction with one `operation_id` and one `undo` unit.
   - `build_apply_layers`: applies compact 2D symbol-palette patches per `Y` layer for interior and facade detailing.
4. **Symmetry and Rhythm Repeat:**
   - `mirror_copy`: duplicates geometry across X, Z, or center axes while automatically flipping directional block states (`facing`, `hinge`, `shape`).
   - `array_repeat` / `distribute`: repeats structural elements along corridors or walls at a fixed stride.
5. **Datapack 26.2+ Specific Operations:**
   - Explicit distinction between `minecraft:air` (carves world terrain when spawned) and `minecraft:structure_void` (preserves surrounding world blocks).
   - `set_block_entity`: writes block-entity data including `LootTable`, `Spawner`, `Sign`, and `Jigsaw Block` NBT (`pool`, `name`, `target`, `final_state`, `joint`, `selection_priority`, `placement_priority`).
   - `place_entity` / `remove_entity`: manages decorative entities (`armor_stand`, `item_frame`, `painting`, `block_display`, `item_display`).
6. **Explicit Execution Target Boundary:**
   - `target="blueprint"` (default during design): executes in-memory on `MBP` (target runtime `< 100 ms`), creating a new revision without touching the Minecraft server.
   - `target="sandbox"`: executes batched server mutations on the isolated Sandbox 26.2+ server, MUST create a pre-mutation snapshot, and MUST perform mandatory read-back verification.

## 5. Change History

| Version | Date | Status | Summary |
|---|---|---|---|
| 0.1.0 | 2026-12-31 | draft | Initial draft specifying consolidated MCP tool ergonomics, safety annotations, five added Datapack 26.2+ tool groups, and six building operation extensions. |
