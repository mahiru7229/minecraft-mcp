---
document_id: implementation_roadmap
title: Implementation Roadmap
version: 0.1.0
status: draft
category: reference
last_updated: 2026-12-31
---

# Implementation Roadmap

> **Status notice:** This document is a draft delivery roadmap for the planned clean-room Minecraft 26.2+ Datapack Builder MCP platform. No product code or scaffolding exists yet.

## 1. Purpose and Scope

This document defines the incremental, phase-gated implementation roadmap from greenfield Phase 0 through Phase 6.

- **V1 (Phase 0–5):** Complete Minecraft 26.2+ Datapack Worldgen, Structure, Biome, Headless Visualization, Sandbox Verification, and Builder Workspace UI platform.
- **Post-V1 / V2+ (Phase 6 and beyond):** Reference Image pipeline, Build Dependency Graph, bounded auto-repair loop, Gameplay Datapack testing (`mcfunction`, `loot_table`, `predicate`, `advancement`), and optional Paper Plugin Bridge over the existing `world_adapter` contract.

## 2. Target Monorepo Architecture

| Path | Runtime / Stack | Responsibility |
|---|---|---|
| `schemas/` | JSON Schema / YAML | Versioned shared contracts (`MBP`, validation report, bridge JSON-RPC, operation events) |
| `packages/core/` | Python | Shared voxel/structure/blueprint/revision models, canonical axes, 4-rotation/mirror math, `unloaded != air` and `air != structure_void` |
| `packages/engine/` | Python | Domain engines (`spatial`, `terrain`, `visualization`, `blueprint`, `materials`, `components`, `building`, `validation`, `history`, `sandbox`) |
| `packages/mcp-server/` | Python | `agent_api` MCP interface, tool consolidation, safety annotations, MCP Resources, and Event Bus emitter |
| `packages/fabric-bridge/` | Java / Fabric Dedicated Server 26.2+ | Headless test server bridge implementing `world_adapter` directly against Minecraft internals (no client) |
| `packages/workspace-ui/` | React + Vite + Tailwind + Three.js | Optional decoupled Local Web CAD Studio consuming the live Event Bus and Python-generated artifacts |
| `docs/` | Markdown | Reference specifications, roadmap, and design docs |

## 3. Phased Roadmap

### 3.1 Phase 0 — Foundation, Contracts, and Self-Managed Test Server (V1 Core)

- **Goal:** Establish clean-room foundations, shared data contracts, an isolated headless Minecraft 26.2+ server with a working Fabric bridge, and live event observability.
- **Dependencies:** None (greenfield start).
- **Key Deliverables:**
  - Monorepo scaffold and `schemas/` contracts.
  - `packages/core/`: canonical coordinate frame (`+X=East`, `-Z=North`, `+Y=Up`), 4 rotations (`NONE`, `CLOCKWISE_90`, `CLOCKWISE_180`, `COUNTERCLOCKWISE_90`), mirror rules, provenance labels, `unloaded != air`, and `air != structure_void`.
  - `packages/fabric-bridge/`: self-managed headless Fabric Dedicated Server `26.2` lifecycle and local JSON-RPC bridge supporting `registry_query`, fast JSON/codec `datapack_validate`, `sandbox_ensure_chunks` (explicit bounded generation strictly in sandbox), and controlled restart when worldgen registries or seed change.
  - `packages/mcp-server/`: persistent local daemon (`mcbuilder daemon`) owning the Fabric `26.2` JVM and Event Bus, plus thin `stdio` (`mcbuilder mcp`) and loopback HTTP MCP transports with safety annotations (`readOnlyHint`, `destructiveHint`, `idempotentHint`) and the 5-state verification enum (`accepted → executed → world_updated → validated → approved`).
  - `packages/workspace-ui/` (Step 1a): Live CLI/MCP Stream plus `Pause`/`Cancel` controls.
- **Exit Gate:** Headless 26.2+ test server starts via bridge, `registry_query` returns live block/biome/tag/pack_format metadata, invalid datapack JSON reports exact server diagnostics, `OperationEvent` streams live to Workspace UI, and unit tests pass for core coordinate/rotation invariants.

### 3.2 Phase 1 — Headless Visual Perception and Cross-Sections (V1 Core)

- **Goal:** Deliver client-free 2D/3D headless rendering, multi-view inspection, read-only cross-sections, and raycast occlusion tracking.
- **Dependencies:** Phase 0.
- **Key Deliverables:**
  - Python 3D voxel raycaster (Amanatides–Woo DDA) and/or face-culled software rasterizer.
  - State-driven non-full block primitives (`full_cube`, `stairs`, `slab`, `wall`/`fence`/`pane`, `door`/`trapdoor`, `fluid`).
  - Clean-room shading palette, directional face shading, voxel AO, optional server light multiplication, and optional runtime-only local texture path support.
  - 6 orthographic + 4 isometric + free camera views, bounding/grid/axis overlays, read-only X/Y/Z/floor/exploded/cutaway sections.
  - Raycast `visible_mask` occlusion detection reporting per-component coverage percentages and recommended next viewpoints.
  - Dual-Output contract (`PNG`/`SVG` + structured JSON tagged with `revision_id`).
  - `packages/workspace-ui/` (Step 1b): interactive 2D `SVG`/`PNG` pan/zoom viewer with auto-refresh and clickable error coordinates.
