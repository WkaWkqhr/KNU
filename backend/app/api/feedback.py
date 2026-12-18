from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AppServices, get_services, require_teacher_auth
from app.db.database import get_db
from app.db.models import FeedbackMessage
from app.schemas.domain import (
    CreateTeacherFeedbackRequest,
    FeedbackResponse,
    FeedbackSource,
    UpdateFeedbackRequest,
)

router = APIRouter(prefix="/api/sessions/{session_id}/feedback", tags=["feedback"])


def _to_dto(fb: FeedbackMessage) -> FeedbackResponse:
    return FeedbackResponse(
        id=fb.id,
        session_id=fb.session_id,
        student_id=fb.student_id,
        source=fb.source,
        plugin_id=fb.plugin_id,
        feedback_type=fb.feedback_type,
        title=fb.title,
        message=fb.message,
        target_event_id=fb.target_event_id,
        target_excerpt=fb.target_excerpt,
        status=fb.status,
        metadata=dict(fb.metadata_json or {}),
        created_at=fb.created_at,
        updated_at=fb.updated_at,
    )


@router.post("", response_model=FeedbackResponse, status_code=status.HTTP_201_CREATED)
async def send_teacher_feedback(
    session_id: str,
    req: CreateTeacherFeedbackRequest,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> FeedbackResponse:
    try:
        fb = await services.feedback_service.create_feedback(
            db=db,
            session_id=session_id,
            student_id=req.student_id,
            source=FeedbackSource.TEACHER,
            title=req.title,
            message=req.message,
            feedback_type=req.feedback_type,
            target_event_id=req.target_event_id,
            target_excerpt=req.target_excerpt,
            metadata=req.metadata,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    dto = _to_dto(fb)
    payload = dto.model_dump(mode="json")
    await services.realtime_hub.send_to_student(session_id, req.student_id, "feedback_created", payload)
    await services.realtime_hub.broadcast_teachers(session_id, "feedback_created", payload)
    return dto


@router.patch("/{feedback_id}", response_model=FeedbackResponse)
async def update_feedback(
    session_id: str,
    feedback_id: str,
    req: UpdateFeedbackRequest,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> FeedbackResponse:
    try:
        fb = await services.feedback_service.update_feedback(
            db=db,
            feedback_id=feedback_id,
            message=req.message,
            status=req.status,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    dto = _to_dto(fb)
    payload = dto.model_dump(mode="json")
    await services.realtime_hub.send_to_student(session_id, fb.student_id, "feedback_updated", payload)
    await services.realtime_hub.broadcast_teachers(session_id, "feedback_updated", payload)
    return dto


@router.get("/student/{student_id}", response_model=list[FeedbackResponse])
async def list_student_feedbacks(
    session_id: str,
    student_id: str,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> list[FeedbackResponse]:
    fbs = await services.feedback_service.list_student_feedbacks(db, student_id, include_cancelled=True)
    return [_to_dto(fb) for fb in fbs if fb.session_id == session_id]
