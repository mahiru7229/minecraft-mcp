---
document_id: minecraft_datapack_builder_platform_design
title: Minecraft 26.2+ Datapack Builder MCP Platform — Unified Design
version: 0.1.0
status: approved
category: system
last_updated: 2026-12-31
---

# Minecraft 26.2+ Datapack Builder MCP Platform — Unified Design

> **Status notice:** This is the approved unified master design document incorporating Decisions `1A`, `2A`, `3A`, and all five engineering defaults.

## 1. Intent and the Why

This project builds a clean-room, AI-native **Minecraft 26.2+ Datapack Builder MCP** platform from scratch in `d:\WORKBASE\minecraft-mcp`.

Instead of generating blind JSON/NBT files or sending raw placement commands, an AI agent must genuinely understand what it creates: inspect structures from multiple angles and interior cross-sections, analyze real terrain and 3D biomes, design through a structured single-source-of-truth blueprint (`MBP`), build and test in an isolated self-managed server sandbox, verify actual world state via read-back, and recover safely from mistakes.

Building clean-room from scratch avoids copyright entanglement with existing repositories and Mojang assets while aligning the architecture directly around Minecraft Java Edition 26.2+ Datapack workflows.

## 2. Goals, Non-Goals, and Anti-Goals

### 2.1 Goals (V1: Phase 0–5)

- Author, compile, decompile, inspect, and verify **Minecraft `26.2` Structure / Jigsaw / `template_pool` / `processor_list` / `structure_set`** Datapacks (Decision `1A`). Custom `biome`, `configured_feature`/`placed_feature`, `noise_settings`, and `dimension` JSON files are **inspected, validated, and tested** in V1 (authoring them is deferred to V2+).
- Support a project-level **Multi-Piece Jigsaw Assembly Graph** above `MBP` managing multiple `MBP` pieces with `weight`, `fallback_pool`, `depth`, `max_distance_from_center`, `pool_aliases`, `start_height`, `liquid_settings`, and cross-piece collision/reachability checks (Decision `2A`).
- Run a **persistent local single-user daemon** (`mcbuilder daemon`) owning the headless Fabric `26.2` JVM lifecycle and Event Bus for Workspace UI; MCP clients attach via thin `stdio` (`mcbuilder mcp`) or local loopback HTTP (`127.0.0.1`), secured with loopback binding, bearer token, and explicit path allowlisting (Decision `3A`).
- Enforce five explicit verification states: `accepted` → `executed` → `world_updated` → `validated` → `approved` (`Approve` is advisory when headless UI is off and an explicit gate when supervised/exporting; `Pause` pauses cleanly at step boundaries without hanging MCP timeouts).
- Enforce concrete V1 size envelopes: Small `<= 24³`, Medium `<= 64³`, Large `<= 128³` (chunked sparse voxel storage above `64³`); terrain scan default max `256×256` columns (explicit override up to `512×512`).
- Use fast in-memory `RegistryOps` / JSON codec validation for instant feedback plus controlled sequential single-JVM server restart when worldgen registries or seed change.
- Never generate unloaded chunks during read-only inspection (always return hatched `unloaded` placeholders); only explicit bounded `sandbox_ensure_chunks` inside an isolated Sandbox may generate chunks prior to `WORLD_SURFACE`/cave/`LevelLightEngine` analysis.
- Pin verified baseline **Minecraft Java `26.2`** in V1 while keeping `world_adapter` and `mc://registry/<version>/` version-keyed for future `26.3+` expansion.
- Query authoritative block registries, valid block states, tags, biomes, pack formats, and lighting directly from a self-managed headless `26.2` test server with a server-side Fabric bridge.
- Generate clean-room headless 2D CAD drawings (`SVG`/`PNG`) and 3D multi-view/cross-section renders paired with structured JSON tagged by `revision_id`.
- Evaluate candidate placements mathematically and on the live Sandbox server, mitigating terrain occlusion with 6 read-only visualization/clipping techniques.
- Provide transactional building operations (`target="blueprint"` vs. `target="sandbox"`), a hybrid clean-room architectural component kernel (~8–10 parametric components), snapshots, 3D semantic diffs, and tested rollback.
- Offer an optional, decoupled Local Web CAD Studio (`packages/workspace-ui`) displaying live CLI/MCP execution, interactive blueprints/3D views, and validation diagnostics.

