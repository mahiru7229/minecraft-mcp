"""Unit tests for BlockState parsing and 8-transform rotation/mirror invariants."""

from mcbuilder_core.block_state import BlockState, mirror_block_state, rotate_block_state, transform_block_state
from mcbuilder_core.coords import Mirror, Rotation


def test_block_state_parse_and_roundtrip():
    bs = BlockState.parse("oak_stairs[shape=outer_left,half=bottom,facing=north]")
    assert bs.id == "minecraft:oak_stairs"
    assert str(bs) == "minecraft:oak_stairs[facing=north,half=bottom,shape=outer_left]"


def test_stair_eight_transforms():
    stair = BlockState.parse("minecraft:oak_stairs[facing=north,half=bottom,shape=inner_left,waterlogged=false]")
    r90 = rotate_block_state(stair, Rotation.CLOCKWISE_90)
    assert r90.get_prop("facing") == "east"
    assert r90.get_prop("shape") == "inner_left"

    m_lr = mirror_block_state(stair, Mirror.LEFT_RIGHT)
    assert m_lr.get_prop("facing") == "south"
    assert m_lr.get_prop("shape") == "inner_right"

    m_fb = mirror_block_state(stair, Mirror.FRONT_BACK)
    assert m_fb.get_prop("facing") == "north"
    assert m_fb.get_prop("shape") == "inner_right"

    # Full 4x rotation cycle returns exact original state
    cur = stair
    for _ in range(4):
        cur = rotate_block_state(cur, Rotation.CLOCKWISE_90)
    assert cur == stair


def test_door_hinge_and_jigsaw_orientation_transforms():
    door = BlockState.parse("minecraft:dark_oak_door[facing=east,half=lower,hinge=left,open=false]")
    mirrored = transform_block_state(door, Rotation.NONE, Mirror.FRONT_BACK)
    assert mirrored.get_prop("facing") == "west"
    assert mirrored.get_prop("hinge") == "right"

    rot_mir = transform_block_state(door, Rotation.CLOCKWISE_90, Mirror.LEFT_RIGHT)
    assert rot_mir.get_prop("facing") == "south"
    assert rot_mir.get_prop("hinge") == "right"

    jigsaw = BlockState.parse("minecraft:jigsaw[orientation=north_up]")
    assert rotate_block_state(jigsaw, Rotation.CLOCKWISE_90).get_prop("orientation") == "east_up"
    assert mirror_block_state(jigsaw, Mirror.LEFT_RIGHT).get_prop("orientation") == "south_up"


def test_log_axis_and_fence_connections():
    log = BlockState.parse("minecraft:oak_log[axis=x]")
    assert rotate_block_state(log, Rotation.CLOCKWISE_90).get_prop("axis") == "z"
    assert rotate_block_state(log, Rotation.CLOCKWISE_180).get_prop("axis") == "x"

    fence = BlockState.parse("minecraft:oak_fence[north=true,east=false,south=false,west=false,waterlogged=false]")
    r = rotate_block_state(fence, Rotation.CLOCKWISE_90)
    assert r.get_prop("east") == "true" and r.get_prop("north") == "false"
