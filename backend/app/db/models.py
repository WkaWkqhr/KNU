from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class ClassSession(Base):
    __tablename__ = "class_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    subject: Mapped[str] = mapped_column(String(100), nullable=False, default="general")
    join_code: Mapped[str] = mapped_column(String(16), nullable=False, unique=True, index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="created", index=True)
    learning_goal: Mapped[str] = mapped_column(Text, nullable=False, default="")
    assignment_prompt: Mapped[str] = mapped_column(Text, nullable=False, default="")
    reference_materials_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    ai_settings_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    students: Mapped[list[StudentParticipant]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )
    segments: Mapped[list[VideoSegment]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )
    events: Mapped[list[LearningEvent]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )
    feedbacks: Mapped[list[FeedbackMessage]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )
    plugins: Mapped[list[SessionPlugin]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )


class StudentParticipant(Base):
    __tablename__ = "student_participants"
    __table_args__ = (
        UniqueConstraint("session_id", "student_code", name="uq_session_student_code"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("class_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_code: Mapped[str] = mapped_column(String(64), nullable=False)
    display_label: Mapped[str] = mapped_column(String(100), nullable=False)
    access_token: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    connection_status: Mapped[str] = mapped_column(String(24), nullable=False, default="offline")
    capture_status: Mapped[str] = mapped_column(String(24), nullable=False, default="idle")
    ai_status: Mapped[str] = mapped_column(String(24), nullable=False, default="idle")
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_analyzed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_segment_seq: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    current_document_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    current_content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    recent_change_summary: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    data_source: Mapped[str] = mapped_column(String(32), nullable=False, default="none")
    export_approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    session: Mapped[ClassSession] = relationship(back_populates="students")


class VideoSegment(Base):
    __tablename__ = "video_segments"
    __table_args__ = (
        UniqueConstraint("session_id", "student_id", "segment_seq", name="uq_student_segment_seq"),
        Index("idx_video_segments_student", "student_id", "segment_seq"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("class_sessions.id", ondelete="CASCADE"), nullable=False
    )
    student_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("student_participants.id", ondelete="CASCADE"), nullable=False
    )
    segment_seq: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_sec: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    analysis_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    analysis_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    displayed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="received")
    analysis_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="mock")
    data_source: Mapped[str] = mapped_column(String(32), nullable=False, default="mock")
    openai_file_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    openai_file_deleted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    local_file_deleted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cached_input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    session: Mapped[ClassSession] = relationship(back_populates="segments")


class LearningEvent(Base):
    __tablename__ = "learning_events"
    __table_args__ = (
        Index("idx_learning_events_student_ver", "student_id", "document_version"),
        Index("idx_learning_events_session_occ", "session_id", "occurred_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("class_sessions.id", ondelete="CASCADE"), nullable=False
    )
    student_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("student_participants.id", ondelete="CASCADE"), nullable=False
    )
    student_code: Mapped[str] = mapped_column(String(64), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    segment_seq: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    previous_content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    changed_content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    current_content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    paper_region: Mapped[str] = mapped_column(String(120), nullable=False, default="unknown")
    content_kind: Mapped[str] = mapped_column(String(32), nullable=False, default="korean_text")
    analysis_rationale: Mapped[str] = mapped_column(Text, nullable=False, default="")
    uncertainty: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    uncertainty_note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    document_version: Mapped[int] = mapped_column(Integer, nullable=False)
    full_document_snapshot: Mapped[str] = mapped_column(Text, nullable=False, default="")
    content_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    data_source: Mapped[str] = mapped_column(String(32), nullable=False, default="mock")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    session: Mapped[ClassSession] = relationship(back_populates="events")


class FeedbackMessage(Base):
    __tablename__ = "feedback_messages"
    __table_args__ = (Index("idx_feedback_student_created", "student_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("class_sessions.id", ondelete="CASCADE"), nullable=False
    )
    student_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("student_participants.id", ondelete="CASCADE"), nullable=False
    )
    source: Mapped[str] = mapped_column(String(24), nullable=False)  # teacher | ai_plugin
    plugin_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    feedback_type: Mapped[str] = mapped_column(String(48), nullable=False, default="text")
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    message: Mapped[str] = mapped_column(Text, nullable=False)
    target_event_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("learning_events.id", ondelete="SET NULL"), nullable=True
    )
    target_excerpt: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    metadata_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    session: Mapped[ClassSession] = relationship(back_populates="feedbacks")


class SessionPlugin(Base):
    __tablename__ = "session_plugins"
    __table_args__ = (UniqueConstraint("session_id", "plugin_id", name="uq_session_plugin"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("class_sessions.id", ondelete="CASCADE"), nullable=False
    )
    plugin_id: Mapped[str] = mapped_column(String(100), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    config_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    session: Mapped[ClassSession] = relationship(back_populates="plugins")


class PluginKVStore(Base):
    __tablename__ = "plugin_kv_store"
    __table_args__ = (
        UniqueConstraint("session_id", "plugin_id", "student_id", "store_key", name="uq_plugin_kv"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("class_sessions.id", ondelete="CASCADE"), nullable=False
    )
    plugin_id: Mapped[str] = mapped_column(String(100), nullable=False)
    student_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("student_participants.id", ondelete="CASCADE"), nullable=True
    )
    store_key: Mapped[str] = mapped_column(String(160), nullable=False)
    value_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class PluginOutput(Base):
    __tablename__ = "plugin_outputs"
    __table_args__ = (Index("idx_plugin_outputs_session", "session_id", "plugin_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("class_sessions.id", ondelete="CASCADE"), nullable=False
    )
    plugin_id: Mapped[str] = mapped_column(String(100), nullable=False)
    student_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("student_participants.id", ondelete="CASCADE"), nullable=True
    )
    output_kind: Mapped[str] = mapped_column(String(48), nullable=False)
    payload_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
