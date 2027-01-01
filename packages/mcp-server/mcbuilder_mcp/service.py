"""Shared stateful orchestrator backing MCP tools, persistent daemon, CLI, and EventBus."""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

LOGGER = logging.getLogger(__name__)

from mcbuilder_core.coords import BoundingBox, Rotation
from mcbuilder_core.event_bus import EventBus
from mcbuilder_core.models import (
    DualOutput,
    OperationEvent,
    OperationStatus,
    Provenance,
    VerificationState,
    WorldAdapter,
)
from mcbuilder_core.security import resolve_allowed_path
from mcbuilder_core.versions import (
    DEFAULT_MC_VERSION,
    detect_version_from_jar,
    get_version_profile,
    list_supported_versions,
    resolve_client_jar_path,
)
from mcbuilder_core.voxel import VoxelVolume
from mcbuilder_engine.blueprint.compiler import compile_datapack, decompile_nbt_to_mbp
from mcbuilder_engine.blueprint.drawings import generate_drawing_set
from mcbuilder_engine.blueprint.jigsaw import test_jigsaw_four_rotations, validate_jigsaw_assembly
from mcbuilder_engine.blueprint.model import BlueprintMBP, JigsawAssembly
from mcbuilder_engine.building.ops import build_apply_ops
from mcbuilder_engine.components.library import build_kernel_registry, inspect_component, validate_component_8_transforms
from mcbuilder_engine.dependency.graph import BuildDependencyGraph
from mcbuilder_engine.environment.analysis import inspect_biomes_at_y, inspect_lighting, render_biome_map_png, test_structure_in_biome
from mcbuilder_engine.history.store import HistoryStore, compute_build_diff
from mcbuilder_engine.materials.catalog import MaterialCatalog
from mcbuilder_engine.placement.evaluator import evaluate_placement_dry_run, placement_test_in_sandbox
from mcbuilder_engine.reference.pipeline import ReferenceBrief, compose_side_by_side_comparison, generate_draft_mbp_from_brief, match_semantic_materials
from mcbuilder_engine.repair.loop import run_bounded_auto_repair
from mcbuilder_engine.sandbox.mock_adapter import DEFAULT_BLOCK_REGISTRY, MockWorldAdapter, save_registry_cache
from mcbuilder_engine.sandbox.server_manager import SandboxServerManager
from mcbuilder_engine.spatial.analysis import (
    check_alignment,
    check_collision,
    check_connectivity,
    detect_symmetry,
    get_bounding_box,
    inspect_spatial_relationship,
    measure_distance,
    measure_volume,
)
from mcbuilder_engine.terrain.analysis import (
    analyze_terrain_summary,
    compute_terrain_profile,
    extract_height_matrix,
    preview_terrain_modification,
)
from mcbuilder_engine.terrain.maps import render_contour_svg, render_heightmap_png, render_profile_png, render_slope_heatmap_png
from mcbuilder_engine.validation.suite import export_verified_datapack, run_validation_suites
from mcbuilder_engine.visualization.mesh import export_face_culled_mesh
from mcbuilder_engine.visualization.occlusion import analyze_occlusion
from mcbuilder_engine.visualization.palette import load_local_jar_average_colors
from mcbuilder_engine.visualization.renderer3d import CameraSpec, render_exploded_floors, render_volume
from mcbuilder_engine.visualization.sections import render_cross_section, render_floor_slice_svg


PACKAGE_REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_BRIDGE_FILENAME = "mcbuilder-bridge-0.1.0.jar"


def _resolve_default_bridge_jar(sandbox_dir: Path) -> Path:
    built = PACKAGE_REPO_ROOT / "packages" / "fabric-bridge" / "build" / "libs" / DEFAULT_BRIDGE_FILENAME
    if built.is_file():
        return built
    return sandbox_dir / "mods" / DEFAULT_BRIDGE_FILENAME


