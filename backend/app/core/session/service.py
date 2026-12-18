from __future__ import annotations

import io
import json
import secrets
import string
from datetime import datetime, timezone
from typing import Any

import qrcode
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.core.video.manager import TempVideoManager
from app.db.models import (
    ClassSession,
    FeedbackMessage,
    LearningEvent,
    PluginOutput,
    SessionPlugin,
    StudentParticipant,
)
from app.schemas.domain import CreateSessionRequest, JoinSessionRequest

JOIN_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def generate_join_code(length: int = 6) -> str:
    return "".join(secrets.choice(JOIN_CODE_ALPHABET) for _ in range(length))


def build_qr_payload(server_url: str, join_code: str, session_id: str) -> str:
    return json.dumps(
        {
            "app": "eduai-student",
            "version": 1,
            "server_url": server_url.rstrip("/"),
            "join_code": join_code,
            "session_id": session_id,
        },
        ensure_ascii=False,
    )


def render_qr_png_bytes(payload: str) -> bytes:
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class SessionService:
    def __init__(
        self,
        settings: Settings | None = None,
        video_manager: TempVideoManager | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.video_manager = video_manager or TempVideoManager(self.settings)

    async def _unique_join_code(self, db: AsyncSession) -> str:
        for _ in range(20):
            code = generate_join_code()
            exists = await db.scalar(select(ClassSession.id).where(ClassSession.join_code == code))
            if not exists:
                return code
        return generate_join_code(8)

    async def create_session(self, db: AsyncSession, req: CreateSessionRequest) -> ClassSession:
        join_code = await self._unique_join_code(db)
        session = ClassSession(
            title=req.title.strip(),
            subject=req.subject.strip() or "general",
            join_code=join_code,
            status="created",
            learning_goal=req.learning_goal,
            assignment_prompt=req.assignment_prompt,
            reference_materials_json=list(req.reference_materials),
            ai_settings_json=req.ai_settings.model_dump(),
        )
        db.add(session)
        await db.flush()

        for plugin_id in req.enabled_plugins:
            db.add(
                SessionPlugin(
                    session_id=session.id,
                    plugin_id=plugin_id,
                    enabled=True,
                    config_json={},
                )
            )
        await db.commit()
        await db.refresh(session)
        return session

    async def get_session(self, db: AsyncSession, session_id: str) -> ClassSession | None:
        return await db.get(ClassSession, session_id)

    async def list_sessions(self, db: AsyncSession) -> list[ClassSession]:
        result = await db.scalars(select(ClassSession).order_by(ClassSession.created_at.desc()))
        return list(result.all())

    async def get_student_counts(self, db: AsyncSession, session_id: str) -> tuple[int, int]:
        total = await db.scalar(
            select(func.count(StudentParticipant.id)).where(StudentParticipant.session_id == session_id)
        )
        online = await db.scalar(
            select(func.count(StudentParticipant.id)).where(
                StudentParticipant.session_id == session_id,
                StudentParticipant.connection_status == "online",
            )
        )
        return int(total or 0), int(online or 0)

    async def transition_status(
        self, db: AsyncSession, session: ClassSession, new_status: str
    ) -> ClassSession:
        session.status = new_status
        now = utcnow()
        if new_status == "active" and session.started_at is None:
            session.started_at = now
        elif new_status == "ended":
            session.ended_at = now
        await db.commit()
        await db.refresh(session)
        return session

    async def join_student(self, db: AsyncSession, req: JoinSessionRequest) -> tuple[ClassSession, StudentParticipant]:
        code = req.join_code.strip().upper()
        session = await db.scalar(select(ClassSession).where(ClassSession.join_code == code))
        if session is None:
            raise LookupError("Invalid join code")
        if session.status == "ended":
            raise ValueError("Cannot join an ended session")

        student_code = req.student_code.strip()
        existing = await db.scalar(
            select(StudentParticipant).where(
                StudentParticipant.session_id == session.id,
                StudentParticipant.student_code == student_code,
            )
        )
        if existing is not None:
            existing.connection_status = "online"
            existing.last_seen_at = utcnow()
            if req.display_label:
                existing.display_label = req.display_label.strip()
            await db.commit()
            await db.refresh(existing)
            return session, existing

        label = (req.display_label or student_code).strip()
        student = StudentParticipant(
            session_id=session.id,
            student_code=student_code,
            display_label=label,
            access_token=secrets.token_urlsafe(32),
            connection_status="online",
            capture_status="idle",
            ai_status="idle",
            last_seen_at=utcnow(),
        )
        db.add(student)
        await db.commit()
        await db.refresh(student)
        return session, student

    async def delete_session_data(self, db: AsyncSession, session_id: str) -> dict[str, Any]:
        """Privacy & lifecycle: delete session and cascade-delete all student records + temp videos."""
        session = await db.get(ClassSession, session_id)
        if session is None:
            raise LookupError("Session not found")
        removed_files = self.video_manager.cleanup_session_files(session_id)
        await db.delete(session)
        await db.commit()
        return {
            "session_id": session_id,
            "deleted": True,
            "temp_video_files_removed": removed_files,
        }

    async def export_approved_records(
        self, db: AsyncSession, session_id: str, include_unapproved: bool = False
    ) -> dict[str, Any]:
        session = await db.get(ClassSession, session_id)
        if session is None:
            raise LookupError("Session not found")

        q = select(StudentParticipant).where(StudentParticipant.session_id == session_id)
        if not include_unapproved:
            q = q.where(StudentParticipant.export_approved.is_(True))
        students = list((await db.scalars(q.order_by(StudentParticipant.student_code.asc()))).all())

        student_records: list[dict[str, Any]] = []
        for st in students:
            events = list(
                (
                    await db.scalars(
                        select(LearningEvent)
                        .where(LearningEvent.student_id == st.id)
                        .order_by(LearningEvent.document_version.asc(), LearningEvent.occurred_at.asc())
                    )
                ).all()
            )
            feedbacks = list(
                (
                    await db.scalars(
                        select(FeedbackMessage)
                        .where(FeedbackMessage.student_id == st.id)
                        .order_by(FeedbackMessage.created_at.asc())
                    )
                ).all()
            )
            plugin_outputs = list(
                (
                    await db.scalars(
                        select(PluginOutput)
                        .where(PluginOutput.session_id == session_id, PluginOutput.student_id == st.id)
                        .order_by(PluginOutput.created_at.asc())
                    )
                ).all()
            )
            student_records.append(
                {
                    "student_id": st.id,
                    "student_code": st.student_code,
                    "display_label": st.display_label,
                    "export_approved": st.export_approved,
                    "data_source": st.data_source,
                    "final_document_version": st.current_document_version,
                    "final_content": st.current_content,
                    "events": [
                        {
                            "id": ev.id,
                            "occurred_at": ev.occurred_at.isoformat(),
                            "segment_seq": ev.segment_seq,
                            "event_type": ev.event_type,
                            "previous_content": ev.previous_content,
                            "changed_content": ev.changed_content,
                            "current_content": ev.current_content,
                            "paper_region": ev.paper_region,
                            "content_kind": ev.content_kind,
                            "analysis_rationale": ev.analysis_rationale,
                            "uncertainty": ev.uncertainty,
                            "document_version": ev.document_version,
                            "data_source": ev.data_source,
                        }
                        for ev in events
                    ],
                    "feedbacks": [
                        {
                            "id": fb.id,
                            "source": fb.source,
                            "plugin_id": fb.plugin_id,
                            "title": fb.title,
                            "message": fb.message,
                            "target_event_id": fb.target_event_id,
                            "target_excerpt": fb.target_excerpt,
                            "status": fb.status,
                            "created_at": fb.created_at.isoformat(),
                        }
                        for fb in feedbacks
                    ],
                    "plugin_outputs": [
                        {
                            "plugin_id": po.plugin_id,
                            "output_kind": po.output_kind,
                            "payload": po.payload_json,
                            "created_at": po.created_at.isoformat(),
                        }
                        for po in plugin_outputs
                    ],
                }
            )

        return {
            "export_version": "1.0",
            "exported_at": utcnow().isoformat(),
            "session": {
                "id": session.id,
                "title": session.title,
                "subject": session.subject,
                "status": session.status,
                "learning_goal": session.learning_goal,
                "assignment_prompt": session.assignment_prompt,
                "started_at": session.started_at.isoformat() if session.started_at else None,
                "ended_at": session.ended_at.isoformat() if session.ended_at else None,
            },
            "approved_only": not include_unapproved,
            "student_count": len(student_records),
            "students": student_records,
        }
