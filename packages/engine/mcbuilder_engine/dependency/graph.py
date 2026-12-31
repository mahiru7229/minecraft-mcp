"""Phase 6 Build Dependency Graph: construction ordering & safe modification impact analysis."""

from __future__ import annotations

from collections import defaultdict, deque
from typing import Any

from mcbuilder_engine.blueprint.model import BlueprintMBP


class BuildDependencyGraph:
    """DAG over MBP components enforcing safe deletion and topological build order."""

    def __init__(self, mbp: BlueprintMBP) -> None:
        self.nodes: dict[str, dict[str, Any]] = {}
        self.deps: dict[str, list[str]] = defaultdict(list)  # node -> required predecessors
        self.rev_deps: dict[str, list[str]] = defaultdict(list)  # node -> dependents

        for comp in mbp.components:
            self.nodes[comp.id] = {"id": comp.id, "type": comp.type, "required": comp.required}
            for dep in comp.depends_on:
                self.deps[comp.id].append(dep)
                self.rev_deps[dep].append(comp.id)

    def construction_order(self) -> list[str]:
        """Return topological build order (raises ValueError on cycle)."""
        indeg: dict[str, int] = {nid: 0 for nid in self.nodes}
        for nid, dlist in self.deps.items():
            for d in dlist:
                if d in self.nodes:
                    indeg[nid] += 1
        q: deque[str] = deque([nid for nid, deg in indeg.items() if deg == 0])
        order: list[str] = []
        while q:
            cur = q.popleft()
            order.append(cur)
            for nxt in self.rev_deps.get(cur, []):
                if nxt in indeg:
                    indeg[nxt] -= 1
                    if indeg[nxt] == 0:
                        q.append(nxt)
        if len(order) != len(self.nodes):
            raise ValueError("Circular dependency detected in BuildDependencyGraph")
        return order

    def impact_of_modifying(self, component_id: str) -> dict[str, Any]:
        """Return all transitive downstream dependents affected by editing/removing component_id."""
        if component_id not in self.nodes:
            return {"component_id": component_id, "exists": False, "affected": []}
        affected: list[str] = []
        visited: set[str] = {component_id}
        q: deque[str] = deque([component_id])
        while q:
            cur = q.popleft()
            for dep in self.rev_deps.get(cur, []):
                if dep not in visited:
                    visited.add(dep)
                    affected.append(dep)
                    q.append(dep)
        return {
            "component_id": component_id,
            "exists": True,
            "affected": affected,
            "requires_authorization_to_delete": len(affected) > 0,
        }

    def can_delete(self, component_id: str, authorized: bool = False) -> bool:
        impact = self.impact_of_modifying(component_id)
        if not impact["exists"]:
            return False
        if impact["affected"] and not authorized:
            return False
        return True
