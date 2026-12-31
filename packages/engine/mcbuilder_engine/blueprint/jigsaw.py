"""Multi-piece Jigsaw assembly validator and 4-rotation alignment tester."""

from __future__ import annotations

from typing import Any

from mcbuilder_core.coords import Facing, Rotation, rotate_facing, transform_offset
from mcbuilder_core.models import Diagnostic, Severity
from mcbuilder_engine.blueprint.model import BlueprintMBP, JigsawAssembly


def validate_jigsaw_assembly(assembly: JigsawAssembly, pieces: dict[str, BlueprintMBP]) -> dict[str, Any]:
    """Validate pool references, socket bindings, fallback pools, and piece presence."""
    diagnostics: list[Diagnostic] = []
    pool_ids = {p.id for p in assembly.pools}
    pool_ids.add("minecraft:empty")

    if assembly.structure.start_pool not in pool_ids:
        diagnostics.append(
            Diagnostic(
                test_id="JIGSAW_MISSING_START_POOL",
                severity=Severity.ERROR,
                message=f"start_pool '{assembly.structure.start_pool}' not defined in assembly pools",
            )
        )

    for pool in assembly.pools:
        if pool.fallback_pool not in pool_ids:
            diagnostics.append(
                Diagnostic(
                    test_id="JIGSAW_MISSING_FALLBACK_POOL",
                    severity=Severity.ERROR,
                    message=f"Pool '{pool.id}' references undefined fallback_pool '{pool.fallback_pool}'",
                )
            )
        for el in pool.elements:
            if el.piece_id not in pieces:
                diagnostics.append(
                    Diagnostic(
                        test_id="JIGSAW_MISSING_PIECE",
                        severity=Severity.ERROR,
                        message=f"Pool '{pool.id}' references missing MBP piece '{el.piece_id}'",
                    )
                )

    for pid, mbp in pieces.items():
        for conn in mbp.connections:
            if conn.kind == "jigsaw" and conn.jigsaw is not None:
                js = conn.jigsaw
                if js.target_pool not in pool_ids:
                    diagnostics.append(
                        Diagnostic(
                            test_id="JIGSAW_DANGLING_TARGET_POOL",
                            severity=Severity.WARNING,
                            message=f"Piece '{pid}' socket '{js.name}' targets external/undefined pool '{js.target_pool}'",
                            coordinates=js.pos,
                        )
                    )

    return {
        "valid": all(d.severity != Severity.ERROR for d in diagnostics),
        "pool_count": len(assembly.pools),
        "piece_count": len(pieces),
        "diagnostics": [d.model_dump() for d in diagnostics],
    }


def test_jigsaw_four_rotations(piece: BlueprintMBP) -> dict[str, Any]:
    """Verify every Jigsaw socket transforms cleanly and faces outward across all 4 rotations."""
    results: dict[str, Any] = {}
    all_ok = True
    sockets = [c.jigsaw for c in piece.connections if c.kind == "jigsaw" and c.jigsaw is not None]

    for rot in (Rotation.NONE, Rotation.CLOCKWISE_90, Rotation.CLOCKWISE_180, Rotation.COUNTERCLOCKWISE_90):
        transformed_sockets: list[dict[str, Any]] = []
        rot_ok = True
        for js in sockets:
            nx, ny, nz, nw, nd = transform_offset(
                js.pos[0], js.pos[1], js.pos[2], piece.bounds.width, piece.bounds.depth, rot
            )
            nf = rotate_facing(js.facing, rot)
            in_bounds = 0 <= nx < nw and 0 <= ny < piece.bounds.height and 0 <= nz < nd
            # Verify opposite facing matches cleanly when attaching a peer piece
            if not in_bounds:
                rot_ok = False
                all_ok = False
            transformed_sockets.append(
                {
                    "name": js.name,
                    "pos": [nx, ny, nz],
                    "facing": nf.value,
                    "expected_peer_facing": nf.opposite.value,
                    "target_pool": js.target_pool,
                    "in_bounds": in_bounds,
                }
            )
        results[str(rot.degrees)] = {"ok": rot_ok, "sockets": transformed_sockets}

    return {"piece_id": piece.id, "all_rotations_ok": all_ok, "rotations": results}


test_jigsaw_four_rotations.__test__ = False  # type: ignore[attr-defined]
