package com.eduai.student.camera

import android.net.Uri
import android.util.Size
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import com.eduai.student.model.QrJoinPayload
import com.google.zxing.BarcodeFormat
import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.MultiFormatReader
import com.google.zxing.PlanarYUVLuminanceSource
import com.google.zxing.common.HybridBinarizer
import org.json.JSONObject
import java.util.concurrent.Executors

fun parseQrJoinPayload(raw: String): QrJoinPayload? {
    val trimmed = raw.trim()
    if (trimmed.isEmpty()) return null

    // Format 1: eduai://join?code=ABC123&server=http://192.168.0.10:8000
    if (trimmed.startsWith("eduai://", ignoreCase = true) || trimmed.startsWith("http://") || trimmed.startsWith("https://")) {
        val uri = Uri.parse(trimmed)
        val code = uri.getQueryParameter("code") ?: uri.getQueryParameter("join_code")
        val server = uri.getQueryParameter("server")
        if (!code.isNullOrBlank()) {
            return QrJoinPayload(serverUrl = server, joinCode = code.uppercase())
        }
    }

    // Format 2: JSON {"join_code": "ABC123", "server_url": "..."}
    if (trimmed.startsWith("{")) {
        try {
            val obj = JSONObject(trimmed)
            val code = obj.optString("join_code").ifBlank { obj.optString("code") }
            val server = obj.optString("server_url").ifBlank { obj.optString("server") }.ifBlank { null }
            if (code.isNotBlank()) {
                return QrJoinPayload(serverUrl = server, joinCode = code.uppercase())
            }
        } catch (_: Exception) {
            // Fall through
        }
    }

    // Format 3: Raw 6-char join code
    if (trimmed.length in 4..12 && trimmed.all { it.isLetterOrDigit() }) {
        return QrJoinPayload(serverUrl = null, joinCode = trimmed.uppercase())
    }
    return null
}

@Composable
fun QrCodeScannerOverlay(
    onQrScanned: (QrJoinPayload) -> Unit,
    onDismiss: () -> Unit
) {
    val context = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current
    val executor = remember { Executors.newSingleThreadExecutor() }
    val reader = remember {
        MultiFormatReader().apply {
            setHints(mapOf(DecodeHintType.POSSIBLE_FORMATS to listOf(BarcodeFormat.QR_CODE)))
        }
    }

    DisposableEffect(Unit) {
        onDispose { executor.shutdown() }
    }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Color.Black)
    ) {
        AndroidView(
            modifier = Modifier.fillMaxSize(),
            factory = { ctx ->
                val previewView = PreviewView(ctx)
                val cameraProviderFuture = ProcessCameraProvider.getInstance(ctx)
                cameraProviderFuture.addListener({
                    val cameraProvider = cameraProviderFuture.get()
                    val preview = Preview.Builder().build().also {
                        it.surfaceProvider = previewView.surfaceProvider
                    }
                    val analysis = ImageAnalysis.Builder()
                        .setTargetResolution(Size(640, 480))
                        .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                        .build()

                    var handled = false
                    analysis.setAnalyzer(executor) { imageProxy ->
                        if (!handled) {
                            val decoded = decodeQrFromImageProxy(reader, imageProxy)
                            if (decoded != null) {
                                val parsed = parseQrJoinPayload(decoded)
                                if (parsed != null) {
                                    handled = true
                                    ContextCompat.getMainExecutor(ctx).execute {
                                        onQrScanned(parsed)
                                    }
                                }
                            }
                        }
                        imageProxy.close()
                    }

                    cameraProvider.unbindAll()
                    cameraProvider.bindToLifecycle(
                        lifecycleOwner,
                        CameraSelector.DEFAULT_BACK_CAMERA,
                        preview,
                        analysis
                    )
                }, ContextCompat.getMainExecutor(ctx))
                previewView
            }
        )

        Column(
            modifier = Modifier
                .align(Alignment.Center)
                .padding(24.dp),
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            Box(
                modifier = Modifier
                    .size(220.dp)
                    .border(2.dp, Color.White, RoundedCornerShape(16.dp))
            )
            Text(
                text = "교사용 대시보드의 수업 QR코드를 비춰주세요",
                color = Color.White,
                fontSize = 14.sp,
                modifier = Modifier.padding(top = 16.dp)
            )
        }

        Button(
            onClick = onDismiss,
            modifier = Modifier
                .align(Alignment.BottomCenter)
                .padding(bottom = 36.dp)
        ) {
            Text("닫기")
        }
    }
}

private fun decodeQrFromImageProxy(reader: MultiFormatReader, image: ImageProxy): String? {
    val plane = image.planes.firstOrNull() ?: return null
    val buffer = plane.buffer
    val bytes = ByteArray(buffer.remaining())
    buffer.get(bytes)
    val source = PlanarYUVLuminanceSource(
        bytes,
        image.width,
        image.height,
        0,
        0,
        image.width,
        image.height,
        false
    )
    return try {
        reader.decodeWithState(BinaryBitmap(HybridBinarizer(source))).text
    } catch (_: Exception) {
        null
    } finally {
        reader.reset()
    }
}
