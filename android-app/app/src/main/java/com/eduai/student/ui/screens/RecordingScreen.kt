package com.eduai.student.ui.screens

import android.app.Activity
import android.view.WindowManager
import androidx.camera.view.PreviewView
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ExitToApp
import androidx.compose.material.icons.filled.FiberManualRecord
import androidx.compose.material.icons.filled.Pause
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Stop
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import com.eduai.student.camera.SegmentRecorderController
import com.eduai.student.model.ConnectionStatus
import com.eduai.student.model.PendingSegmentUpload
import com.eduai.student.model.RecordingStatus
import com.eduai.student.ui.components.FeedbackBanner
import com.eduai.student.viewmodel.StudentUiState

@Composable
fun RecordingScreen(
    uiState: StudentUiState,
    onSegmentReady: (PendingSegmentUpload) -> Unit,
    onRecordingStatusChanged: (RecordingStatus) -> Unit,
    onDismissFeedback: (String) -> Unit,
    onError: (String) -> Unit,
    onLeaveSession: () -> Unit
) {
    val context = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current
    val scope = rememberCoroutineScope()
    val conn = uiState.connection ?: return

    val recorderController = remember(conn.studentId, conn.lastSegmentSeq) {
        SegmentRecorderController(
            context = context,
            scope = scope,
            initialSeq = conn.lastSegmentSeq,
            onSegmentReady = onSegmentReady,
            onError = onError
        )
    }

    // Keep screen awake only while actively recording on desk stand
    DisposableEffect(uiState.recordingStatus) {
        val window = (context as? Activity)?.window
        if (uiState.recordingStatus == RecordingStatus.RECORDING) {
            window?.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        } else {
            window?.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        }
        onDispose {
            window?.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        }
    }

    // Stop camera capture automatically if teacher ends the session
    LaunchedEffect(conn.sessionStatus) {
        if (conn.sessionStatus == "ended" && uiState.recordingStatus == RecordingStatus.RECORDING) {
            recorderController.stopLoop()
            onRecordingStatusChanged(RecordingStatus.STOPPED)
        }
    }

    DisposableEffect(Unit) {
        onDispose {
            recorderController.stopLoop()
            recorderController.cleanupAllTempFiles()
        }
    }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Color.Black)
    ) {
        // Full-screen rear CameraX live preview
        AndroidView(
            modifier = Modifier.fillMaxSize(),
            factory = { ctx ->
                PreviewView(ctx).apply {
                    scaleType = PreviewView.ScaleType.FILL_CENTER
                    recorderController.bindCamera(lifecycleOwner, this)
                }
            }
        )

        // Top Bar: Session info + explicit recording-active privacy badge + connection state
        Column(
            modifier = Modifier
                .align(Alignment.TopCenter)
                .fillMaxWidth()
                .padding(top = 36.dp, start = 14.dp, end = 14.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            Surface(
                shape = RoundedCornerShape(14.dp),
                color = Color(0xCC0F172A),
                modifier = Modifier.fillMaxWidth()
            ) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 12.dp, vertical = 10.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = "${conn.sessionTitle} · ${conn.studentCode}",
                            color = Color.White,
                            fontSize = 14.sp,
                            fontWeight = FontWeight.Bold
                        )
                        Text(
                            text = connectionLabel(uiState.connectionStatus, uiState.pendingUploadCount, uiState.uploadedSegmentCount),
                            color = connectionColor(uiState.connectionStatus),
                            fontSize = 11.sp
                        )
                    }

                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp)
                    ) {
                        if (uiState.recordingStatus == RecordingStatus.RECORDING) {
                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(4.dp),
                                modifier = Modifier
                                    .background(Color(0xFFDC2626), RoundedCornerShape(999.dp))
                                    .padding(horizontal = 9.dp, vertical = 4.dp)
                            ) {
                                Icon(
                                    imageVector = Icons.Default.FiberManualRecord,
                                    contentDescription = "촬영 중",
                                    tint = Color.White,
                                    modifier = Modifier.size(10.dp)
                                )
                                Text(
                                    text = "촬영 중",
                                    color = Color.White,
                                    fontSize = 11.sp,
                                    fontWeight = FontWeight.SemiBold
                                )
                            }
                        }

                        IconButton(
                            onClick = {
                                recorderController.stopLoop()
                                onRecordingStatusChanged(RecordingStatus.STOPPED)
                                onLeaveSession()
                            },
                            modifier = Modifier.size(32.dp)
                        ) {
                            Icon(
                                imageVector = Icons.Default.ExitToApp,
                                contentDescription = "수업 나가기",
                                tint = Color(0xFFCBD5E1)
                            )
                        }
                    }
                }
            }

            if (uiState.statusNotice != null) {
                Surface(
                    shape = RoundedCornerShape(10.dp),
                    color = Color(0xD9F59E0B),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Text(
                        text = uiState.statusNotice,
                        color = Color(0xFF1F2937),
                        fontSize = 12.sp,
                        fontWeight = FontWeight.Medium,
                        modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp)
                    )
                }
            }
        }

        // Bottom Area: Independent FeedbackBanner + Simple Recording Controls
        Column(
            modifier = Modifier
                .align(Alignment.BottomCenter)
                .fillMaxWidth()
                .padding(horizontal = 14.dp, vertical = 22.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            FeedbackBanner(
                feedbackList = uiState.feedbackList,
                onDismiss = onDismissFeedback
            )

            Surface(
                shape = RoundedCornerShape(20.dp),
                color = Color(0xCC0F172A),
                modifier = Modifier.fillMaxWidth()
            ) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp, vertical = 12.dp),
                    horizontalArrangement = Arrangement.SpaceEvenly,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    when (uiState.recordingStatus) {
                        RecordingStatus.IDLE, RecordingStatus.STOPPED -> {
                            Button(
                                onClick = {
                                    recorderController.startLoop(conn.segmentDurationSeconds)
                                    onRecordingStatusChanged(RecordingStatus.RECORDING)
                                },
                                colors = ButtonDefaults.buttonColors(containerColor = Color(0xFFDC2626)),
                                shape = CircleShape
                            ) {
                                Icon(Icons.Default.PlayArrow, contentDescription = null)
                                Text("촬영 시작", modifier = Modifier.padding(start = 6.dp))
                            }
                        }

                        RecordingStatus.RECORDING -> {
                            Button(
                                onClick = {
                                    recorderController.pauseLoop()
                                    onRecordingStatusChanged(RecordingStatus.PAUSED)
                                },
                                colors = ButtonDefaults.buttonColors(containerColor = Color(0xFFD97706)),
                                shape = CircleShape
                            ) {
                                Icon(Icons.Default.Pause, contentDescription = null)
                                Text("일시정지", modifier = Modifier.padding(start = 4.dp))
                            }

                            Button(
                                onClick = {
                                    recorderController.stopLoop()
                                    onRecordingStatusChanged(RecordingStatus.STOPPED)
                                },
                                colors = ButtonDefaults.buttonColors(containerColor = Color(0xFF334155)),
                                shape = CircleShape
                            ) {
                                Icon(Icons.Default.Stop, contentDescription = null)
                                Text("촬영 종료", modifier = Modifier.padding(start = 4.dp))
                            }
                        }

                        RecordingStatus.PAUSED -> {
                            Button(
                                onClick = {
                                    recorderController.startLoop(conn.segmentDurationSeconds)
                                    onRecordingStatusChanged(RecordingStatus.RECORDING)
                                },
                                colors = ButtonDefaults.buttonColors(containerColor = Color(0xFF059669)),
                                shape = CircleShape
                            ) {
                                Icon(Icons.Default.PlayArrow, contentDescription = null)
                                Text("촬영 재개", modifier = Modifier.padding(start = 4.dp))
                            }

                            Button(
                                onClick = {
                                    recorderController.stopLoop()
                                    onRecordingStatusChanged(RecordingStatus.STOPPED)
                                },
                                colors = ButtonDefaults.buttonColors(containerColor = Color(0xFF334155)),
                                shape = CircleShape
                            ) {
                                Icon(Icons.Default.Stop, contentDescription = null)
                                Text("촬영 종료", modifier = Modifier.padding(start = 4.dp))
                            }
                        }
                    }
                }
            }
        }
    }
}

private fun connectionLabel(status: ConnectionStatus, pending: Int, uploaded: Int): String {
    val base = when (status) {
        ConnectionStatus.CONNECTED -> "수업 참여 중"
        ConnectionStatus.CONNECTING -> "연결 중..."
        ConnectionStatus.RECONNECTING -> "다시 연결하는 중..."
        ConnectionStatus.ERROR -> "연결을 확인해 주세요"
        ConnectionStatus.DISCONNECTED -> "연결 대기"
    }
    return if (pending > 0) {
        "$base · 내용 전달 중"
    } else if (uploaded > 0 && status == ConnectionStatus.CONNECTED) {
        "$base · 자동 기록됨"
    } else {
        base
    }
}

private fun connectionColor(status: ConnectionStatus): Color = when (status) {
    ConnectionStatus.CONNECTED -> Color(0xFF6EE7B7)
    ConnectionStatus.RECONNECTING, ConnectionStatus.CONNECTING -> Color(0xFFFCD34D)
    else -> Color(0xFFFCA5A5)
}
