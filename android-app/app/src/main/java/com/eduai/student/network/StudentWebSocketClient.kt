package com.eduai.student.network

import com.eduai.student.model.ConnectionStatus
import com.eduai.student.model.FeedbackItem
import com.eduai.student.model.SessionConnection
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONObject
import java.net.URLEncoder
import kotlin.math.min

class StudentWebSocketClient(
    private val httpClient: OkHttpClient,
    private val scope: CoroutineScope,
    private val onConnectionStatus: (ConnectionStatus) -> Unit,
    private val onFeedbackReceived: (FeedbackItem) -> Unit,
    private val onFeedbackRevoked: (String) -> Unit,
    private val onSessionStatusChanged: (String) -> Unit,
    private val onSegmentDurationChanged: (Int) -> Unit
) {
    private var webSocket: WebSocket? = null
    private var activeConnection: SessionConnection? = null
    private var reconnectJob: Job? = null
    private var heartbeatJob: Job? = null
    private var retryAttempt = 0

    @Volatile
    private var intentionallyClosed = false

    fun connect(conn: SessionConnection) {
        intentionallyClosed = false
        activeConnection = conn
        retryAttempt = 0
        openSocket(conn)
    }

    fun disconnect() {
        intentionallyClosed = true
        reconnectJob?.cancel()
        heartbeatJob?.cancel()
        webSocket?.close(1000, "Student disconnected")
        webSocket = null
        activeConnection = null
        onConnectionStatus(ConnectionStatus.DISCONNECTED)
    }

    private fun openSocket(conn: SessionConnection) {
        onConnectionStatus(
            if (retryAttempt == 0) ConnectionStatus.CONNECTING else ConnectionStatus.RECONNECTING
        )
        val wsBase = conn.serverBaseUrl
            .replaceFirst("https://", "wss://")
            .replaceFirst("http://", "ws://")
        val encodedToken = URLEncoder.encode(conn.studentToken, "UTF-8")
        val url = "$wsBase/ws/student/${conn.sessionId}/${conn.studentId}?token=$encodedToken"

        val request = Request.Builder().url(url).build()
        webSocket = httpClient.newWebSocket(request, object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                retryAttempt = 0
                onConnectionStatus(ConnectionStatus.CONNECTED)
                startHeartbeat(webSocket)
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                try {
                    val root = JSONObject(text)
                    val type = root.optString("type")
                    val payload = root.optJSONObject("payload") ?: return
                    when (type) {
                        "feedback_created", "feedback_updated" -> {
                            val item = ApiClient.parseFeedbackJson(payload)
                            if (item.revoked) {
                                onFeedbackRevoked(item.id)
                            } else {
                                onFeedbackReceived(item)
                            }
                        }
                        "session_status" -> {
                            val status = payload.optString("status")
                            if (status.isNotBlank()) onSessionStatusChanged(status)
                        }
                        "config_updated" -> {
                            val sec = payload.optInt("segment_duration_sec", -1)
                            if (sec in 4..30) onSegmentDurationChanged(sec)
                        }
                    }
                } catch (_: Exception) {
                    // Ignore malformed frames
                }
            }

            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                webSocket.close(1000, null)
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                heartbeatJob?.cancel()
                if (!intentionallyClosed) scheduleReconnect()
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                heartbeatJob?.cancel()
                if (!intentionallyClosed) scheduleReconnect()
            }
        })
    }

    private fun startHeartbeat(socket: WebSocket) {
        heartbeatJob?.cancel()
        heartbeatJob = scope.launch {
            while (!intentionallyClosed) {
                delay(20_000)
                socket.send("""{"type":"ping"}""")
            }
        }
    }

    private fun scheduleReconnect() {
        val conn = activeConnection ?: return
        onConnectionStatus(ConnectionStatus.RECONNECTING)
        reconnectJob?.cancel()
        reconnectJob = scope.launch {
            retryAttempt += 1
            val backoffMs = min(15_000L, 1_500L * retryAttempt)
            delay(backoffMs)
            if (!intentionallyClosed) {
                openSocket(conn)
            }
        }
    }
}
