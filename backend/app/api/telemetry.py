from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AppServices, get_services, require_teacher_auth
from app.db.database import get_db
from app.db.models import ClassSession, VideoSegment
from app.schemas.domain import (
    DisplayAckRequest,
    SegmentTelemetryItem,
    TelemetrySummaryResponse,
)

router = APIRouter(prefix="/api/sessions/{session_id}/telemetry", tags=["telemetry"])


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _diff_ms(start: datetime | None, end: datetime | None) -> float | None:
    if start is None or end is None:
        return None
    s = start if start.tzinfo else start.replace(tzinfo=timezone.utc)
    e = end if end.tzinfo else end.replace(tzinfo=timezone.utc)
    return round(max(0.0, (e - s).total_seconds() * 1000.0), 2)


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 2)


@router.get("", response_model=TelemetrySummaryResponse)
async def get_telemetry_summary(
    session_id: str,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> TelemetrySummaryResponse:
    session = await db.get(ClassSession, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")

    segments = list(
        (
            await db.scalars(
                select(VideoSegment)
                .where(VideoSegment.session_id == session_id)
                .order_by(VideoSegment.received_at.desc())
                .limit(200)
            )
        ).all()
    )

    ai_ms_list: list[float] = []
    e2e_ms_list: list[float] = []
    real_count = 0
    mock_count = 0
    total_cost = 0.0
    items: list[SegmentTelemetryItem] = []

    for seg in segments:
        up_ms = _diff_ms(seg.captured_at, seg.received_at)
        q_ms = _diff_ms(seg.received_at, seg.analysis_started_at)
        ai_ms = _diff_ms(seg.analysis_started_at, seg.analysis_completed_at)
        e2e_comp = _diff_ms(seg.captured_at, seg.analysis_completed_at)
        e2e_disp = _diff_ms(seg.captured_at, seg.displayed_at)

        if seg.status == "completed":
            if seg.data_source == "real_ai":
                real_count += 1
            else:
                mock_count += 1
            if ai_ms is not None:
                ai_ms_list.append(ai_ms)
            best_e2e = e2e_disp if e2e_disp is not None else e2e_comp
            if best_e2e is not None:
                e2e_ms_list.append(best_e2e)
        total_cost += float(seg.estimated_cost_usd or 0.0)

        if len(items) < 40:
            items.append(
                SegmentTelemetryItem(
                    segment_id=seg.id,
                    student_id=seg.student_id,
                    segment_seq=seg.segment_seq,
                    status=seg.status,
                    analysis_mode=seg.analysis_mode,
                    data_source=seg.data_source,
                    duration_sec=seg.duration_sec,
                    upload_to_receive_ms=up_ms,
                    queue_wait_ms=q_ms,
                    ai_inference_ms=ai_ms,
                    e2e_capture_to_complete_ms=e2e_comp,
                    e2e_capture_to_display_ms=e2e_disp,
                    input_tokens=seg.input_tokens,
                    cached_input_tokens=seg.cached_input_tokens,
                    output_tokens=seg.output_tokens,
                    estimated_cost_usd=seg.estimated_cost_usd,
                    local_file_deleted=seg.local_file_deleted,
                    openai_file_deleted=seg.openai_file_deleted,
                )
            )

    req_mode = (session.ai_settings_json or {}).get("analysis_mode")
    eff_mode = services.analysis_service.resolve_mode(req_mode)

    return TelemetrySummaryResponse(
        effective_ai_mode=eff_mode,
        has_openai_api_key=services.settings.has_openai_api_key,
        active_workers=services.pipeline.active_workers,
        max_concurrent_requests=services.settings.ai_max_concurrent_requests,
        queued_segments_total=services.pipeline.total_queued,
        total_segments_processed=real_count + mock_count,
        real_ai_segments=real_count,
        mock_segments=mock_count,
        avg_ai_inference_ms=round(sum(ai_ms_list) / len(ai_ms_list), 2) if ai_ms_list else 0.0,
        p95_ai_inference_ms=_percentile(ai_ms_list, 95.0),
        avg_e2e_ms=round(sum(e2e_ms_list) / len(e2e_ms_list), 2) if e2e_ms_list else 0.0,
        p95_e2e_ms=_percentile(e2e_ms_list, 95.0),
        total_estimated_cost_usd=round(total_cost, 6),
        recent_segments=items,
    )


@router.post("/display-ack")
async def ack_teacher_display(
    session_id: str,
    req: DisplayAckRequest,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
) -> dict:
    now = utcnow()
    updated = 0
    for seg_id in req.segment_ids:
        seg = await db.get(VideoSegment, seg_id)
        if seg and seg.session_id == session_id and seg.displayed_at is None:
            seg.displayed_at = now
            updated += 1
    await db.commit()
    return {"acked": updated}
