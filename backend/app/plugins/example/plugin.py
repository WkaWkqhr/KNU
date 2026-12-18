from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.core.plugin_manager.interface import (
    BasePlugin,
    PluginContext,
    PluginMetadata,
    PluginPermission,
    PluginResult,
    StudentFeedbackDirective,
)


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class ExampleObserverPlugin(BasePlugin):
    """
    Reference example plugin verifying the common plugin interface:
    - Detects newly written or revised handwriting events
    - Publishes a structured card & alert to the Teacher Dashboard
    - Allows the teacher to send test AI-plugin feedback to verify end-to-end delivery
    - Generates a concise post-session summary report on session end
    """

    @property
    def metadata(self) -> PluginMetadata:
        return PluginMetadata(
            plugin_id="example_observer",
            name="필기 과정 알림 도우미",
            version="1.0.0",
            description=(
                "학생이 새로운 내용을 작성하거나 고쳐 쓸 때 주요 변화를 교사 화면에 요약해 알리고 "
                "맞춤 격려 피드백 전송을 돕는 기본 학습 관찰 플러그인입니다."
            ),
            permissions={
                PluginPermission.READ_SESSION_GOAL,
                PluginPermission.READ_CURRENT_CONTENT,
                PluginPermission.READ_EVENT_HISTORY,
                PluginPermission.WRITE_TEACHER_DASHBOARD,
                PluginPermission.WRITE_STUDENT_FEEDBACK,
                PluginPermission.PLUGIN_STORAGE,
            },
        )

    async def on_session_start(self, ctx: PluginContext) -> PluginResult | None:
        goal = await ctx.get_learning_goal()
        await ctx.storage_set("session_stats", {"detected_count": 0, "started_at": utcnow_iso()})
        return PluginResult(
            class_analysis={
                "plugin_id": self.metadata.plugin_id,
                "status": "active",
                "summary": f"필기 과정 알림 활성화 ({goal.get('title', '')})",
            }
        )

    async def on_learning_event(self, ctx: PluginContext, event: dict[str, Any]) -> PluginResult | None:
        ev_type = event.get("event_type", "")
        if ev_type not in {"WRITING_STARTED", "CONTENT_ADDED", "CONTENT_MODIFIED", "CONTENT_MOVED"}:
            return None

        excerpt = (event.get("changed_content") or event.get("current_content") or "").strip()
        if not excerpt:
            return None

        stats = await ctx.storage_get("session_stats") or {"detected_count": 0}
        stats["detected_count"] = int(stats.get("detected_count", 0)) + 1
        stats["last_event_at"] = utcnow_iso()
        await ctx.storage_set("session_stats", stats)

        student_code = event.get("student_code", "")
        student_id = event.get("student_id", "")
        label = {
            "WRITING_STARTED": "작성 시작",
            "CONTENT_ADDED": "새 내용 작성",
            "CONTENT_MODIFIED": "내용 고쳐쓰기",
            "CONTENT_MOVED": "문장 위치 이동",
        }.get(ev_type, "필기 변화")

        card = {
            "student_id": student_id,
            "student_code": student_code,
            "event_id": event.get("id"),
            "event_type": ev_type,
            "title": label,
            "excerpt": excerpt[:160],
            "previous_content": (event.get("previous_content") or "")[:160],
            "document_version": event.get("document_version", 0),
            "data_source": event.get("data_source", "mock"),
            "can_send_test_feedback": True,
            "detected_at": utcnow_iso(),
        }
        alert = {
            "student_id": student_id,
            "severity": "info",
            "badge": label,
            "preview": excerpt[:60],
            "event_id": event.get("id"),
        }
        return PluginResult(
            teacher_cards=[card],
            teacher_alerts=[alert],
            suggested_feedback_timing={
                "student_id": student_id,
                "recommended": True,
                "reason": f"{label} 확인 — 격려 피드백 전달 가능",
            },
        )

    async def generate_feedback(
        self, ctx: PluginContext, trigger: dict[str, Any]
    ) -> StudentFeedbackDirective | None:
        student_id = str(trigger.get("student_id") or ctx.student_id or "")
        if not student_id:
            return None
        state = await ctx.get_current_content(student_id)
        custom_msg = (trigger.get("message") or "").strip()
        latest_line = ""
        if state.get("current_content"):
            lines = [ln.strip() for ln in state["current_content"].splitlines() if ln.strip()]
            latest_line = lines[-1] if lines else ""

        message = custom_msg or (
            f"작성한 내용(\"{latest_line[:40]}\")이 잘 정리되고 있어요. 생각을 이어서 적어 보세요."
            if latest_line
            else "차분하게 생각을 정리하며 이어서 작성해 보세요."
        )
        return StudentFeedbackDirective(
            action="create",
            student_id=student_id,
            feedback_type="example_notice",
            title="AI 학습 도우미",
            message=message,
            target_event_id=trigger.get("target_event_id"),
            target_excerpt=latest_line[:120],
            metadata={
                "plugin_name": self.metadata.name,
                "trigger_origin": trigger.get("origin", "teacher_test"),
            },
        )

    async def on_session_end(self, ctx: PluginContext) -> PluginResult | None:
        stats = await ctx.storage_get("session_stats") or {"detected_count": 0}
        return PluginResult(
            post_session_report={
                "plugin_id": self.metadata.plugin_id,
                "plugin_name": self.metadata.name,
                "detected_writing_updates": stats.get("detected_count", 0),
                "ended_at": utcnow_iso(),
                "note": f"수업 중 총 {stats.get('detected_count', 0)}건의 필기 작성 및 고쳐쓰기 변화를 기록했습니다.",
            }
        )
