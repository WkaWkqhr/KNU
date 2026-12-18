package com.eduai.student.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.QrCodeScanner
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.eduai.student.camera.QrCodeScannerOverlay
import com.eduai.student.viewmodel.StudentUiState

@Composable
fun JoinSessionScreen(
    uiState: StudentUiState,
    hasCameraPermission: Boolean,
    onRequestCameraPermission: () -> Unit,
    onUpdateForm: (serverUrl: String?, joinCode: String?, studentCode: String?, displayName: String?) -> Unit,
    onJoinClick: () -> Unit
) {
    var showQrScanner by remember { mutableStateOf(false) }
    var showServerSetting by remember { mutableStateOf(false) }

    if (showQrScanner) {
        QrCodeScannerOverlay(
            onQrScanned = { payload ->
                onUpdateForm(payload.serverUrl, payload.joinCode, null, null)
                showQrScanner = false
            },
            onDismiss = { showQrScanner = false }
        )
        return
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(Color(0xFFF8FAFC))
            .verticalScroll(rememberScrollState())
            .padding(22.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp)
    ) {
        Spacer(modifier = Modifier.height(16.dp))
        Text(
            text = "EduAI 클래스룸",
            fontSize = 26.sp,
            fontWeight = FontWeight.Bold,
            color = Color(0xFF0F172A)
        )
        Text(
            text = "스마트폰을 거치대에 두고 평소처럼 종이에 필기하세요.",
            fontSize = 14.sp,
            color = Color(0xFF475569)
        )

        Card(
            colors = CardDefaults.cardColors(containerColor = Color.White),
            shape = RoundedCornerShape(20.dp),
            elevation = CardDefaults.cardElevation(defaultElevation = 2.dp),
            modifier = Modifier.fillMaxWidth()
        ) {
            Column(
                modifier = Modifier.padding(20.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp)
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        text = "수업 입장",
                        fontWeight = FontWeight.Bold,
                        fontSize = 17.sp,
                        color = Color(0xFF1E293B)
                    )
                    OutlinedButton(
                        onClick = {
                            if (hasCameraPermission) {
                                showQrScanner = true
                            } else {
                                onRequestCameraPermission()
                            }
                        },
                        shape = RoundedCornerShape(12.dp)
                    ) {
                        Icon(
                            imageVector = Icons.Default.QrCodeScanner,
                            contentDescription = "QR 스캔",
                            modifier = Modifier.padding(end = 6.dp)
                        )
                        Text("QR 스캔")
                    }
                }

                OutlinedTextField(
                    value = uiState.joinCode,
                    onValueChange = { onUpdateForm(null, it, null, null) },
                    label = { Text("수업 참여 코드") },
                    placeholder = { Text("6자리 코드 입력") },
                    singleLine = true,
                    shape = RoundedCornerShape(12.dp),
                    modifier = Modifier.fillMaxWidth()
                )

                OutlinedTextField(
                    value = uiState.studentCode,
                    onValueChange = { onUpdateForm(null, null, it, null) },
                    label = { Text("번호") },
                    placeholder = { Text("예: 1번") },
                    singleLine = true,
                    shape = RoundedCornerShape(12.dp),
                    modifier = Modifier.fillMaxWidth()
                )

                OutlinedTextField(
                    value = uiState.displayName,
                    onValueChange = { onUpdateForm(null, null, null, it) },
                    label = { Text("이름 (선택)") },
                    singleLine = true,
                    shape = RoundedCornerShape(12.dp),
                    modifier = Modifier.fillMaxWidth()
                )

                if (showServerSetting) {
                    OutlinedTextField(
                        value = uiState.serverUrl,
                        onValueChange = { onUpdateForm(it, null, null, null) },
                        label = { Text("연결 주소") },
                        singleLine = true,
                        shape = RoundedCornerShape(12.dp),
                        modifier = Modifier.fillMaxWidth()
                    )
                }

                if (uiState.joinError != null) {
                    Text(
                        text = uiState.joinError,
                        color = Color(0xFFDC2626),
                        fontSize = 13.sp
                    )
                }

                Button(
                    onClick = {
                        if (!hasCameraPermission) {
                            onRequestCameraPermission()
                        } else {
                            onJoinClick()
                        }
                    },
                    enabled = !uiState.isJoining,
                    colors = ButtonDefaults.buttonColors(containerColor = Color(0xFF4F46E5)),
                    shape = RoundedCornerShape(14.dp),
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(52.dp)
                ) {
                    if (uiState.isJoining) {
                        CircularProgressIndicator(
                            color = Color.White,
                            strokeWidth = 2.dp
                        )
                    } else {
                        Text(
                            text = if (hasCameraPermission) "수업 입장하기" else "카메라 권한 허용 후 입장",
                            fontSize = 16.sp,
                            fontWeight = FontWeight.SemiBold
                        )
                    }
                }

                TextButton(
                    onClick = { showServerSetting = !showServerSetting },
                    modifier = Modifier.align(Alignment.End)
                ) {
                    Icon(
                        imageVector = Icons.Default.Settings,
                        contentDescription = null,
                        tint = Color(0xFF94A3B8),
                        modifier = Modifier.padding(end = 4.dp)
                    )
                    Text(
                        text = if (showServerSetting) "연결 설정 닫기" else "연결 설정",
                        fontSize = 12.sp,
                        color = Color(0xFF64748B)
                    )
                }
            }
        }

        Card(
            colors = CardDefaults.cardColors(containerColor = Color(0xFFEEF2FF)),
            shape = RoundedCornerShape(16.dp),
            modifier = Modifier.fillMaxWidth()
        ) {
            Column(
                modifier = Modifier.padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(4.dp)
            ) {
                Text(
                    text = "이용 안내",
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Bold,
                    color = Color(0xFF3730A3)
                )
                Text(
                    text = "• 종이와 손이 화면 가운데에 오도록 거치대를 맞춰 주세요.\n• 화면의 종이를 한 번 터치하면 선명하게 초점이 맞춰집니다.\n• 언제든지 일시정지하거나 촬영을 종료할 수 있습니다.",
                    fontSize = 12.sp,
                    lineHeight = 19.sp,
                    color = Color(0xFF312E81)
                )
            }
        }
    }
}
