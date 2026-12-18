from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from fastapi import WebSocket


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class RealtimeHub:
    """Manages teacher and student WebSocket rooms per class session."""

    def __init__(self) -> None:
        self._teacher_sockets: dict[str, set[WebSocket]] = defaultdict(set)
        self._student_sockets: dict[tuple[str, str], set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def connect_teacher(self, session_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._teacher_sockets[session_id].add(websocket)

    async def disconnect_teacher(self, session_id: str, websocket: WebSocket) -> None:
        async with self._lock:
            self._teacher_sockets[session_id].discard(websocket)

    async def connect_student(self, session_id: str, student_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._student_sockets[(session_id, student_id)].add(websocket)

    async def disconnect_student(self, session_id: str, student_id: str, websocket: WebSocket) -> None:
        async with self._lock:
            self._student_sockets[(session_id, student_id)].discard(websocket)

    async def broadcast_teachers(self, session_id: str, event_name: str, payload: dict[str, Any]) -> None:
        envelope = {
            "type": event_name,
            "timestamp": utcnow_iso(),
            "payload": payload,
        }
        async with self._lock:
            sockets = list(self._teacher_sockets.get(session_id, set()))
        dead: list[WebSocket] = []
        for ws in sockets:
            try:
                await ws.send_json(envelope)
            except Exception:
                dead.append(ws)
        if dead:
            async with self._lock:
                for ws in dead:
                    self._teacher_sockets[session_id].discard(ws)

    async def send_to_student(
        self, session_id: str, student_id: str, event_name: str, payload: dict[str, Any]
    ) -> None:
        envelope = {
            "type": event_name,
            "timestamp": utcnow_iso(),
            "payload": payload,
        }
        key = (session_id, student_id)
        async with self._lock:
            sockets = list(self._student_sockets.get(key, set()))
        dead: list[WebSocket] = []
        for ws in sockets:
            try:
                await ws.send_json(envelope)
            except Exception:
                dead.append(ws)
        if dead:
            async with self._lock:
                for ws in dead:
                    self._student_sockets[key].discard(ws)

    async def broadcast_all_students(self, session_id: str, event_name: str, payload: dict[str, Any]) -> None:
        async with self._lock:
            matching_keys = [k for k in self._student_sockets.keys() if k[0] == session_id]
        for _, student_id in matching_keys:
            await self.send_to_student(session_id, student_id, event_name, payload)
