"""HTTP JSON-RPC client adapter talking to the Fabric 26.2 Dedicated Server Bridge."""

from __future__ import annotations

from typing import Any

import httpx

from mcbuilder_core.coords import BoundingBox
from mcbuilder_core.voxel import AIR_ID, BlockEntityRecord, EntityRecord, STRUCTURE_VOID_ID, UNLOADED_ID, VoxelCellKind, VoxelVolume


class FabricBridgeError(RuntimeError):
    """Raised when the Fabric loopback bridge returns an RPC error."""


class FabricWorldAdapter:
    """WorldAdapter implementation communicating with packages/fabric-bridge over loopback JSON-RPC."""

    def __init__(self, host: str = "127.0.0.1", port: int = 18765, token: str = "", timeout: float = 45.0) -> None:
        self.base_url = f"http://{host}:{port}"
        self.token = token
        self.timeout = timeout
        self._req_id = 0

    def _call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self._req_id += 1
        payload = {"jsonrpc": "2.0", "id": self._req_id, "method": method, "params": params or {}}
        headers = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(f"{self.base_url}/rpc", json=payload, headers=headers)
        data = resp.json()
        if "error" in data:
            raise FabricBridgeError(f"{method} failed: {data['error'].get('message')}")
        return data.get("result", {})

    def health(self) -> dict[str, Any]:
        return self._call("health")

    def server_status(self) -> dict[str, Any]:
        return self._call("server_status")

    def registry_query(self, category: str = "summary", query: str = "", limit: int = 2000) -> dict[str, Any]:
        return self._call("registry_query", {"category": category, "query": query, "limit": limit})

    def datapack_validate(self, pack_path: str) -> dict[str, Any]:
        return self._call("datapack_validate", {"pack_path": pack_path})

    def sandbox_ensure_chunks(self, bounds: BoundingBox, dimension: str = "minecraft:overworld") -> dict[str, Any]:
        return self._call(
            "sandbox_ensure_chunks",
            {"dimension": dimension, "x1": bounds.x1, "z1": bounds.z1, "x2": bounds.x2, "z2": bounds.z2},
        )

    def read_region(
        self,
        bounds: BoundingBox,
        dimension: str = "minecraft:overworld",
        include_light: bool = True,
        include_biomes: bool = True,
        include_entities: bool = True,
        heightmaps: bool = True,
    ) -> tuple[VoxelVolume, dict[str, Any]]:
        raw = self._call(
            "world_read_region",
            {
                "dimension": dimension,
                "x1": bounds.x1,
                "y1": bounds.y1,
                "z1": bounds.z1,
                "x2": bounds.x2,
                "y2": bounds.y2,
                "z2": bounds.z2,
                "include_light": include_light,
                "include_biomes": include_biomes,
                "include_entities": include_entities,
                "heightmaps": heightmaps,
            },
        )
        w, h, d = raw["width"], raw["height"], raw["depth"]
        vol = VoxelVolume(w, h, d, origin=(raw["origin_x"], raw["origin_y"], raw["origin_z"]), default_fill=VoxelCellKind.UNLOADED)
        palette: list[str] = raw["palette"]
        cells: list[int] = raw["cells"]
        light: list[int] | None = raw.get("light")
        biomes: list[str] | None = raw.get("biomes")

        idx = 0
        for ly in range(h):
            for lz in range(d):
                for lx in range(w):
                    c = cells[idx]
                    if c == -1:
                        vol.set_unloaded_local(lx, ly, lz)
                    elif c == 0:
                        vol.set_index_local(lx, ly, lz, AIR_ID)
                    elif c == 1:
                        vol.set_index_local(lx, ly, lz, STRUCTURE_VOID_ID)
                    else:
                        vol.set_local(lx, ly, lz, palette[c])
                    if light is not None:
                        bl, sl = light[idx * 2], light[idx * 2 + 1]
                        if bl >= 0:
                            vol.block_light[(lx, ly, lz)] = bl
                        if sl >= 0:
                            vol.sky_light[(lx, ly, lz)] = sl
                    if biomes is not None and biomes[idx] != "unloaded":
                        vol.biomes[(lx, ly, lz)] = biomes[idx]
                    idx += 1

        for be in raw.get("block_entities", []):
            pos = (be["lx"], be["ly"], be["lz"])
            vol.block_entities[pos] = BlockEntityRecord(pos=pos, id=be["id"], data=be.get("data", {}))
        for ent in raw.get("entities", []):
            vol.entities.append(
                EntityRecord(
                    pos=(ent["x"], ent["y"], ent["z"]),
                    id=ent["id"],
                    rotation=(ent.get("yaw", 0.0), ent.get("pitch", 0.0)),
                )
            )
        meta = {
            "dimension": raw.get("dimension", dimension),
            "unloaded_columns": raw.get("unloaded_columns", 0),
            "heightmaps": raw.get("heightmaps"),
        }
        return vol, meta

    def place_blocks(
        self,
        volume: VoxelVolume,
        dimension: str = "minecraft:overworld",
        include_air: bool = True,
    ) -> dict[str, Any]:
        blocks: list[dict[str, Any]] = []
        for lx, ly, lz, bs in volume.iter_explicit_cells(include_air=include_air):
            if bs.is_structure_void:
                continue
            blocks.append(
                {
                    "x": volume.origin.x + lx,
                    "y": volume.origin.y + ly,
                    "z": volume.origin.z + lz,
                    "state": str(bs),
                }
            )
        return self._call("world_place_blocks", {"dimension": dimension, "blocks": blocks})

    def place_structure(
        self,
        structure_id: str,
        x: int,
        y: int,
        z: int,
        rotation: str = "NONE",
        mirror: str = "NONE",
        dimension: str = "minecraft:overworld",
    ) -> dict[str, Any]:
        return self._call(
            "world_place_structure",
            {"structure_id": structure_id, "x": x, "y": y, "z": z, "rotation": rotation, "mirror": mirror, "dimension": dimension},
        )

    def place_jigsaw(
        self,
        pool_id: str,
        target: str,
        max_depth: int,
        x: int,
        y: int,
        z: int,
        dimension: str = "minecraft:overworld",
    ) -> dict[str, Any]:
        return self._call(
            "world_place_jigsaw",
            {"pool_id": pool_id, "target": target, "max_depth": max_depth, "x": x, "y": y, "z": z, "dimension": dimension},
        )

    def locate(
        self,
        kind: str,
        target_id: str,
        x: int | None = None,
        y: int | None = None,
        z: int | None = None,
        dimension: str = "minecraft:overworld",
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"kind": kind, "target_id": target_id, "dimension": dimension}
        if x is not None and z is not None:
            params["x"] = x
            params["y"] = 64 if y is None else y
            params["z"] = z
        return self._call("world_locate", params)

    def run_command(self, command: str, dimension: str = "minecraft:overworld") -> dict[str, Any]:
        return self._call("run_command", {"command": command, "dimension": dimension})

    def run_commands(
        self,
        commands: list[str],
        tick_steps: int = 0,
        dimension: str = "minecraft:overworld",
    ) -> dict[str, Any]:
        return self._call(
            "sandbox_run_commands",
            {"commands": commands, "tick_steps": tick_steps, "dimension": dimension},
        )

    def inspect_entities(
        self,
        dimension: str = "minecraft:overworld",
        center: tuple[float, float, float] = (0.0, 64.0, 0.0),
        radius: float = 32.0,
        limit: int = 200,
    ) -> dict[str, Any]:
        return self._call(
            "sandbox_inspect_entities",
            {
                "dimension": dimension,
                "center": [float(center[0]), float(center[1]), float(center[2])],
                "radius": float(radius),
                "limit": int(limit),
            },
        )
