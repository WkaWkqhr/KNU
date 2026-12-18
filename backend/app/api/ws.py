from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from app.api.deps import AppServices
from app.db.database import get_session_factory
from app.db.models import StudentParticipant

router = APIRouter(tags=["websocket"])


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@router.websocket("/ws/teacher/{session_id}")
async def teacher_websocket(
    websocket: WebSocket,
    session_id: str,
    token: str | None = Query(default=None),
) -> None:
    services: AppServices = websocket.app.state.services
    expected = services.settings.teacher_auth_token.strip()
    if expected and token != expected:
        await websocket.close(code=4401)
        return

    await services.realtime_hub.connect_teacher(session_id, websocket)
    try:
        while True:
            msg = await websocket.receive_json()
            if isinstance(msg, dict) and msg.get("type") == "ping":
                await websocket.send_json({"type": "pong", "timestamp": utcnow().isoformat()})
    except WebSocketDisconnect:
        pass
    finally:
        await services.realtime_hub.disconnect_teacher(session_id, websocket)


@router.websocket("/ws/student/{session_id}/{student_id}")
async def student_websocket(
    websocket: WebSocket,
    session_id: str,
    student_id: str,
    token: str = Query(...),
) -> None:
    services: AppServices = websocket.app.state.services
    factory = get_session_factory()

    async with factory() as db:
        student = await db.get(StudentParticipant, student_id)
        if student is None or student.session_id != session_id or student.access_token != token:
            await websocket.close(code=4401)
            return
        student.connection_status = "online"
        student.last_seen_at = utcnow()
        await db.commit()

    await services.realtime_hub.connect_student(session_id, student_id, websocket)
    await services.realtime_hub.broadcast_teachers(
        session_id,
        "student_status",
        {"student_id": student_id, "connection_status": "online"},
    )

    try:
        while True:
            msg = await websocket.receive_json()
            if isinstance(msg, dict) and msg.get("type") == "ping":
                await websocket.send_json({"type": "pong", "timestamp": utcnow().isoformat()})
    except WebSocketDisconnect:
        pass
    finally:
        await services.realtime_hub.disconnect_student(session_id, student_id, websocket)
        async with factory() as db:
            student = await db.get(StudentParticipant, student_id)
            if student is not None:
                student.connection_status = "offline"
                student.last_seen_at = utcnow()
                await db.commit()
        await services.realtime_hub.broadcast_teachers(
            session_id,
            "student_status",
            {"student_id": student_id, "connection_status": "offline"},
        )
