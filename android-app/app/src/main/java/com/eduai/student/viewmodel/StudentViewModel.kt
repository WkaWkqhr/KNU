package com.eduai.student.viewmodel

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.eduai.student.model.ConnectionStatus
import com.eduai.student.model.FeedbackItem
import com.eduai.student.model.PendingSegmentUpload
import com.eduai.student.model.RecordingStatus
import com.eduai.student.model.SessionConnection
import com.eduai.student.network.ApiClient
import com.eduai.student.network.StudentWebSocketClient
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.util.concurrent.ConcurrentLinkedQueue

data class StudentUiState(
    val serverUrl: String = "http://192.168.4.34:8000",
    val joinCode: String = "",
    val studentCode: String = "1번",
    val displayName: String = "",
    val isJoining: Boolean = false,
    val joinError: String? = null,
    val connection: SessionConnection? = null,
    val connectionStatus: ConnectionStatus = ConnectionStatus.DISCONNECTED,
    val recordingStatus: RecordingStatus = RecordingStatus.IDLE,
    val uploadedSegmentCount: Int = 0,
    val pendingUploadCount: Int = 0,
    val lastUploadStatus: String? = null,
    val feedbackList: List<FeedbackItem> = emptyList(),
    val statusNotice: String? = null
)

class StudentViewModel : ViewModel() {
    private val apiClient = ApiClient()
    private val uploadQueue = ConcurrentLinkedQueue<PendingSegmentUpload>()
    private var uploadWorkerRunning = false

    private val _uiState = MutableStateFlow(StudentUiState())
    val uiState: StateFlow<StudentUiState> = _uiState.asStateFlow()

    private val wsClient = StudentWebSocketClient(
        httpClient = apiClient.httpClient,
        scope = viewModelScope,
        onConnectionStatus = { status ->
            _uiState.update { it.copy(connectionStatus = status) }
            if (status == ConnectionStatus.CONNECTED) {
                drainUploadQueue()
            }
        },
        onFeedbackReceived = { item ->
            _uiState.update { state ->
                val updated = listOf(item) + state.feedbackList.filterNot { it.id == item.id }
                state.copy(feedbackList = updated.filterNot { it.revoked })
            }
        },
        onFeedbackRevoked = { id ->
            _uiState.update { state ->
                state.copy(feedbackList = state.feedbackList.filterNot { it.id == id })
            }
        },
        onSessionStatusChanged = { newStatus ->
            _uiState.update { state ->
                state.copy(
                    connection = state.connection?.copy(sessionStatus = newStatus),
                    statusNotice = when (newStatus) {
                        "paused" -> "선생님이 수업을 잠시 멈췄습니다."
                        "ended" -> "수업이 종료되었습니다."
                        else -> null
                    }
                )
            }
        },
        onSegmentDurationChanged = { sec ->
            _uiState.update { state ->
                state.copy(connection = state.connection?.copy(segmentDurationSeconds = sec))
            }
        }
    )

    fun updateJoinForm(
        serverUrl: String? = null,
        joinCode: String? = null,
        studentCode: String? = null,
        displayName: String? = null
    ) {
        _uiState.update {
            it.copy(
                serverUrl = serverUrl ?: it.serverUrl,
                joinCode = (joinCode ?: it.joinCode).uppercase(),
                studentCode = studentCode ?: it.studentCode,
                displayName = displayName ?: it.displayName,
                joinError = null
            )
        }
    }

    fun joinSession() {
        val state = _uiState.value
        if (state.serverUrl.isBlank() || state.joinCode.isBlank() || state.studentCode.isBlank()) {
            _uiState.update { it.copy(joinError = "수업 참여 코드와 번호를 입력해 주세요.") }
            return
        }

        viewModelScope.launch {
            _uiState.update { it.copy(isJoining = true, joinError = null) }
            try {
                val conn = apiClient.joinSession(
                    serverBaseUrl = state.serverUrl,
                    joinCode = state.joinCode,
                    studentCode = state.studentCode,
                    displayName = state.displayName.ifBlank { null }
                )
                _uiState.update {
                    it.copy(
                        isJoining = false,
                        connection = conn,
                        recordingStatus = RecordingStatus.IDLE,
                        uploadedSegmentCount = 0,
                        pendingUploadCount = 0,
                        feedbackList = emptyList(),
                        statusNotice = null
                    )
                }
                wsClient.connect(conn)
                try {
                    val existing = apiClient.fetchFeedback(conn).filterNot { it.revoked }
                    _uiState.update { it.copy(feedbackList = existing) }
                } catch (_: Exception) {
                    // ignore initial fetch failure
                }
            } catch (e: Exception) {
                _uiState.update {
                    it.copy(
                        isJoining = false,
                        joinError = e.message ?: "서버에 연결할 수 없습니다."
                    )
                }
            }
        }
    }

