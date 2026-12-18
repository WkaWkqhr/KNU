from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import FeedbackMessage, StudentParticipant
from app.schemas.domain import FeedbackSource


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class FeedbackService:
    async def create_feedback(
        self,
        db: AsyncSession,
        session_id: str,
        student_id: str,
        source: FeedbackSource,
        message: str,
        title: str = "",
        plugin_id: str | None = None,
        feedback_type: str = "text",
        target_event_id: str | None = None,
        target_excerpt: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> FeedbackMessage:
        student = await db.get(StudentParticipant, student_id)
        if student is None or student.session_id != session_id:
            raise LookupError("Student not found in session")

        default_title = "교사 피드백" if source == FeedbackSource.TEACHER else f"AI 피드백 ({plugin_id or 'plugin'})"
        fb = FeedbackMessage(
            session_id=session_id,
            student_id=student_id,
            source=source.value,
            plugin_id=plugin_id,
            feedback_type=feedback_type,
            title=title or default_title,
            message=message,
            target_event_id=target_event_id,
            target_excerpt=target_excerpt,
            status="active",
            metadata_json=metadata or {},
        )
        db.add(fb)
        await db.commit()
        await db.refresh(fb)
        return fb

    async def update_feedback(
        self,
        db: AsyncSession,
        feedback_id: str,
        message: str | None = None,
        status: str | None = None,
    ) -> FeedbackMessage:
        fb = await db.get(FeedbackMessage, feedback_id)
        if fb is None:
            raise LookupError("Feedback not found")
        if message is not None:
            fb.message = message
            if status is None:
                fb.status = "updated"
        if status is not None:
            fb.status = status
        fb.updated_at = utcnow()
        await db.commit()
        await db.refresh(fb)
        return fb

    async def list_student_feedbacks(
        self,
        db: AsyncSession,
        student_id: str,
        include_cancelled: bool = False,
    ) -> list[FeedbackMessage]:
        q = select(FeedbackMessage).where(FeedbackMessage.student_id == student_id)
        if not include_cancelled:
            q = q.where(FeedbackMessage.status != "cancelled")
        res = await db.scalars(q.order_by(FeedbackMessage.created_at.desc()))
        return list(res.all())
