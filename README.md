# Minecraft 26.2–26.4.1 Datapack Builder MCP Platform

Clean-room, client-free, AI-native platform for designing, compiling, inspecting, testing, and verifying **Minecraft Java `26.2`–`26.4.1`** Structure/Jigsaw Datapacks (live-verified on `26.2` and `26.4.1`; profile-configured for `26.3` and `26.4`).

## Clean-Room Boundary

- This repository contains **zero** Mojang source code, server JARs, vanilla `.nbt` structures, or Mojang textures.
- Default headless renders use an internal synthetic material color palette. Optional local texture archive loading requires an explicit user-supplied path inside configured allowed roots.
- `SandboxServerManager` downloads Fabric server launcher (`2.0.1`) and the matching Fabric API (`0.161.2+26.2` for `26.2`, `0.170.1+26.4.1` for `26.4.1`) into gitignored `.runtime/sandbox/mc-<version>/` strictly at runtime.

## Quickstart

### 1. Python Environment

```powershell
uv sync --extra dev
uv run pytest -v -m "not live_mc"
```

### 2. Build Fabric `26.2–26.4.1` Dedicated Server Bridge

Requires OpenJDK 25 and Gradle `9.9.4`:

```powershell
gradle -p packages\fabric-bridge build --no-daemon
```

Output jar: `packages/fabric-bridge/build/libs/mcbuilder-bridge-0.1.0.jar` (`minecraft: >=26.2 <=26.4.1`).

### 3. Run Live Headless Minecraft `26.2` & `26.4.1` E2E Tests

```powershell
uv run pytest tests/e2e/test_live_mc262.py -m live_mc -s -v
```

### 4. Start Persistent Daemon, MCP Server, or Workspace UI

```powershell
# Persistent loopback daemon (http://127.0.0.1:8765 + ws://127.0.0.1:8765/ws/events)
uv run mcbuilder daemon --host 127.0.0.1 --port 8765

# Thin stdio MCP server targeting an external datapack workspace without polluting it with .runtime/
uv run mcbuilder mcp `
  --workspace <path-to-datapacks-workspace> `
  --artifacts-dir <path-to-artifacts-dir> `
  --sandbox-dir <path-to-sandbox-dir> `
  --java <path-to-java-25-executable> `
  --mc-version 26.4.1 `
  --texture-jar <path-to-minecraft-client-jar-or-version-dir>

# Optional decoupled Local Web CAD Studio
npm --prefix packages\workspace-ui install
npm --prefix packages\workspace-ui run build
npm --prefix packages\workspace-ui run dev
```

Runtime flags also accept environment variables: `MCBUILDER_JAVA`, `MCBUILDER_SANDBOX_DIR`, `MCBUILDER_BRIDGE_JAR`, `MCBUILDER_ARTIFACTS_DIR`, `MCBUILDER_TEXTURE_JAR`, and `MCBUILDER_MC_VERSION`.
`--texture-jar` accepts either a `.jar` file or a version directory containing `<version>.jar` and auto-detects `mc_version` from `version.json` when `--mc-version` is omitted.
In `mcp` mode, startup uses `MockWorldAdapter` immediately (loading `<sandbox_dir>/registry_cache_<mc_version>.json` when available) and the `sandbox_lifecycle` tool starts/restarts/stops (and switches `mc_version` across `26.2`–`26.4.1`) on the live Fabric JVM on demand with automatic `atexit` cleanup. `datapack_paths` accepts single datapack directories, parent directories holding multiple datapacks, and globs (e.g., `packs/veilbound_*`); `Registry loading errors:` codec failures from `server-stdout.log` are extracted with registry, element ID, pack, and parser cause.
`compile_datapack` emits `Name`/`Properties` structure `.nbt` palettes for `26.2` (`DV 4903`, `pack_format 107.1`) and lowercase `id`/`properties` palettes for `26.3`–`26.4.1` (`DV >= 5023`, `pack_format 121.0`/`129.0`); `read_structure_nbt` reads both schemas and preserves `Vault`, `Trial Spawner`, `Jigsaw` (`selection_priority`/`placement_priority`), `Chest`/`Barrel` (`LootTable`), `End Portal Frame`, and embedded entities (`item_display`, `block_display`, `marker`, `item_frame`).
World inspection, worldgen, terrain, biome, lighting, placement, and `render_view_set` tools accept a `dimension` parameter (including custom dimensions); `render_view_set` supports live `region` + `min_y`/`max_y` cutaway inspection, and `biome_inspect_and_test` outputs 2D biome map PNGs. Default synthetic rendering includes palettes for `1.21.4`–`26.4.1` blocks and biomes (`Pale Oak`, `Sulfur`, `Cinnabar`, `Poplar`/Dappled, `Calcite`, `Packed Ice Bricks`, `Snow Bricks`, `Brittle Ice`, `Icicles`, `Ice Crystals`, `Chiseled Soulshale`).
`sandbox_run_command` runs command/function lists with optional `tick_steps` and reports average/max MSPT and TPS; `sandbox_inspect_entities` reads entities in a radius (`type`, `pos`, `motion`, `health`, `tags`, `active_effects`, `scoreboard`, `offers`). `registry_query` supports `summary`, `blocks`, `biomes`, `structures`, `entities`, `items` (and components), `enchantments`, `tags`, `loot_tables`, `sounds`, and `particles`.

## Documentation Index

- [CURRENT_ARCHITECTURE.md](./docs/CURRENT_ARCHITECTURE.md) — Implemented packages, flows, and benchmarks
- [COMPATIBILITY_MATRIX.md](./docs/COMPATIBILITY_MATRIX.md) — Verified versions tested locally
- [IMPLEMENTATION_ROADMAP.md](./docs/IMPLEMENTATION_ROADMAP.md) — Phase 0–6 roadmap and Definition of Done
- [2026-12-31-minecraft-datapack-builder-platform-design.md](./docs/superpowers/specs/2026-12-31-minecraft-datapack-builder-platform-design.md) — Approved master design spec
- [VISUALIZATION_AND_TERRAIN_MATH.md](./docs/VISUALIZATION_AND_TERRAIN_MATH.md) — Headless rendering pipeline and terrain formulas
- [BLUEPRINT_AND_DRAWINGS.md](./docs/BLUEPRINT_AND_DRAWINGS.md) — 4-tier `MBP`, `JigsawAssembly`, and CAD SVG drawings
- [PLACEMENT_EVALUATION_AND_OCCLUSION.md](./docs/PLACEMENT_EVALUATION_AND_OCCLUSION.md) — 3-step placement evaluation and 6 terrain-occlusion mitigation modes
- [MCP_TOOLS_AND_BUILDING_OPS.md](./docs/MCP_TOOLS_AND_BUILDING_OPS.md) — Consolidated MCP tool surface and building operation extensions
- [ARCHITECTURAL_COMPONENTS.md](./docs/ARCHITECTURAL_COMPONENTS.md) — Hybrid parametric component kernel and 8-transform QA
- [BUILDER_INTELLIGENCE_AND_REFERENCE_PIPELINE.md](./docs/BUILDER_INTELLIGENCE_AND_REFERENCE_PIPELINE.md) — Heuristics, 26.2 physics, fix hints, and Reference Image pipeline
- [BUILDER_WORKSPACE_UI.md](./docs/BUILDER_WORKSPACE_UI.md) — Local Web CAD Studio specification
