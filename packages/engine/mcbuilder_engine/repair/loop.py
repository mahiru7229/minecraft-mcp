"""Phase 6 bounded auto-repair feedback loop consuming structured validation fix hints."""

from __future__ import annotations

from typing import Any

from mcbuilder_engine.blueprint.model import BlueprintMBP, PrimitiveSpec
from mcbuilder_engine.materials.catalog import MaterialCatalog
from mcbuilder_engine.validation.suite import run_validation_suites


def run_bounded_auto_repair(
    mbp: BlueprintMBP,
    catalog: MaterialCatalog,
    revision_prefix: str = "repair",
    max_iterations: int = 3,
) -> dict[str, Any]:
    """Iteratively apply safe structured fix_hints within an explicit iteration budget."""
    working = mbp.model_copy(deep=True)
    history: list[dict[str, Any]] = []
    final_report: dict[str, Any] = {}

    for it in range(1, max_iterations + 1):
        rev_id = f"{revision_prefix}-it{it}"
        report = run_validation_suites(working, catalog=catalog, revision_id=rev_id)
        final_report = report
        applied = 0

        for diag in report["diagnostics"]:
            hint = diag.get("fix_hint")
            if not hint:
                continue
            action = hint.get("action")
            if action == "fill_foundation":
                y = int(hint.get("y", 0))
                blk = str(hint.get("block", "minecraft:deepslate_bricks"))
                working.primitives.append(
                    PrimitiveSpec(op="fill", x1=0, y1=y, z1=0, x2=working.bounds.width - 1, y2=y, z2=working.bounds.depth - 1, block=blk)
                )
                applied += 1
            elif action == "place_support_below":
                pos = hint.get("pos")
                if pos and len(pos) == 3:
                    working.overrides.append({"x": int(pos[0]), "y": int(pos[1]), "z": int(pos[2]), "block": str(hint.get("block", "minecraft:stone"))})
                    applied += 1
            elif action == "place_light":
                for c in hint.get("coords", []):
                    working.overrides.append({"x": int(c[0]), "y": int(c[1]), "z": int(c[2]), "block": str(hint.get("block", "minecraft:lantern[hanging=false]"))})
                    applied += 1

        history.append({"iteration": it, "errors": report["summary"]["errors"], "warnings": report["summary"]["warnings"], "fixes_applied": applied})
        if report["summary"]["errors"] == 0 or applied == 0:
            break

    return {
        "iterations_run": len(history),
        "max_iterations": max_iterations,
        "converged": final_report.get("summary", {}).get("passed", False),
        "history": history,
        "blueprint": working,
        "final_report": final_report,
    }
