"""Persistent local FastAPI daemon owning EventBus, WebSocket stream, REST API, and MCP."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from mcbuilder_core.security import PathAllowlistError, resolve_allowed_path
from mcbuilder_mcp.mcp_app import create_mcp_server
from mcbuilder_mcp.service import BuilderService


def create_daemon_app(service: BuilderService) -> FastAPI:
    # Build MCP Streamable HTTP app first so its session_manager runs in FastAPI lifespan
    mcp = create_mcp_server(service)
    mcp_http_app = mcp.streamable_http_app()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        async with mcp.session_manager.run():
            yield

    app = FastAPI(title="MC 26.2-26.4.1 Datapack Builder Daemon", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    async def api_health() -> dict[str, Any]:
        return {"ok": True, "server": service.adapter.health()}

    @app.get("/api/state")
    async def api_state() -> dict[str, Any]:
        return service.snapshot_state()

    @app.post("/api/control/pause")
    async def api_pause() -> dict[str, Any]:
        service.event_bus.pause()
        return {"paused": True}

    @app.post("/api/control/resume")
    async def api_resume() -> dict[str, Any]:
        service.event_bus.resume()
        return {"paused": False}

    @app.post("/api/control/cancel")
    async def api_cancel() -> dict[str, Any]:
        service.event_bus.request_cancel()
        return {"cancel_requested": True}

    @app.post("/api/control/follow/{enabled}")
    async def api_follow(enabled: bool) -> dict[str, Any]:
        service.event_bus.set_follow_ai(enabled)
        return {"follow_ai": service.event_bus.follow_ai}

    @app.get("/api/mesh/{blueprint_id}")
    async def api_mesh(blueprint_id: str, max_y: int | None = None) -> dict[str, Any]:
        try:
            return service.mesh_for_blueprint(blueprint_id, max_y=max_y)
        except KeyError as ex:
            raise HTTPException(status_code=404, detail=str(ex))

    @app.get("/api/artifacts/{filepath:path}")
    async def api_artifact(filepath: str) -> FileResponse:
        try:
            target = resolve_allowed_path(service.artifacts_dir / filepath, [service.artifacts_dir])
        except PathAllowlistError:
            raise HTTPException(status_code=403, detail="Forbidden artifact path")
        if not target.is_file():
            raise HTTPException(status_code=404, detail="Artifact not found")
        return FileResponse(target)

    @app.websocket("/ws/events")
    async def ws_events(websocket: WebSocket) -> None:
        await websocket.accept()
        q = service.event_bus.subscribe()
        try:
            # Send recent history on connect
            for evt in service.event_bus.history(50):
                await websocket.send_text(evt.model_dump_json())
            while True:
                evt = await q.get()
                await websocket.send_text(evt.model_dump_json())
        except WebSocketDisconnect:
            pass
        finally:
            service.event_bus.unsubscribe(q)

    # Mount MCP Streamable HTTP endpoint for remote-free loopback clients
    app.mount("/mcp-server", mcp_http_app)
    return app
