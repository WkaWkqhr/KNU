package com.eduai.student.ui.components

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.AutoAwesome
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Groups
import androidx.compose.material.icons.filled.Person
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.eduai.student.model.FeedbackItem
import com.eduai.student.model.FeedbackSource

/**
 * Plugin-extensible renderer interface.
 * Future subject plugins (e.g., Korean writing, math) can register custom UI cards
 * keyed by FeedbackItem.category without modifying RecordingScreen.
 */
fun interface FeedbackCardRenderer {
    @Composable
    fun Render(item: FeedbackItem, onDismiss: (String) -> Unit)
}

object FeedbackRendererRegistry {
    private val customRenderers = mutableMapOf<String, FeedbackCardRenderer>()

    init {
        // Register Korean writing plugin visual cards ("AI 질문" & "짝과 함께 읽기")
        register("ai_question") { item, onDismiss ->
            DefaultFeedbackCard(item = item, extraCount = 0, onDismiss = { onDismiss(item.id) })
        }
        register("peer_prompt") { item, onDismiss ->
            DefaultFeedbackCard(item = item, extraCount = 0, onDismiss = { onDismiss(item.id) })
        }
    }

    fun register(category: String, renderer: FeedbackCardRenderer) {
        customRenderers[category] = renderer
    }

    fun resolve(category: String): FeedbackCardRenderer? = customRenderers[category]
}

/**
 * Unobtrusive bottom feedback banner designed NOT to interrupt paper handwriting:
 * - No sound, no vibration, no forced modal popup.
 * - Clearly distinguishes Teacher feedback vs. AI Plugin feedback.
 */
@Composable
fun FeedbackBanner(
    feedbackList: List<FeedbackItem>,
    onDismiss: (String) -> Unit,
    modifier: Modifier = Modifier
) {
    val latest = feedbackList.firstOrNull()
    AnimatedVisibility(
        visible = latest != null,
        enter = fadeIn(),
        exit = fadeOut(),
        modifier = modifier.fillMaxWidth()
    ) {
        if (latest != null) {
            val customRenderer = FeedbackRendererRegistry.resolve(latest.category)
            if (customRenderer != null) {
                customRenderer.Render(latest, onDismiss)
            } else {
                DefaultFeedbackCard(
                    item = latest,
                    extraCount = (feedbackList.size - 1).coerceAtLeast(0),
                    onDismiss = { onDismiss(latest.id) }
                )
            }
        }
    }
}

@Composable
private fun DefaultFeedbackCard(
    item: FeedbackItem,
    extraCount: Int,
    onDismiss: () -> Unit
) {
    val isTeacher = item.source == FeedbackSource.TEACHER
    val isPeerPrompt = !isTeacher && item.category == "peer_prompt"
    val accentBg = when {
        isTeacher -> Color(0xFF2563EB)
        isPeerPrompt -> Color(0xFF7C3AED)
        else -> Color(0xFF059669)
    }
    val badgeLabel = when {
        isTeacher -> "선생님 의견"
        isPeerPrompt -> "짝과 함께 읽기"
        !item.title.isNullOrBlank() -> item.title
        else -> "AI 질문"
    }
    val focusDim = item.metadata["focus_dimension"]

    Surface(
        shape = RoundedCornerShape(16.dp),
        color = Color(0xEB0F172A),
        tonalElevation = 4.dp,
        modifier = Modifier.fillMaxWidth()
    ) {
        Column(modifier = Modifier.padding(horizontal = 14.dp, vertical = 12.dp)) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
                modifier = Modifier.fillMaxWidth()
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(6.dp)
                ) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(4.dp),
                        modifier = Modifier
                            .background(accentBg, RoundedCornerShape(999.dp))
                            .padding(horizontal = 9.dp, vertical = 3.dp)
                    ) {
                        Icon(
                            imageVector = when {
                                isTeacher -> Icons.Default.Person
                                isPeerPrompt -> Icons.Default.Groups
                                else -> Icons.Default.AutoAwesome
                            },
                            contentDescription = null,
                            tint = Color.White,
                            modifier = Modifier.size(13.dp)
                        )
                        Text(
                            text = badgeLabel,
                            color = Color.White,
                            fontSize = 11.sp,
                            fontWeight = FontWeight.SemiBold
                        )
                    }
                    if (!focusDim.isNullOrBlank()) {
                        Text(
                            text = focusDim,
                            color = Color(0xFFA5B4FC),
                            fontSize = 11.sp,
                            fontWeight = FontWeight.Medium
                        )
                    }
                    if (extraCount > 0) {
                        Text(
                            text = "+$extraCount",
                            color = Color(0xFFCBD5E1),
                            fontSize = 11.sp
                        )
                    }
                }

                IconButton(
                    onClick = onDismiss,
                    modifier = Modifier.size(24.dp)
                ) {
                    Icon(
                        imageVector = Icons.Default.Close,
                        contentDescription = "닫기",
                        tint = Color(0xFF94A3B8),
                        modifier = Modifier.size(16.dp)
                    )
                }
            }

            if (!item.targetExcerpt.isNullOrBlank()) {
                Spacer(modifier = Modifier.height(6.dp))
                Text(
                    text = if (isTeacher) "★ 별표 구절: \"${item.targetExcerpt}\"" else "살펴본 구절: \"${item.targetExcerpt}\"",
                    color = Color(0xFF93C5FD),
                    fontSize = 11.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis
                )
            }

            Spacer(modifier = Modifier.height(6.dp))
            Text(
                text = item.message,
                color = Color.White,
                fontSize = 14.sp,
                lineHeight = 20.sp,
                maxLines = 3,
                overflow = TextOverflow.Ellipsis
            )

            if (isTeacher) {
                Spacer(modifier = Modifier.height(4.dp))
                Text(
                    text = "촬영을 잠시 멈추고 종이 원문과 함께 읽어 보세요.",
                    color = Color(0xFF94A3B8),
                    fontSize = 10.sp
                )
            }
        }
    }
}
