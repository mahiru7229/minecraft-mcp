---
document_id: builder_workspace_ui
title: Builder Workspace Web GUI Specification
version: 0.1.0
status: draft
category: reference
last_updated: 2026-12-31
---

# Builder Workspace Web GUI Specification

> **Status notice:** This document is a draft design reference for the planned platform. None of the web interface components, event-bus streams, or 3D canvas views described here are implemented yet.

## 1. Purpose and Scope

This document defines the optional, decoupled Local Web CAD Studio (`packages/workspace-ui`) that lets human operators observe AI CLI/MCP tool execution in real time and interactively inspect blueprints, 3D voxel geometry, terrain maps, cross-sections, and validation diagnostics without launching a Minecraft client.

It covers:

- Dual-control synchronization between CLI/MCP execution and the live browser UI.
- Layout regions, Dark Mode OLED design tokens, typography, and accessibility requirements.
- The frontend technology stack and two-step delivery rollout.

It does not cover:

- Headless Python rendering internals or terrain math formulas (see [VISUALIZATION_AND_TERRAIN_MATH.md](./VISUALIZATION_AND_TERRAIN_MATH.md)).
- `MBP` Blueprint schemas or CAD drawing generation rules (see [BLUEPRINT_AND_DRAWINGS.md](./BLUEPRINT_AND_DRAWINGS.md)).
- MCP tool contracts or building operations (see [MCP_TOOLS_AND_BUILDING_OPS.md](./MCP_TOOLS_AND_BUILDING_OPS.md)).
- Placement evaluation workflows or terrain-occlusion mitigation math (see [PLACEMENT_EVALUATION_AND_OCCLUSION.md](./PLACEMENT_EVALUATION_AND_OCCLUSION.md)).

## 2. Dual-Control Architecture

The Workspace UI operates as a live observer and manual inspection client over the same local Python engine and structured data models used by CLI and MCP clients.

### 2.1 Event Stream and Human Controls

- Every CLI/MCP operation (including `build_apply_ops`, `terrain_analyze`, `placement_test_in_sandbox`, `datapack_reload`, `lighting_inspect`, and `snapshot_restore`) MUST emit structured `OperationEvent` messages onto a local Event Bus streamed to the browser via WebSocket or SSE.
- The UI displays the live command stream, operation duration (ms), block diff counts, verification state, and refreshes active viewports automatically upon completion.
- Human operators MAY trigger `Pause`, `Cancel`, `Approve`, manual orbit/pan/zoom navigation, `Layer Y` slicing, and click validation diagnostics to jump directly to target coordinates.

### 2.2 Decoupling Requirement

- `packages/workspace-ui` MUST remain strictly decoupled from `packages/core` and `packages/mcp-server`.
- Disabling or closing the GUI MUST NOT degrade headless CLI or MCP execution.
- The workspace MUST NOT require a Minecraft client to display 2D drawings or 3D voxel views.

## 3. Layout and UI/UX Design System

The design system targets a dense developer CAD workspace console (`density: 8/10`, `variance: 5/10`, `motion: 3/10`).

### 3.1 CAD App Shell Regions

| Region | Responsibility |
|---|---|
| Top Status Bar | Active target/sandbox summary, seed, revision identifier, and `Pause AI` control |
| Left Structure & Snapshot Tree | Navigation for `Floors`, `Rooms`, `Jigsaw` sockets, and `Snapshots` |
| Center Interactive Viewport | Tabs for `3D Voxel`, `Floor SVG`, `Terrain`, `Sections`, `Jigsaw 2×2`, and `Placement`, plus `Layer Y` and `Terrain Ghost %` sliders and `Foliage Strip` toggle |
| Right Inspector & Validation Panel | Selected coordinate block state, authoritative light readings, and clickable validation diagnostics |
| Bottom Live CLI/MCP Stream | Chronological operation log with duration, diff summary, and `Follow AI` toggle |

### 3.2 Color Tokens and Typography

Dark Mode OLED is the default theme to reduce eye strain and preserve block/status readability:

| Token | Value | Usage |
|---|---|---|
| Background | `#0F172A` | Application shell canvas |
| Primary Surface | `#1E293B` | Navigation bars and structural panels |
| Card | `#1B2336` | Inset cards and diagnostic rows |
| Border | `#475569` | Panel dividers and outlines |
| Foreground | `#F8FAFC` | Primary text |
| Muted Foreground | `#94A3B8` | Secondary labels and metadata |
| Pass / Running | `#22C55E` | Successful checks and active healthy operations |
| Warning | `#F59E0B` | Heuristic warnings and physics advisories |
| Error / Conflict | `#EF4444` | Errors, dark spawnable tiles, and placement conflicts |
| Jigsaw / Active Camera | `#38BDF8` | Jigsaw socket indicators and active AI camera frustum |

Typography pairs:

- **`JetBrains Mono`:** CLI stream, coordinates, block states, and NBT/JSON values.
- **`IBM Plex Sans`:** UI labels, panel titles, and summaries.

### 3.3 Accessibility and Interaction Standards

- Use SVG icons only (Lucide); emoji characters MUST NOT be used as UI icons.
- Maintain a minimum `4.5:1` text contrast ratio.
- Keep visible focus indicators for keyboard navigation across all interactive controls.
- Keyboard shortcuts: `1–6` switch viewport tabs, `[` / `]` step `Layer Y`, and `Space` toggles pause/follow AI.
- Respect `prefers-reduced-motion` by skipping non-essential transitions.

## 4. Technology Stack and Two-Step Rollout

- **Frontend stack:** React, Vite, Tailwind CSS, and Three.js inside `packages/workspace-ui`.

| Step | Target Phase | Deliverables |
|---|---|---|
| Step 1 (MVP) | Phase 0–1 | Live CLI/MCP Stream, `Pause`/`Undo` controls, interactive 2D `SVG`/`PNG` pan/zoom viewer auto-refreshing on every AI command, and clickable error coordinates |
| Step 2 (Full 3D CAD) | Phase 2–3 | Three.js interactive 3D Voxel Canvas consuming face-culled meshes from Python, live `Layer Y` slice slider, `Terrain Ghost %` opacity slider, `Foliage Strip` toggle, and live AI Camera Frustum display |

## 5. Change History

| Version | Date | Status | Summary |
|---|---|---|---|
| 0.1.0 | 2026-12-31 | draft | Initial draft defining the decoupled Local Web CAD Studio architecture, Dark Mode OLED design tokens, accessibility rules, React/Vite/Tailwind/Three.js stack, and two-step rollout. |