- **Exit Gate:** Multi-view and cross-section renders complete headlessly without a client, non-full blocks orient correctly, occlusion test detects a deliberately enclosed room as hidden, and every render tool returns both visual artifact and `revision_id`-tagged JSON.

### 3.3 Phase 2 — Spatial, Terrain, Biome, and Lighting Intelligence (V1 Core)

- **Goal:** Give the agent deterministic mathematical understanding of space, terrain, 3D biomes, lighting, and Minecraft 26.2+ material physics.
- **Dependencies:** Phase 0, Phase 1.
- **Key Deliverables:**
  - Spatial math suite (distance, volume, bounding box, collision, alignment, symmetry) plus `1 × 2` player hitbox reachability graph.
  - `terrain_analyze`: Heightmap & Hillshade, Marching Squares Contour `SVG`, Central-Difference Slope Heatmap, discrete Laplacian Curvature, and 2D DDA Terrain Profile with cave voids.
  - Authoritative 3D `Y`-level `biome_inspect` and `biome_test_structure` (including climate snow/ice/fire and `min_y`–`max_y` checks).
  - Authoritative `LevelLightEngine` `lighting_inspect` and Mob-Spawn Heatmap highlighting `block_light == 0` spawnable coordinates.
  - Material intelligence backed by live 26.2+ registry: architectural roles, Palette Completeness checks, and physics validation (gravity, flammability, support-dependent blocks).
- **Exit Gate:** Analytical maps match mathematical test fixtures, unloaded chunks render hatched and are excluded from `air`, 3D underground biomes resolve accurately at target `Y` slices, and light diagnostics return authoritative server light values matching dark spawnable positions.

### 3.4 Phase 3 — Blueprint Engine (`MBP` ↔ `.nbt`), CAD Drawings, and Placement/Occlusion (V1 Core)

- **Goal:** Complete the single-source-of-truth Blueprint model, CAD drawing generator, 2-way Datapack 26.2+ round-trip, terrain-aware placement verification, and interactive 3D Workspace UI.
- **Dependencies:** Phase 1, Phase 2.
- **Key Deliverables:**
  - Four-tier `MBP` schema (reserving `depends_on`, `confidence`, and `reference_brief` for future phases).
  - CAD Drawing Engine (`SVG`/`PNG` + JSON): Floor Plans (with automatic flood-fill room detection, CAD symbols, door arcs, stair arrows, `LootTable`/Jigsaw labels), 4 Elevations + `2 × 2` Jigsaw rotation grid, Sections X/Z, Exploded Floor, and Material Schedule.
  - Two-way Datapack 26.2+ compiler/decompiler (`MBP ↔ data/<ns>/structure/*.nbt`, `template_pool/*.json`, `worldgen/structure/*.json`, `processor_list/*.json`).
  - Three-step placement evaluation: `placement_evaluate_dry_run` (`< 50 ms`), `placement_test_in_sandbox`, and 5-label 3D semantic voxel diff (`STRUCTURE_INTACT`, `TERRAIN_CARVED`, `TERRAIN_ADDED_BEARD`, `TERRAIN_ORIGINAL`, `CONFLICT_OR_EXPOSED`).
  - All 6 read-only terrain-occlusion mitigation modes and `site_visually_verified` coverage gate.
  - `packages/workspace-ui/` (Step 2): Three.js interactive 3D Voxel Canvas with face-culled meshes, `Layer Y` slider, `Terrain Ghost %` slider, `Foliage Strip` toggle, and live AI Camera Frustum display.
- **Exit Gate:** Round-trip `MBP → .nbt → MBP` preserves structure geometry, Jigsaw sockets, and directional block states across all 4 rotations; placement testing handles buried/forested/mountainous sites with all 6 occlusion modes; `site_visually_verified` blocks false completion on occluded faces.

### 3.5 Phase 4 — Building Operations, Component Library, and History/Rollback (V1 Complete)

- **Goal:** Equip the agent with full transactional building capabilities, reusable clean-room architectural components, and safe snapshot/diff/rollback control.
- **Dependencies:** Phase 3.
- **Key Deliverables:**
  - Building engine supporting core primitives, selections, and all 6 extensions (`walls`/`outline`/`line`/`curve`/`extend_to_ground`, `mask`/`paint_noise`/`gradient_paint`/`weather` → `processor_list`, `build_apply_ops` transactions & `build_apply_layers`, `mirror_copy`/`array_repeat`, explicit `air` vs. `structure_void` / `set_block_entity` / `place_entity`).
  - Explicit `target="blueprint"` (in-memory `< 100 ms`) versus `target="sandbox"` (batched mutation with pre-snapshot and mandatory read-back verification).
  - Hybrid Architectural Component Library contract plus ~8–10 clean-room parametric kernel components (`wall_bay`, `arch`, `pillar`, `window_bay`, `door_frame`, `straight_stair`, `spiral_stair`, `gable_roof`, `foundation_skirt`) with 8-transform validation and mini headless previews.
  - History subsystem: `snapshot_create`, `snapshot_list`, `snapshot_restore`, 3D Build Diff, Undo/Redo, and operation logs.
