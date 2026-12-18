-- ==============================================================================
-- EduAI Real-Time Handwriting Observation Platform - PostgreSQL Schema DDL
-- (SQLAlchemy ORM models in app/db/models.py mirror this schema for both
--  PostgreSQL and SQLite development environments.)
-- ==============================================================================

CREATE TABLE IF NOT EXISTS class_sessions (
    id VARCHAR(36) PRIMARY KEY,
    title VARCHAR(200) NOT NULL,
    subject VARCHAR(100) NOT NULL DEFAULT 'general',
    join_code VARCHAR(16) NOT NULL UNIQUE,
    status VARCHAR(24) NOT NULL DEFAULT 'created', -- created | active | paused | ended
    learning_goal TEXT NOT NULL DEFAULT '',
    assignment_prompt TEXT NOT NULL DEFAULT '',
    reference_materials_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    ai_settings_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at TIMESTAMPTZ NULL,
    ended_at TIMESTAMPTZ NULL
);

CREATE INDEX IF NOT EXISTS idx_class_sessions_join_code ON class_sessions(join_code);
CREATE INDEX IF NOT EXISTS idx_class_sessions_status ON class_sessions(status);

CREATE TABLE IF NOT EXISTS student_participants (
    id VARCHAR(36) PRIMARY KEY,
    session_id VARCHAR(36) NOT NULL REFERENCES class_sessions(id) ON DELETE CASCADE,
    student_code VARCHAR(64) NOT NULL, -- e.g. S01 .. S20 (no real PII required)
    display_label VARCHAR(100) NOT NULL,
    access_token VARCHAR(64) NOT NULL UNIQUE,
    connection_status VARCHAR(24) NOT NULL DEFAULT 'offline', -- online | offline | reconnecting
    capture_status VARCHAR(24) NOT NULL DEFAULT 'idle',       -- idle | recording | paused | stopped
    ai_status VARCHAR(24) NOT NULL DEFAULT 'idle',            -- idle | queued | analyzing | error
    last_seen_at TIMESTAMPTZ NULL,
    last_analyzed_at TIMESTAMPTZ NULL,
    last_segment_seq INTEGER NOT NULL DEFAULT 0,
    current_document_version INTEGER NOT NULL DEFAULT 0,
    current_content TEXT NOT NULL DEFAULT '',
    recent_change_summary VARCHAR(500) NOT NULL DEFAULT '',
    data_source VARCHAR(32) NOT NULL DEFAULT 'none', -- real_ai | mock | none
    export_approved BOOLEAN NOT NULL DEFAULT FALSE,
    joined_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_session_student_code UNIQUE (session_id, student_code)
);

CREATE INDEX IF NOT EXISTS idx_student_participants_session ON student_participants(session_id);

CREATE TABLE IF NOT EXISTS video_segments (
    id VARCHAR(36) PRIMARY KEY,
    session_id VARCHAR(36) NOT NULL REFERENCES class_sessions(id) ON DELETE CASCADE,
    student_id VARCHAR(36) NOT NULL REFERENCES student_participants(id) ON DELETE CASCADE,
    segment_seq INTEGER NOT NULL,
    duration_sec DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    file_size_bytes INTEGER NOT NULL DEFAULT 0,
    captured_at TIMESTAMPTZ NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    analysis_started_at TIMESTAMPTZ NULL,
    analysis_completed_at TIMESTAMPTZ NULL,
    displayed_at TIMESTAMPTZ NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'received', -- received | queued | analyzing | completed | discarded_stale | discarded_duplicate | failed
    analysis_mode VARCHAR(32) NOT NULL DEFAULT 'mock', -- astra_server | astra_client | mock
    data_source VARCHAR(32) NOT NULL DEFAULT 'mock',   -- real_ai | mock
    openai_file_id VARCHAR(128) NULL,
    openai_file_deleted BOOLEAN NOT NULL DEFAULT FALSE,
    local_file_deleted BOOLEAN NOT NULL DEFAULT FALSE,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    cached_input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    estimated_cost_usd DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    error_message TEXT NULL,
    CONSTRAINT uq_student_segment_seq UNIQUE (session_id, student_id, segment_seq)
);

CREATE INDEX IF NOT EXISTS idx_video_segments_student ON video_segments(student_id, segment_seq);

