# Minecraft 26.2+ Datapack Builder MCP Platform Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build all 6 phases (Phase 0 → Phase 6) of the clean-room, client-free Minecraft Java `26.2` Datapack Builder MCP platform, including a live Fabric Dedicated Server bridge, Python headless domain/render engines, persistent local daemon + MCP server + CLI, decoupled React/Three.js Workspace UI, and verified end-to-end Datapack compilation/validation/export.

**Architecture:** Clean-room monorepo (`schemas/`, `packages/core/`, `packages/engine/`, `packages/mcp-server/`, `packages/fabric-bridge/`, `packages/workspace-ui/`) using a pluggable `world_adapter` JSON-RPC contract. Adapter #1 is a Java 25 Fabric Dedicated Server `26.2` mod running headlessly in `.runtime/sandbox/`; all rendering, terrain math, CAD drawings, blueprint round-trips, placement/occlusion evaluation, building ops, components, history, validation, reference-image pipeline, dependency graph, and bounded repair run in Python (`numpy`, `Pillow`, `nbtlib`, `pydantic`).

**Tech Stack:** Python 3.14 (`uv`), `numpy`, `pillow`, `pydantic>=2`, `pyyaml`, `nbtlib`, `fastapi`, `uvicorn`, `websockets`, `httpx`, `mcp`, `jsonschema`, `pytest`; Java 25 (`Temurin 25.0.4.1`), Gradle, Fabric Loom `1.20.2`, Minecraft `26.2`, Fabric Loader `0.20.1`, Fabric API `0.161.2+26.2`; React, Vite, Tailwind CSS, Lucide icons, Three.js.

**Spec:** [2026-12-31-minecraft-datapack-builder-platform-design.md](../specs/2026-12-31-minecraft-datapack-builder-platform-design.md)

## Global Constraints

- Clean-room repository: MUST NOT commit Mojang source code, `server.jar`, vanilla `.nbt` structures, or Mojang textures.
- Zero Minecraft client: all visual outputs are rendered headlessly in Python or Three.js from structured server/blueprint data.
- Target baseline: Minecraft Java `26.2` (unobfuscated, Java 25), `pack_format` queried live from server registry.
- Decision `1A`: V1 authors Structure / Jigsaw / `template_pool` / `processor_list` / `structure_set`; biome/feature/noise/dimension are inspected & validated.
- Decision `2A`: Project-level Multi-Piece `JigsawAssembly` graph above `MBP`.
- Decision `3A`: Persistent local daemon (`127.0.0.1` loopback + bearer token + path allowlist) owns JVM + Event Bus; thin `stdio` MCP client attaches via `mcbuilder mcp`.
- Five verification states: `accepted` → `executed` → `world_updated` → `validated` → `approved`.
- Explicit semantics: `UNLOADED != AIR != STRUCTURE_VOID`. Read-only tools NEVER generate chunks; only `sandbox_ensure_chunks` may generate bounded chunks inside Sandbox.
- Size envelopes: Small `<= 24³`, Medium `<= 64³` (dense `numpy`), Large `<= 128³` (chunked `16³` sparse storage); terrain scan default max `256×256` (override `512×512`).

## Review Focus

1. Unloaded chunk mistakenly coerced to `air` during terrain/placement/render → pinned by `tests/core/test_voxel.py` and `tests/terrain/test_terrain.py`.
2. Stair corner `shape`, double-door `hinge`, and Jigsaw `facing` inverted after rotation/mirror → pinned by `tests/core/test_block_state.py` and `tests/components/test_components.py`.
3. `structure_void` flattened to `air` on `.nbt` compile/decompile round-trip → pinned by `tests/blueprint/test_compiler.py`.
4. Read-only inspection tool accidentally calling chunk generation or reporting `site_visually_verified=True` when terrain occludes `> 15%` → pinned by `tests/placement/test_placement_occlusion.py`.
5. Path traversal outside allowlist on local texture / `.nbt` import or unauthenticated bridge RPC → pinned by `tests/mcp_server/test_security_daemon.py`.

---

