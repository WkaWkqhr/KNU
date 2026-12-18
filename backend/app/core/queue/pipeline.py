from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings, get_settings
from app.core.ai.astra_client import VideoAnalysisService
from app.core.learning_events.engine import LearningEventEngine
from app.core.plugin_manager.manager import PluginManager
from app.core.realtime.hub import RealtimeHub
from app.core.video.manager import TempVideoManager
from app.db.models import ClassSession, StudentParticipant, VideoSegment

logger = logging.getLogger(__name__)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class QueuedSegmentJob:
    segment_id: str
    session_id: str
    student_id: str
    segment_seq: int
    video_path: Path
    duration_sec: float
    mock_hint: dict[str, Any] | None = None


class StudentProcessingPipeline:
    """
    Maintains an independent FIFO queue & worker per student so one student's slow upload
    or reconnect burst never blocks other students, while enforcing a global concurrency
    semaphore to respect OpenAI API rate limits.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        analysis_service: VideoAnalysisService,
        event_engine: LearningEventEngine,
        plugin_manager: PluginManager,
        realtime_hub: RealtimeHub,
        video_manager: TempVideoManager,
        settings: Settings | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.analysis_service = analysis_service
        self.event_engine = event_engine
        self.plugin_manager = plugin_manager
        self.realtime_hub = realtime_hub
        self.video_manager = video_manager
        self.settings = settings or get_settings()

        self._student_queues: dict[str, asyncio.Queue[QueuedSegmentJob]] = {}
        self._student_workers: dict[str, asyncio.Task[None]] = {}
        self._concurrency_sem = asyncio.Semaphore(self.settings.ai_max_concurrent_requests)
        self._active_workers = 0
        self._lock = asyncio.Lock()

    @property
    def active_workers(self) -> int:
        return self._active_workers

    @property
    def total_queued(self) -> int:
        return sum(q.qsize() for q in self._student_queues.values())

    def student_queue_depth(self, student_id: str) -> int:
        q = self._student_queues.get(student_id)
        return q.qsize() if q else 0

    def update_max_concurrency(self, max_concurrent: int) -> None:
        self.settings.ai_max_concurrent_requests = max(1, min(50, int(max_concurrent)))
        self._concurrency_sem = asyncio.Semaphore(self.settings.ai_max_concurrent_requests)

    async def enqueue(self, job: QueuedSegmentJob) -> int:
        async with self._lock:
            q = self._student_queues.get(job.student_id)
            if q is None:
                q = asyncio.Queue(maxsize=self.settings.student_queue_max_size)
                self._student_queues[job.student_id] = q
            worker = self._student_workers.get(job.student_id)
            if worker is None or worker.done():
                self._student_workers[job.student_id] = asyncio.create_task(
                    self._student_worker_loop(job.student_id),
                    name=f"student-worker-{job.student_id[:8]}",
                )

        # Backpressure guard: if student queue is full (e.g., burst after Wi-Fi outage), drop oldest queued job
        if q.full():
            try:
                dropped = q.get_nowait()
                q.task_done()
                self.video_manager.delete_file(dropped.video_path)
                await self._mark_segment_status(
                    dropped.segment_id, "discarded_stale", local_deleted=True, error="Queue backpressure drop"
                )
            except asyncio.QueueEmpty:
                pass

        await q.put(job)
        return q.qsize()

    async def _mark_segment_status(
        self,
        segment_id: str,
        status: str,
        local_deleted: bool = False,
        error: str | None = None,
    ) -> None:
        async with self.session_factory() as db:
            seg = await db.get(VideoSegment, segment_id)
            if seg:
                seg.status = status
                seg.local_file_deleted = local_deleted or seg.local_file_deleted
                if error:
                    seg.error_message = error
                await db.commit()

    async def _student_worker_loop(self, student_id: str) -> None:
        q = self._student_queues[student_id]
        while True:
            try:
                job = await asyncio.wait_for(q.get(), timeout=30.0)
            except asyncio.TimeoutError:
                async with self._lock:
                    if q.empty():
                        self._student_workers.pop(student_id, None)
                        self._student_queues.pop(student_id, None)
                        return
                continue

            try:
                await self._process_job(job)
            except Exception as exc:
                logger.exception("Unhandled error in student worker: %s", type(exc).__name__)
            finally:
                q.task_done()

    async def _process_job(self, job: QueuedSegmentJob) -> None:
        local_deleted = False
        try:
            async with self._concurrency_sem:
                self._active_workers += 1
                try:
                    await self._run_single_segment(job)
                finally:
                    self._active_workers -= 1
        finally:
            local_deleted = self.video_manager.delete_file(job.video_path)
            async with self.session_factory() as db:
                seg = await db.get(VideoSegment, job.segment_id)
                if seg:
                    seg.local_file_deleted = local_deleted
                    await db.commit()

    async def _run_single_segment(self, job: QueuedSegmentJob) -> None:
        async with self.session_factory() as db:
            seg = await db.get(VideoSegment, job.segment_id)
            student = await db.get(StudentParticipant, job.student_id)
            session = await db.get(ClassSession, job.session_id)
            if seg is None or student is None or session is None:
                return

            # Out-of-order / stale arrival check BEFORE invoking AI API
            if job.segment_seq <= student.last_segment_seq:
                seg.status = "discarded_stale"
                seg.error_message = (
                    f"Out-of-order stale segment (seq={job.segment_seq} <= last={student.last_segment_seq})"
                )
                await db.commit()
                return

            seg.status = "analyzing"
            seg.analysis_started_at = utcnow()
            student.ai_status = "analyzing"
            await db.commit()

            await self.realtime_hub.broadcast_teachers(
                job.session_id,
                "student_status",
                {
                    "student_id": student.id,
                    "ai_status": "analyzing",
                    "segment_seq": job.segment_seq,
                },
            )

            try:
                topic_parts = [p.strip() for p in (session.learning_goal, session.assignment_prompt) if p and p.strip()]
                analysis = await self.analysis_service.analyze_segment(
                    video_path=job.video_path,
                    previous_full_content=student.current_content or "",
                    segment_seq=job.segment_seq,
                    duration_sec=job.duration_sec,
                    subject=session.subject,
                    assignment_context=" · ".join(topic_parts),
                    session_ai_settings=session.ai_settings_json,
                    mock_hint=job.mock_hint,
                )
            except Exception as exc:
                seg.status = "failed"
                seg.error_message = f"{type(exc).__name__}: {str(exc)[:300]}"
                seg.analysis_completed_at = utcnow()
                student.ai_status = "error"
                await db.commit()
                await self.realtime_hub.broadcast_teachers(
                    job.session_id,
                    "student_status",
                    {
                        "student_id": student.id,
                        "ai_status": "error",
                        "segment_seq": job.segment_seq,
                        "error": seg.error_message,
                    },
                )
                return

            # Re-check staleness after async API call in case a newer segment completed first
            await db.refresh(student)
            if job.segment_seq <= student.last_segment_seq:
                seg.status = "discarded_stale"
                seg.analysis_completed_at = utcnow()
                seg.analysis_mode = analysis.analysis_mode
                seg.data_source = analysis.data_source
                seg.openai_file_id = analysis.openai_file_id
                seg.openai_file_deleted = analysis.openai_file_deleted
                seg.input_tokens = analysis.input_tokens
                seg.cached_input_tokens = analysis.cached_input_tokens
                seg.output_tokens = analysis.output_tokens
                seg.estimated_cost_usd = analysis.estimated_cost_usd
                seg.error_message = "Late analysis result superseded by newer segment"
                student.ai_status = "idle"
                await db.commit()
                return

            created_events = await self.event_engine.apply_analysis_result(
                db=db,
                student=student,
                segment_seq=job.segment_seq,
                analysis=analysis,
            )

            seg.status = "completed"
            seg.analysis_completed_at = utcnow()
            seg.analysis_mode = analysis.analysis_mode
            seg.data_source = analysis.data_source
            seg.openai_file_id = analysis.openai_file_id
            seg.openai_file_deleted = analysis.openai_file_deleted
            seg.input_tokens = analysis.input_tokens
            seg.cached_input_tokens = analysis.cached_input_tokens
            seg.output_tokens = analysis.output_tokens
            seg.estimated_cost_usd = analysis.estimated_cost_usd
            student.ai_status = "idle"
            await db.commit()

            # Dispatch isolated plugins for each newly created event
            q_depth = self.student_queue_depth(student.id)
            for ev in created_events:
                await self.plugin_manager.dispatch_learning_event(
                    db, job.session_id, student, ev, pending_queue_depth=q_depth
                )

            await self.realtime_hub.broadcast_teachers(
                job.session_id,
                "student_updated",
                {
                    "segment_id": seg.id,
                    "student_id": student.id,
                    "student_code": student.student_code,
                    "display_label": student.display_label,
                    "connection_status": student.connection_status,
                    "capture_status": student.capture_status,
                    "ai_status": student.ai_status,
                    "last_segment_seq": student.last_segment_seq,
                    "current_document_version": student.current_document_version,
                    "current_content_preview": (student.current_content or "")[:240],
                    "recent_change_summary": student.recent_change_summary,
                    "last_analyzed_at": student.last_analyzed_at.isoformat() if student.last_analyzed_at else None,
                    "data_source": student.data_source,
                    "analysis_mode": seg.analysis_mode,
                    "events_added": [
                        {
                            "id": ev.id,
                            "event_type": ev.event_type,
                            "changed_content": ev.changed_content,
                            "document_version": ev.document_version,
                            "uncertainty": ev.uncertainty,
                            "occurred_at": ev.occurred_at.isoformat(),
                        }
                        for ev in created_events
                    ],
                },
            )

    async def wait_until_idle(self, timeout_sec: float = 30.0) -> None:
        """Utility for tests and simulations to drain all student queues."""
        deadline = asyncio.get_running_loop().time() + timeout_sec
        while asyncio.get_running_loop().time() < deadline:
            if self.total_queued == 0 and self._active_workers == 0:
                # Confirm all active queues have processed
                all_done = True
                for q in list(self._student_queues.values()):
                    if not q.empty():
                        all_done = False
                        break
                if all_done:
                    return
            await asyncio.sleep(0.05)

    async def shutdown(self) -> None:
        for task in list(self._student_workers.values()):
            task.cancel()
        if self._student_workers:
            await asyncio.gather(*self._student_workers.values(), return_exceptions=True)
        self._student_workers.clear()
        self._student_queues.clear()