### 2.2 Non-Goals (Deferred Beyond V1)

- Gameplay Datapack testing (`mcfunction`, `predicate`, `loot_table`, `advancement` logic execution) is deferred to V2+.
- Automating or launching a Minecraft game client for screenshots or world inspection.
- Large curated style component libraries (beyond the ~8–10 parametric kernel components in V1).
- Paper Plugin Bridge (left as a future `world_adapter` implementation in V2+).
- Reference Image → Blueprint → Minecraft pipeline (assigned to Phase 6; schema hooks reserved in Phase 3).

### 2.3 Anti-Goals (Failure Modes to Prevent)

- Treating command acceptance as proof of valid construction.
- Silently treating unloaded/ungenerated chunks as `air`, or conflating `minecraft:air` with `minecraft:structure_void`.
- Inventing block IDs, block-state properties, or unverified compatibility claims.
- Bundling Mojang code, `server.jar`, vanilla `.nbt` structures, or textures inside the repository.
- Accidentally modifying production worlds or hiding mutations behind read-only inspection tools.
- Introducing tool bloat (~65–75 narrow tools) instead of consolidated, strongly typed coarse-grained MCP tools.

## 3. Hard Constraints

1. **Clean-room copyright boundary:** Repository MUST NOT contain Mojang source code, server JARs, vanilla `.nbt` structures, or Mojang textures. Default rendering uses an internal clean-room color palette; local game textures MAY be loaded ONLY when explicitly supplied by the user at runtime.
2. **Zero Minecraft client:** All rendering, terrain/biome inspection, lighting analysis, and verification MUST run headlessly via the Python engine and self-managed dedicated test server.
3. **Self-managed server with server-side bridge:** Terrain, biome, lighting, codec validation, and structure placement tests run on an isolated headless Minecraft 26.2+ server containing a server-side bridge mod.
4. **Structured Data > Images:** Every visual output is a visualization derivative paired with authoritative structured JSON tagged by `revision_id`.
5. **Server Authority:** The Minecraft server is authoritative for world state, registries, lighting, and worldgen behavior.
6. **Safe by Default:** Read-only operations are the default; mutations require explicit targets, bounds, pre-mutation snapshots (for `sandbox`), and server-side validation.
7. **Target Version:** Minecraft Java Edition **26.2+** (calendar-versioned series).

## 4. Approaches Considered and Chosen Architecture

| Approach | Summary | Trade-offs | Decision |
|---|---|---|---|
| **Paper Plugin Only** | Implement server bridge as a Bukkit/Paper plugin | Paper lags vanilla 26.2+ releases and alters/hides internal worldgen APIs (`ChunkGenerator`, `JigsawPlacement`) | Dropped for V1 |
| **Approach A: Pure Vanilla Server + `.mca`/`.nbt`** | Headless vanilla `server.jar`, `--reports`, CLI commands, offline `.mca` parsing | Fast startup on new versions and single stack, but 1–2s save/flush latency per cycle and no direct in-memory access to `ChunkGenerator`, `BiomeSource`, or `LevelLightEngine` | Incorporated only as design inspiration for headless rendering |
| **Approach B: Fabric Mod Bridge Only** | Java Fabric mod in 26.2+ exposing all server internals directly | Deep, fast access to game internals, but couples domain engines to Fabric/Minecraft update cycles | Too tightly coupled for long-term multi-loader reuse |
| **Approach C: Hybrid Pluggable `world_adapter` (Chosen)** | Domain engines and headless renderer in **Python** talking over a versioned local **JSON-RPC** `world_adapter` contract; **Adapter #1 = Fabric Dedicated Server 26.2+ Bridge (Java)**; optional **React/Vite/Tailwind/Three.js** Workspace UI | Isolates Minecraft-specific APIs strictly inside `packages/fabric-bridge/`, preserves 100% vanilla worldgen/jigsaw behavior, avoids any Minecraft client, and keeps the door open for a future Paper Plugin Bridge without rewriting core engines | **Chosen** |