### Task 1: Phase 0 — Schemas, `packages/core/`, and Unit Tests
**Files:** `schemas/*.schema.json`, `pyproject.toml`, `packages/core/mcbuilder_core/{__init__,coords,block_state,voxel,models,event_bus,security}.py`, `tests/core/*.py`
- [ ] Write 7 versioned JSON Schemas and Python workspace `pyproject.toml`.
- [ ] Implement canonical coordinates, 8-transform `BlockState`, dense/sparse `VoxelVolume`, `VerificationState`/`Provenance`/`DualOutput`/`WorldAdapter`, `EventBus`, and path allowlist security helper.
- [ ] Run `uv run pytest tests/core -v` and verify PASS.

### Task 2: Phase 0 — Fabric Dedicated Server `26.2` Bridge (`packages/fabric-bridge/`)
**Files:** `packages/fabric-bridge/{settings.gradle,build.gradle,gradle.properties,src/main/resources/fabric.mod.json,src/main/java/dev/mcbuilder/bridge/*.java}`
- [ ] Configure Gradle + Fabric Loom `1.20.2` (unobfuscated MC `26.2`, Java 25, `implementation`, `jar`).
- [ ] Implement `McBuilderBridgeMod` and loopback bearer-authenticated JSON-RPC `BridgeHttpServer` dispatching `health`, `registry_query`, `datapack_validate`, `sandbox_ensure_chunks`, `world_read_region`, `world_place_blocks`, `world_place_structure`, `world_place_jigsaw`, `world_locate`.
- [ ] Run `gradlew.bat build` and verify `mcbuilder-bridge-*.jar` is produced.

### Task 3: Phase 0 — Sandbox Manager, MockAdapter, Persistent Daemon, MCP Server, CLI, UI Step 1a
**Files:** `packages/engine/mcbuilder_engine/sandbox/{mock_adapter,fabric_adapter,server_manager}.py`, `packages/mcp-server/mcbuilder_mcp/{daemon,mcp_app,cli,service}.py`, `packages/workspace-ui/*`, `tests/sandbox/*.py`, `tests/mcp_server/*.py`
- [ ] Implement `MockWorldAdapter`, `FabricWorldAdapter`, `SandboxServerManager` (bootstrapping `.runtime/sandbox/` at runtime), FastAPI daemon + WebSocket `/ws/events`, consolidated ~32 MCP tools with annotations + MCP Resources, and `mcbuilder` CLI.
- [ ] Scaffold React + Vite + Tailwind + Lucide + Three.js Workspace UI Step 1a (OLED Dark Mode shell, Live CLI/MCP Stream, `Pause`/`Resume`/`Cancel`/`Follow AI`).
- [ ] Run `uv run pytest tests/core tests/sandbox tests/mcp_server -v` and `npm run build` in `packages/workspace-ui`.

### Task 4: Phase 1 — Headless Visualization, Cross-Sections, Occlusion, UI Step 1b
**Files:** `packages/engine/mcbuilder_engine/visualization/{__init__,palette,renderer3d,sections,occlusion}.py`, `packages/workspace-ui/src/*`, `tests/visualization/*.py`
- [ ] Implement clean-room palette + optional allowlisted local texture loader, CPU 3D voxel raycaster/rasterizer with non-full block primitives + directional shading + 4-vertex AO + optional server light multiplier, 6 ortho + 4 iso + free camera + overlays, X/Y/Z/floor/exploded/cutaway sections, and `visible_mask` occlusion detection returning `DualOutput`.
- [ ] Extend Workspace UI with Step 1b interactive 2D SVG/PNG pan/zoom viewer, Structure Tree, Right Inspector, and clickable diagnostics.
- [ ] Run `uv run pytest tests/visualization -v` and `npm run build`.

### Task 5: Phase 2 — Spatial, Terrain, 3D Biome, Lighting & Material Intelligence
**Files:** `packages/engine/mcbuilder_engine/{spatial,terrain,environment,materials}/*.py`, `tests/{spatial,terrain,environment,materials}/*.py`
- [ ] Implement spatial math + `1×2` player reachability graph; terrain heightmap/hillshade, Marching Squares contour SVG, central-difference slope heatmap, Laplacian curvature, 2D DDA profile, `find_sites`, `preview_modification`, unloaded hatching; 3D `Y`-level biome map & biome structure test; authoritative light/mob-spawn heatmap; material roles, Palette Completeness, and 26.2 physics validator.
- [ ] Run `uv run pytest tests/spatial tests/terrain tests/environment tests/materials -v`.

