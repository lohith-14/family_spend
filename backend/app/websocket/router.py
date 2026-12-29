"""Authenticated WebSocket endpoint for real-time family synchronization."""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from app.config import get_settings
from app.database import SessionLocal
from app.middleware.auth import get_user_from_access_token
from app.models.family import FamilyMember
from app.utils.constants import EVENT_PONG
from app.utils.datetime_utils import utcnow
from app.websocket.manager import ws_manager

router = APIRouter(tags=["WebSocket"])


def _extract_token(websocket: WebSocket) -> str | None:
    """Read JWT from Authorization header first, falling back to query param ?token=..."""
    auth_header = websocket.headers.get("authorization")
    if auth_header and auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if token:
            return token
    token = websocket.query_params.get("token")
    return token.strip() if token else None


def _authenticate_ws_connection(token: str) -> tuple[int, int] | tuple[None, None]:
    """Validate token and active family membership inside a short-lived DB session."""
    db = SessionLocal()
    try:
        user = get_user_from_access_token(token, db)
        if user is None:
            return None, None
        membership = db.scalar(select(FamilyMember).where(FamilyMember.user_id == user.id))
        if membership is None:
            return user.id, None
        return user.id, membership.family_id
    finally:
        db.close()


@router.websocket("/ws/family")
async def family_websocket(websocket: WebSocket) -> None:
    """Join the authenticated user's authorized family WebSocket room.

    Close codes:
      4401 - Missing or invalid JWT access token
      4403 - User does not belong to any family
    """
    token = _extract_token(websocket)
    if not token:
        await websocket.close(code=4401, reason="Authentication required")
        return

    user_id, family_id = _authenticate_ws_connection(token)
    if user_id is None:
        await websocket.close(code=4401, reason="Invalid or expired token")
        return
    if family_id is None:
        await websocket.close(code=4403, reason="No active family membership")
        return

    settings = get_settings()
    conn = await ws_manager.connect(websocket=websocket, family_id=family_id, user_id=user_id)
    try:
        # Send immediate connected confirmation (with no sensitive data)
        await websocket.send_json(
            {
                "event": "connected",
                "family_id": family_id,
                "timestamp": utcnow().isoformat(),
                "data": {"heartbeat_interval_seconds": settings.WS_HEARTBEAT_INTERVAL_SECONDS},
            }
        )

        # Keepalive loop supporting client ping/pong and idle server ping
        heartbeat_timeout = settings.WS_HEARTBEAT_INTERVAL_SECONDS * 2
        while True:
            try:
                raw = await asyncio.wait_for(websocket.receive_text(), timeout=heartbeat_timeout)
            except asyncio.TimeoutError:
                # Re-verify user still belongs to the family on idle check
                active_user_id, active_family_id = _authenticate_ws_connection(token)
                if active_user_id is None or active_family_id != family_id:
                    await websocket.close(code=4401, reason="Session or membership expired")
                    break
                await websocket.send_json(
                    {
                        "event": "ping",
                        "family_id": family_id,
                        "timestamp": utcnow().isoformat(),
                        "data": {},
                    }
                )
                continue

            if raw == "ping":
                await websocket.send_json(
                    {
                        "event": EVENT_PONG,
                        "family_id": family_id,
                        "timestamp": utcnow().isoformat(),
                        "data": {},
                    }
                )
                continue

            try:
                message = json.loads(raw)
            except json.JSONDecodeError:
                continue

            if isinstance(message, dict) and message.get("type") in {"ping", "heartbeat"}:
                await websocket.send_json(
                    {
                        "event": EVENT_PONG,
                        "family_id": family_id,
                        "timestamp": utcnow().isoformat(),
                        "data": {},
                    }
                )
    except WebSocketDisconnect:
        pass
    finally:
        await ws_manager.disconnect(conn)
