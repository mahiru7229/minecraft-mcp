"""Async Event Bus with step-boundary pause/cancel semantics."""

from __future__ import annotations

import asyncio
from collections import deque
from typing import Awaitable, Callable

from mcbuilder_core.models import OperationEvent

Subscriber = Callable[[OperationEvent], Awaitable[None]]


class OperationCancelledError(RuntimeError):
    """Raised when an operator cancels a running job at a step boundary."""


class EventBus:
    """In-memory pub/sub bus streaming OperationEvent records to Workspace UI."""

    def __init__(self, max_history: int = 500) -> None:
        self._history: deque[OperationEvent] = deque(maxlen=max_history)
        self._subscribers: set[asyncio.Queue[OperationEvent]] = set()
        self._paused: bool = False
        self._cancel_requested: bool = False
        self._pause_event = asyncio.Event()
        self._pause_event.set()
        self._follow_ai: bool = True
        self._callbacks: list[Subscriber] = []

    @property
    def paused(self) -> bool:
        return self._paused

    @property
    def cancel_requested(self) -> bool:
        return self._cancel_requested

    @property
    def follow_ai(self) -> bool:
        return self._follow_ai

    def set_follow_ai(self, value: bool) -> None:
        self._follow_ai = bool(value)

    def pause(self) -> None:
        self._paused = True
        self._pause_event.clear()

    def resume(self) -> None:
        self._paused = False
        self._cancel_requested = False
        self._pause_event.set()

    def request_cancel(self) -> None:
        self._cancel_requested = True
        # Release any pause wait so running step boundaries exit promptly.
        self._pause_event.set()

    def clear_cancel(self) -> None:
        self._cancel_requested = False

    def history(self, limit: int | None = None) -> list[OperationEvent]:
        items = list(self._history)
        if limit is not None:
            return items[-limit:]
        return items

    def subscribe(self) -> asyncio.Queue[OperationEvent]:
        q: asyncio.Queue[OperationEvent] = asyncio.Queue(maxsize=256)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[OperationEvent]) -> None:
        self._subscribers.discard(q)

    def add_callback(self, cb: Subscriber) -> None:
        self._callbacks.append(cb)

    async def publish(self, event: OperationEvent) -> None:
        self._history.append(event)
        dead: list[asyncio.Queue[OperationEvent]] = []
        for q in list(self._subscribers):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                try:
                    q.get_nowait()
                    q.put_nowait(event)
                except asyncio.QueueEmpty:
                    dead.append(q)
        for q in dead:
            self._subscribers.discard(q)
        for cb in list(self._callbacks):
            await cb(event)

    async def checkpoint(self, max_wait_seconds: float = 0.05) -> str:
        """Check step-boundary pause/cancel without hanging MCP timeouts.

        Returns 'ok' or 'paused'; raises OperationCancelledError if cancelled.
        """
        if self._cancel_requested:
            raise OperationCancelledError("Operation cancelled by operator")
        if self._paused:
            try:
                await asyncio.wait_for(self._pause_event.wait(), timeout=max_wait_seconds)
            except asyncio.TimeoutError:
                return "paused"
            if self._cancel_requested:
                raise OperationCancelledError("Operation cancelled by operator")
        return "ok"
