from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AppServices, get_services, require_student_auth, require_teacher_auth
from app.core.learning_events.engine import compute_diff
from app.db.database import get_db
from app.db.models import FeedbackMessage, LearningEvent, PluginOutput, StudentParticipant
from app.schemas.domain import (
    FeedbackResponse,
    JoinSessionRequest,
    JoinSessionResponse,
    LearningEventResponse,
    SnapshotAtVersionResponse,
    StudentCardResponse,
    StudentDetailResponse,
    UpdateCaptureStatusRequest,
)

router = APIRouter(tags=["students"])


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _event_to_dto(ev: LearningEvent) -> LearningEventResponse:
    return LearningEventResponse(
        id=ev.id,
        session_id=ev.session_id,
        student_id=ev.student_id,
        student_code=ev.student_code,
        occurred_at=ev.occurred_at,
        segment_seq=ev.segment_seq,
        event_type=ev.event_type,
        previous_content=ev.previous_content,
        changed_content=ev.changed_content,
        current_content=ev.current_content,
        paper_region=ev.paper_region,
        content_kind=ev.content_kind,
        analysis_rationale=ev.analysis_rationale,
        uncertainty=ev.uncertainty,
        uncertainty_note=ev.uncertainty_note,
        document_version=ev.document_version,
        full_document_snapshot=ev.full_document_snapshot,
        data_source=ev.data_source,
    )


def _feedback_to_dto(fb: FeedbackMessage) -> FeedbackResponse:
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


def _student_to_card(
    st: StudentParticipant, plugin_alerts: list[dict] | None = None
) -> StudentCardResponse:
    return StudentCardResponse(
        id=st.id,
        session_id=st.session_id,
        student_code=st.student_code,
        display_label=st.display_label,
        connection_status=st.connection_status,
        capture_status=st.capture_status,
        ai_status=st.ai_status,
        last_seen_at=st.last_seen_at,
        last_analyzed_at=st.last_analyzed_at,
        last_segment_seq=st.last_segment_seq,
        current_document_version=st.current_document_version,
        current_content_preview=(st.current_content or "")[:240],
        recent_change_summary=st.recent_change_summary,
        data_source=st.data_source,
        export_approved=st.export_approved,
        plugin_alerts=plugin_alerts or [],
    )


