"""Family-isolated WebSocket room manager with extensible EventBroker interface.

Uses an in-memory broker for single-instance deployment. To scale horizontally
across multiple backend instances, implement EventBroker backed by Redis Pub/Sub
and swap it into ConnectionManager without changing router or service code.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Protocol

from fastapi import WebSocket

from app.utils.datetime_utils import utcnow

logger = logging.getLogger("familyspend.ws")


def build_event_payload(event: str, family_id: int, data: dict[str, Any]) -> dict[str, Any]:
    """Construct a standardized real-time event envelope."""
    return {
        "event_id": str(uuid.uuid4()),
        "event": event,
        "family_id": family_id,
        "timestamp": utcnow().isoformat(),
        "data": data,
    }


class EventBroker(Protocol):
    """Abstraction allowing future Redis Pub/Sub fan-out across instances."""

    async def publish(self, family_id: int, payload: dict[str, Any]) -> None: ...


class InMemoryEventBroker:
    """Single-instance in-memory broker forwarding directly to local sockets."""

    def __init__(self, deliver: Callable[[int, dict[str, Any]], Awaitable[None]]) -> None:
        self._deliver = deliver

    async def publish(self, family_id: int, payload: dict[str, Any]) -> None:
        await self._deliver(family_id, payload)


@dataclass(eq=False)
class ClientConnection:
    websocket: WebSocket
    family_id: int
    user_id: int


class ConnectionManager:
    """Tracks authenticated WebSocket clients grouped strictly by family_id."""

    def __init__(self) -> None:
        self._rooms: dict[int, set[ClientConnection]] = {}
        self._lock = asyncio.Lock()
        self._broker: EventBroker = InMemoryEventBroker(self._deliver_local)

    def set_broker(self, broker: EventBroker) -> None:
        """Replace the event broker (e.g., with a Redis Pub/Sub implementation)."""
        self._broker = broker

    async def connect(self, websocket: WebSocket, family_id: int, user_id: int) -> ClientConnection:
        await websocket.accept()
        conn = ClientConnection(websocket=websocket, family_id=family_id, user_id=user_id)
        async with self._lock:
            self._rooms.setdefault(family_id, set()).add(conn)
        logger.debug("WebSocket connected: family_id=%s user_id=%s", family_id, user_id)
        return conn

    async def disconnect(self, conn: ClientConnection) -> None:
        async with self._lock:
            room = self._rooms.get(conn.family_id)
            if room is not None:
                room.discard(conn)
                if not room:
                    del self._rooms[conn.family_id]
        logger.debug("WebSocket disconnected: family_id=%s user_id=%s", conn.family_id, conn.user_id)

    async def _deliver_local(self, family_id: int, payload: dict[str, Any]) -> None:
        async with self._lock:
            targets = list(self._rooms.get(family_id, ()))
        if not targets:
            return

        stale: list[ClientConnection] = []
        for conn in targets:
            try:
                await conn.websocket.send_json(payload)
            except Exception:
                stale.append(conn)

        for conn in stale:
            await self.disconnect(conn)

    async def broadcast_to_family(
        self, family_id: int, event: str, data: dict[str, Any]
    ) -> dict[str, Any]:
        """Publish an event strictly to clients inside the given family room."""
        payload = build_event_payload(event=event, family_id=family_id, data=data)
        await self._broker.publish(family_id, payload)
        return payload

    async def disconnect_user_from_family(
        self,
        family_id: int,
        user_id: int,
        code: int = 4403,
        reason: str = "Removed from family",
    ) -> None:
        """Forcibly close active sockets for a user removed from a family."""
        async with self._lock:
            room = self._rooms.get(family_id, set())
            targets = [conn for conn in room if conn.user_id == user_id]

        for conn in targets:
            try:
                await conn.websocket.close(code=code, reason=reason)
            except Exception:
                pass
            await self.disconnect(conn)

    def active_connection_count(self, family_id: int | None = None) -> int:
        if family_id is not None:
            return len(self._rooms.get(family_id, ()))
        return sum(len(room) for room in self._rooms.values())


ws_manager = ConnectionManager()
