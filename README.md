# Minecraft 26.2+ Datapack Builder MCP Platform

Clean-room, client-free, AI-native platform for designing, compiling, inspecting, testing, and verifying **Minecraft Java `26.2`** Structure/Jigsaw Datapacks.

## Clean-Room Boundary

- This repository contains **zero** Mojang source code, server JARs, vanilla `.nbt` structures, or Mojang textures.
- Default headless renders use an internal synthetic material color palette. Optional local texture archive loading requires an explicit user-supplied path inside configured allowed roots.
- `SandboxServerManager` downloads Fabric server launcher (`2.0.1`) and Fabric API (`0.161.2+26.2`) into gitignored `.runtime/sandbox/` strictly at runtime.

## Quickstart

### 1. Python Environment

```powershell
uv sync --extra dev
uv run pytest -v -m "not live_mc"
```

### 2. Build Fabric `26.2` Dedicated Server Bridge

Requires OpenJDK 25 and Gradle `9.9.4`:

```powershell
gradle -p packages\fabric-bridge build --no-daemon
```

Output jar: `packages/fabric-bridge/build/libs/mcbuilder-bridge-0.1.0.jar`.

### 3. Run Live Headless Minecraft `26.2` E2E Test

```powershell
uv run pytest tests/e2e/test_live_mc262.py -m live_mc -s -v
```

### 4. Start Persistent Daemon, MCP Server, or Workspace UI

```powershell
# Persistent loopback daemon (http://127.0.0.1:8765 + ws://127.0.0.1:8765/ws/events)
uv run mcbuilder daemon --host 127.0.0.1 --port 8765

# Thin stdio MCP server targeting an external datapack workspace without polluting it with .runtime/
uv run mcbuilder mcp `
  --workspace D:\WORKBASE\minecraft-datapacks `
  --artifacts-dir D:\WORKBASE\minecraft-mcp\.runtime\artifacts `
  --sandbox-dir D:\WORKBASE\minecraft-mcp\.runtime\sandbox `
  --java D:\mcw-launcher-windows-x64\runtimes\java-25\bin\java.exe `
  --texture-jar D:\mcw-launcher-windows-x64\cache\versions\26.2\26.2.jar

# Optional decoupled Local Web CAD Studio
npm --prefix packages\workspace-ui install
npm --prefix packages\workspace-ui run build
npm --prefix packages\workspace-ui run dev
```

Runtime flags also accept environment variables: `MCBUILDER_JAVA`, `MCBUILDER_SANDBOX_DIR`, `MCBUILDER_BRIDGE_JAR`, `MCBUILDER_ARTIFACTS_DIR`, and `MCBUILDER_TEXTURE_JAR`.
In `mcp` mode, startup uses `MockWorldAdapter` immediately (loading `<sandbox_dir>/registry_cache_26.2.json` when available) and the `sandbox_lifecycle` tool starts/restarts/stops the live Fabric `26.2` JVM on demand with automatic `atexit` cleanup.
`render_view_set` accepts optional `max_y` / `min_y` parameters for cutaway roof/interior inspection.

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
