package com.eduai.student.model

import java.io.File

enum class ConnectionStatus {
    DISCONNECTED,
    CONNECTING,
    CONNECTED,
    RECONNECTING,
    ERROR
}

enum class RecordingStatus {
    IDLE,
    RECORDING,
    PAUSED,
    STOPPED
}

enum class FeedbackSource {
    TEACHER,
    AI_PLUGIN;

    companion object {
        fun fromApi(raw: String): FeedbackSource {
            return if (raw.equals("teacher", ignoreCase = true)) TEACHER else AI_PLUGIN
        }
    }
}

data class SessionConnection(
    val serverBaseUrl: String,
    val sessionId: String,
    val sessionTitle: String,
    val joinCode: String,
    val studentId: String,
    val studentCode: String,
    val studentToken: String,
    val segmentDurationSeconds: Int,
    val lastSegmentSeq: Int = 0,
    val sessionStatus: String
)

data class FeedbackItem(
    val id: String,
    val source: FeedbackSource,
    val pluginId: String?,
    val category: String,
    val title: String?,
    val message: String,
    val targetExcerpt: String?,
    val createdAt: String,
    val revoked: Boolean = false,
    val metadata: Map<String, String> = emptyMap()
)

data class PendingSegmentUpload(
    val file: File,
    val sequenceNumber: Int,
    val captureStartedAtIso: String,
    val captureEndedAtIso: String,
    val durationSeconds: Double,
    val retryCount: Int = 0
)

data class QrJoinPayload(
    val serverUrl: String?,
    val joinCode: String
)
