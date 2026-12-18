from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.core.ai.astra_client import VideoAnalysisService
from app.core.ai.vector_analyst_ai import VectorPedagogicalAnalystAI
from app.core.ai.voyage_embeddings import VoyageVectorService
from app.core.feedback.service import FeedbackService
from app.core.learning_events.engine import LearningEventEngine
from app.core.plugin_manager.manager import PluginManager
from app.core.queue.pipeline import StudentProcessingPipeline
from app.core.realtime.hub import RealtimeHub
from app.core.session.service import SessionService
from app.core.video.manager import TempVideoManager
from app.db.database import get_db, get_session_factory
from app.db.models import StudentParticipant


@dataclass
class AppServices:
    settings: Settings
    video_manager: TempVideoManager
    analysis_service: VideoAnalysisService
    voyage_service: VoyageVectorService
    vector_analyst_ai: VectorPedagogicalAnalystAI
    session_service: SessionService
    event_engine: LearningEventEngine
    feedback_service: FeedbackService
    realtime_hub: RealtimeHub
    plugin_manager: PluginManager
    pipeline: StudentProcessingPipeline


def build_services(settings: Settings | None = None) -> AppServices:
    cfg = settings or get_settings()
    video_mgr = TempVideoManager(cfg)
    analysis_svc = VideoAnalysisService(cfg, video_mgr)
    voyage_svc = VoyageVectorService(cfg)
    vector_ai = VectorPedagogicalAnalystAI(cfg)
    session_svc = SessionService(cfg, video_mgr)
    event_engine = LearningEventEngine()
    feedback_svc = FeedbackService()
    hub = RealtimeHub()
    plugin_mgr = PluginManager(feedback_service=feedback_svc, realtime_hub=hub)
    pipeline = StudentProcessingPipeline(
        session_factory=get_session_factory(),
        analysis_service=analysis_svc,
        event_engine=event_engine,
        plugin_manager=plugin_mgr,
        realtime_hub=hub,
        video_manager=video_mgr,
        settings=cfg,
    )
    return AppServices(
        settings=cfg,
        video_manager=video_mgr,
        analysis_service=analysis_svc,
        voyage_service=voyage_svc,
        vector_analyst_ai=vector_ai,
        session_service=session_svc,
        event_engine=event_engine,
        feedback_service=feedback_svc,
        realtime_hub=hub,
        plugin_manager=plugin_mgr,
        pipeline=pipeline,
    )


def get_services(request: Request) -> AppServices:
    return request.app.state.services


async def require_teacher_auth(
    request: Request,
    x_teacher_token: str | None = Header(default=None),
) -> None:
    services: AppServices = request.app.state.services
    expected = services.settings.teacher_auth_token.strip()
    if expected and x_teacher_token != expected:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid teacher token")


async def require_student_auth(
    x_student_token: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> StudentParticipant:
    if not x_student_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing X-Student-Token")
    from sqlalchemy import select

    student = await db.scalar(
        select(StudentParticipant).where(StudentParticipant.access_token == x_student_token)
    )
    if student is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid student token")
    return student
