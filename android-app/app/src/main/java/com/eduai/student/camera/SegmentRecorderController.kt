package com.eduai.student.camera

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.view.MotionEvent
import androidx.camera.core.Camera
import androidx.camera.core.CameraSelector
import androidx.camera.core.FocusMeteringAction
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.video.FallbackStrategy
import androidx.camera.video.FileOutputOptions
import androidx.camera.video.Quality
import androidx.camera.video.QualitySelector
import androidx.camera.video.Recorder
import androidx.camera.video.Recording
import androidx.camera.video.VideoCapture
import androidx.camera.video.VideoRecordEvent
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import androidx.lifecycle.LifecycleOwner
import com.eduai.student.model.PendingSegmentUpload
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.io.File
import java.time.Instant
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger

/**
 * Rear-camera CameraX controller capturing high-clarity 1080p (FHD) MP4 segments.
 * Includes tap-to-focus for sharp paper handwriting and captures pen-on-paper audio
 * when RECORD_AUDIO permission is granted (falling back cleanly to video-only otherwise).
 */
class SegmentRecorderController(
    private val context: Context,
    private val scope: CoroutineScope,
    initialSeq: Int = 0,
    private val onSegmentReady: (PendingSegmentUpload) -> Unit,
    private val onError: (String) -> Unit
) {
    private var videoCapture: VideoCapture<Recorder>? = null
    private var camera: Camera? = null
    private var activeRecording: Recording? = null
    private var rotationJob: Job? = null
    private val seqCounter = AtomicInteger(initialSeq)

    @Volatile
    private var isLoopRunning = false

    @Volatile
    private var segmentDurationSeconds = 12

    fun hasAudioPermission(): Boolean =
        ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.RECORD_AUDIO
        ) == PackageManager.PERMISSION_GRANTED

    @SuppressLint("ClickableViewAccessibility")
    fun bindCamera(lifecycleOwner: LifecycleOwner, previewView: PreviewView) {
        val cameraProviderFuture = ProcessCameraProvider.getInstance(context)
        cameraProviderFuture.addListener({
            try {
                val cameraProvider = cameraProviderFuture.get()
                val preview = Preview.Builder().build().also {
                    it.surfaceProvider = previewView.surfaceProvider
                }

                // Prefer 1080p FHD for crisp Korean handwriting stroke legibility
                val qualitySelector = QualitySelector.fromOrderedList(
                    listOf(Quality.FHD, Quality.HD, Quality.SD),
                    FallbackStrategy.higherQualityOrLowerThan(Quality.HD)
                )
                val recorder = Recorder.Builder()
                    .setQualitySelector(qualitySelector)
                    .build()
                videoCapture = VideoCapture.withOutput(recorder)

                cameraProvider.unbindAll()
                camera = cameraProvider.bindToLifecycle(
                    lifecycleOwner,
                    CameraSelector.DEFAULT_BACK_CAMERA,
                    preview,
                    videoCapture
                )

                // Tap anywhere on the paper preview to lock razor-sharp autofocus & exposure
                previewView.setOnTouchListener { _, motionEvent ->
                    if (motionEvent.action == MotionEvent.ACTION_UP) {
                        val factory = previewView.meteringPointFactory
                        val point = factory.createPoint(motionEvent.x, motionEvent.y)
                        val action = FocusMeteringAction.Builder(point, FocusMeteringAction.FLAG_AF or FocusMeteringAction.FLAG_AE)
                            .setAutoCancelDuration(5, TimeUnit.SECONDS)
                            .build()
                        camera?.cameraControl?.startFocusAndMetering(action)
                    }
                    true
                }
            } catch (e: Exception) {
                onError("카메라 초기화 실패: ${e.message}")
            }
        }, ContextCompat.getMainExecutor(context))
    }

    fun startLoop(durationSeconds: Int) {
        if (isLoopRunning) return
        segmentDurationSeconds = durationSeconds.coerceIn(4, 30)
        isLoopRunning = true
        recordNextSegment()
    }

    fun pauseLoop() {
        isLoopRunning = false
        rotationJob?.cancel()
        activeRecording?.stop()
        activeRecording = null
    }

    fun stopLoop() {
        isLoopRunning = false
        rotationJob?.cancel()
        activeRecording?.stop()
        activeRecording = null
    }

    @SuppressLint("MissingPermission")
    private fun recordNextSegment() {
        if (!isLoopRunning) return
        val capture = videoCapture ?: run {
            onError("카메라가 아직 준비되지 않았습니다.")
            isLoopRunning = false
            return
        }

        val seq = seqCounter.incrementAndGet()
        val tempDir = File(context.cacheDir, "segments").apply { mkdirs() }
        val outputFile = File(tempDir, "seg_${seq}_${System.currentTimeMillis()}.mp4")
        val outputOptions = FileOutputOptions.Builder(outputFile).build()
        val startedAt = Instant.now()

        val pendingRecording = capture.output.prepareRecording(context, outputOptions).let { rec ->
            if (hasAudioPermission()) rec.withAudioEnabled() else rec
        }

        val recording = pendingRecording
            .start(ContextCompat.getMainExecutor(context)) { event ->
                if (event is VideoRecordEvent.Finalize) {
                    val endedAt = Instant.now()
                    if (event.hasError() && event.error != VideoRecordEvent.Finalize.ERROR_SOURCE_INACTIVE) {
                        outputFile.delete()
                        if (isLoopRunning) {
                            onError("영상 구간 녹화 오류 (code=${event.error})")
                        }
                    } else if (outputFile.exists() && outputFile.length() > 0) {
                        val elapsedSec = ((endedAt.toEpochMilli() - startedAt.toEpochMilli()) / 1000.0)
                            .coerceAtLeast(1.0)
                        onSegmentReady(
                            PendingSegmentUpload(
                                file = outputFile,
                                sequenceNumber = seq,
                                captureStartedAtIso = startedAt.toString(),
                                captureEndedAtIso = endedAt.toString(),
                                durationSeconds = elapsedSec
                            )
                        )
                    } else {
                        outputFile.delete()
                    }

                    if (isLoopRunning) {
                        recordNextSegment()
                    }
                }
            }

        activeRecording = recording
        rotationJob?.cancel()
        rotationJob = scope.launch {
            delay(segmentDurationSeconds * 1000L)
            recording.stop()
        }
    }

    fun cleanupAllTempFiles() {
        val tempDir = File(context.cacheDir, "segments")
        tempDir.listFiles()?.forEach { it.delete() }
    }
}
