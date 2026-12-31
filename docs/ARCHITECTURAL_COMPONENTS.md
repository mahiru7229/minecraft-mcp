---
document_id: architectural_components
title: Architectural Component Library Specification
version: 0.1.0
status: draft
category: reference
last_updated: 2026-12-31
---

# Architectural Component Library Specification

> **Status notice:** This document is a draft design reference for the planned platform. None of the component schemas, parametric generators, template libraries, or automated 8-transform validators described here are implemented yet.

## 1. Purpose and Scope

This document defines the planned hybrid Architectural Component Library for Minecraft 26.2+ Datapacks, supporting both design-time composition inside `MBP` blueprints and worldgen-time Jigsaw structure authoring.

It covers:

- Dual usage modes linking `MBP` design-time assembly with Datapack worldgen-time Jigsaw pools.
- The hybrid architecture combining parametric Python generators and curated structural templates.
- Automated 8-transform verification, headless previews, and clean-room copyright rules.
- Phased rollout across early V1 (`P0`) and late V1 (`P1`).

It does not cover:

- `MBP` Blueprint schemas or architectural drawing formats (see [BLUEPRINT_AND_DRAWINGS.md](./BLUEPRINT_AND_DRAWINGS.md)).
- Building primitive commands and execution targets (see [MCP_TOOLS_AND_BUILDING_OPS.md](./MCP_TOOLS_AND_BUILDING_OPS.md)).
- Headless renderer internals (see [VISUALIZATION_AND_TERRAIN_MATH.md](./VISUALIZATION_AND_TERRAIN_MATH.md)).

## 2. Dual Usage Modes

Every component follows one shared contract to serve two modes:

| Mode | Context | Output |
|---|---|---|
| Design-time | Invoked inside an `MBP` blueprint | Generates parameterized blocks and local semantics prior to compilation |
| Worldgen-time | Exported for Minecraft 26.2+ Datapacks | Emits `.nbt` pieces equipped with `jigsaw_sockets`, `template_pool`, and `processor_list` definitions |

## 3. Hybrid Component Architecture

Rather than storing only rigid static block files, the library supports two component classes sharing a single schema:

### 3.1 Parametric Generators

Python generators operating directly on `MBP` for elements that must scale across room and building dimensions (for example: `wall_bay`, `arch`, `pillar`, `window_bay`, `staircase`, `roof`, and `foundation_skirt`):

- Accept dimensional parameters rather than fixed coordinates.
- Bind materials through abstract `palette_slots` (`primary`, `secondary`, `trim`, `stair`, `slab`, `accent`) instead of hardcoding block IDs.
- Enforce explicit structural `constraints` (for example, odd `width >= 3` for centered arches; `clearance_y >= 3` for staircases).

### 3.2 Curated Structural Templates and Jigsaw Modules

Stored reusable assemblies (`MBP` / `.nbt`) suited for complex forms that are impractical to express purely procedurally (such as gates, watchtowers, bridges, balconies, and sample interior rooms):

- Support `palette_slots` remapping at design time or `processor_list` substitution in Datapacks.
- Declare explicit `anchors` and `jigsaw_sockets` for reliable attachment to walls, rooms, or neighboring pool pieces.

## 4. Verification, Preview, and Clean-Room Rules

- **Mandatory 8-transform validation:** Every component MUST pass automated checks across all 8 transforms (4 rotations `0°`, `90°`, `180°`, `270°` × 2 mirror states `none`, `mirror`) against authoritative Minecraft 26.2+ registry block-state rules.
- **Automated headless preview:** Each component MUST generate a compact headless preview (mini isometric plus elevation/floor-plan annotated with dimensions and anchors/sockets) returned by `component_inspect()`.
- **Clean-room copyright boundary:** Default bundled components MUST be original or procedurally authored and MUST NOT extract vanilla `.nbt` structures from `minecraft.jar` or third-party builds. Users MAY register private project-local component libraries.

## 5. Phased Rollout

| Phase | Priority | Deliverable |
|---|---|---|
| Early V1 | `P0` | Lock the Component Contract (schema, `palette_slots`, `anchors`/`jigsaw_sockets`, and 8-transform validator) inside `core`/`blueprint` |
| Late V1 | `P1` | Ship a compact kernel of roughly `8–10` essential parametric components (`wall_bay`, `arch`, `pillar`, `window_bay`, `door_frame`, `straight_stair`, `spiral_stair`, `gable_roof`, `foundation_skirt`) |
| V1.5 / V2 | Beyond V1 | Expand curated style collections after the core pipeline is proven |

## 6. Change History

| Version | Date | Status | Summary |
|---|---|---|---|
| 0.1.0 | 2026-12-31 | draft | Initial draft defining the hybrid Architectural Component Library, dual usage modes, 8-transform validation, clean-room rules, and phased rollout. |