- **Exit Gate:** All kernel components pass 8-transform validation against 26.2+ registry rules; transactional `build_apply_ops` rolls back cleanly on failure or `build_undo`; `target="sandbox"` mutations pass before/after snapshot and read-back verification tests.

### 3.6 Phase 5 — Automated Sandbox Verification Suite and Datapack Export (V1 Ship Gate)

- **Goal:** Deliver end-to-end automated verification across geometry, structure, gameplay reachability, world/biome/light integration, and visual coverage, culminating in verified Datapack export.
- **Dependencies:** Phase 4.
- **Key Deliverables:**
  - Unified `test_run` / `test_report` executing all 5 test suites (Geometry, Structural, Gameplay, World/Biome/Light Integration, Visual Coverage) with `ERROR` / `WARNING` / `INFO` severities.
  - Builder Intelligence heuristics (wall flatness, proportion/overhang ratios, structural plausibility, 26.2+ physics checks) emitting structured fix hints with bounded iteration budgets.
  - Multi-seed, multi-biome Sandbox stress verification (small, medium, and large structures) measuring duration, memory, and server impact.
  - `datapack_export` producing a clean 26.2+ Datapack paired with `revision_id`, validation report, and CAD drawing package.
- **Exit Gate:** Sample end-to-end Datapack 26.2+ structure builds, validates across multiple seeds/biomes/rotations, exports cleanly, reloads in a fresh headless 26.2+ server with zero codec errors, and meets both Feature and Construction Definition of Done criteria.

### 3.7 Phase 6 — Advanced Intelligence and V2+ Expansion (Post-V1)

- **Goal:** Enable reference-driven design workflows, component dependency tracking, and extension seams for additional Datapack domains and server loaders.
- **Dependencies:** Phase 5.
- **Key Deliverables:**
  - `Reference Image → Blueprint → Minecraft` workflow (Scale Anchoring, `observed`/`inferred`/`synthesized` tagging, `gameplay_scale` vs. `monument_scale`, semantic material matching + Palette Completeness, Camera-Matched Side-by-Side 2–4 pass loop).
  - Build Dependency Graph tracking component relationships and modification impact.
  - Bounded automated repair proposal loop.
  - V2+ extension seams: Gameplay Datapack testing (`mcfunction`, `loot_table`, `predicate`, `advancement`) and optional Paper Plugin Bridge plugging into the existing `world_adapter` contract.
- **Exit Gate:** Reference-driven draft retains explicit uncertainty tags across passes and exports verified prototypes without inventing unseen geometry as authoritative; dependency graph flags affected components before edits.

## 4. Milestone Summary and Definition of Done

| Phase | Scope | Primary Exit Artifact |
|---|---|---|
| Phase 0 | V1 Core | Live headless 26.2+ Fabric bridge + Event Bus + Workspace Stream |
| Phase 1 | V1 Core | Client-free multi-view/section renderer + occlusion metrics + 2D Viewer |
| Phase 2 | V1 Core | Terrain/biome/light/physics intelligence + spatial & reachability checks |
| Phase 3 | V1 Core | `MBP ↔ .nbt`, CAD drawings, 3-step placement & 6 occlusion modes, 3D Workspace |
| Phase 4 | V1 Complete | Transactional building ops, kernel components, snapshots, diff, rollback |
| Phase 5 | V1 Ship Gate | 5-suite automated Sandbox test runner + verified `datapack_export` |
| Phase 6 | Post-V1 | Reference pipeline, dependency graph, gameplay datapacks, optional Paper bridge |

### 4.1 Definition of Done Gates

- **Feature DoD:** Documentation updated, inputs/outputs validated, server-side permissions enforced, actionable errors, tests passing, performance measured, output traceable to `revision_id`, regressions checked, and limitations documented.
- **Construction DoD:** Blueprint/build plan validated, operation finished, actual world state read back, required tests executed, required viewpoints inspected, required sections inspected, remaining issues reported, and final revision recorded.

## 5. Change History

| Version | Date | Status | Summary |
|---|---|---|---|
| 0.1.0 | 2026-12-31 | draft | Initial draft establishing the monorepo layout, Phase 0–6 implementation roadmap, exit gates, and Definition of Done criteria. |
| 0.2.0 | 2026-12-31 | approved | Updated Phase 0 to reflect Decisions `1A/2A/3A`, explicit `sandbox_ensure_chunks`, persistent local daemon, and 5 verification states. |
