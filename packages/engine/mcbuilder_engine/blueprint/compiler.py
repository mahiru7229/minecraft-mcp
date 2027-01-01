"""Two-way Minecraft 26.2 Datapack compiler and decompiler (MBP + JigsawAssembly <-> .nbt/JSON)."""

from __future__ import annotations

import json
import math
from collections import deque
from pathlib import Path
from typing import Any

import nbtlib
from nbtlib import Compound, Double, Float, Int, List, String

from mcbuilder_core.block_state import BlockState
from mcbuilder_core.coords import Facing
from mcbuilder_core.models import Provenance
from mcbuilder_core.versions import DEFAULT_MC_VERSION, get_version_profile
from mcbuilder_core.voxel import AIR_ID, BlockEntityRecord, EntityRecord, STRUCTURE_VOID_ID, VoxelCellKind, VoxelVolume
from mcbuilder_engine.blueprint.model import (
    BlueprintMBP,
    BoundsSpec,
    ConnectionSpec,
    FloorSpec,
    JigsawAssembly,
    JigsawSocketSpec,
    RoomSpec,
)


def parse_pack_format(pack_format: str | int | list[int]) -> list[int] | int:
    if isinstance(pack_format, (int, list)):
        return pack_format
    raw = str(pack_format).strip()
    if "." in raw:
        parts = [int(p) for p in raw.split(".") if p.isdigit()]
        if len(parts) == 2:
            return parts
    if raw.isdigit():
        return int(raw)
    return list(get_version_profile(DEFAULT_MC_VERSION).pack_format_tuple)


