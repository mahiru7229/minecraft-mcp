---
document_id: current_architecture
title: Current Architecture
version: 1.0.0
status: active
category: reference
last_updated: 2026-12-31
---

# Current Architecture

## 1. Purpose and Scope

This document describes the implemented architecture of the clean-room Minecraft Java `26.2` Datapack Builder MCP platform in this repository.

## 2. Implemented Monorepo Structure

| Path | Language / Runtime | Responsibility |
|---|---|---|
| `schemas/` | JSON Schema Draft 2020-12 | 7 shared schemas (`mbp-v1`, `jigsaw-assembly-v1`, `bridge-rpc-v1`, `validation-report-v1`, `operation-event-v1`, `component-v1`, `reference-brief-v1`) |
| `packages/core/mcbuilder_core/` | Python | Canonical coordinate/rotation/mirror math, 8-transform `BlockState` (including Jigsaw `orientation`), dense/sparse `VoxelVolume` (`UNLOADED != AIR != STRUCTURE_VOID`), 5-state `VerificationState`, `DualOutput`, `WorldAdapter`, `EventBus`, and path-allowlist security |
| `packages/engine/mcbuilder_engine/` | Python | Domain engines: `sandbox`, `visualization`, `spatial`, `terrain`, `environment`, `materials`, `blueprint`, `placement`, `building`, `components`, `history`, `validation`, `reference`, `dependency`, `repair` |
| `packages/mcp-server/mcbuilder_mcp/` | Python | Persistent local FastAPI daemon (`mcbuilder daemon`), WebSocket `/ws/events`, REST API, consolidated MCP server (35 tools including `sandbox_lifecycle`, 3 static resources, 1 resource template), and `mcbuilder` CLI |
| `packages/fabric-bridge/` | Java 25 / Fabric Dedicated Server `26.2` | Server-side mod (`mcbuilder_bridge`) exposing bearer-authenticated loopback JSON-RPC (`http://127.0.0.1:<port>/rpc`) directly against Minecraft `26.2` server internals |
| `packages/workspace-ui/` | React + Vite + Tailwind + Three.js | Optional decoupled Local Web CAD Studio with live CLI/MCP stream, 2D SVG/PNG viewer, and interactive 3D voxel canvas |
| `tests/` | Python (`pytest`) | Unit, integration, benchmark, and live headless Minecraft `26.2` E2E test suites |

## 3. Data and Control Flow

1. **AI Agent ↔ MCP Server:** Attaches over thin `stdio` (`mcbuilder mcp`) or loopback HTTP (`/mcp-server`). Exposes 35 tools annotated with `read_only_hint`, `destructive_hint`, and `idempotent_hint`. Supports `--java`/`MCBUILDER_JAVA`, `--sandbox-dir`/`MCBUILDER_SANDBOX_DIR`, `--bridge-jar`/`MCBUILDER_BRIDGE_JAR`, `--artifacts-dir`/`MCBUILDER_ARTIFACTS_DIR`, and `--texture-jar`/`MCBUILDER_TEXTURE_JAR`.
2. **On-Demand Sandbox Lifecycle & Registry Cache:** Starts immediately with `MockWorldAdapter` (reading `<sandbox_dir>/registry_cache_26.2.json` if present). `sandbox_lifecycle(action="start"|"restart"|"stop"|"status", ...)` boots/restarts the headless Fabric `26.2` JVM on demand, mounts allowlisted datapack directories, caches the full live block/biome registry offline, and stops cleanly on `stop` or process exit (`atexit`).
2. **Event Bus ↔ Workspace UI:** Every tool call emits `OperationEvent` records streamed over WebSocket `/ws/events`. Operators can toggle `Follow AI`, `Pause AI`, `Resume`, or `Cancel` at step boundaries without blocking MCP calls indefinitely.
3. **Domain Engines ↔ `WorldAdapter`:** `MockWorldAdapter` serves deterministic fast unit tests; `FabricWorldAdapter` talks over loopback HTTP JSON-RPC (`Authorization: Bearer <token>`) to the Fabric `26.2` dedicated server managed by `SandboxServerManager`.
4. **Chunk Safety:** Read-only region reads (`world_read_region`) use `cache.getChunkNow(...)` and return `unloaded` placeholders without generating chunks. Explicit bounded chunk generation happens ONLY via `sandbox_ensure_chunks` (`level.setChunkForced(cx, cz, true)` + `ChunkStatus.FULL`).
5. **Clean-Room Assets:** Zero Mojang JARs, textures, or vanilla `.nbt` files are stored in the repository. `SandboxServerManager` downloads Fabric server launcher and Fabric API into gitignored `.runtime/sandbox/` at runtime.

## 4. Measured Size-Envelope Benchmarks

Measured via `tests/e2e/test_live_mc262.py::test_size_envelope_benchmarks`:

| Envelope | Dimensions | Storage | Blocks Placed | Elapsed (ms) |
|---|---|---|---|---|
| Small | `24 × 24 × 24` | `dense` | `968` | `0.49` |
| Medium | `64 × 64 × 64` | `dense` | `7,688` | `2.21` |
| Large | `96 × 96 × 96` | `sparse` (`16³` chunks) | `17,672` | `20.58` |

## 5. Change History

| Version | Date | Status | Summary |
|---|---|---|---|
| 1.0.0 | 2026-12-31 | active | Initial active architecture document matching implemented Phases 0–6. |
| 1.1.0 | 2026-12-31 | active | Added on-demand `sandbox_lifecycle` (35 tools), external runtime CLI/env options, local client JAR average color extraction with biome tint/fallbacks, offline `26.2` registry cache, and `max_y`/`min_y` cutaway support on `render_view_set`. |
