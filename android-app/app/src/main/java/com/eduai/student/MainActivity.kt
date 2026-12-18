package com.eduai.student

import android.Manifest
import android.content.pm.PackageManager
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.ContextCompat
import androidx.lifecycle.viewmodel.compose.viewModel
import com.eduai.student.ui.screens.JoinSessionScreen
import com.eduai.student.ui.screens.RecordingScreen
import com.eduai.student.viewmodel.StudentViewModel

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            MaterialTheme {
                val context = LocalContext.current
                val vm: StudentViewModel = viewModel()
                val uiState by vm.uiState.collectAsState()

                var hasCameraPermission by remember {
                    mutableStateOf(
                        ContextCompat.checkSelfPermission(
                            context,
                            Manifest.permission.CAMERA
                        ) == PackageManager.PERMISSION_GRANTED
                    )
                }

                val permissionLauncher = rememberLauncherForActivityResult(
                    contract = ActivityResultContracts.RequestMultiplePermissions()
                ) { results ->
                    hasCameraPermission = results[Manifest.permission.CAMERA] == true ||
                        ContextCompat.checkSelfPermission(
                            context,
                            Manifest.permission.CAMERA
                        ) == PackageManager.PERMISSION_GRANTED
                }

                if (uiState.connection == null) {
                    JoinSessionScreen(
                        uiState = uiState,
                        hasCameraPermission = hasCameraPermission,
                        onRequestCameraPermission = {
                            permissionLauncher.launch(
                                arrayOf(
                                    Manifest.permission.CAMERA,
                                    Manifest.permission.RECORD_AUDIO
                                )
                            )
                        },
                        onUpdateForm = { s, j, sc, dn ->
                            vm.updateJoinForm(s, j, sc, dn)
                        },
                        onJoinClick = { vm.joinSession() }
                    )
                } else {
                    RecordingScreen(
                        uiState = uiState,
                        onSegmentReady = { vm.enqueueSegment(it) },
                        onRecordingStatusChanged = { vm.setRecordingStatus(it) },
                        onDismissFeedback = { vm.dismissFeedback(it) },
                        onError = { vm.reportNotice(it) },
                        onLeaveSession = { vm.leaveSession() }
                    )
                }
            }
        }
    }
}
