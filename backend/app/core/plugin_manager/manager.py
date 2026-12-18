from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.feedback.service import FeedbackService
from app.core.plugin_manager.interface import (
    BasePlugin,
    PluginContext,
    PluginPermission,
    PluginResult,
    StudentFeedbackDirective,
)
from app.core.realtime.hub import RealtimeHub
from app.db.models import (
    ClassSession,
    FeedbackMessage,
    LearningEvent,
    PluginKVStore,
    PluginOutput,
    SessionPlugin,
    StudentParticipant,
)
from app.schemas.domain import FeedbackSource

logger = logging.getLogger(__name__)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PluginManager:
    """
    Independent plugin registry and isolated execution runtime.
    Guarantees that any exception or timeout in a plugin NEVER breaks core recording or event storage.
    """

    def __init__(
        self,
        feedback_service: FeedbackService,
        realtime_hub: RealtimeHub,
        hook_timeout_sec: float = 5.0,
    ) -> None:
        self._plugins: dict[str, BasePlugin] = {}
        self._error_counts: dict[str, int] = {}
        self._last_errors: dict[str, str | None] = {}
        self.feedback_service = feedback_service
        self.realtime_hub = realtime_hub
        self.hook_timeout_sec = hook_timeout_sec

    def register(self, plugin: BasePlugin) -> None:
        pid = plugin.metadata.plugin_id
        self._plugins[pid] = plugin
        self._error_counts.setdefault(pid, 0)
        self._last_errors.setdefault(pid, None)

    def unregister(self, plugin_id: str) -> None:
        self._plugins.pop(plugin_id, None)

    def get_plugin(self, plugin_id: str) -> BasePlugin | None:
        return self._plugins.get(plugin_id)

    def list_registered(self) -> list[BasePlugin]:
        return list(self._plugins.values())

    def get_plugin_diagnostics(self, plugin_id: str) -> tuple[int, str | None]:
        return self._error_counts.get(plugin_id, 0), self._last_errors.get(plugin_id)

    async def set_session_plugin_state(
        self,
        db: AsyncSession,
        session_id: str,
        plugin_id: str,
        enabled: bool,
        config: dict[str, Any] | None = None,
    ) -> SessionPlugin:
        if plugin_id not in self._plugins:
            raise LookupError(f"Plugin '{plugin_id}' is not registered")

        row = await db.scalar(
            select(SessionPlugin).where(
                SessionPlugin.session_id == session_id,
                SessionPlugin.plugin_id == plugin_id,
            )
        )
        if row is None:
            row = SessionPlugin(
                session_id=session_id,
                plugin_id=plugin_id,
                enabled=enabled,
                config_json=config or {},
            )
            db.add(row)
        else:
            row.enabled = enabled
            if config is not None:
                row.config_json = config
            row.updated_at = utcnow()
        await db.commit()
        await db.refresh(row)
        return row

    async def get_enabled_plugins(
        self, db: AsyncSession, session_id: str
    ) -> list[tuple[BasePlugin, dict[str, Any]]]:
        rows = list(
            (
                await db.scalars(
                    select(SessionPlugin).where(
                        SessionPlugin.session_id == session_id,
                        SessionPlugin.enabled.is_(True),
                    )
                )
            ).all()
        )
        enabled: list[tuple[BasePlugin, dict[str, Any]]] = []
        for row in rows:
            plugin = self._plugins.get(row.plugin_id)
            if plugin is not None:
                enabled.append((plugin, row.config_json or {}))
        return enabled

    def _build_context(
        self,
        db: AsyncSession,
        plugin: BasePlugin,
        session_id: str,
        config: dict[str, Any],
        student_id: str | None = None,
        pending_queue_depth: int = 0,
        student_capture_status: str = "idle",
        student_connection_status: str = "online",
    ) -> PluginContext:
        pid = plugin.metadata.plugin_id

        async def load_session_info() -> dict[str, Any]:
            s = await db.get(ClassSession, session_id)
            if s is None:
                return {"title": "", "subject": "", "learning_goal": "", "assignment_prompt": "", "reference_materials": []}
            return {
                "title": s.title,
                "subject": s.subject,
                "learning_goal": s.learning_goal,
                "assignment_prompt": s.assignment_prompt,
                "reference_materials": s.reference_materials_json,
            }

        async def load_student_content(sid: str) -> dict[str, Any]:
            st = await db.get(StudentParticipant, sid)
            if st is None or st.session_id != session_id:
                return {"student_id": sid, "student_code": "", "current_content": "", "document_version": 0}
            return {
                "student_id": st.id,
                "student_code": st.student_code,
                "display_label": st.display_label,
                "current_content": st.current_content,
                "document_version": st.current_document_version,
                "data_source": st.data_source,
            }

        async def load_event_history(sid: str) -> list[dict[str, Any]]:
            evs = list(
                (
                    await db.scalars(
                        select(LearningEvent)
                        .where(LearningEvent.session_id == session_id, LearningEvent.student_id == sid)
                        .order_by(LearningEvent.document_version.asc())
                    )
                ).all()
            )
            return [
                {
                    "id": e.id,
                    "event_type": e.event_type,
                    "segment_seq": e.segment_seq,
                    "previous_content": e.previous_content,
                    "changed_content": e.changed_content,
                    "current_content": e.current_content,
                    "paper_region": e.paper_region,
                    "document_version": e.document_version,
                            "full_document_snapshot": e.full_document_snapshot,
                    "occurred_at": e.occurred_at.isoformat(),
                    "data_source": e.data_source,
                }
                for e in evs
            ]

        async def load_feedbacks(sid: str, source: str) -> list[dict[str, Any]]:
            fbs = list(
                (
                    await db.scalars(
                        select(FeedbackMessage)
                        .where(
                            FeedbackMessage.session_id == session_id,
                            FeedbackMessage.student_id == sid,
                            FeedbackMessage.source == source,
                        )
                        .order_by(FeedbackMessage.created_at.desc())
                    )
                ).all()
            )
            return [
                {
                    "id": fb.id,
                    "source": fb.source,
                    "plugin_id": fb.plugin_id,
                    "title": fb.title,
                    "message": fb.message,
                    "status": fb.status,
                    "created_at": fb.created_at.isoformat(),
                }
                for fb in fbs
            ]

        async def kv_get(key: str, sid: str | None) -> dict[str, Any] | None:
            row = await db.scalar(
                select(PluginKVStore).where(
                    PluginKVStore.session_id == session_id,
                    PluginKVStore.plugin_id == pid,
                    PluginKVStore.student_id == sid,
                    PluginKVStore.store_key == key,
                )
            )
            return row.value_json if row else None

        async def kv_set(key: str, value: dict[str, Any], sid: str | None) -> None:
            row = await db.scalar(
                select(PluginKVStore).where(
                    PluginKVStore.session_id == session_id,
                    PluginKVStore.plugin_id == pid,
                    PluginKVStore.student_id == sid,
                    PluginKVStore.store_key == key,
                )
            )
            if row is None:
                db.add(
                    PluginKVStore(
                        session_id=session_id,
                        plugin_id=pid,
                        student_id=sid,
                        store_key=key,
                        value_json=value,
                    )
                )
            else:
                row.value_json = value
                row.updated_at = utcnow()
            await db.flush()

        return PluginContext(
            plugin_id=pid,
            session_id=session_id,
            permissions=plugin.metadata.permissions,
            config=config,
            student_id=student_id,
            load_session_info=load_session_info,
            load_student_content=load_student_content,
            load_event_history=load_event_history,
            load_feedbacks=load_feedbacks,
            kv_get=kv_get,
            kv_set=kv_set,
            pending_queue_depth=pending_queue_depth,
            student_capture_status=student_capture_status,
            student_connection_status=student_connection_status,
        )

    async def _persist_plugin_result(
        self,
        db: AsyncSession,
        plugin: BasePlugin,
        session_id: str,
        student_id: str | None,
        result: PluginResult | None,
    ) -> None:
        if result is None:
            return
        pid = plugin.metadata.plugin_id
        perms = plugin.metadata.permissions

        if PluginPermission.WRITE_TEACHER_DASHBOARD in perms:
            for card in result.teacher_cards:
                db.add(
                    PluginOutput(
                        session_id=session_id,
                        plugin_id=pid,
                        student_id=card.get("student_id", student_id),
                        output_kind="teacher_card",
                        payload_json=card,
                    )
                )
            for alert in result.teacher_alerts:
                db.add(
                    PluginOutput(
                        session_id=session_id,
                        plugin_id=pid,
                        student_id=alert.get("student_id", student_id),
                        output_kind="teacher_alert",
                        payload_json=alert,
                    )
                )
            if result.class_analysis:
                db.add(
                    PluginOutput(
                        session_id=session_id,
                        plugin_id=pid,
                        student_id=None,
                        output_kind="class_summary",
                        payload_json=result.class_analysis,
                    )
                )
            if result.visualization_data:
                db.add(
                    PluginOutput(
                        session_id=session_id,
                        plugin_id=pid,
                        student_id=student_id,
                        output_kind="visualization",
                        payload_json=result.visualization_data,
                    )
                )
            if result.post_session_report:
                db.add(
                    PluginOutput(
                        session_id=session_id,
                        plugin_id=pid,
                        student_id=None,
                        output_kind="post_session_report",
                        payload_json=result.post_session_report,
                    )
                )
            await db.flush()

            if result.teacher_cards or result.teacher_alerts or result.class_analysis or result.post_session_report:
                await self.realtime_hub.broadcast_teachers(
                    session_id,
                    "plugin_output",
                    {
                        "plugin_id": pid,
                        "student_id": student_id,
                        "teacher_cards": result.teacher_cards,
                        "teacher_alerts": result.teacher_alerts,
                        "suggested_feedback_timing": result.suggested_feedback_timing,
                        "class_analysis": result.class_analysis,
                    },
                )

        if PluginPermission.WRITE_STUDENT_FEEDBACK in perms:
            for directive in result.student_feedbacks:
                await self._apply_feedback_directive(db, pid, session_id, student_id, directive)

    async def _apply_feedback_directive(
        self,
        db: AsyncSession,
        plugin_id: str,
        session_id: str,
        default_student_id: str | None,
        directive: StudentFeedbackDirective,
    ) -> FeedbackMessage | None:
        target_student = directive.student_id or default_student_id
        if directive.action == "create" and target_student:
            fb = await self.feedback_service.create_feedback(
                db=db,
                session_id=session_id,
                student_id=target_student,
                source=FeedbackSource.AI_PLUGIN,
                plugin_id=plugin_id,
                feedback_type=directive.feedback_type,
                title=directive.title,
                message=directive.message,
                target_event_id=directive.target_event_id,
                target_excerpt=directive.target_excerpt,
                metadata=directive.metadata,
            )
            payload = {
                "id": fb.id,
                "session_id": fb.session_id,
                "student_id": fb.student_id,
                "source": fb.source,
                "plugin_id": fb.plugin_id,
                "feedback_type": fb.feedback_type,
                "title": fb.title,
                "message": fb.message,
                "target_event_id": fb.target_event_id,
                "target_excerpt": fb.target_excerpt,
                "status": fb.status,
                "metadata": fb.metadata_json,
                "created_at": fb.created_at.isoformat(),
            }
            await self.realtime_hub.send_to_student(session_id, target_student, "feedback_created", payload)
            await self.realtime_hub.broadcast_teachers(session_id, "feedback_created", payload)
            return fb
        if directive.action in {"update", "cancel"} and directive.feedback_id:
            status = "cancelled" if directive.action == "cancel" else "updated"
            fb = await self.feedback_service.update_feedback(
                db=db,
                feedback_id=directive.feedback_id,
                message=directive.message if directive.action == "update" else None,
                status=status,
            )
            payload = {
                "id": fb.id,
                "student_id": fb.student_id,
                "source": fb.source,
                "plugin_id": fb.plugin_id,
                "message": fb.message,
                "status": fb.status,
                "updated_at": fb.updated_at.isoformat(),
            }
            await self.realtime_hub.send_to_student(session_id, fb.student_id, "feedback_updated", payload)
            await self.realtime_hub.broadcast_teachers(session_id, "feedback_updated", payload)
            return fb
        return None

    async def _run_isolated(self, plugin: BasePlugin, coro: Any) -> Any:
        pid = plugin.metadata.plugin_id
        try:
            return await asyncio.wait_for(coro, timeout=self.hook_timeout_sec)
        except Exception as exc:
            self._error_counts[pid] = self._error_counts.get(pid, 0) + 1
            self._last_errors[pid] = f"{type(exc).__name__}: {exc}"
            logger.warning("Isolated plugin failure in '%s': %s", pid, type(exc).__name__)
            return None

    async def dispatch_session_start(self, db: AsyncSession, session_id: str) -> None:
        for plugin, cfg in await self.get_enabled_plugins(db, session_id):
            ctx = self._build_context(db, plugin, session_id, cfg)
            result = await self._run_isolated(plugin, plugin.on_session_start(ctx))
            await self._persist_plugin_result(db, plugin, session_id, None, result)
        await db.commit()

    async def dispatch_learning_event(
        self,
        db: AsyncSession,
        session_id: str,
        student: StudentParticipant,
        event: LearningEvent,
        pending_queue_depth: int = 0,
    ) -> None:
        event_dict = {
            "id": event.id,
            "session_id": event.session_id,
            "student_id": event.student_id,
            "student_code": event.student_code,
            "segment_seq": event.segment_seq,
            "event_type": event.event_type,
            "previous_content": event.previous_content,
            "changed_content": event.changed_content,
            "current_content": event.current_content,
            "paper_region": event.paper_region,
            "content_kind": event.content_kind,
            "analysis_rationale": event.analysis_rationale,
            "uncertainty": event.uncertainty,
            "document_version": event.document_version,
            "full_document_snapshot": event.full_document_snapshot,
            "occurred_at": event.occurred_at.isoformat(),
            "data_source": event.data_source,
        }
        for plugin, cfg in await self.get_enabled_plugins(db, session_id):
            ctx = self._build_context(
                db,
                plugin,
                session_id,
                cfg,
                student_id=student.id,
                pending_queue_depth=pending_queue_depth,
                student_capture_status=student.capture_status,
                student_connection_status=student.connection_status,
            )

            res1 = await self._run_isolated(plugin, plugin.on_learning_event(ctx, event_dict))
            await self._persist_plugin_result(db, plugin, session_id, student.id, res1)

            if event.event_type in {
                "WRITING_STARTED",
                "CONTENT_ADDED",
                "CONTENT_MODIFIED",
                "CONTENT_DELETED",
                "CONTENT_MOVED",
            }:
                res2 = await self._run_isolated(
                    plugin,
                    plugin.on_content_updated(ctx, student.current_content, student.current_document_version),
                )
                await self._persist_plugin_result(db, plugin, session_id, student.id, res2)

            if event.event_type in {"WRITING_PAUSED", "CONTENT_COMPLETED"}:
                res3 = await self._run_isolated(plugin, plugin.on_writing_paused(ctx, event_dict))
                await self._persist_plugin_result(db, plugin, session_id, student.id, res3)

        await db.commit()

    async def dispatch_session_end(self, db: AsyncSession, session_id: str) -> None:
        for plugin, cfg in await self.get_enabled_plugins(db, session_id):
            ctx = self._build_context(db, plugin, session_id, cfg)
            result = await self._run_isolated(plugin, plugin.on_session_end(ctx))
            await self._persist_plugin_result(db, plugin, session_id, None, result)
        await db.commit()

    async def trigger_plugin_feedback(
        self,
        db: AsyncSession,
        session_id: str,
        plugin_id: str,
        student_id: str,
        trigger: dict[str, Any],
    ) -> FeedbackMessage | None:
        plugin = self._plugins.get(plugin_id)
        if plugin is None:
            raise LookupError(f"Plugin '{plugin_id}' not found")
        row = await db.scalar(
            select(SessionPlugin).where(
                SessionPlugin.session_id == session_id,
                SessionPlugin.plugin_id == plugin_id,
            )
        )
        cfg = (row.config_json if row else {}) or {}
        ctx = self._build_context(db, plugin, session_id, cfg, student_id=student_id)
        directive = await self._run_isolated(plugin, plugin.generate_feedback(ctx, trigger))
        if directive is None:
            return None
        return await self._apply_feedback_directive(db, plugin_id, session_id, student_id, directive)
