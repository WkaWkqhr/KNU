from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class SessionStatus(str, Enum):
    CREATED = "created"
    ACTIVE = "active"
    PAUSED = "paused"
    ENDED = "ended"


class EventType(str, Enum):
    WRITING_STARTED = "WRITING_STARTED"
    CONTENT_ADDED = "CONTENT_ADDED"
    CONTENT_DELETED = "CONTENT_DELETED"
    CONTENT_MODIFIED = "CONTENT_MODIFIED"
    CONTENT_MOVED = "CONTENT_MOVED"
    WRITING_PAUSED = "WRITING_PAUSED"
    WRITING_RESUMED = "WRITING_RESUMED"
    CONTENT_COMPLETED = "CONTENT_COMPLETED"
    OBSERVATION_UNCERTAIN = "OBSERVATION_UNCERTAIN"


class ContentKind(str, Enum):
    KOREAN_TEXT = "korean_text"
    MATH = "math"
    ENGLISH = "english"
    DIAGRAM = "diagram"
    MEMO = "memo"
    MIXED = "mixed"


class FeedbackSource(str, Enum):
    TEACHER = "teacher"
    AI_PLUGIN = "ai_plugin"


class AISettings(BaseModel):
    analysis_mode: Literal["auto", "astra_server", "astra_client", "mock"] = "auto"
    segment_duration_sec: int = Field(default=12, ge=2, le=60)
    max_concurrent_requests: int = Field(default=6, ge=1, le=50)
    reasoning_effort: Literal["low", "medium", "high", "xhigh", "max"] = "high"
    store_responses: bool = False
    auto_delete_uploaded_file: bool = True


# --- Class Session Schemas ---
class CreateSessionRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    subject: str = Field(default="general", max_length=100)
    learning_goal: str = ""
    assignment_prompt: str = ""
    reference_materials: list[str] = Field(default_factory=list)
    ai_settings: AISettings = Field(default_factory=AISettings)
    enabled_plugins: list[str] = Field(default_factory=lambda: ["example_observer"])


class UpdateSessionAISettingsRequest(BaseModel):
    ai_settings: AISettings


class SessionSummaryResponse(BaseModel):
    id: str
    title: str
    subject: str
    join_code: str
    status: str
    learning_goal: str
    assignment_prompt: str
    reference_materials: list[str]
    ai_settings: dict[str, Any]
    student_count: int = 0
    online_count: int = 0
    effective_ai_mode: str
    has_openai_api_key: bool
    qr_payload: str
    created_at: datetime
    started_at: datetime | None = None
    ended_at: datetime | None = None


# --- Student Schemas ---
class JoinSessionRequest(BaseModel):
    join_code: str = Field(..., min_length=4, max_length=16)
    student_code: str = Field(..., min_length=1, max_length=64)
    display_label: str | None = Field(default=None, max_length=100)


class JoinSessionResponse(BaseModel):
    session_id: str
    session_title: str
    session_status: str
    join_code: str
    student_id: str
    student_code: str
    display_label: str
    access_token: str
    segment_duration_sec: int
    last_segment_seq: int = 0
    ws_url: str


class UpdateCaptureStatusRequest(BaseModel):
    capture_status: Literal["idle", "recording", "paused", "stopped"]


class StudentCardResponse(BaseModel):
    id: str
    session_id: str
    student_code: str
    display_label: str
    connection_status: str
    capture_status: str
    ai_status: str
    last_seen_at: datetime | None = None
    last_analyzed_at: datetime | None = None
    last_segment_seq: int
    current_document_version: int
    current_content_preview: str
    recent_change_summary: str
    data_source: str
    export_approved: bool
    plugin_alerts: list[dict[str, Any]] = Field(default_factory=list)


class LearningEventResponse(BaseModel):
    id: str
    session_id: str
    student_id: str
    student_code: str
    occurred_at: datetime
    segment_seq: int
    event_type: str
    previous_content: str
    changed_content: str
    current_content: str
    paper_region: str
    content_kind: str
    analysis_rationale: str
    uncertainty: float
    uncertainty_note: str
    document_version: int
    full_document_snapshot: str
    data_source: str


class FeedbackResponse(BaseModel):
    id: str
    session_id: str
    student_id: str
    source: str
    plugin_id: str | None = None
    feedback_type: str
    title: str
    message: str
    target_event_id: str | None = None
    target_excerpt: str
    status: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class CreateTeacherFeedbackRequest(BaseModel):
    student_id: str
    title: str = Field(default="교사 피드백", max_length=200)
    message: str = Field(..., min_length=1, max_length=2000)
    feedback_type: str = Field(default="text", max_length=48)
    target_event_id: str | None = None
    target_excerpt: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class UpdateFeedbackRequest(BaseModel):
    message: str | None = Field(default=None, min_length=1, max_length=2000)
    status: Literal["active", "updated", "cancelled"] | None = None


class DiffLine(BaseModel):
    op: Literal["equal", "added", "deleted", "modified"]
    previous: str = ""
    current: str = ""


class StudentDetailResponse(BaseModel):
    student: StudentCardResponse
    full_content: str
    events: list[LearningEventResponse]
    feedbacks: list[FeedbackResponse]
    plugin_outputs: list[dict[str, Any]]
    latest_diff: list[DiffLine]


class SnapshotAtVersionResponse(BaseModel):
    student_id: str
    document_version: int
    occurred_at: datetime | None = None
    content: str
    diff_from_previous: list[DiffLine]


# --- Video Segment Upload Response ---
class VideoUploadResponse(BaseModel):
    segment_id: str
    student_id: str
    segment_seq: int
    status: str
    queue_depth: int
    analysis_mode: str
    received_at: datetime


# --- Plugin Schemas ---
class PluginInfoResponse(BaseModel):
    plugin_id: str
    name: str
    version: str
    description: str
    permissions: list[str]
    enabled: bool = False
    config: dict[str, Any] = Field(default_factory=dict)
    error_count: int = 0
    last_error: str | None = None


class TogglePluginRequest(BaseModel):
    enabled: bool
    config: dict[str, Any] | None = None


class PluginTestFeedbackRequest(BaseModel):
    student_id: str
    message: str | None = None
    target_event_id: str | None = None


# --- Telemetry Schemas ---
class SegmentTelemetryItem(BaseModel):
    segment_id: str
    student_id: str
    segment_seq: int
    status: str
    analysis_mode: str
    data_source: str
    duration_sec: float
    upload_to_receive_ms: float | None = None
    queue_wait_ms: float | None = None
    ai_inference_ms: float | None = None
    e2e_capture_to_complete_ms: float | None = None
    e2e_capture_to_display_ms: float | None = None
    input_tokens: int
    cached_input_tokens: int
    output_tokens: int
    estimated_cost_usd: float
    local_file_deleted: bool
    openai_file_deleted: bool


class TelemetrySummaryResponse(BaseModel):
    effective_ai_mode: str
    has_openai_api_key: bool
    active_workers: int
    max_concurrent_requests: int
    queued_segments_total: int
    total_segments_processed: int
    real_ai_segments: int
    mock_segments: int
    avg_ai_inference_ms: float
    p95_ai_inference_ms: float
    avg_e2e_ms: float
    p95_e2e_ms: float
    total_estimated_cost_usd: float
    recent_segments: list[SegmentTelemetryItem]


class DisplayAckRequest(BaseModel):
    segment_ids: list[str]
