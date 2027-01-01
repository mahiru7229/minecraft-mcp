"""Core domain models, verification states, diagnostics, dual outputs, and WorldAdapter."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Protocol
from uuid import uuid4

from pydantic import BaseModel, Field

from mcbuilder_core.coords import BoundingBox
from mcbuilder_core.voxel import VoxelVolume


class VerificationState(str, Enum):
    """Exact five-state verification lifecycle required across the platform."""

    ACCEPTED = "accepted"
    EXECUTED = "executed"
    WORLD_UPDATED = "world_updated"
    VALIDATED = "validated"
    APPROVED = "approved"


class Provenance(str, Enum):
    BLUEPRINT_PLANNED = "blueprint_planned"
    NBT_IMPORTED = "nbt_imported"
    WORLD_ACTUAL = "world_actual"


class Severity(str, Enum):
    ERROR = "ERROR"
    WARNING = "WARNING"
    INFO = "INFO"


class OperationStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    PAUSED = "paused"
    OK = "ok"
    ERROR = "error"
    CANCELLED = "cancelled"


class Diagnostic(BaseModel):
    test_id: str
    severity: Severity
    message: str
    coordinates: tuple[int, int, int] | None = None
    expected: Any = None
    actual: Any = None
    suggested_action: str | None = None
    fix_hint: dict[str, Any] | None = None


class ArtifactRef(BaseModel):
    artifact_id: str
    kind: str  # "png", "svg", "json", "nbt", "zip"
    path: str
    label: str
    url: str | None = None


class DualOutput(BaseModel):
    """Contract enforcing Structured Data > Images: every render pairs artifact(s) with JSON."""

    revision_id: str
    verification_state: VerificationState = VerificationState.VALIDATED
    artifacts: list[ArtifactRef] = Field(default_factory=list)
    data: dict[str, Any] = Field(default_factory=dict)
    diagnostics: list[Diagnostic] = Field(default_factory=list)


class Revision(BaseModel):
    revision_id: str = Field(default_factory=lambda: f"rev-{uuid4().hex[:10]}")
    parent_id: str | None = None
    provenance: Provenance
    label: str
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    operation_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class OperationEvent(BaseModel):
    event_id: str = Field(default_factory=lambda: f"evt-{uuid4().hex[:10]}")
    operation_id: str
    tool: str
    status: OperationStatus
    verification_state: VerificationState = VerificationState.ACCEPTED
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    duration_ms: float | None = None
    revision_id: str | None = None
    summary: str = ""
    diff: dict[str, Any] | None = None
    artifacts: list[dict[str, Any]] = Field(default_factory=list)
    camera: dict[str, Any] | None = None


class WorldAdapter(Protocol):
    """Abstract contract isolating Minecraft-specific APIs from domain engines."""

    def health(self) -> dict[str, Any]: ...

    def server_status(self) -> dict[str, Any]: ...

    def registry_query(self, category: str = "summary", query: str = "") -> dict[str, Any]: ...

    def datapack_validate(self, pack_path: str) -> dict[str, Any]: ...

    def sandbox_ensure_chunks(self, bounds: BoundingBox, dimension: str = "minecraft:overworld") -> dict[str, Any]: ...

    def read_region(
        self,
        bounds: BoundingBox,
        dimension: str = "minecraft:overworld",
        include_light: bool = True,
        include_biomes: bool = True,
        include_entities: bool = True,
        heightmaps: bool = True,
    ) -> tuple[VoxelVolume, dict[str, Any]]: ...

    def place_blocks(
        self,
        volume: VoxelVolume,
        dimension: str = "minecraft:overworld",
        include_air: bool = True,
    ) -> dict[str, Any]: ...

    def place_structure(
        self,
        structure_id: str,
        x: int,
        y: int,
        z: int,
        rotation: str = "NONE",
        mirror: str = "NONE",
        dimension: str = "minecraft:overworld",
    ) -> dict[str, Any]: ...

    def place_jigsaw(
        self,
        pool_id: str,
        target: str,
        max_depth: int,
        x: int,
        y: int,
        z: int,
        dimension: str = "minecraft:overworld",
    ) -> dict[str, Any]: ...

    def locate(
        self,
        kind: str,
        target_id: str,
        x: int = 0,
        y: int = 64,
        z: int = 0,
        dimension: str = "minecraft:overworld",
    ) -> dict[str, Any]: ...

    def run_commands(
        self,
        commands: list[str],
        tick_steps: int = 0,
        dimension: str = "minecraft:overworld",
    ) -> dict[str, Any]: ...

    def inspect_entities(
        self,
        dimension: str = "minecraft:overworld",
        center: tuple[float, float, float] = (0.0, 64.0, 0.0),
        radius: float = 32.0,
        limit: int = 200,
    ) -> dict[str, Any]: ...