CREATE TABLE IF NOT EXISTS learning_events (
    id VARCHAR(36) PRIMARY KEY,
    session_id VARCHAR(36) NOT NULL REFERENCES class_sessions(id) ON DELETE CASCADE,
    student_id VARCHAR(36) NOT NULL REFERENCES student_participants(id) ON DELETE CASCADE,
    student_code VARCHAR(64) NOT NULL,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    segment_seq INTEGER NOT NULL,
    event_type VARCHAR(40) NOT NULL,
    -- WRITING_STARTED | CONTENT_ADDED | CONTENT_DELETED | CONTENT_MODIFIED |
    -- CONTENT_MOVED | WRITING_PAUSED | WRITING_RESUMED | CONTENT_COMPLETED | OBSERVATION_UNCERTAIN
    previous_content TEXT NOT NULL DEFAULT '',
    changed_content TEXT NOT NULL DEFAULT '',
    current_content TEXT NOT NULL DEFAULT '',
    paper_region VARCHAR(120) NOT NULL DEFAULT 'unknown',
    content_kind VARCHAR(32) NOT NULL DEFAULT 'korean_text', -- korean_text | math | english | diagram | memo | mixed
    analysis_rationale TEXT NOT NULL DEFAULT '',
    uncertainty DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    uncertainty_note TEXT NOT NULL DEFAULT '',
    document_version INTEGER NOT NULL,
    full_document_snapshot TEXT NOT NULL DEFAULT '',
    content_fingerprint VARCHAR(64) NOT NULL DEFAULT '',
    data_source VARCHAR(32) NOT NULL DEFAULT 'mock', -- real_ai | mock
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_learning_events_student_ver ON learning_events(student_id, document_version);
CREATE INDEX IF NOT EXISTS idx_learning_events_session ON learning_events(session_id, occurred_at);

CREATE TABLE IF NOT EXISTS feedback_messages (
    id VARCHAR(36) PRIMARY KEY,
    session_id VARCHAR(36) NOT NULL REFERENCES class_sessions(id) ON DELETE CASCADE,
    student_id VARCHAR(36) NOT NULL REFERENCES student_participants(id) ON DELETE CASCADE,
    source VARCHAR(24) NOT NULL, -- teacher | ai_plugin
    plugin_id VARCHAR(100) NULL,
    feedback_type VARCHAR(48) NOT NULL DEFAULT 'text', -- extensible type for Android FeedbackBanner
    title VARCHAR(200) NOT NULL DEFAULT '',
    message TEXT NOT NULL,
    target_event_id VARCHAR(36) NULL REFERENCES learning_events(id) ON DELETE SET NULL,
    target_excerpt TEXT NOT NULL DEFAULT '',
    status VARCHAR(24) NOT NULL DEFAULT 'active', -- active | updated | cancelled
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_feedback_student ON feedback_messages(student_id, created_at);

CREATE TABLE IF NOT EXISTS session_plugins (
    id VARCHAR(36) PRIMARY KEY,
    session_id VARCHAR(36) NOT NULL REFERENCES class_sessions(id) ON DELETE CASCADE,
    plugin_id VARCHAR(100) NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT FALSE,
    config_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_session_plugin UNIQUE (session_id, plugin_id)
);

CREATE TABLE IF NOT EXISTS plugin_kv_store (
    id VARCHAR(36) PRIMARY KEY,
    session_id VARCHAR(36) NOT NULL REFERENCES class_sessions(id) ON DELETE CASCADE,
    plugin_id VARCHAR(100) NOT NULL,
    student_id VARCHAR(36) NULL REFERENCES student_participants(id) ON DELETE CASCADE,
    store_key VARCHAR(160) NOT NULL,
    value_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_plugin_kv UNIQUE (session_id, plugin_id, student_id, store_key)
);

CREATE TABLE IF NOT EXISTS plugin_outputs (
    id VARCHAR(36) PRIMARY KEY,
    session_id VARCHAR(36) NOT NULL REFERENCES class_sessions(id) ON DELETE CASCADE,
    plugin_id VARCHAR(100) NOT NULL,
    student_id VARCHAR(36) NULL REFERENCES student_participants(id) ON DELETE CASCADE,
    output_kind VARCHAR(48) NOT NULL, -- teacher_card | teacher_alert | class_summary | visualization | post_session_report
    payload_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_plugin_outputs_session ON plugin_outputs(session_id, plugin_id);
