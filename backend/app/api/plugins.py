from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AppServices, get_services, require_teacher_auth
from app.db.database import get_db
from app.db.models import PluginOutput, SessionPlugin
from app.schemas.domain import (
    FeedbackResponse,
    PluginInfoResponse,
    PluginTestFeedbackRequest,
    TogglePluginRequest,
)

router = APIRouter(prefix="/api/sessions/{session_id}/plugins", tags=["plugins"])


@router.get("", response_model=list[PluginInfoResponse])
async def list_session_plugins(
    session_id: str,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> list[PluginInfoResponse]:
    rows = list(
        (await db.scalars(select(SessionPlugin).where(SessionPlugin.session_id == session_id))).all()
    )
    row_by_pid = {r.plugin_id: r for r in rows}

    results: list[PluginInfoResponse] = []
    for plugin in services.plugin_manager.list_registered():
        meta = plugin.metadata
        row = row_by_pid.get(meta.plugin_id)
        err_count, last_err = services.plugin_manager.get_plugin_diagnostics(meta.plugin_id)
        results.append(
            PluginInfoResponse(
                plugin_id=meta.plugin_id,
                name=meta.name,
                version=meta.version,
                description=meta.description,
                permissions=sorted([p.value for p in meta.permissions]),
                enabled=bool(row.enabled) if row else False,
                config=dict(row.config_json or {}) if row else {},
                error_count=err_count,
                last_error=last_err,
            )
        )
    return results


@router.put("/{plugin_id}", response_model=PluginInfoResponse)
async def toggle_plugin(
    session_id: str,
    plugin_id: str,
    req: TogglePluginRequest,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> PluginInfoResponse:
    try:
        row = await services.plugin_manager.set_session_plugin_state(
            db=db,
            session_id=session_id,
            plugin_id=plugin_id,
            enabled=req.enabled,
            config=req.config,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    plugin = services.plugin_manager.get_plugin(plugin_id)
    assert plugin is not None
    meta = plugin.metadata
    err_count, last_err = services.plugin_manager.get_plugin_diagnostics(plugin_id)
    return PluginInfoResponse(
        plugin_id=meta.plugin_id,
        name=meta.name,
        version=meta.version,
        description=meta.description,
        permissions=sorted([p.value for p in meta.permissions]),
        enabled=row.enabled,
        config=dict(row.config_json or {}),
        error_count=err_count,
        last_error=last_err,
    )


@router.get("/outputs")
async def list_plugin_outputs(
    session_id: str,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    rows = list(
        (
            await db.scalars(
                select(PluginOutput)
                .where(PluginOutput.session_id == session_id)
                .order_by(PluginOutput.created_at.desc())
                .limit(100)
            )
        ).all()
    )
    return [
        {
            "id": r.id,
            "plugin_id": r.plugin_id,
            "student_id": r.student_id,
            "output_kind": r.output_kind,
            "payload": r.payload_json,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/{plugin_id}/test-feedback", response_model=FeedbackResponse)
async def trigger_plugin_test_feedback(
    session_id: str,
    plugin_id: str,
    req: PluginTestFeedbackRequest,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> FeedbackResponse:
    try:
        fb = await services.plugin_manager.trigger_plugin_feedback(
            db=db,
            session_id=session_id,
            plugin_id=plugin_id,
            student_id=req.student_id,
            trigger={
                "student_id": req.student_id,
                "message": req.message,
                "target_event_id": req.target_event_id,
                "origin": "teacher_test",
            },
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    if fb is None:
        raise HTTPException(status_code=400, detail="Plugin did not generate feedback")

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
