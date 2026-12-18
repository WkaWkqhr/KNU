from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AppServices, get_services, require_student_auth, require_teacher_auth
from app.core.queue.pipeline import QueuedSegmentJob
from app.db.database import get_db
from app.db.models import ClassSession, StudentParticipant, VideoSegment
from app.schemas.domain import VideoUploadResponse

router = APIRouter(tags=["video"])


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _parse_iso(ts: str | None) -> datetime:
    if not ts:
        return utcnow()
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return utcnow()


@router.post(
    "/api/sessions/{session_id}/students/{student_id}/segments",
    response_model=VideoUploadResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_video_segment(
    session_id: str,
    student_id: str,
    segment_seq: int = Form(..., ge=1),
    duration_sec: float = Form(default=8.0, ge=0.5, le=120.0),
    captured_at: str | None = Form(default=None),
    mock_hint_json: str | None = Form(default=None),
    file: UploadFile = File(...),
    auth_student: StudentParticipant = Depends(require_student_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> VideoUploadResponse:
    if auth_student.id != student_id or auth_student.session_id != session_id:
        raise HTTPException(status_code=403, detail="Student token does not match target student/session")

    session = await db.get(ClassSession, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    if session.status == "ended":
        raise HTTPException(status_code=400, detail="Session has ended")

    # Duplicate segment check
    existing = await db.scalar(
        select(VideoSegment).where(
            VideoSegment.session_id == session_id,
            VideoSegment.student_id == student_id,
            VideoSegment.segment_seq == segment_seq,
        )
    )
    if existing is not None:
        return VideoUploadResponse(
            segment_id=existing.id,
            student_id=student_id,
            segment_seq=segment_seq,
            status="discarded_duplicate",
            queue_depth=services.pipeline.student_queue_depth(student_id),
            analysis_mode=existing.analysis_mode,
            received_at=existing.received_at,
        )

    raw_bytes = await file.read()
    ext = Path(file.filename or "segment.mp4").suffix or ".mp4"
    try:
        temp_path = await services.video_manager.save_bytes(
            session_id=session_id,
            student_id=student_id,
            segment_seq=segment_seq,
            content=raw_bytes,
            ext=ext,
        )
    except ValueError as exc:
        raise HTTPException(status_code=413, detail=str(exc))

    req_mode = (session.ai_settings_json or {}).get("analysis_mode")
    eff_mode = services.analysis_service.resolve_mode(req_mode)
    data_source = "real_ai" if eff_mode.startswith("astra_") else "mock"

    mock_hint = None
    if mock_hint_json:
        try:
            mock_hint = json.loads(mock_hint_json)
        except json.JSONDecodeError:
            mock_hint = None

    seg = VideoSegment(
        session_id=session_id,
        student_id=student_id,
        segment_seq=segment_seq,
        duration_sec=duration_sec,
        file_size_bytes=len(raw_bytes),
        captured_at=_parse_iso(captured_at),
        received_at=utcnow(),
        status="queued",
        analysis_mode=eff_mode,
        data_source=data_source,
    )
    db.add(seg)
    auth_student.last_seen_at = utcnow()
    auth_student.connection_status = "online"
    auth_student.capture_status = "recording"
    auth_student.ai_status = "queued"
    await db.commit()
    await db.refresh(seg)

    queue_depth = await services.pipeline.enqueue(
        QueuedSegmentJob(
            segment_id=seg.id,
            session_id=session_id,
            student_id=student_id,
            segment_seq=segment_seq,
            video_path=temp_path,
            duration_sec=duration_sec,
            mock_hint=mock_hint,
        )
    )

    return VideoUploadResponse(
        segment_id=seg.id,
        student_id=student_id,
        segment_seq=segment_seq,
        status="queued",
        queue_depth=queue_depth,
        analysis_mode=eff_mode,
        received_at=seg.received_at,
    )


@router.post(
    "/api/sessions/{session_id}/students/{student_id}/segments/demo-trigger",
    response_model=VideoUploadResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def trigger_mock_demo_segment(
    session_id: str,
    student_id: str,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> VideoUploadResponse:
    """
    Teacher-only explicit MOCK simulation endpoint so dashboards can be verified
    without a physical phone. Always stamped data_source='mock'.
    """
    student = await db.get(StudentParticipant, student_id)
    if student is None or student.session_id != session_id:
        raise HTTPException(status_code=404, detail="Student not found in session")

    max_seq = await db.scalar(
        select(VideoSegment.segment_seq)
        .where(VideoSegment.student_id == student_id)
        .order_by(VideoSegment.segment_seq.desc())
        .limit(1)
    )
    next_seq = int(max_seq or 0) + 1
    temp_path = await services.video_manager.save_bytes(
        session_id=session_id,
        student_id=student_id,
        segment_seq=next_seq,
        content=b"MOCK_VIDEO_PLACEHOLDER",
        ext=".mp4",
    )

    seg = VideoSegment(
        session_id=session_id,
        student_id=student_id,
        segment_seq=next_seq,
        duration_sec=float(services.settings.default_segment_duration_sec),
        file_size_bytes=22,
        captured_at=utcnow(),
        received_at=utcnow(),
        status="queued",
        analysis_mode="mock",
        data_source="mock",
    )
    db.add(seg)
    student.capture_status = "recording"
    student.ai_status = "queued"
    await db.commit()
    await db.refresh(seg)

    # Force mock mode even if session has auto, since no real video was captured
    session = await db.get(ClassSession, session_id)
    if session and (session.ai_settings_json or {}).get("analysis_mode") != "mock":
        # Pass an empty hint? Better: pass None only when effective mode is mock;
        # if real key IS set, use an explicit mock_hint from progression so real API isn't called on placeholder bytes.
        idx = (next_seq - 1) % len(services.analysis_service.mock.DEFAULT_KOREAN_PROGRESSION)
        ev_type, prev_c, changed_c, full_doc, region, rationale, unc = (
            services.analysis_service.mock.DEFAULT_KOREAN_PROGRESSION[idx]
        )
        hint = {
            "event_type": ev_type,
            "previous_content": prev_c,
            "changed_content": changed_c,
            "current_content": changed_c or full_doc,
            "full_document_text": full_doc,
            "paper_region": region,
            "analysis_rationale": rationale,
            "uncertainty": unc,
            "recent_change_summary": f"[모의 데이터] 구간 #{next_seq}: {ev_type}",
        }
    else:
        hint = None

    queue_depth = await services.pipeline.enqueue(
        QueuedSegmentJob(
            segment_id=seg.id,
            session_id=session_id,
            student_id=student_id,
            segment_seq=next_seq,
            video_path=temp_path,
            duration_sec=seg.duration_sec,
            mock_hint=hint,
        )
    )
    return VideoUploadResponse(
        segment_id=seg.id,
        student_id=student_id,
        segment_seq=next_seq,
        status="queued",
        queue_depth=queue_depth,
        analysis_mode="mock",
        received_at=seg.received_at,
    )
