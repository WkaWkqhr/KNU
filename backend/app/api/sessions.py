from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AppServices, get_services, require_teacher_auth
from app.core.session.service import build_qr_payload, render_qr_png_bytes
from app.db.database import get_db
from app.db.models import ClassSession
from app.schemas.domain import (
    CreateSessionRequest,
    SessionSummaryResponse,
    UpdateSessionAISettingsRequest,
)

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


async def _to_summary(
    db: AsyncSession, services: AppServices, session: ClassSession
) -> SessionSummaryResponse:
    total, online = await services.session_service.get_student_counts(db, session.id)
    req_mode = (session.ai_settings_json or {}).get("analysis_mode")
    eff_mode = services.analysis_service.resolve_mode(req_mode)
    qr_payload = build_qr_payload(services.settings.public_server_url, session.join_code, session.id)
    return SessionSummaryResponse(
        id=session.id,
        title=session.title,
        subject=session.subject,
        join_code=session.join_code,
        status=session.status,
        learning_goal=session.learning_goal,
        assignment_prompt=session.assignment_prompt,
        reference_materials=list(session.reference_materials_json or []),
        ai_settings=dict(session.ai_settings_json or {}),
        student_count=total,
        online_count=online,
        effective_ai_mode=eff_mode,
        has_openai_api_key=services.settings.has_openai_api_key,
        qr_payload=qr_payload,
        created_at=session.created_at,
        started_at=session.started_at,
        ended_at=session.ended_at,
    )


@router.post("", response_model=SessionSummaryResponse, status_code=status.HTTP_201_CREATED)
async def create_session(
    req: CreateSessionRequest,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> SessionSummaryResponse:
    session = await services.session_service.create_session(db, req)
    return await _to_summary(db, services, session)


@router.get("", response_model=list[SessionSummaryResponse])
async def list_sessions(
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> list[SessionSummaryResponse]:
    sessions = await services.session_service.list_sessions(db)
    return [await _to_summary(db, services, s) for s in sessions]


@router.get("/{session_id}", response_model=SessionSummaryResponse)
async def get_session(
    session_id: str,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> SessionSummaryResponse:
    session = await services.session_service.get_session(db, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return await _to_summary(db, services, session)


@router.get("/{session_id}/qr")
async def get_session_qr(
    session_id: str,
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> Response:
    session = await services.session_service.get_session(db, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    payload = build_qr_payload(services.settings.public_server_url, session.join_code, session.id)
    png_bytes = render_qr_png_bytes(payload)
    return Response(content=png_bytes, media_type="image/png")


@router.post("/{session_id}/start", response_model=SessionSummaryResponse)
async def start_session(
    session_id: str,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> SessionSummaryResponse:
    session = await services.session_service.get_session(db, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    session = await services.session_service.transition_status(db, session, "active")
    await services.plugin_manager.dispatch_session_start(db, session_id)
    await services.realtime_hub.broadcast_teachers(session_id, "session_status", {"status": "active"})
    await services.realtime_hub.broadcast_all_students(session_id, "session_status", {"status": "active"})
    return await _to_summary(db, services, session)


@router.post("/{session_id}/pause", response_model=SessionSummaryResponse)
async def pause_session(
    session_id: str,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> SessionSummaryResponse:
    session = await services.session_service.get_session(db, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    session = await services.session_service.transition_status(db, session, "paused")
    await services.realtime_hub.broadcast_teachers(session_id, "session_status", {"status": "paused"})
    await services.realtime_hub.broadcast_all_students(session_id, "session_status", {"status": "paused"})
    return await _to_summary(db, services, session)


@router.post("/{session_id}/end", response_model=SessionSummaryResponse)
async def end_session(
    session_id: str,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> SessionSummaryResponse:
    session = await services.session_service.get_session(db, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    session = await services.session_service.transition_status(db, session, "ended")
    await services.plugin_manager.dispatch_session_end(db, session_id)
    services.voyage_service.purge_session(session_id)
    await services.realtime_hub.broadcast_teachers(session_id, "session_status", {"status": "ended"})
    await services.realtime_hub.broadcast_all_students(session_id, "session_status", {"status": "ended"})
    return await _to_summary(db, services, session)


@router.patch("/{session_id}/ai-settings", response_model=SessionSummaryResponse)
async def update_ai_settings(
    session_id: str,
    req: UpdateSessionAISettingsRequest,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> SessionSummaryResponse:
    session = await services.session_service.get_session(db, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    session.ai_settings_json = req.ai_settings.model_dump()
    await db.commit()
    await db.refresh(session)
    services.pipeline.update_max_concurrency(req.ai_settings.max_concurrent_requests)
    await services.realtime_hub.broadcast_all_students(
        session_id,
        "config_updated",
        {"segment_duration_sec": req.ai_settings.segment_duration_sec},
    )
    return await _to_summary(db, services, session)


@router.get("/{session_id}/export")
async def export_session_records(
    session_id: str,
    include_unapproved: bool = Query(default=False),
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> dict:
    try:
        return await services.session_service.export_approved_records(
            db, session_id, include_unapproved=include_unapproved
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="Session not found")


@router.delete("/{session_id}")
async def delete_session(
    session_id: str,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> dict:
    try:
        services.voyage_service.purge_session(session_id)
        return await services.session_service.delete_session_data(db, session_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="Session not found")
