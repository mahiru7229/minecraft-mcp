---
document_id: compatibility_matrix
title: Verified Compatibility Matrix
version: 1.0.0
status: active
category: reference
last_updated: 2026-12-31
---

# Verified Compatibility Matrix

## 1. Purpose and Scope

This document records ONLY versions actually built and tested in this workspace. Untested versions are NOT claimed as supported.

## 2. Tested Stack Matrix

| Component | Tested Version | Verification Evidence |
|---|---|---|
| Operating System | Windows (PowerShell 5.1) | All commands, builds, and tests executed locally |
| Minecraft Java Edition | `26.2` (Data Version `4903`, Server Data Pack Format `107.1`) | Live headless Fabric server E2E test (`tests/e2e/test_live_mc262.py`) passed; custom `ashen:watchtower` loaded into `Registries.STRUCTURE`, `/place structure` succeeded (`result_code: 1`), live snapshot rollback diff = `0` |
| Java Runtime | OpenJDK `25.0.4.1` LTS (Temurin) | Built `mcbuilder-bridge-0.1.0.jar` and ran headless MC `26.2` server |
| Fabric Loader | `0.20.1` | Loaded `mcbuilder_bridge` on MC `26.2` |
| Fabric API | `0.161.2+26.2` | Compiled and ran live server lifecycle hooks |
| Fabric Loom | `1.20.2` (unobfuscated `net.fabricmc.fabric-loom`) | `gradle build` succeeded |
| Fabric Installer (runtime server launcher) | `2.0.1` | Bootstrapped `.runtime/sandbox/fabric-server-launch.jar` |
| Gradle | `9.9.4` | Built `packages/fabric-bridge` |
| Python | `3.14.8` (managed with `uv`) | `33/33` non-live pytest tests + `1/1` live MC `26.2` E2E test passed |
| MCP Python SDK | `mcp 2.4.1` (`MCPServer` + `ToolAnnotations`) | Registered and listed 34 tools and 3 static resources |
| Key Python Packages | `numpy 2.6.0`, `pillow 13.0.0`, `pydantic 2.14.4`, `nbtlib 2.0.4`, `fastapi 0.170.8`, `uvicorn 0.58.0`, `websockets 17.4`, `httpx 0.29.0`, `jsonschema 4.26.0`, `pytest 9.2.0` | Installed via `uv sync --extra dev` and verified via pytest |
| Node.js / npm | Node `v26.13.1`, npm `11.20.0` | Installed 144 packages and built `packages/workspace-ui` |
| Workspace UI Stack | React `18.3.1`, Vite `6.4.6`, Tailwind CSS `3.4.16`, Three.js `0.171.0`, `lucide-react 0.468.0`, TypeScript `5.7.2` | `tsc && vite build` succeeded in `5.17s` |
| Blueprint Schema (`MBP`) | `1.0.0` | Validated by `schemas/mbp-v1.schema.json` and 2-way `.nbt` round-trip tests |

## 3. Known Untested / Deferred Targets

- Minecraft `26.1.x`, `26.3`, and `26.4.x`: NOT tested in this workspace.
- Paper / Purpur plugin bridge: NOT implemented (reserved for V2+).
- Linux and macOS host execution: NOT tested in this workspace.
- Gameplay datapack runtime execution (`mcfunction`, `predicate`, `loot_table`, `advancement`): deferred to V2+.

## 4. Change History

| Version | Date | Status | Summary |
|---|---|---|---|
| 1.0.0 | 2026-12-31 | active | Recorded exact verified versions from local builds and live Minecraft `26.2` E2E run. |