## 5. Decided Architecture and Subsystem Summary

```text
AI Agent (MCP Client)                Human Operator (Optional Browser)
        │  MCP (stdio / HTTP)                    ▲  WebSocket / SSE + Controls
        ▼                                        │  (Pause/Cancel/Inspect)
┌────────────────────────────────────────────────┴─────────────────────────┐
│  packages/mcp-server (Python) & packages/engine (Python)                 │
│  ├─ agent_api    : ~30-35 coarse tools, Resources, safety annotations    │
│  ├─ Event Bus    : OperationEvent live stream -> Workspace UI            │
│  ├─ blueprint    : 4-tier MBP <-> .nbt / worldgen JSON, CAD SVG drawings │
│  ├─ visualization: Headless 3D DDA/rasterizer, 2D maps, occlusion modes  │
│  ├─ spatial      : Math, collision, symmetry, 1x2 reachability graph     │
│  ├─ terrain      : Heightmap, slope, contour, curvature, profile         │
│  ├─ materials    : Live 26.2+ catalog, roles, physics, palette checks    │
│  ├─ components   : Hybrid parametric + template kernel (8-transform QA)  │
│  ├─ building     : Primitives + 6 extensions (blueprint vs sandbox)      │
│  ├─ validation   : 5 suites, Builder Intelligence hints & budget         │
│  ├─ history      : Snapshots, 5-label semantic diff, undo/rollback       │
│  └─ sandbox      : Isolated test server lifecycle & multi-seed runner    │
│     (All share packages/core data models + schemas/ contracts)           │
└────────────────────────────────────┬─────────────────────────────────────┘
                                     │  Local Loopback JSON-RPC
                                     │  (world_adapter contract)
                                     ▼
┌──────────────────────────────────────────────────────────────────────────┐
│  Self-Managed Headless Test Server (Minecraft Java 26.2+)                │
│  └─ packages/fabric-bridge (Java / Fabric Dedicated Server Mod)          │
│     ├─ Live RegistryAccess (blocks, states, biomes, tags, pack_format)   │
│     ├─ Datapack load/reload with exact JSON/codec error diagnostics      │
│     ├─ Direct ChunkGenerator / BiomeSource / LevelLightEngine queries    │
│     ├─ /place structure & jigsaw execution, block entities & entities    │
│     └─ Isolated seed / superflat Sandbox world management                │
└──────────────────────────────────────────────────────────────────────────┘
```

### 5.1 Repository Layout

- `schemas/` — versioned JSON/YAML schemas (`MBP`, validation report, bridge JSON-RPC protocol, `OperationEvent`).
- `packages/core/` — Python shared data models, coordinate/rotation/mirror math, provenance labels, `unloaded != air`, `air != structure_void`.
- `packages/engine/` — Python domain modules (`spatial`, `terrain`, `visualization`, `blueprint`, `materials`, `components`, `building`, `validation`, `history`, `sandbox`).
- `packages/mcp-server/` — Python MCP server exposing ~30–35 coarse-grained tools with safety annotations, MCP Resources, and the local Event Bus.
- `packages/fabric-bridge/` — Java Fabric Dedicated Server 26.2+ mod implementing the `world_adapter` contract.
- `packages/workspace-ui/` — optional decoupled React + Vite + Tailwind CSS + Three.js Local Web CAD Studio.
- `docs/` — modular technical reference specifications and roadmap.

### 5.2 Detailed Specification Index