@router.post("/api/students/join", response_model=JoinSessionResponse)
async def join_session(
    req: JoinSessionRequest,
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> JoinSessionResponse:
    try:
        session, student = await services.session_service.join_student(db, req)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    seg_dur = int(
        (session.ai_settings_json or {}).get(
            "segment_duration_sec", services.settings.default_segment_duration_sec
        )
    )
    ws_base = services.settings.public_server_url.rstrip("/").replace("http://", "ws://").replace("https://", "wss://")
    ws_url = f"{ws_base}/ws/student/{session.id}/{student.id}?token={student.access_token}"

    await services.realtime_hub.broadcast_teachers(
        session.id,
        "student_joined",
        {
            "student_id": student.id,
            "student_code": student.student_code,
            "display_label": student.display_label,
            "connection_status": student.connection_status,
        },
    )

    return JoinSessionResponse(
        session_id=session.id,
        session_title=session.title,
        session_status=session.status,
        join_code=session.join_code,
        student_id=student.id,
        student_code=student.student_code,
        display_label=student.display_label,
        access_token=student.access_token,
        segment_duration_sec=seg_dur,
        last_segment_seq=student.last_segment_seq,
        ws_url=ws_url,
    )


@router.get("/api/sessions/{session_id}/students", response_model=list[StudentCardResponse])
async def list_students(
    session_id: str,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
) -> list[StudentCardResponse]:
    students = list(
        (
            await db.scalars(
                select(StudentParticipant)
                .where(StudentParticipant.session_id == session_id)
                .order_by(StudentParticipant.student_code.asc())
            )
        ).all()
    )
    alerts = list(
        (
            await db.scalars(
                select(PluginOutput)
                .where(
                    PluginOutput.session_id == session_id,
                    PluginOutput.output_kind == "teacher_alert",
                )
                .order_by(PluginOutput.created_at.desc())
                .limit(100)
            )
        ).all()
    )
    alerts_by_student: dict[str, list[dict]] = {}
    for a in alerts:
        if a.student_id:
            bucket = alerts_by_student.setdefault(a.student_id, [])
            if len(bucket) < 3:
                bucket.append({"plugin_id": a.plugin_id, **(a.payload_json or {})})

    return [_student_to_card(st, alerts_by_student.get(st.id, [])) for st in students]


@router.get("/api/sessions/{session_id}/students/{student_id}", response_model=StudentDetailResponse)
async def get_student_detail(
    session_id: str,
    student_id: str,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> StudentDetailResponse:
    student = await db.get(StudentParticipant, student_id)
    if student is None or student.session_id != session_id:
        raise HTTPException(status_code=404, detail="Student not found in session")

    events = await services.event_engine.get_student_events(db, student_id)
    feedbacks = await services.feedback_service.list_student_feedbacks(db, student_id, include_cancelled=True)
    plugin_outputs = list(
        (
            await db.scalars(
                select(PluginOutput)
                .where(PluginOutput.session_id == session_id, PluginOutput.student_id == student_id)
                .order_by(PluginOutput.created_at.desc())
                .limit(50)
            )
        ).all()
    )
    prev_snapshot = events[-2].full_document_snapshot if len(events) >= 2 else ""
    latest_diff = compute_diff(prev_snapshot, student.current_content or "")

    alerts = [
        {"plugin_id": po.plugin_id, **(po.payload_json or {})}
        for po in plugin_outputs
        if po.output_kind == "teacher_alert"
    ][:3]

    return StudentDetailResponse(
        student=_student_to_card(student, alerts),
        full_content=student.current_content or "",
        events=[_event_to_dto(ev) for ev in events],
        feedbacks=[_feedback_to_dto(fb) for fb in feedbacks],
        plugin_outputs=[
            {
                "id": po.id,
                "plugin_id": po.plugin_id,
                "output_kind": po.output_kind,
                "payload": po.payload_json,
                "created_at": po.created_at.isoformat(),
            }
            for po in plugin_outputs
        ],
        latest_diff=latest_diff,
    )


@router.get(
    "/api/sessions/{session_id}/students/{student_id}/snapshot/{document_version}",
    response_model=SnapshotAtVersionResponse,
)
async def get_student_snapshot_at_version(
    session_id: str,
    student_id: str,
    document_version: int,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> SnapshotAtVersionResponse:
    student = await db.get(StudentParticipant, student_id)
    if student is None or student.session_id != session_id:
        raise HTTPException(status_code=404, detail="Student not found in session")

    target, content, diff = await services.event_engine.get_snapshot_at_version(
        db, student_id, document_version
    )
    return SnapshotAtVersionResponse(
        student_id=student_id,
        document_version=target.document_version if target else 0,
        occurred_at=target.occurred_at if target else None,
        content=content,
        diff_from_previous=diff,
    )


@router.patch("/api/sessions/{session_id}/students/{student_id}/capture-status")
async def update_capture_status(
    session_id: str,
    student_id: str,
    req: UpdateCaptureStatusRequest,
    auth_student: StudentParticipant = Depends(require_student_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> dict:
    if auth_student.id != student_id or auth_student.session_id != session_id:
        raise HTTPException(status_code=403, detail="Cannot modify another student's status")
    auth_student.capture_status = req.capture_status
    auth_student.last_seen_at = utcnow()
    if req.capture_status == "stopped":
        from app.db.models import PluginKVStore

        kv = await db.scalar(
            select(PluginKVStore).where(
                PluginKVStore.session_id == session_id,
                PluginKVStore.plugin_id == "korean_writing",
                PluginKVStore.student_id == student_id,
                PluginKVStore.store_key == "student_pedagogy",
            )
        )
        if kv and isinstance(kv.value_json, dict) and kv.value_json.get("held_question"):
            updated_kv = dict(kv.value_json)
            updated_kv["held_question"] = ""
            updated_kv["gatekeeper_status"] = "discarded_capture_off"
            updated_kv["gatekeeper_note"] = "촬영이 종료되어 대기 중이던 자동 질문을 폐기했습니다."
            kv.value_json = updated_kv
            kv.updated_at = utcnow()
    await db.commit()

    await services.realtime_hub.broadcast_teachers(
        session_id,
        "student_status",
        {
            "student_id": student_id,
            "capture_status": req.capture_status,
            "connection_status": auth_student.connection_status,
        },
    )
    return {"student_id": student_id, "capture_status": req.capture_status}


@router.patch("/api/sessions/{session_id}/students/{student_id}/export-approval")
async def set_export_approval(
    session_id: str,
    student_id: str,
    approved: bool = Query(...),
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
) -> dict:
    student = await db.get(StudentParticipant, student_id)
    if student is None or student.session_id != session_id:
        raise HTTPException(status_code=404, detail="Student not found in session")
    student.export_approved = approved
    await db.commit()
    return {"student_id": student_id, "export_approved": approved}


@router.get("/api/students/me/feedbacks", response_model=list[FeedbackResponse])
async def get_my_feedbacks(
    auth_student: StudentParticipant = Depends(require_student_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> list[FeedbackResponse]:
    fbs = await services.feedback_service.list_student_feedbacks(db, auth_student.id)
    return [_feedback_to_dto(fb) for fb in fbs]
