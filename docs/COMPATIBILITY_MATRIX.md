---
document_id: compatibility_matrix
title: Verified Compatibility Matrix
version: 1.2.0
status: active
category: reference
last_updated: 2027-01-01
---

# Verified Compatibility Matrix

## 1. Purpose and Scope

This document records ONLY versions actually built and tested in this workspace. Untested versions are NOT claimed as supported.

## 2. Tested Stack Matrix

| Component | Tested Version | Verification Evidence |
|---|---|---|
| Operating System | Windows (PowerShell 5.1) | All commands, builds, and tests executed locally |
| Minecraft Java Edition `26.2` | `26.2` (Data Version `4903`, Server Data Pack Format `107.1`, NBT palette `Name`/`Properties`) | Live headless Fabric E2E (`tests/e2e/test_live_mc262.py::test_live_minecraft_26_2_e2e`) passed: `1,196` blocks, `66` biomes, `ashen:watchtower` loaded, `locate` OK (`distance_blocks: 0` & `217`), `placement_test_in_sandbox` `STRUCTURE_INTACT: 417`, `CONFLICT_OR_EXPOSED: 0`, `verified=True`, rollback diff `0`, exported `ashen_watchtower_26.2.zip` |
| Minecraft Java Edition `26.4.1` | `26.4.1` (Data Version `5141`, Server Data Pack Format `129.0`, NBT palette `id`/`properties`) | Live headless Fabric E2E (`tests/e2e/test_live_mc262.py::test_live_minecraft_26_4_1_e2e` and `test_live_mc_26_4_1_veilbound_workflow`) passed: `1,311` blocks, `68` biomes, `52` structures, `163` entities, `1,686` items, `43` enchantments, `2,049` sounds, `128` particles, `1,473` loot tables, `#minecraft:in_enchanting_table` (`36` entries); `ashen:watchtower` loaded, `locate` OK (`distance_blocks: 0` & `217`), `placement_test_in_sandbox` `STRUCTURE_INTACT: 417`, `CONFLICT_OR_EXPOSED: 0`, `verified=True`, rollback diff `0`, exported `ashen_watchtower_26.4.1.zip`; multi-pack load (`2` packs), `RegistryDataLoader` codec error extraction (`veilbound_test:broken_codec` / `Not a json array: "not_a_list"`), custom dimension `veilbound_test:sky_realm` (`minecraft:ice_caves: 169`, 2D biome map PNG, cutaway `render_views`), `sandbox_run_command` (`function veilbound_test:setup_arena`, `ok=True`, `20` ticks, `mspt_avg_ms=5.354`, `tps_avg=20.0`), `sandbox_inspect_entities` (`vb_trader`, `glowing` duration `580`, `scoreboard.vb_ai=42`, `offers`), and `registry_cache_26.4.1.json` persistence verified; client JAR palette smoke test loaded `1,321` texture colors |
| Java Runtime | OpenJDK `25.0.4.1` LTS (Temurin) | Built `mcbuilder-bridge-0.1.0.jar` and ran headless MC `26.2` and `26.4.1` servers |
| Fabric Loader | `0.20.1` | Loaded `mcbuilder_bridge` (`>=26.2 <=26.4.1`) on MC `26.2` and `26.4.1` |
| Fabric API | `0.161.2+26.2` (for `26.2`), `0.170.1+26.4.1` (for `26.4.1`) | Compiled and ran live server lifecycle hooks on both targets |
| Fabric Loom | `1.20.2` (unobfuscated `net.fabricmc.fabric-loom`) | `gradle build` succeeded |
| Fabric Installer (runtime server launcher) | `2.0.1` | Bootstrapped `.runtime/sandbox/mc-26.2/` and `.runtime/sandbox/mc-26.4.1/` |
| Gradle | `9.9.4` | Built `packages/fabric-bridge` |
| Python | `3.14.8` (managed with `uv`) | `59/59` non-live pytest tests + `3/3` live Fabric E2E tests (`26.2`, `26.4.1`, and `26.4.1` Veilbound workflow) passed |
| MCP Python SDK | `mcp 2.4.1` (`MCPServer` + `ToolAnnotations`) | Registered and listed 37 tools and versioned `mc://registry/...` resources |
| Key Python Packages | `numpy 2.6.0`, `pillow 13.0.0`, `pydantic 2.14.4`, `nbtlib 2.0.4`, `fastapi 0.170.8`, `uvicorn 0.58.0`, `websockets 17.4`, `httpx 0.29.0`, `jsonschema 4.26.0`, `pytest 9.2.0` | Installed via `uv sync --extra dev` and verified via pytest |
| Node.js / npm | Node `v26.13.1`, npm `11.20.0` | Installed 144 packages and built `packages/workspace-ui` |
| Workspace UI Stack | React `18.3.1`, Vite `6.4.6`, Tailwind CSS `3.4.16`, Three.js `0.171.0`, `lucide-react 0.468.0`, TypeScript `5.7.2` | `tsc && vite build` succeeded in `8.73s` |
| Blueprint Schema (`MBP`) | `1.0.0` | Validated by `schemas/mbp-v1.schema.json` and 2-way `.nbt` round-trip tests (`Name`/`Properties` and `id`/`properties`) |

## 3. Known Untested / Deferred Targets

- Minecraft `26.3` (`DV 5023`, `pack_format 121.0`, `Fabric API 0.170.0+26.3`) and `26.4` (`DV 5136`, `pack_format 129.0`, `Fabric API 0.169.4+26.4`): profile-configured in `packages/core/mcbuilder_core/versions.py` (`id`/`properties` schema inspected from local `26.3` JAR), NOT live-server E2E tested in this workspace.
- Minecraft `26.1.x`: NOT tested in this workspace.
- Paper / Purpur plugin bridge: NOT implemented (reserved for V2+).
- Linux and macOS host execution: NOT tested in this workspace.
- Dedicated `predicate` and `advancement` schema validators, and Resource Pack (`104.0`/Vulkan) / SMP `.zip` packaging: out of scope for MCP (deferred or handled in the datapack repository). Note: `mcfunction` execution, tick/MSPT simulation, entity inspection, and `loot_table` `RegistryDataLoader` codec error extraction ARE live-verified on `26.4.1`.

## 4. Change History

| Version | Date | Status | Summary |
|---|---|---|---|
| 1.2.0 | 2027-01-01 | active | Live-verified Veilbound `26.4.1` capabilities (`test_live_mc_26_4_1_veilbound_workflow`, `3/3` live E2E, `59/59` non-live pytest, `37` MCP tools): multi-pack loading, `RegistryDataLoader` codec error parsing, custom dimension (`veilbound_test:sky_realm`) with 2D biome map and cutaway render, `sandbox_run_command` tick/MSPT/TPS runner (`/function` callback handling), `sandbox_inspect_entities` (with `areEntitiesLoaded` wait in `sandbox_ensure_chunks`), and expanded `26.4.1` registry cache (`entities`, `items`, `enchantments`, `sounds`, `particles`, `loot_tables`, `tags`). |
| 1.1.0 | 2027-01-01 | active | Added and live-verified Minecraft `26.4.1` (`DV 5141`, `pack_format 129.0`, `id`/`properties` NBT palette) alongside `26.2` (`DV 4903`, `pack_format 107.1`, `Name`/`Properties`) using a single cross-version `mcbuilder-bridge-0.1.0.jar`. Removed deprecated `Commands.getDispatcher()` call. Marked `26.3` and `26.4` as profile-configured but not live-tested. |
| 1.0.0 | 2026-12-31 | active | Recorded exact verified versions from local builds and live Minecraft `26.2` E2E run. |