| Document | Scope |
|---|---|
| [VISUALIZATION_AND_TERRAIN_MATH.md](../../VISUALIZATION_AND_TERRAIN_MATH.md) | Headless 2D/3D pipeline, non-full block primitives, clean-room shading, terrain formulas (heightmap, hillshade, contour, slope, curvature, profile), biome/light/surface maps, occlusion math, Dual-Output contract |
| [BLUEPRINT_AND_DRAWINGS.md](../../BLUEPRINT_AND_DRAWINGS.md) | 4-tier `MBP` model, canonical orientation & 4 rotations, CAD drawings (`Floor Plan`, `4 Elevations + 2×2 Jigsaw`, `Sections`, `Exploded`, `Material Schedule`), `1×2` reachability, 2-way `MBP ↔ .nbt` round-trip |
| [PLACEMENT_EVALUATION_AND_OCCLUSION.md](../../PLACEMENT_EVALUATION_AND_OCCLUSION.md) | 3-step placement evaluation (`< 50 ms` dry-run, Sandbox server `/place`, 5-label 3D semantic voxel diff), 6 read-only terrain-occlusion mitigation techniques, `site_visually_verified` gate |
| [MCP_TOOLS_AND_BUILDING_OPS.md](../../MCP_TOOLS_AND_BUILDING_OPS.md) | Tool consolidation (~30–35 tools), MCP Resources, safety annotations, 5 added Datapack 26.2+ tool groups, core building primitives + 6 extensions, `target="blueprint"` vs. `target="sandbox"` |
| [ARCHITECTURAL_COMPONENTS.md](../../ARCHITECTURAL_COMPONENTS.md) | Dual design-time/worldgen-time component contract, hybrid parametric + template model, `palette_slots`, 8-transform QA, clean-room rules, V1 ~8–10 component kernel |
| [BUILDER_INTELLIGENCE_AND_REFERENCE_PIPELINE.md](../../BUILDER_INTELLIGENCE_AND_REFERENCE_PIPELINE.md) | Proportion/wall-flatness/overhang heuristics, material roles & 26.2+ physics checks, structured fix hints & iteration budget, Phase 6 `Reference Image → Blueprint → Minecraft` loop |
| [BUILDER_WORKSPACE_UI.md](../../BUILDER_WORKSPACE_UI.md) | Decoupled Local Web CAD Studio, Event Bus dual control, Dark Mode OLED tokens, typography, accessibility, React/Vite/Tailwind/Three.js two-step rollout |
| [IMPLEMENTATION_ROADMAP.md](../../IMPLEMENTATION_ROADMAP.md) | Phase 0–6 roadmap, deliverables, dependencies, exit gates, and Feature/Construction Definition of Done |

## 6. What Is Left to the Builder

The following implementation details are intentionally left to the implementation plan and engineering execution (without changing product scope or architectural guarantees):

- Exact Python version pinning (Python 3.12+ recommended), packaging tool (`uv` / `poetry` / `pip`), and internal submodule file layouts.
- Exact local loopback JSON-RPC transport framing (newline-delimited TCP JSON-RPC vs. local WebSocket) and authentication token mechanism between `packages/mcp-server` and `packages/fabric-bridge`.
- Exact Gradle, Fabric Loom, Fabric Loader, and Fabric API dependency versions resolved live against Minecraft 26.2+ Maven repositories.
- Specific caching strategy, revision-keyed invalidation implementation, and memory-bounding thresholds for large voxel volumes.
- Automated test fixture generation, server download/bootstrap automation (respecting clean-room rules with no bundled JARs), and CI runner configuration.
- Exact SVG layout metrics, font embedding, and Three.js mesh batching/shader details inside `packages/workspace-ui`.

## 7. Change History

| Version | Date | Status | Summary |
|---|---|---|---|
| 0.1.0 | 2026-12-31 | draft | Initial unified master design document consolidating architecture decisions, hard constraints, linked specs, and builder-owned implementation details. |
| 0.2.0 | 2026-12-31 | approved | Approved with Decisions `1A` (structure/jigsaw/`structure_set` authoring; biome/feature/noise/dimension inspection), `2A` (multi-piece Jigsaw assembly graph), `3A` (persistent local daemon), and 5 engineering defaults (codec check + restart, 5 verification states, size envelopes, `sandbox_ensure_chunks`, MC `26.2` pin). |