def write_structure_nbt(
    volume: VoxelVolume,
    out_path: Path,
    data_version: int | None = None,
    include_air: bool = True,
    mc_version: str | None = None,
) -> Path:
    """Export VoxelVolume to gzipped Minecraft structure .nbt preserving structure_void vs air."""
    eff_dv = data_version if data_version is not None else get_version_profile(mc_version).data_version
    use_lowercase = get_version_profile(mc_version).nbt_palette_lowercase if mc_version is not None else eff_dv >= 5000
    name_key = "id" if use_lowercase else "Name"
    props_key = "properties" if use_lowercase else "Properties"
    palette_entries: list[Compound] = []
    state_to_idx: dict[BlockState, int] = {}

    def get_idx(bs: BlockState) -> int:
        if bs in state_to_idx:
            return state_to_idx[bs]
        entry = Compound({name_key: String(bs.id)})
        if bs.properties:
            entry[props_key] = Compound({k: String(v) for k, v in bs.properties})
        idx = len(palette_entries)
        palette_entries.append(entry)
        state_to_idx[bs] = idx
        return idx

    blocks_list: list[Compound] = []
    for lx, ly, lz, bs in volume.iter_explicit_cells(include_air=include_air):
        blk = Compound(
            {
                "pos": List[Int]([Int(lx), Int(ly), Int(lz)]),
                "state": Int(get_idx(bs)),
            }
        )
        be = volume.block_entities.get((lx, ly, lz))
        if be is not None:
            nbt_data = _py_to_nbt_compound({"id": be.id, **be.data})
            blk["nbt"] = nbt_data
        blocks_list.append(blk)

    entities_list: list[Compound] = []
    for ent in volume.entities:
        entities_list.append(
            Compound(
                {
                    "blockPos": List[Int]([Int(math.floor(ent.pos[0])), Int(math.floor(ent.pos[1])), Int(math.floor(ent.pos[2]))]),
                    "pos": List[Double]([Double(ent.pos[0]), Double(ent.pos[1]), Double(ent.pos[2])]),
                    "nbt": _py_to_nbt_compound(
                        {
                            "id": ent.id,
                            "Rotation": [Float(ent.rotation[0]), Float(ent.rotation[1])],
                            **ent.data,
                        }
                    ),
                }
            )
        )

    root = Compound(
        {
            "DataVersion": Int(eff_dv),
            "size": List[Int]([Int(volume.width), Int(volume.height), Int(volume.depth)]),
            "palette": List[Compound](palette_entries),
            "blocks": List[Compound](blocks_list),
            "entities": List[Compound](entities_list),
        }
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    nbtlib.File(root, gzipped=True).save(out_path)
    return out_path


def read_structure_nbt(nbt_path: Path) -> VoxelVolume:
    """Read a gzipped Minecraft structure .nbt preserving air, structure_void, states, block entities, and entities."""
    nbt_file = nbtlib.load(nbt_path, gzipped=True)
    size = [int(v) for v in nbt_file["size"]]
    w, h, d = size[0], size[1], size[2]

    palette: list[BlockState] = []
    for entry in nbt_file.get("palette", []):
        name = str(entry["id"] if "id" in entry else entry["Name"])
        props_tag = entry.get("properties") if "properties" in entry else entry.get("Properties")
        props = {str(k): str(v) for k, v in props_tag.items()} if props_tag else {}
        palette.append(BlockState.from_parts(name, props))

    # Cells omitted from NBT blocks list remain AIR by default (not unloaded)
    vol = VoxelVolume(w, h, d, default_fill=VoxelCellKind.AIR)
    for blk in nbt_file.get("blocks", []):
        pos = [int(v) for v in blk["pos"]]
        state_idx = int(blk["state"])
        if 0 <= state_idx < len(palette):
            bs = palette[state_idx]
            vol.set_local(pos[0], pos[1], pos[2], bs)
        nbt_tag = blk.get("nbt")
        if nbt_tag is not None:
            data = _nbt_to_py(nbt_tag)
            be_id = str(data.pop("id", "minecraft:unknown"))
            vol.block_entities[(pos[0], pos[1], pos[2])] = BlockEntityRecord(
                pos=(pos[0], pos[1], pos[2]),
                id=be_id,
                data=data,
            )

    for ent in nbt_file.get("entities", []):
        pos = [float(v) for v in ent.get("pos", [0.0, 0.0, 0.0])]
        nbt_tag = ent.get("nbt")
        data = _nbt_to_py(nbt_tag) if nbt_tag is not None else {}
        eid = str(data.pop("id", "minecraft:unknown"))
        rot = data.pop("Rotation", [0.0, 0.0])
        vol.entities.append(EntityRecord(pos=(pos[0], pos[1], pos[2]), id=eid, rotation=(float(rot[0]), float(rot[1])), data=data))

    return vol


def compile_datapack(
    assembly: JigsawAssembly,
    pieces: dict[str, BlueprintMBP],
    out_dir: Path,
    pack_format: str | int | list[int] | None = None,
    data_version: int | None = None,
    description: str = "Generated by MC Builder MCP (clean-room)",
    mc_version: str | None = None,
    volumes: dict[str, VoxelVolume] | None = None,
) -> dict[str, Any]:
    """Compile MBP pieces + JigsawAssembly into a Minecraft 26.2-26.4.1 Datapack directory."""
    prof = get_version_profile(mc_version)
    eff_fmt = pack_format if pack_format is not None else prof.pack_format
    eff_dv = data_version if data_version is not None else prof.data_version
    ns = assembly.namespace
    fmt = parse_pack_format(eff_fmt)
    written: list[str] = []

    out_dir.mkdir(parents=True, exist_ok=True)
    mcmeta_path = out_dir / "pack.mcmeta"
    mcmeta = {"pack": {"description": description, "min_format": fmt, "max_format": fmt}}
    mcmeta_path.write_text(json.dumps(mcmeta, indent=2), encoding="utf-8")
    written.append(str(mcmeta_path))

    # 1. Structure .nbt files (singular folder 'structure/' per 1.21+/26.2+)
    struct_nbt_dir = out_dir / "data" / ns / "structure"
    for piece_id, mbp in pieces.items():
        vol = volumes[piece_id] if (volumes is not None and piece_id in volumes) else mbp.compile_volume()
        p = write_structure_nbt(vol, struct_nbt_dir / f"{piece_id}.nbt", data_version=eff_dv, mc_version=mc_version)
        written.append(str(p))

    # 2. Template pools
    pool_dir = out_dir / "data" / ns / "worldgen" / "template_pool"
    pool_dir.mkdir(parents=True, exist_ok=True)
    for pool in assembly.pools:
        pool_name = pool.id.split(":", 1)[1] if ":" in pool.id else pool.id
        doc = {
            "fallback": pool.fallback_pool,
            "elements": [
                {
                    "weight": el.weight,
                    "element": {
                        "element_type": "minecraft:single_pool_element",
                        "location": f"{ns}:{el.piece_id}",
                        "projection": el.projection,
                        "processors": el.processors,
                    },
                }
                for el in pool.elements
            ],
        }
        p = pool_dir / f"{pool_name}.json"
        p.write_text(json.dumps(doc, indent=2), encoding="utf-8")
        written.append(str(p))

    # 3. Processor lists
    if assembly.processors:
        proc_dir = out_dir / "data" / ns / "worldgen" / "processor_list"
        proc_dir.mkdir(parents=True, exist_ok=True)
        for proc in assembly.processors:
            pname = proc.id.split(":", 1)[1] if ":" in proc.id else proc.id
            p = proc_dir / f"{pname}.json"
            p.write_text(json.dumps({"processors": proc.rules}, indent=2), encoding="utf-8")
            written.append(str(p))

    # 4. Worldgen structure definition
    wg_struct_dir = out_dir / "data" / ns / "worldgen" / "structure"
    wg_struct_dir.mkdir(parents=True, exist_ok=True)
    st = assembly.structure
    struct_doc: dict[str, Any] = {
        "type": "minecraft:jigsaw",
        "biomes": st.biomes,
        "step": st.step,
        "spawn_overrides": st.spawn_overrides,
        "terrain_adaptation": st.terrain_adaptation,
        "start_pool": st.start_pool,
        "size": st.size,
        "start_height": st.start_height,
        "max_distance_from_center": st.max_distance_from_center,
        "liquid_settings": st.liquid_settings,
        "use_expansion_hack": st.use_expansion_hack,
    }
    if st.project_start_to_heightmap:
        struct_doc["project_start_to_heightmap"] = st.project_start_to_heightmap
    if st.start_jigsaw_name:
        struct_doc["start_jigsaw_name"] = st.start_jigsaw_name
    if st.pool_aliases:
        struct_doc["pool_aliases"] = st.pool_aliases

    sp = wg_struct_dir / f"{assembly.structure_id}.json"
    sp.write_text(json.dumps(struct_doc, indent=2), encoding="utf-8")
    written.append(str(sp))

    # 5. Worldgen structure_set definition (Decision 1A)
    ss_dir = out_dir / "data" / ns / "worldgen" / "structure_set"
    ss_dir.mkdir(parents=True, exist_ok=True)
    ss = assembly.structure_set
    ss_doc = {
        "structures": [{"structure": f"{ns}:{assembly.structure_id}", "weight": ss.weight}],
        "placement": {
            "type": ss.placement_type,
            "salt": ss.salt,
            "spacing": ss.spacing,
            "separation": ss.separation,
        },
    }
    ssp = ss_dir / f"{assembly.structure_id}.json"
    ssp.write_text(json.dumps(ss_doc, indent=2), encoding="utf-8")
    written.append(str(ssp))

    return {"ok": True, "pack_dir": str(out_dir), "namespace": ns, "files_written": len(written), "files": written}


def detect_rooms_flood_fill(volume: VoxelVolume, floor_y: int, ceiling_y: int) -> list[dict[str, Any]]:
    """Detect enclosed interior rooms vs exterior air using 2D flood-fill from box perimeter."""
    arr = volume.to_dense_array()
    h, d, w = arr.shape
    check_y = max(0, min(h - 1, floor_y + 1))

    is_open = [[int(arr[check_y, z, x]) in (AIR_ID, STRUCTURE_VOID_ID) for x in range(w)] for z in range(d)]
    exterior: set[tuple[int, int]] = set()
    q: deque[tuple[int, int]] = deque()
    for x in range(w):
        for z in (0, d - 1):
            if is_open[z][x] and (x, z) not in exterior:
                exterior.add((x, z))
                q.append((x, z))
    for z in range(d):
        for x in (0, w - 1):
            if is_open[z][x] and (x, z) not in exterior:
                exterior.add((x, z))
                q.append((x, z))
    while q:
        cx, cz = q.popleft()
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, nz = cx + dx, cz + dz
            if 0 <= nx < w and 0 <= nz < d and is_open[nz][nx] and (nx, nz) not in exterior:
                exterior.add((nx, nz))
                q.append((nx, nz))

    visited: set[tuple[int, int]] = set(exterior)
    rooms: list[dict[str, Any]] = []
    idx = 1
    for z in range(d):
        for x in range(w):
            if not is_open[z][x] or (x, z) in visited:
                continue
            comp: list[tuple[int, int]] = []
            rq: deque[tuple[int, int]] = deque([(x, z)])
            visited.add((x, z))
            while rq:
                cx, cz = rq.popleft()
                comp.append((cx, cz))
                for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, nz = cx + dx, cz + dz
                    if 0 <= nx < w and 0 <= nz < d and is_open[nz][nx] and (nx, nz) not in visited:
                        visited.add((nx, nz))
                        rq.append((nx, nz))
            xs = [p[0] for p in comp]
            zs = [p[1] for p in comp]
            rooms.append(
                {
                    "id": f"room_{idx}",
                    "name": f"Room {idx}",
                    "area": len(comp),
                    "classification": "interior",
                    "bounds": {"x1": min(xs), "y1": floor_y + 1, "z1": min(zs), "x2": max(xs), "y2": ceiling_y, "z2": max(zs)},
                }
            )
            idx += 1
    return rooms


def decompile_nbt_to_mbp(nbt_path: Path, structure_id: str | None = None) -> BlueprintMBP:
    """Decompile an existing .nbt structure into MBP with segmented floors, flood-fill rooms, and Jigsaw sockets."""
    vol = read_structure_nbt(nbt_path)
    sid = structure_id or nbt_path.stem

    # Detect likely floor elevations by finding Y slices with highest solid block density
    arr = vol.to_dense_array()
    h, d, w = arr.shape
    floor_ys: list[int] = [0]
    for y in range(2, h - 2):
        solid_ratio = float((arr[y] > STRUCTURE_VOID_ID).mean())
        above_air_ratio = float((arr[y + 1] <= STRUCTURE_VOID_ID).mean())
        if solid_ratio > 0.55 and above_air_ratio > 0.35 and (y - floor_ys[-1]) >= 3:
            floor_ys.append(y)

    floors: list[FloorSpec] = []
    rooms: list[RoomSpec] = []
    for i, fy in enumerate(floor_ys):
        y_ceil = (floor_ys[i + 1] - 1) if i + 1 < len(floor_ys) else (h - 1)
        fid = f"floor_{i}"
        floors.append(FloorSpec(id=fid, y_min=fy, y_floor=fy, y_ceiling=y_ceil, purpose="detected"))
        for rm in detect_rooms_flood_fill(vol, fy, y_ceil):
            rooms.append(
                RoomSpec(
                    id=f"{fid}_{rm['id']}",
                    name=rm["name"],
                    floor_id=fid,
                    bounds=rm["bounds"],
                    purpose="detected_interior",
                    min_clearance_y=max(1, y_ceil - fy),
                )
            )

    # Extract Jigsaw sockets + overrides preserving structure_void & air
    connections: list[ConnectionSpec] = []
    overrides: list[dict[str, Any]] = []
    for lx, ly, lz, st in vol.iter_explicit_cells(include_air=False):
        if st.id == "minecraft:jigsaw":
            be = vol.block_entities.get((lx, ly, lz))
            orient = st.get_prop("orientation", "north_up") or "north_up"
            front_s = orient.split("_", 1)[0]
            try:
                facing = Facing(front_s)
            except ValueError:
                facing = Facing.NORTH
            bdata = be.data if be else {}
            connections.append(
                ConnectionSpec(
                    id=f"jigsaw_{lx}_{ly}_{lz}",
                    kind="jigsaw",
                    jigsaw=JigsawSocketSpec(
                        name=str(bdata.get("name", f"socket_{lx}_{ly}_{lz}")),
                        target_pool=str(bdata.get("pool", "minecraft:empty")),
                        target_name=str(bdata.get("target", "minecraft:empty")),
                        facing=facing,
                        joint="rollable" if bdata.get("joint") == "rollable" else "aligned",
                        final_state=str(bdata.get("final_state", "minecraft:air")),
                        pos=(lx, ly, lz),
                        selection_priority=int(bdata.get("selection_priority", 0)),
                        placement_priority=int(bdata.get("placement_priority", 0)),
                    ),
                )
            )
            continue
        overrides.append({"x": lx, "y": ly, "z": lz, "block": str(st)})

    block_entities = [
        {"x": pos[0], "y": pos[1], "z": pos[2], "id": rec.id, "data": rec.data}
        for pos, rec in vol.block_entities.items()
        if rec.id != "minecraft:jigsaw"
    ]
    entities = [
        {"x": e.pos[0], "y": e.pos[1], "z": e.pos[2], "id": e.id, "rotation": list(e.rotation), "data": e.data}
        for e in vol.entities
    ]

    return BlueprintMBP(
        id=sid,
        name=f"Imported {sid}",
        provenance=Provenance.NBT_IMPORTED,
        bounds=BoundsSpec(width=w, height=h, depth=d),
        floors=floors,
        rooms=rooms,
        connections=connections,
        overrides=overrides,
        block_entities=block_entities,
        entities=entities,
    )


def _py_to_nbt_compound(obj: dict[str, Any]) -> Compound:
    res = Compound()
    for k, v in obj.items():
        res[k] = _py_to_nbt_val(v)
    return res


def _py_to_nbt_val(v: Any) -> Any:
    if isinstance(v, (Compound, List, String, Int, Float, Double)):
        return v
    if isinstance(v, bool):
        return Int(1 if v else 0)
    if isinstance(v, int):
        return Int(v)
    if isinstance(v, float):
        return Float(v)
    if isinstance(v, str):
        return String(v)
    if isinstance(v, list):
        return List([_py_to_nbt_val(item) for item in v])
    if isinstance(v, dict):
        return _py_to_nbt_compound(v)
    return String(str(v))


def _nbt_to_py(tag: Any) -> Any:
    if isinstance(tag, Compound):
        return {str(k): _nbt_to_py(v) for k, v in tag.items()}
    if isinstance(tag, List):
        return [_nbt_to_py(x) for x in tag]
    if isinstance(tag, (String,)):
        return str(tag)
    if isinstance(tag, (Int,)):
        return int(tag)
    if isinstance(tag, (Float, Double)):
        return float(tag)
    return tag.unpack() if hasattr(tag, "unpack") else str(tag)