    fun setRecordingStatus(newStatus: RecordingStatus) {
        _uiState.update { it.copy(recordingStatus = newStatus) }
        val conn = _uiState.value.connection ?: return
        val apiStatus = when (newStatus) {
            RecordingStatus.IDLE -> "idle"
            RecordingStatus.RECORDING -> "recording"
            RecordingStatus.PAUSED -> "paused"
            RecordingStatus.STOPPED -> "stopped"
        }
        viewModelScope.launch {
            try {
                apiClient.updateStudentStatus(conn, apiStatus)
            } catch (_: Exception) {
                // Retry on reconnect
            }
        }
    }

    fun enqueueSegment(segment: PendingSegmentUpload) {
        // Bound local retry queue to avoid unbounded disk usage on poor school Wi-Fi
        while (uploadQueue.size >= 8) {
            val dropped = uploadQueue.poll()
            dropped?.file?.delete()
        }
        uploadQueue.add(segment)
        _uiState.update { it.copy(pendingUploadCount = uploadQueue.size) }
        drainUploadQueue()
    }

    private fun drainUploadQueue() {
        if (uploadWorkerRunning) return
        val conn = _uiState.value.connection ?: return
        uploadWorkerRunning = true
        viewModelScope.launch {
            try {
                while (true) {
                    val next = uploadQueue.peek() ?: break
                    try {
                        val status = apiClient.uploadVideoSegment(conn, next)
                        uploadQueue.poll()
                        // Privacy: immediately delete temporary video file after server accepts it
                        next.file.delete()
                        _uiState.update {
                            it.copy(
                                uploadedSegmentCount = it.uploadedSegmentCount + 1,
                                pendingUploadCount = uploadQueue.size,
                                lastUploadStatus = "구간 #${next.sequenceNumber} 전송됨 ($status)"
                            )
                        }
                    } catch (e: Exception) {
                        val failed = uploadQueue.poll() ?: break
                        if (failed.retryCount < 3) {
                            uploadQueue.add(failed.copy(retryCount = failed.retryCount + 1))
                        } else {
                            // Drop stale video and clean up temp file
                            failed.file.delete()
                        }
                        _uiState.update {
                            it.copy(
                                pendingUploadCount = uploadQueue.size,
                                lastUploadStatus = "네트워크 지연 - 재전송 대기 중 (${uploadQueue.size}개)"
                            )
                        }
                        delay(3_000)
                    }
                }
            } finally {
                uploadWorkerRunning = false
            }
        }
    }

    fun dismissFeedback(feedbackId: String) {
        _uiState.update { state ->
            state.copy(feedbackList = state.feedbackList.filterNot { it.id == feedbackId })
        }
    }

    fun reportNotice(message: String) {
        _uiState.update { it.copy(statusNotice = message) }
    }

    fun leaveSession() {
        wsClient.disconnect()
        while (true) {
            val item = uploadQueue.poll() ?: break
            item.file.delete()
        }
        _uiState.update {
            it.copy(
                connection = null,
                connectionStatus = ConnectionStatus.DISCONNECTED,
                recordingStatus = RecordingStatus.IDLE,
                pendingUploadCount = 0,
                feedbackList = emptyList(),
                statusNotice = null
            )
        }
    }

    override fun onCleared() {
        wsClient.disconnect()
        while (true) {
            val item = uploadQueue.poll() ?: break
            item.file.delete()
        }
        super.onCleared()
    }
}
