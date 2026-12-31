"""Snapshots, 3D build diff, revision history, undo, and redo."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from mcbuilder_core.models import Provenance, Revision
from mcbuilder_core.voxel import AIR_ID, STRUCTURE_VOID_ID, UNLOADED_ID, VoxelVolume


def compute_build_diff(before: VoxelVolume, after: VoxelVolume) -> dict[str, Any]:
    """Compute exact block-level and block-state-level diff between two same-sized volumes."""
    if (before.width, before.height, before.depth) != (after.width, after.height, after.depth):
        return {
            "dimension_changed": True,
            "before_dims": [before.width, before.height, before.depth],
            "after_dims": [after.width, after.height, after.depth],
        }
    added = 0
    removed = 0
    replaced = 0
    state_changed = 0
    for ly in range(before.height):
        for lz in range(before.depth):
            for lx in range(before.width):
                bs = before.get_local(lx, ly, lz)
                as_ = after.get_local(lx, ly, lz)
                if bs is None and as_ is None:
                    continue
                b_empty = bs is None or bs.is_air
                a_empty = as_ is None or as_.is_air
                if b_empty and not a_empty:
                    added += 1
                elif not b_empty and a_empty:
                    removed += 1
                elif bs is not None and as_ is not None:
                    if bs.id != as_.id:
                        replaced += 1
                    elif bs.properties != as_.properties:
                        state_changed += 1

    be_changed = len(set(before.block_entities.keys()) ^ set(after.block_entities.keys()))
    for k in set(before.block_entities.keys()) & set(after.block_entities.keys()):
        if before.block_entities[k].data != after.block_entities[k].data:
            be_changed += 1

    return {
        "added": added,
        "removed": removed,
        "replaced": replaced,
        "state_changed": state_changed,
        "block_entities_changed": be_changed,
        "entities_delta": len(after.entities) - len(before.entities),
        "total_changed": added + removed + replaced + state_changed,
    }


@dataclass
class SnapshotEntry:
    snapshot_id: str
    revision: Revision
    volume: VoxelVolume


class HistoryStore:
    """In-memory snapshot, undo/redo stack, and operation revision log."""

    def __init__(self) -> None:
        self._snapshots: dict[str, SnapshotEntry] = {}
        self._order: list[str] = []
        self._undo_stack: list[tuple[str, VoxelVolume]] = []
        self._redo_stack: list[tuple[str, VoxelVolume]] = []
        self._logs: list[Revision] = []

    def create_snapshot(self, snapshot_id: str, volume: VoxelVolume, label: str = "", provenance: Provenance = Provenance.BLUEPRINT_PLANNED) -> Revision:
        parent = self._logs[-1].revision_id if self._logs else None
        rev = Revision(parent_id=parent, provenance=provenance, label=label or snapshot_id)
        self._snapshots[snapshot_id] = SnapshotEntry(snapshot_id=snapshot_id, revision=rev, volume=volume.copy())
        if snapshot_id not in self._order:
            self._order.append(snapshot_id)
        self._logs.append(rev)
        return rev

    def list_snapshots(self) -> list[dict[str, Any]]:
        return [
            {
                "snapshot_id": sid,
                "revision_id": self._snapshots[sid].revision.revision_id,
                "label": self._snapshots[sid].revision.label,
                "provenance": self._snapshots[sid].revision.provenance.value,
                "created_at": self._snapshots[sid].revision.created_at,
            }
            for sid in self._order
        ]

    def restore_snapshot(self, snapshot_id: str) -> VoxelVolume:
        if snapshot_id not in self._snapshots:
            raise KeyError(f"Unknown snapshot: {snapshot_id}")
        return self._snapshots[snapshot_id].volume.copy()

    def push_undo(self, label: str, before_volume: VoxelVolume) -> None:
        self._undo_stack.append((label, before_volume.copy()))
        self._redo_stack.clear()

    def undo(self, current_volume: VoxelVolume) -> tuple[str, VoxelVolume] | None:
        if not self._undo_stack:
            return None
        label, prev = self._undo_stack.pop()
        self._redo_stack.append((label, current_volume.copy()))
        return label, prev.copy()

    def redo(self, current_volume: VoxelVolume) -> tuple[str, VoxelVolume] | None:
        if not self._redo_stack:
            return None
        label, nxt = self._redo_stack.pop()
        self._undo_stack.append((label, current_volume.copy()))
        return label, nxt.copy()
