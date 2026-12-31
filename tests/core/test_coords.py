"""Unit tests for canonical coordinates, rotations, mirrors, and BoundingBox."""

import pytest

from mcbuilder_core.coords import (
    BoundingBox,
    Facing,
    Mirror,
    Rotation,
    Vec3i,
    canonical_views_for_front,
    mirror_facing,
    rotate_facing,
    transform_offset,
)


def test_rotate_facing_full_cycle():
    f = Facing.NORTH
    assert rotate_facing(f, Rotation.CLOCKWISE_90) == Facing.EAST
    assert rotate_facing(f, Rotation.CLOCKWISE_180) == Facing.SOUTH
    assert rotate_facing(f, Rotation.COUNTERCLOCKWISE_90) == Facing.WEST
    assert rotate_facing(f, Rotation.NONE) == Facing.NORTH
    assert rotate_facing(Facing.UP, Rotation.CLOCKWISE_90) == Facing.UP
    assert rotate_facing(Facing.DOWN, Rotation.CLOCKWISE_180) == Facing.DOWN


def test_mirror_facing():
    assert mirror_facing(Facing.NORTH, Mirror.LEFT_RIGHT) == Facing.SOUTH
    assert mirror_facing(Facing.EAST, Mirror.LEFT_RIGHT) == Facing.EAST
    assert mirror_facing(Facing.EAST, Mirror.FRONT_BACK) == Facing.WEST
    assert mirror_facing(Facing.SOUTH, Mirror.FRONT_BACK) == Facing.SOUTH


def test_transform_offset_bounds_and_order():
    # Box width=5, depth=3, corner (0, 1, 0)
    assert transform_offset(0, 1, 0, 5, 3, Rotation.CLOCKWISE_90) == (2, 1, 0, 3, 5)
    assert transform_offset(0, 1, 0, 5, 3, Rotation.CLOCKWISE_180) == (4, 1, 2, 5, 3)
    assert transform_offset(0, 1, 0, 5, 3, Rotation.COUNTERCLOCKWISE_90) == (0, 1, 4, 3, 5)
    # Four CW 90 rotations return to origin
    x, y, z, w, d = 1, 2, 2, 5, 3
    for _ in range(4):
        x, y, z, w, d = transform_offset(x, y, z, w, d, Rotation.CLOCKWISE_90)
    assert (x, y, z, w, d) == (1, 2, 2, 5, 3)


def test_canonical_views_for_front():
    views = canonical_views_for_front(Facing.SOUTH)
    assert views["front"] == Facing.SOUTH
    assert views["back"] == Facing.NORTH
    assert views["right"] == Facing.EAST
    assert views["left"] == Facing.WEST
    assert views["top"] == Facing.UP
    assert views["bottom"] == Facing.DOWN
    with pytest.raises(ValueError):
        canonical_views_for_front(Facing.UP)


def test_bounding_box_operations():
    b1 = BoundingBox.from_size(Vec3i(x=10, y=64, z=-5), 5, 4, 3)
    assert b1.width == 5 and b1.height == 4 and b1.depth == 3
    assert b1.volume == 60
    assert b1.contains(10, 64, -5)
    assert not b1.contains(15, 64, -5)
    b2 = BoundingBox.from_corners((14, 65, -4), (20, 70, 0))
    assert b1.intersects(b2)
    assert b1.pad(2).width == 9
