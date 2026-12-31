"""Unit tests for schemas, EventBus pause/cancel, and path allowlist security."""

import json
from pathlib import Path

import jsonschema
import pytest

from mcbuilder_core.event_bus import EventBus, OperationCancelledError
from mcbuilder_core.models import OperationEvent, OperationStatus, VerificationState
from mcbuilder_core.security import PathAllowlistError, resolve_allowed_path, verify_bearer_token

SCHEMAS_DIR = Path(__file__).resolve().parents[2] / "schemas"


def test_all_json_schemas_are_valid():
    schema_files = list(SCHEMAS_DIR.glob("*.schema.json"))
    assert len(schema_files) == 7
    for sf in schema_files:
        doc = json.loads(sf.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator.check_schema(doc)


def test_path_allowlist_blocks_traversal(tmp_path: Path):
    allowed = tmp_path / "workspace"
    allowed.mkdir()
    ok = resolve_allowed_path(allowed / "pack" / "a.nbt", [allowed])
    assert ok == (allowed / "pack" / "a.nbt").resolve()

    with pytest.raises(PathAllowlistError):
        resolve_allowed_path(allowed / ".." / "secret.txt", [allowed])

    assert verify_bearer_token("Bearer abc123", "abc123")
    assert not verify_bearer_token("Bearer wrong", "abc123")


async def test_event_bus_pause_resume_cancel():
    bus = EventBus()
    q = bus.subscribe()
    evt = OperationEvent(
        operation_id="op-1",
        tool="registry_query",
        status=OperationStatus.OK,
        verification_state=VerificationState.VALIDATED,
        summary="queried blocks",
    )
    await bus.publish(evt)
    received = await q.get()
    assert received.event_id == evt.event_id

    bus.pause()
    assert await bus.checkpoint(max_wait_seconds=0.02) == "paused"
    bus.resume()
    assert await bus.checkpoint(max_wait_seconds=0.02) == "ok"

    bus.request_cancel()
    with pytest.raises(OperationCancelledError):
        await bus.checkpoint(max_wait_seconds=0.02)