class BuilderService:
    """Single domain coordinator used by daemon, MCP tools, and CLI."""

    def __init__(
        self,
        workspace_root: Path,
        adapter: WorldAdapter | None = None,
        artifacts_dir: Path | None = None,
        sandbox_dir: Path | None = None,
        bridge_jar: Path | None = None,
        java_bin: str = "java",
        texture_jar: Path | None = None,
        mc_version: str | None = None,
    ) -> None:
        self.workspace_root = workspace_root.resolve()
        self.sandbox_dir = (sandbox_dir or (PACKAGE_REPO_ROOT / ".runtime" / "sandbox")).resolve()
        self.artifacts_dir = (artifacts_dir or (PACKAGE_REPO_ROOT / ".runtime" / "artifacts")).resolve()
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        self.bridge_jar = (bridge_jar or _resolve_default_bridge_jar(self.sandbox_dir)).resolve()
        self.java_bin = java_bin or "java"
        self.texture_jar = resolve_client_jar_path(texture_jar) if texture_jar is not None else None
        detected_ver = detect_version_from_jar(self.texture_jar) if self.texture_jar is not None else None
        if mc_version is not None and str(mc_version).strip():
            self.version_profile = get_version_profile(mc_version)
        elif detected_ver is not None:
            try:
                self.version_profile = get_version_profile(detected_ver)
            except ValueError:
                self.version_profile = get_version_profile(DEFAULT_MC_VERSION)
        else:
            self.version_profile = get_version_profile(DEFAULT_MC_VERSION)
        self.mc_version = self.version_profile.mc_version
        self.registry_cache_path = self.sandbox_dir / f"registry_cache_{self.mc_version}.json"
        self.allowed_roots = [self.workspace_root, self.artifacts_dir, self.sandbox_dir]
        self.adapter: WorldAdapter = (
            adapter
            if adapter is not None
            else MockWorldAdapter(
                mc_version=self.mc_version,
                registry_cache_path=self.registry_cache_path,
            )
        )
        self.server_manager: SandboxServerManager | None = None
        self.event_bus = EventBus()
        self.history = HistoryStore()
        self.blueprints: dict[str, BlueprintMBP] = {}
        self.assemblies: dict[str, JigsawAssembly] = {}
        self.volumes: dict[str, VoxelVolume] = {}
        self.components = build_kernel_registry()
        self.active_blueprint_id: str | None = None
        self.active_camera: dict[str, Any] = {"view": "iso_se", "yaw_deg": 45.0, "pitch_deg": 35.264}
        self.latest_diagnostics: list[dict[str, Any]] = []
        self._catalog_cache: MaterialCatalog | None = None
        self._texture_palette_cache: dict[str, tuple[int, int, int]] | None = None

    @property
    def texture_palette(self) -> dict[str, tuple[int, int, int]] | None:
        if self._texture_palette_cache is None and self.texture_jar is not None:
            # Read-only allowlist scoped strictly to the user-supplied JAR file parent
            self._texture_palette_cache = load_local_jar_average_colors(self.texture_jar, [self.texture_jar.parent])
        return self._texture_palette_cache

    def _ensure_server_manager(self, seed: int | None = None, level_type: str | None = None) -> SandboxServerManager:
        if self.server_manager is None or self.server_manager.mc_version != self.mc_version:
            self.server_manager = SandboxServerManager(
                runtime_dir=self.sandbox_dir,
                bridge_jar=self.bridge_jar,
                seed=seed if seed is not None else 4209,
                level_type=level_type or "minecraft:normal",
                java_bin=self.java_bin,
                mc_version=self.mc_version,
            )
        return self.server_manager

    def _cache_live_registry(self) -> dict[str, Any]:
        blocks_resp = self.adapter.registry_query(category="blocks", query="")
        biomes_resp = self.adapter.registry_query(category="biomes", query="")
        status = self.adapter.server_status()
        blocks = blocks_resp.get("items") or []
        biomes = biomes_resp.get("items") or []
        extras: dict[str, Any] = {}
        for cat in ("entities", "items", "enchantments", "sounds", "particles"):
            try:
                extras[cat] = self.adapter.registry_query(category=cat, query="").get("items") or []
            except Exception:
                extras[cat] = None
        if blocks:
            save_registry_cache(
                self.registry_cache_path,
                blocks=blocks,
                biomes=biomes,
                mc_version=str(blocks_resp.get("mc_version", self.mc_version)),
                pack_format=str(blocks_resp.get("pack_format", self.version_profile.pack_format)),
                data_version=int(status.get("data_version", self.version_profile.data_version)),
                entities=extras["entities"],
                items=extras["items"],
                enchantments=extras["enchantments"],
                sounds=extras["sounds"],
                particles=extras["particles"],
            )
        return {
            "blocks_cached": len(blocks),
            "biomes_cached": len(biomes),
            "entities_cached": len(extras["entities"] or []),
            "items_cached": len(extras["items"] or []),
            "enchantments_cached": len(extras["enchantments"] or []),
            "cache_path": str(self.registry_cache_path),
        }

    def expand_datapack_paths(self, raw_paths: list[str] | None) -> list[Path]:
        """Resolve single datapacks, container folders holding multiple packs, and globs safely."""
        if not raw_paths:
            return []
        discovered: list[Path] = []
        seen: set[Path] = set()

        def _add(p: Path) -> None:
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                discovered.append(rp)

        for raw in raw_paths:
            if any(ch in raw for ch in ("*", "?", "[")):
                raw_p = Path(raw)
                if raw_p.is_absolute():
                    import glob as _glob
                    matches = [Path(m) for m in sorted(_glob.glob(raw))]
                else:
                    matches = sorted(self.workspace_root.glob(raw))
                for m in matches:
                    safe = resolve_allowed_path(m, self.allowed_roots)
                    if safe.is_dir() and (safe / "pack.mcmeta").is_file():
                        _add(safe)
                continue

            safe = self.safe_path(raw)
            if safe.is_dir() and (safe / "pack.mcmeta").is_file():
                _add(safe)
            elif safe.is_dir():
                children = sorted(c for c in safe.iterdir() if c.is_dir() and (c / "pack.mcmeta").is_file())
                if children:
                    for c in children:
                        _add(c)
                else:
                    _add(safe)
            else:
                _add(safe)
        return discovered

    def sandbox_lifecycle(
        self,
        action: str = "status",
        datapack_paths: list[str] | None = None,
        seed: int | None = None,
        level_type: str | None = None,
        wipe_world: bool = False,
        mc_version: str | None = None,
    ) -> dict[str, Any]:
        """Manage on-demand headless Fabric 26.2-26.4.1 sandbox JVM lifecycle."""
        act = action.lower().strip()
        if act == "status":
            running = bool(self.server_manager and self.server_manager.is_running)
            return {
                "action": "status",
                "running": running,
                "adapter": "fabric" if running else "mock",
                "mc_version": self.mc_version,
                "supported_versions": list_supported_versions(),
                "sandbox_dir": str(self.sandbox_dir),
                "bridge_jar": str(self.bridge_jar),
                "java_bin": self.java_bin,
                "registry_cache_exists": self.registry_cache_path.is_file(),
                "load_errors": self.server_manager.extract_datapack_load_errors() if self.server_manager else [],
                "server": self.adapter.server_status(),
            }

        if act == "stop":
            if self.server_manager is not None:
                self.server_manager.stop()
            self.adapter = MockWorldAdapter(mc_version=self.mc_version, registry_cache_path=self.registry_cache_path)
            self._catalog_cache = None
            return {"action": "stop", "running": False, "adapter": "mock", "mc_version": self.mc_version}

        if act in ("start", "restart"):
            version_changed = False
            if mc_version is not None and str(mc_version).strip():
                target_profile = get_version_profile(mc_version)
                if target_profile.mc_version != self.mc_version:
                    if self.server_manager is not None:
                        self.server_manager.stop()
                        self.server_manager = None
                    self.version_profile = target_profile
                    self.mc_version = target_profile.mc_version
                    self.registry_cache_path = self.sandbox_dir / f"registry_cache_{self.mc_version}.json"
                    version_changed = True
            resolved_packs: list[Path] = self.expand_datapack_paths(datapack_paths)
            mgr = self._ensure_server_manager(seed=seed, level_type=level_type)
            if (
                act == "start"
                and not version_changed
                and mgr.is_running
                and not resolved_packs
                and seed is None
                and level_type is None
                and not wipe_world
            ):
                return {
                    "action": "start",
                    "running": True,
                    "adapter": "fabric",
                    "mc_version": self.mc_version,
                    "already_running": True,
                    "load_errors": mgr.extract_datapack_load_errors(),
                    "server": mgr.adapter.server_status(),
                }
            mgr.restart(new_seed=seed, level_type=level_type, wipe_world=wipe_world, datapack_paths=resolved_packs)
            self.adapter = mgr.adapter
            self._catalog_cache = None
            cache_info = self._cache_live_registry()
            return {
                "action": act,
                "running": True,
                "adapter": "fabric",
                "mc_version": self.mc_version,
                "port": mgr.port,
                "datapacks_installed": [str(p) for p in resolved_packs],
                "load_errors": mgr.extract_datapack_load_errors(),
                "registry_cache": cache_info,
                "server": self.adapter.server_status(),
            }

        raise ValueError(f"Unsupported sandbox_lifecycle action: {action!r}; expected start|stop|restart|status")

    def shutdown(self) -> None:
        """Stop any managed Fabric JVM cleanly on process exit."""
        if self.server_manager is not None:
            try:
                self.server_manager.stop()
            except Exception:
                pass

    @property
    def catalog(self) -> MaterialCatalog:
        if self._catalog_cache is None:
            try:
                reg = self.adapter.registry_query(category="blocks", query="")
                items = reg.get("items") or DEFAULT_BLOCK_REGISTRY
            except Exception:
                items = DEFAULT_BLOCK_REGISTRY
            self._catalog_cache = MaterialCatalog(items)
        return self._catalog_cache

    def _artifact_path(self, name: str) -> Path:
        safe = f"{uuid4().hex[:8]}_{name}"
        return self.artifacts_dir / safe

    async def emit_event(
        self,
        tool: str,
        status: OperationStatus,
        op_id: str,
        summary: str = "",
        duration_ms: float | None = None,
        revision_id: str | None = None,
        verification_state: VerificationState = VerificationState.EXECUTED,
        diff: dict[str, Any] | None = None,
        artifacts: list[dict[str, Any]] | None = None,
    ) -> None:
        await self.event_bus.publish(
            OperationEvent(
                operation_id=op_id,
                tool=tool,
                status=status,
                verification_state=verification_state,
                duration_ms=round(duration_ms, 2) if duration_ms is not None else None,
                revision_id=revision_id,
                summary=summary,
                diff=diff,
                artifacts=artifacts or [],
                camera=self.active_camera,
            )
        )

    async def run_tracked(self, tool: str, fn: Any, summary: str = "") -> dict[str, Any]:
        op_id = f"op-{uuid4().hex[:8]}"
        t0 = time.perf_counter()
        await self.emit_event(tool, OperationStatus.RUNNING, op_id, summary=summary or f"Starting {tool}")
        try:
            chk = await self.event_bus.checkpoint(max_wait_seconds=0.02)
            if chk == "paused":
                await self.emit_event(tool, OperationStatus.PAUSED, op_id, summary="Paused at step boundary")
                return {"paused": True, "operation_id": op_id, "message": "Paused by operator"}
            result = fn()
            dur = (time.perf_counter() - t0) * 1000.0
            rev = result.get("revision_id") if isinstance(result, dict) else None
            arts = result.get("artifacts", []) if isinstance(result, dict) else []
            await self.emit_event(tool, OperationStatus.OK, op_id, summary=summary or f"Completed {tool}", duration_ms=dur, revision_id=rev, verification_state=VerificationState.VALIDATED, artifacts=arts)
            return result
        except Exception as ex:
            dur = (time.perf_counter() - t0) * 1000.0
            LOGGER.exception("MCP tool %s failed (%s)", tool, op_id)
            await self.emit_event(tool, OperationStatus.ERROR, op_id, summary=f"{type(ex).__name__}: {ex}", duration_ms=dur)
            raise

    def get_blueprint_volume(self, blueprint_id: str) -> VoxelVolume:
        if blueprint_id in self.volumes:
            return self.volumes[blueprint_id]
        if blueprint_id not in self.blueprints:
            raise KeyError(f"Unknown blueprint: {blueprint_id}")
        vol = self.blueprints[blueprint_id].compile_volume()
        self.volumes[blueprint_id] = vol
        return vol

    def register_blueprint(self, mbp: BlueprintMBP) -> dict[str, Any]:
        self.blueprints[mbp.id] = mbp
        vol = mbp.compile_volume()
        self.volumes[mbp.id] = vol
        self.active_blueprint_id = mbp.id
        rev = self.history.create_snapshot(f"{mbp.id}_initial", vol, label=f"Registered {mbp.id}", provenance=mbp.provenance)
        return {"blueprint_id": mbp.id, "revision_id": rev.revision_id, "summary": vol.count_summary()}

    def snapshot_state(self) -> dict[str, Any]:
        status = self.adapter.server_status()
        active_bp = None
        if self.active_blueprint_id and self.active_blueprint_id in self.blueprints:
            bp = self.blueprints[self.active_blueprint_id]
            active_bp = {
                "id": bp.id,
                "name": bp.name,
                "bounds": bp.bounds.model_dump(),
                "floors": [f.model_dump() for f in bp.floors],
                "rooms": [r.model_dump() for r in bp.rooms],
                "jigsaw_count": sum(1 for c in bp.connections if c.kind == "jigsaw"),
                "provenance": bp.provenance.value,
            }
        return {
            "server": status,
            "paused": self.event_bus.paused,
            "follow_ai": self.event_bus.follow_ai,
            "active_blueprint": active_bp,
            "blueprints": list(self.blueprints.keys()),
            "assemblies": list(self.assemblies.keys()),
            "snapshots": self.history.list_snapshots(),
            "recent_events": [e.model_dump() for e in self.event_bus.history(50)],
            "active_camera": self.active_camera,
            "diagnostics": self.latest_diagnostics,
        }

    # --- Convenience operations invoked by MCP tools ---
    def render_views(
        self,
        blueprint_id: str | None = None,
        views: list[str] | None = None,
        foliage_strip: bool = False,
        terrain_ghost_opacity: float | None = None,
        max_y: int | None = None,
        min_y: int | None = None,
        dimension: str | None = None,
        region: list[int] | None = None,
    ) -> dict[str, Any]:
        if region is not None:
            if len(region) != 6:
                raise ValueError("region must contain 6 integers: [x1, y1, z1, x2, y2, z2]")
            box = BoundingBox.from_corners((int(region[0]), int(region[1]), int(region[2])), (int(region[3]), int(region[4]), int(region[5])))
            dim = dimension or "minecraft:overworld"
            vol, _ = self.adapter.read_region(box, dimension=dim, include_light=False, include_biomes=False, include_entities=False, heightmaps=False)
            label_id = f"region_{dim.replace(':', '_')}"
            mbp = None
        else:
            if not blueprint_id:
                raise ValueError("Either blueprint_id or region [x1, y1, z1, x2, y2, z2] is required")
            vol = self.get_blueprint_volume(blueprint_id)
            label_id = blueprint_id
            mbp = self.blueprints.get(blueprint_id)

        view_list = views or ["iso_se", "front", "top"]
        clip_min: tuple[int, int, int] | None = None
        clip_max: tuple[int, int, int] | None = None
        if min_y is not None or max_y is not None:
            base_y = vol.origin.y if region is not None else 0
            local_min = 0 if min_y is None else (min_y - base_y)
            local_max = (vol.height - 1) if max_y is None else (max_y - base_y)
            y0 = max(0, min(vol.height - 1, local_min))
            y1 = max(y0, min(vol.height - 1, local_max))
            clip_min = (0, y0, 0)
            clip_max = (vol.width - 1, y1, vol.depth - 1)
        rev_id = f"rev-{uuid4().hex[:8]}"
        artifacts: list[dict[str, Any]] = []
        for v in view_list:
            suffix = f"_y{clip_min[1]}-{clip_max[1]}" if (clip_min and clip_max) else ""
            out_p = self._artifact_path(f"{label_id}_{v}{suffix}.png")
            render_volume(
                vol,
                CameraSpec(
                    view=v,
                    foliage_strip=foliage_strip,
                    terrain_ghost_opacity=terrain_ghost_opacity,
                    clip_min=clip_min,
                    clip_max=clip_max,
                    custom_palette=self.texture_palette,
                ),
                output_path=out_p,
            )
            artifacts.append({"artifact_id": out_p.name, "kind": "png", "label": v, "path": str(out_p), "url": f"/api/artifacts/{out_p.name}"})
        self.active_camera = {"view": view_list[-1], "views": view_list, "min_y": min_y, "max_y": max_y, "dimension": dimension}
        room_boxes = {r.id: BoundingBox(x1=r.bounds["x1"], y1=r.bounds["y1"], z1=r.bounds["z1"], x2=r.bounds["x2"], y2=r.bounds["y2"], z2=r.bounds["z2"]) for r in (mbp.rooms if mbp else [])}
        occ = analyze_occlusion(vol, views=view_list, regions=room_boxes, clip_min=clip_min, clip_max=clip_max)
        return DualOutput(
            revision_id=rev_id,
            data={"occlusion": occ, "cutaway": {"min_y": min_y, "max_y": max_y}, "dimension": dimension, "texture_palette_active": self.texture_palette is not None},
            artifacts=artifacts,
        ).model_dump()

    def mesh_for_blueprint(self, blueprint_id: str, max_y: int | None = None) -> dict[str, Any]:
        vol = self.get_blueprint_volume(blueprint_id)
        return export_face_culled_mesh(vol, max_y=max_y, custom_palette=self.texture_palette)

    def safe_path(self, candidate: str) -> Path:
        p = Path(candidate)
        if not p.is_absolute():
            p = self.workspace_root / p
        return resolve_allowed_path(p, self.allowed_roots)