### Task 6: Phase 3 — `MBP` + `JigsawAssembly`, Compiler/Decompiler, CAD Drawings, Placement/Occlusion & 3D UI
**Files:** `packages/engine/mcbuilder_engine/{blueprint,placement}/*.py`, `packages/workspace-ui/src/components/Viewport3D.tsx`, `tests/{blueprint,placement}/*.py`
- [ ] Implement 4-tier `MBP` + `JigsawAssembly`, 2-way `nbtlib` Datapack `26.2` compiler/decompiler (including `structure_set` & flood-fill room detection), `jigsaw_validate`/`jigsaw_test_assembly`, CAD SVG/PNG drawing suite, 3-step placement evaluator (`<50ms` dry-run, sandbox `/place`, 5-label semantic diff), all 6 read-only terrain-occlusion mitigation modes + `site_visually_verified` gate, and face-culled mesh endpoint + Three.js interactive 3D Viewport (`Layer Y`, `Terrain Ghost %`, `Foliage Strip`, AI Camera Frustum).
- [ ] Run `uv run pytest tests/blueprint tests/placement -v` and `npm run build`.

### Task 7: Phase 4 — Building Ops (Core + 6 Extensions), Component Kernel & History/Rollback
**Files:** `packages/engine/mcbuilder_engine/{building,components,history}/*.py`, `tests/{building,components,history}/*.py`
- [ ] Implement core building primitives, 7 selections, 6 practical extensions (`walls/outline/line/curve/extend_to_ground`, `mask/paint_noise/gradient_paint/weather→processor_list`, `build_apply_ops` transaction & `build_apply_layers`, `mirror_copy/array_repeat`, `air` vs `structure_void`/`set_block_entity`/`place_entity`, `target="blueprint"` vs `"sandbox"`), 10 clean-room parametric kernel components + 8-transform QA + mini preview, and Snapshot/3D Build Diff/Undo/Redo.
- [ ] Run `uv run pytest tests/building tests/components tests/history -v`.

### Task 8: Phase 5 — Automated 5-Suite Sandbox Validation, Datapack Export, Live MC 26.2 E2E & Benchmarks
**Files:** `packages/engine/mcbuilder_engine/validation/*.py`, `tests/validation/*.py`, `tests/e2e/test_live_mc262.py`
- [ ] Implement unified 5-suite `test_run`/`test_report`, Builder Intelligence heuristics + structured fix hints + iteration budget, and `datapack_export`.
- [ ] Boot real headless Minecraft `26.2` + Fabric `0.20.1` + Fabric API `0.161.2+26.2` + `mcbuilder-bridge.jar`, run full live E2E test (registry query, compile multi-piece watchtower datapack, validate codecs, ensure sandbox chunks, read terrain/biome/light, place structure, read back & diff, render views/SVG/occlusion, rollback, export), and run Small/Medium/Large benchmarks.
- [ ] Run `uv run pytest -v`.

### Task 9: Phase 6 — Reference Image Pipeline, Dependency Graph, Auto-Repair & Final Verified Docs
**Files:** `packages/engine/mcbuilder_engine/{reference,dependency,repair}/*.py`, `docs/CURRENT_ARCHITECTURE.md`, `docs/COMPATIBILITY_MATRIX.md`, `README.md`, `tests/{reference,dependency,repair}/*.py`
- [ ] Implement `ReferenceBrief` + scale anchoring + `observed/inferred/synthesized` + scale modes + semantic material matching + camera-matched side-by-side comparison composer; Build Dependency Graph; bounded auto-repair loop.
- [ ] Write `docs/CURRENT_ARCHITECTURE.md`, `docs/COMPATIBILITY_MATRIX.md`, and `README.md` strictly matching actually verified versions and test outputs.
- [ ] Run full verification (`uv run pytest`, `gradlew.bat build`, `npm run build`, live 26.2 E2E), inspect `git status` for zero Mojang assets, and commit cleanly.
