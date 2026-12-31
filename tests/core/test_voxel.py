"""Unit tests for VoxelVolume semantics (UNLOADED != AIR != STRUCTURE_VOID) and dense/sparse parity."""

from mcbuilder_core.coords import Mirror, Rotation
from mcbuilder_core.voxel import BlockEntityRecord, EntityRecord, VoxelCellKind, VoxelVolume


def test_unloaded_air_structure_void_distinct():
    vol = VoxelVolume(4, 4, 4, default_fill=VoxelCellKind.UNLOADED)
    vol.set_local(0, 0, 0, "minecraft:air")
    vol.set_local(1, 0, 0, "minecraft:structure_void")
    vol.set_local(2, 0, 0, "minecraft:stone_bricks")

    assert vol.cell_kind_local(3, 0, 0) == VoxelCellKind.UNLOADED
    assert vol.get_local(3, 0, 0) is None
    assert vol.cell_kind_local(0, 0, 0) == VoxelCellKind.AIR
    assert vol.get_local(0, 0, 0).id == "minecraft:air"
    assert vol.cell_kind_local(1, 0, 0) == VoxelCellKind.STRUCTURE_VOID
    assert vol.get_local(1, 0, 0).id == "minecraft:structure_void"
    assert vol.cell_kind_local(2, 0, 0) == VoxelCellKind.BLOCK

    summary = vol.count_summary()
    assert summary["unloaded"] == 61
    assert summary["air"] == 1
    assert summary["structure_void"] == 1
    assert summary["blocks"] == 1


def test_dense_and_sparse_parity():
    dense = VoxelVolume(20, 18, 20, force_sparse=False)
    sparse = VoxelVolume(20, 18, 20, force_sparse=True)
    assert not dense.is_sparse and sparse.is_sparse

    for vol in (dense, sparse):
        vol.fill_local(1, 1, 1, 17, 2, 17, "minecraft:deepslate_bricks")
        vol.set_local(18, 17, 18, "minecraft:structure_void")
        vol.set_unloaded_local(0, 0, 0)

    ds = dense.count_summary()
    ss = sparse.count_summary()
    assert ds.pop("storage") == "dense" and ss.pop("storage") == "sparse"
    assert ds == ss
    assert dense.get_local(0, 0, 0) is None and sparse.get_local(0, 0, 0) is None
    assert sparse.get_local(18, 17, 18).id == "minecraft:structure_void"


def test_volume_transform_preserves_states_and_entities():
    vol = VoxelVolume(5, 3, 4)
    vol.set_local(0, 0, 0, "minecraft:oak_stairs[facing=north,half=bottom,shape=straight]")
    vol.set_local(1, 0, 0, "minecraft:structure_void")
    vol.block_entities[(0, 0, 0)] = BlockEntityRecord(pos=(0, 0, 0), id="minecraft:chest", data={"LootTable": "test:chest"})
    vol.entities.append(EntityRecord(pos=(0.5, 1.0, 0.5), id="minecraft:armor_stand", rotation=(0.0, 0.0)))

    rot = vol.transformed(Rotation.CLOCKWISE_90, Mirror.NONE)
    assert rot.width == 4 and rot.depth == 5
    st = rot.get_local(3, 0, 0)
    assert st is not None and st.get_prop("facing") == "east"
    assert rot.get_local(3, 0, 1).id == "minecraft:structure_void"
    assert (3, 0, 0) in rot.block_entities
    assert rot.entities[0].rotation[0] == 90.0
