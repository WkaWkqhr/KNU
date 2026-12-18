from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Awaitable, Callable


class PluginPermission(str, Enum):
    READ_SESSION_GOAL = "read_session_goal"
    READ_ASSIGNMENT = "read_assignment"
    READ_CURRENT_CONTENT = "read_current_content"
    READ_EVENT_HISTORY = "read_event_history"
    READ_TEACHER_FEEDBACK = "read_teacher_feedback"
    READ_AI_FEEDBACK = "read_ai_feedback"
    WRITE_STUDENT_FEEDBACK = "write_student_feedback"
    WRITE_TEACHER_DASHBOARD = "write_teacher_dashboard"
    PLUGIN_STORAGE = "plugin_storage"


class PluginPermissionError(PermissionError):
    """Raised when a plugin attempts to access data outside its declared permissions."""


@dataclass
class StudentFeedbackDirective:
    action: str = "create"  # create | update | cancel
    student_id: str = ""
    feedback_id: str | None = None
    feedback_type: str = "text"
    title: str = ""
    message: str = ""
    target_event_id: str | None = None
    target_excerpt: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class PluginResult:
    teacher_cards: list[dict[str, Any]] = field(default_factory=list)
    teacher_alerts: list[dict[str, Any]] = field(default_factory=list)
    student_feedbacks: list[StudentFeedbackDirective] = field(default_factory=list)
    suggested_feedback_timing: dict[str, Any] | None = None
    class_analysis: dict[str, Any] | None = None
    visualization_data: dict[str, Any] | None = None
    post_session_report: dict[str, Any] | None = None


@dataclass
class PluginMetadata:
    plugin_id: str
    name: str
    version: str
    description: str
    permissions: set[PluginPermission]


class PluginContext:
    """
    Scoped runtime context passed to plugins.
    Enforces declared PluginPermissions for every read/write operation.
    """

    def __init__(
        self,
        plugin_id: str,
        session_id: str,
        permissions: set[PluginPermission],
        config: dict[str, Any],
        student_id: str | None = None,
        *,
        load_session_info: Callable[[], Awaitable[dict[str, Any]]],
        load_student_content: Callable[[str], Awaitable[dict[str, Any]]],
        load_event_history: Callable[[str], Awaitable[list[dict[str, Any]]]],
        load_feedbacks: Callable[[str, str], Awaitable[list[dict[str, Any]]]],
        kv_get: Callable[[str, str | None], Awaitable[dict[str, Any] | None]],
        kv_set: Callable[[str, dict[str, Any], str | None], Awaitable[None]],
        pending_queue_depth: int = 0,
        student_capture_status: str = "idle",
        student_connection_status: str = "online",
    ) -> None:
        self.plugin_id = plugin_id
        self.session_id = session_id
        self.student_id = student_id
        self.config = dict(config)
        self.pending_queue_depth = pending_queue_depth
        self.student_capture_status = student_capture_status
        self.student_connection_status = student_connection_status
        self._permissions = set(permissions)
        self._load_session_info = load_session_info
        self._load_student_content = load_student_content
        self._load_event_history = load_event_history
        self._load_feedbacks = load_feedbacks
        self._kv_get = kv_get
        self._kv_set = kv_set

    def require(self, permission: PluginPermission) -> None:
        if permission not in self._permissions:
            raise PluginPermissionError(
                f"Plugin '{self.plugin_id}' lacks required permission '{permission.value}'"
            )

    async def get_learning_goal(self) -> dict[str, Any]:
        self.require(PluginPermission.READ_SESSION_GOAL)
        info = await self._load_session_info()
        return {"title": info["title"], "subject": info["subject"], "learning_goal": info["learning_goal"]}

    async def get_assignment(self) -> dict[str, Any]:
        self.require(PluginPermission.READ_ASSIGNMENT)
        info = await self._load_session_info()
        return {
            "assignment_prompt": info["assignment_prompt"],
            "reference_materials": info["reference_materials"],
        }

    async def get_current_content(self, student_id: str | None = None) -> dict[str, Any]:
        self.require(PluginPermission.READ_CURRENT_CONTENT)
        sid = student_id or self.student_id
        if not sid:
            raise ValueError("student_id is required")
        return await self._load_student_content(sid)

    async def get_event_history(self, student_id: str | None = None) -> list[dict[str, Any]]:
        self.require(PluginPermission.READ_EVENT_HISTORY)
        sid = student_id or self.student_id
        if not sid:
            raise ValueError("student_id is required")
        return await self._load_event_history(sid)

    async def get_teacher_feedbacks(self, student_id: str | None = None) -> list[dict[str, Any]]:
        self.require(PluginPermission.READ_TEACHER_FEEDBACK)
        sid = student_id or self.student_id
        if not sid:
            raise ValueError("student_id is required")
        return await self._load_feedbacks(sid, "teacher")

    async def get_ai_feedbacks(self, student_id: str | None = None) -> list[dict[str, Any]]:
        self.require(PluginPermission.READ_AI_FEEDBACK)
        sid = student_id or self.student_id
        if not sid:
            raise ValueError("student_id is required")
        return await self._load_feedbacks(sid, "ai_plugin")

    async def storage_get(self, key: str, student_id: str | None = None) -> dict[str, Any] | None:
        self.require(PluginPermission.PLUGIN_STORAGE)
        return await self._kv_get(key, student_id)

    async def storage_set(self, key: str, value: dict[str, Any], student_id: str | None = None) -> None:
        self.require(PluginPermission.PLUGIN_STORAGE)
        await self._kv_set(key, value, student_id)


class BasePlugin(ABC):
    """Common interface implemented by all subject-specific & utility plugins."""

    @property
    @abstractmethod
    def metadata(self) -> PluginMetadata:
        ...

    async def on_session_start(self, ctx: PluginContext) -> PluginResult | None:
        return None

    async def on_learning_event(self, ctx: PluginContext, event: dict[str, Any]) -> PluginResult | None:
        return None

    async def on_content_updated(
        self, ctx: PluginContext, full_content: str, document_version: int
    ) -> PluginResult | None:
        return None

    async def on_writing_paused(self, ctx: PluginContext, event: dict[str, Any]) -> PluginResult | None:
        return None

    async def on_session_end(self, ctx: PluginContext) -> PluginResult | None:
        return None

    async def analyze(self, ctx: PluginContext) -> PluginResult | None:
        return None

    async def generate_feedback(
        self, ctx: PluginContext, trigger: dict[str, Any]
    ) -> StudentFeedbackDirective | None:
        return None

    async def get_teacher_dashboard_data(self, ctx: PluginContext) -> dict[str, Any]:
        return {}

    async def get_student_feedback(self, ctx: PluginContext, student_id: str) -> list[dict[str, Any]]:
        return []
