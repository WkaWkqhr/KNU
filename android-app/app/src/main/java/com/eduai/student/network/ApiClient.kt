package com.eduai.student.network

import com.eduai.student.model.FeedbackItem
import com.eduai.student.model.FeedbackSource
import com.eduai.student.model.PendingSegmentUpload
import com.eduai.student.model.SessionConnection
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.asRequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.util.concurrent.TimeUnit

class ApiClient {
    private val jsonMediaType = "application/json; charset=utf-8".toMediaType()
    private val mp4MediaType = "video/mp4".toMediaType()

    val httpClient: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(45, TimeUnit.SECONDS)
        .writeTimeout(45, TimeUnit.SECONDS)
        .retryOnConnectionFailure(true)
        .build()

    fun normalizeBaseUrl(raw: String): String {
        return raw.trim().trimEnd('/')
    }

    suspend fun joinSession(
        serverBaseUrl: String,
        joinCode: String,
        studentCode: String,
        displayName: String?
    ): SessionConnection = withContext(Dispatchers.IO) {
        val base = normalizeBaseUrl(serverBaseUrl)
        val payload = JSONObject().apply {
            put("join_code", joinCode.trim().uppercase())
            put("student_code", studentCode.trim())
            if (!displayName.isNullOrBlank()) {
                put("display_label", displayName.trim())
            }
        }
        val req = Request.Builder()
            .url("$base/api/students/join")
            .post(payload.toString().toRequestBody(jsonMediaType))
            .build()

        httpClient.newCall(req).execute().use { resp ->
            val bodyStr = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) {
                throw IOException("수업 참여 실패 (${resp.code}): $bodyStr")
            }
            val json = JSONObject(bodyStr)
            SessionConnection(
                serverBaseUrl = base,
                sessionId = json.getString("session_id"),
                sessionTitle = json.getString("session_title"),
                joinCode = json.optString("join_code", joinCode.trim().uppercase()),
                studentId = json.getString("student_id"),
                studentCode = json.getString("student_code"),
                studentToken = json.getString("access_token"),
                segmentDurationSeconds = json.optInt("segment_duration_sec", 12),
                lastSegmentSeq = json.optInt("last_segment_seq", 0),
                sessionStatus = json.optString("session_status", "active")
            )
        }
    }

    suspend fun updateStudentStatus(
        conn: SessionConnection,
        recordingStatus: String
    ) = withContext(Dispatchers.IO) {
        val payload = JSONObject().apply {
            put("capture_status", recordingStatus)
        }
        val req = Request.Builder()
            .url("${conn.serverBaseUrl}/api/sessions/${conn.sessionId}/students/${conn.studentId}/capture-status")
            .header("X-Student-Token", conn.studentToken)
            .patch(payload.toString().toRequestBody(jsonMediaType))
            .build()

        httpClient.newCall(req).execute().use { resp ->
            if (!resp.isSuccessful) {
                throw IOException("상태 전송 실패 (${resp.code})")
            }
        }
    }

    suspend fun uploadVideoSegment(
        conn: SessionConnection,
        segment: PendingSegmentUpload
    ): String = withContext(Dispatchers.IO) {
        val body = MultipartBody.Builder()
            .setType(MultipartBody.FORM)
            .addFormDataPart("segment_seq", segment.sequenceNumber.toString())
            .addFormDataPart("duration_sec", segment.durationSeconds.toString())
            .addFormDataPart("captured_at", segment.captureStartedAtIso)
            .addFormDataPart(
                "file",
                segment.file.name,
                segment.file.asRequestBody(mp4MediaType)
            )
            .build()

        val req = Request.Builder()
            .url("${conn.serverBaseUrl}/api/sessions/${conn.sessionId}/students/${conn.studentId}/segments")
            .header("X-Student-Token", conn.studentToken)
            .post(body)
            .build()

        httpClient.newCall(req).execute().use { resp ->
            val bodyStr = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) {
                throw IOException("영상 업로드 실패 (${resp.code}): $bodyStr")
            }
            val json = JSONObject(bodyStr)
            json.optString("status", "queued")
        }
    }

    suspend fun fetchFeedback(conn: SessionConnection): List<FeedbackItem> = withContext(Dispatchers.IO) {
        val req = Request.Builder()
            .url("${conn.serverBaseUrl}/api/students/me/feedbacks")
            .header("X-Student-Token", conn.studentToken)
            .get()
            .build()

        httpClient.newCall(req).execute().use { resp ->
            val bodyStr = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) {
                throw IOException("피드백 조회 실패 (${resp.code})")
            }
            val arr = JSONArray(bodyStr)
            buildList {
                for (i in 0 until arr.length()) {
                    add(parseFeedbackJson(arr.getJSONObject(i)))
                }
            }
        }
    }

    companion object {
        fun parseFeedbackJson(obj: JSONObject): FeedbackItem {
            val metaObj = obj.optJSONObject("metadata")
            val metaMap = mutableMapOf<String, String>()
            if (metaObj != null) {
                val keys = metaObj.keys()
                while (keys.hasNext()) {
                    val k = keys.next()
                    metaMap[k] = metaObj.opt(k)?.toString().orEmpty()
                }
            }
            val statusStr = obj.optString("status", "active")
            return FeedbackItem(
                id = obj.getString("id"),
                source = FeedbackSource.fromApi(obj.optString("source", "teacher")),
                pluginId = if (obj.isNull("plugin_id")) null else obj.optString("plugin_id"),
                category = obj.optString("feedback_type", "text"),
                title = if (obj.isNull("title")) null else obj.optString("title"),
                message = obj.optString("message", ""),
                targetExcerpt = if (obj.isNull("target_excerpt")) null else obj.optString("target_excerpt"),
                createdAt = obj.optString("created_at", ""),
                revoked = statusStr.equals("cancelled", ignoreCase = true),
                metadata = metaMap
            )
        }
    }
}
