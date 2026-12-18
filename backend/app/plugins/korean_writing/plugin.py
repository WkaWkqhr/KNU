from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.core.ai.voyage_embeddings import VoyageVectorService, analyze_korean_passage
from app.core.plugin_manager.interface import (
    BasePlugin,
    PluginContext,
    PluginMetadata,
    PluginPermission,
    PluginResult,
    StudentFeedbackDirective,
)


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _questions_overlap(existing_messages: list[str], focus_dim: str, candidate_q: str) -> bool:
    """Checks whether teacher or AI already asked a question with the same pedagogical intent."""
    if not existing_messages:
        return False
    focus_keywords = {
        "사실과 까닭 · 관찰 근거": ["관찰표", "수용", "확인", "재어", "무엇을 센", "공개 제안", "3분", "10분"],
        "다른 의견 · 규칙과 절차": ["나란히", "견주", "비교", "두 장소", "다른 의견", "다수결", "규칙"],
        "독자 첫 행동 · 결정 순서": ["먼저 결정", "순서", "첫 행동", "투표", "주어", "바꿀 수"],
        "표현 구체화 · 의미 퇴고": ["불편", "모습", "장면", "거기", "가리키", "대상", "충분히", "아주"],
    }.get(focus_dim, [])

    cand_norm = candidate_q.replace(" ", "")
    for msg in existing_messages:
        m = (msg or "").strip()
        if not m:
            continue
        if m.replace(" ", "") == cand_norm:
            return True
        if any(kw in m for kw in focus_keywords):
            return True
    return False


class KoreanWritingSupportPlugin(BasePlugin):
    """
    Korean Proposal & Revision Support Plugin (`korean_writing`):
    - Analyzes how a reader interprets the student's phrasing (`reader_perception`)
    - Indexes initial and revised passages in Voyage vector space (`document` vectors)
    - Enforces Real-Time Feedback Gatekeeping:
      1) Holds questions while the student is still writing or when newer video segments are queued
      2) Cancels held questions automatically if a moved/added sentence resolves the missing comparison
      3) Suppresses duplicate student prompts when the teacher/AI already asked the same intent,
         surfacing a side-by-side comparison card on the Teacher Dashboard instead
      4) Releases at most ONE concise `AI 질문` per writing stretch when the student pauses
    - Computes 4-group Classroom Triage (`interview`, `recheck`, `writing`, `sync_wait`)
      and 4x5 Post-Session Growth Matrix (`도움 전 / AI 이후 / 짝 이후 / 교사 이후 / 재확인`).
    """

    def __init__(self, voyage_service: VoyageVectorService) -> None:
        self.voyage_service = voyage_service

    @property
    def metadata(self) -> PluginMetadata:
        return PluginMetadata(
            plugin_id="korean_writing",
            name="국어 제안문 · 고쳐쓰기 지원",
            version="1.0.0",
            description=(
                "독자 관점의 구절 해석, 고쳐쓰기 전후 비교, 중복·지연 발문 보류 및 자동 취소, "
                "Voyage 의미 벡터 기반 사례·짝 추천과 수업 후 변화 분석을 제공합니다."
            ),
            permissions={
                PluginPermission.READ_SESSION_GOAL,
                PluginPermission.READ_ASSIGNMENT,
                PluginPermission.READ_CURRENT_CONTENT,
                PluginPermission.READ_EVENT_HISTORY,
                PluginPermission.READ_TEACHER_FEEDBACK,
                PluginPermission.READ_AI_FEEDBACK,
                PluginPermission.WRITE_TEACHER_DASHBOARD,
                PluginPermission.WRITE_STUDENT_FEEDBACK,
                PluginPermission.PLUGIN_STORAGE,
            },
        )

    async def on_session_start(self, ctx: PluginContext) -> PluginResult | None:
        goal = await ctx.get_learning_goal()
        assignment = await ctx.get_assignment()
        await self.voyage_service.ensure_session_exemplars(
            ctx.session_id,
            reference_materials=assignment.get("reference_materials", []),
        )
        await ctx.storage_set(
            "session_gatekeeper_stats",
            {
                "started_at": utcnow_iso(),
                "held_count": 0,
                "cancelled_count": 0,
                "suppressed_duplicate_count": 0,
                "sent_question_count": 0,
            },
        )
        return PluginResult(
            class_analysis={
                "plugin_id": self.metadata.plugin_id,
                "status": "active",
                "summary": f"국어 제안문 · 고쳐쓰기 분석 및 의미 벡터 공간 준비 완료 ({goal.get('title', '')})",
            }
        )

    async def on_learning_event(self, ctx: PluginContext, event: dict[str, Any]) -> PluginResult | None:
        student_id = str(event.get("student_id") or ctx.student_id or "")
        if not student_id:
            return None

        ev_type = str(event.get("event_type") or "")
        st_info = await ctx.get_current_content(student_id)
        history = await ctx.get_event_history(student_id)
        teacher_fbs = await ctx.get_teacher_feedbacks(student_id)
        ai_fbs = await ctx.get_ai_feedbacks(student_id)

        current_text = (st_info.get("current_content") or event.get("full_document_snapshot") or "").strip()
        initial_text = ""
        for h in history:
            snap = (h.get("full_document_snapshot") or h.get("current_content") or "").strip()
            if snap:
                initial_text = snap
                break

        prev_state = await ctx.storage_get("student_pedagogy", student_id=student_id) or {}
        sharing_consented = bool(prev_state.get("sharing_consented", True))

        # Reset stretch auto-question counter when resuming a new writing stretch
        auto_q_stretch = int(prev_state.get("auto_questions_this_stretch", 0))
        if ev_type == "WRITING_RESUMED":
            auto_q_stretch = 0

        prev_phrase = (event.get("previous_content") or prev_state.get("before_excerpt") or "").strip()
        cur_phrase = (event.get("current_content") or event.get("changed_content") or current_text).strip()

        sem = analyze_korean_passage(current_text, previous_text=prev_phrase)
        if current_text:
            await self.voyage_service.upsert_student_writing(
                session_id=ctx.session_id,
                student_id=student_id,
                student_code=st_info.get("student_code", event.get("student_code", "")),
                display_label=st_info.get("display_label", st_info.get("student_code", "")),
                current_text=current_text,
                initial_text=initial_text,
                sharing_consented=sharing_consented,
            )

        active_teacher_msgs = [f["message"] for f in teacher_fbs if f.get("status") != "cancelled"]
        active_ai_fbs = [f for f in ai_fbs if f.get("status") != "cancelled"]
        active_ai_msgs = [f["message"] for f in active_ai_fbs]
        existing_msgs = active_teacher_msgs + active_ai_msgs

        # Focus dimension can be manually overridden by the teacher after a 2-min interview
        focus_dim = str(prev_state.get("teacher_override_focus") or sem.focus_dimension)
        held_q: dict[str, Any] | None = prev_state.get("held_question")
        gatekeeper_logs: list[dict[str, Any]] = list(prev_state.get("gatekeeper_logs") or [])
        directives: list[StudentFeedbackDirective] = []
        cards: list[dict[str, Any]] = []
        alerts: list[dict[str, Any]] = []

        needs_attention = sem.attitude in {
            "assertive",
            "preference_only",
            "intensifier_without_scene",
            "ambiguous_reference",
            "referent_mixed",
        }
        resolved_gap = sem.attitude in {"comparative_grounded", "tentative_verifiable", "concrete_operational"}

        gatekeeper_status = prev_state.get("gatekeeper_status", "idle")
        gatekeeper_note = prev_state.get("gatekeeper_note", "")

        # 1) Capture stopped -> discard any pending held question
        if ctx.student_capture_status == "stopped":
            if held_q:
                held_q = None
                gatekeeper_status = "discarded_capture_off"
                gatekeeper_note = "학생이 촬영을 종료하여 대기 중이던 자동 질문을 폐기했습니다."
                gatekeeper_logs.insert(0, {"at": utcnow_iso(), "status": gatekeeper_status, "note": gatekeeper_note})

        # 2) Missing reason/comparison resolved by move or subsequent writing (11번 구간 52가 사례)
        elif resolved_gap or ev_type == "CONTENT_MOVED":
            if held_q:
                gatekeeper_status = "cancelled_by_move"
                gatekeeper_note = "비교·근거 문장이 다른 자리에 작성된 것을 확인하여 준비했던 질문을 자동 취소했습니다."
                held_q = None
                gatekeeper_logs.insert(0, {"at": utcnow_iso(), "status": gatekeeper_status, "note": gatekeeper_note})
                await self._bump_stat(ctx, "cancelled_count")

            # Also revoke any earlier AI question whose gap has now been addressed
            for afb in active_ai_fbs:
                if afb.get("plugin_id") == self.metadata.plugin_id:
                    directives.append(
                        StudentFeedbackDirective(
                            action="cancel",
                            student_id=student_id,
                            feedback_id=afb["id"],
                        )
                    )

        # 3) Newer segment already waiting in queue -> hold before asking
        elif ctx.pending_queue_depth > 0 and needs_attention:
            held_q = {
                "question": sem.teacher_question,
                "focus_dimension": focus_dim,
                "target_excerpt": sem.ending_marker,
                "segment_seq": event.get("segment_seq", 0),
            }
            gatekeeper_status = "held_queue_pending"
            gatekeeper_note = "다음 영상 구간을 이어서 확인 중이므로 학생 질문을 잠시 보류합니다."
            gatekeeper_logs.insert(0, {"at": utcnow_iso(), "status": gatekeeper_status, "note": gatekeeper_note})

        # 4) Revision or attention point where teacher/AI already asked same intent -> suppress & show side-by-side card (02번, 11번 53 사례)
        elif needs_attention and (
            _questions_overlap(existing_msgs, focus_dim, sem.teacher_question)
            or (ev_type == "CONTENT_MODIFIED" and auto_q_stretch >= 1)
        ):
            held_q = None
            gatekeeper_status = "suppressed_duplicate"
            gatekeeper_note = "교사(또는 직전 발문)가 이미 같은 뜻을 물었으므로 학생 재알림을 거두고 두 구절을 나란히 비교합니다."
            gatekeeper_logs.insert(0, {"at": utcnow_iso(), "status": gatekeeper_status, "note": gatekeeper_note})
            await self._bump_stat(ctx, "suppressed_duplicate_count")

            cards.append(
                {
                    "student_id": student_id,
                    "student_code": st_info.get("student_code", ""),
                    "card_kind": "side_by_side_comparison",
                    "title": "고쳐쓴 두 구절 비교 · 중복 발문 거둠",
                    "before_excerpt": prev_phrase or initial_text,
                    "after_excerpt": cur_phrase,
                    "excerpt": f"{prev_phrase or '초고'} → {cur_phrase}",
                    "reader_perception": sem.reader_perception,
                    "interview_prompt": sem.teacher_question,
                    "gatekeeper_note": gatekeeper_note,
                    "focus_dimension": focus_dim,
                    "detected_at": utcnow_iso(),
                }
            )
            alerts.append(
                {
                    "student_id": student_id,
                    "severity": "interview",
                    "badge": "면담 확인",
                    "preview": sem.reader_perception[:60],
                    "event_id": event.get("id"),
                }
            )

        # 5) Actively writing / deleting -> hold candidate question until pause (11번 구간 51 사례)
        elif needs_attention and ev_type in {"WRITING_STARTED", "CONTENT_ADDED", "CONTENT_DELETED", "CONTENT_MODIFIED"}:
            held_q = {
                "question": sem.teacher_question,
                "focus_dimension": focus_dim,
                "target_excerpt": sem.ending_marker,
                "segment_seq": event.get("segment_seq", 0),
                "before_excerpt": prev_phrase,
                "after_excerpt": cur_phrase,
            }
            gatekeeper_status = "held_while_writing"
            gatekeeper_note = (
                "비교 구절 이동이나 후속 문장 작성이 이어질 수 있어 쓰는 동안에는 질문을 보류합니다."
                if ev_type == "CONTENT_DELETED" or sem.attitude == "preference_only"
                else "문단 마무리를 확인할 때까지 한 줄 질문을 대기 중입니다."
            )
            gatekeeper_logs.insert(0, {"at": utcnow_iso(), "status": gatekeeper_status, "note": gatekeeper_note})
            await self._bump_stat(ctx, "held_count")

        # Determine Classroom Triage Group (`interview` | `recheck` | `writing` | `sync_wait`)
        triage_group = self._compute_triage(
            connection_status=ctx.student_connection_status,
            needs_attention=needs_attention,
            has_prior_teacher_or_peer=bool(active_teacher_msgs or prev_state.get("peer_feedback_note")),
            sem_attitude=sem.attitude,
            teacher_resolved=bool(prev_state.get("interview_completed", False)),
        )

        # Determine Growth Matrix Stage (`before_help` | `after_ai` | `after_peer` | `after_teacher` | `recheck`)
        growth_stage = self._compute_growth_stage(
            prev_stage=prev_state.get("growth_stage"),
            resolved_gap=resolved_gap,
            needs_attention=needs_attention,
            has_teacher_fb=bool(active_teacher_msgs),
            has_peer_fb=bool(prev_state.get("peer_feedback_note")),
            has_ai_fb=bool(active_ai_fbs),
        )

        new_state = {
            **prev_state,
            "student_id": student_id,
            "student_code": st_info.get("student_code", ""),
            "triage_group": triage_group,
            "focus_dimension": focus_dim,
            "attitude": sem.attitude,
            "attitude_label": sem.attitude_label,
            "ending_marker": sem.ending_marker,
            "target_place": sem.target_place,
            "criterion": sem.criterion,
            "reader_perception": sem.reader_perception,
            "interview_prompt": sem.teacher_question,
            "initial_excerpt": initial_text,
            "before_excerpt": prev_phrase or prev_state.get("before_excerpt", ""),
            "after_excerpt": cur_phrase,
            "semantic_scores": {
                "specificity_score": sem.specificity_score,
                "comparison_score": sem.comparison_score,
                "openness_score": sem.openness_score,
            },
            "held_question": held_q,
            "gatekeeper_status": gatekeeper_status,
            "gatekeeper_note": gatekeeper_note,
            "gatekeeper_logs": gatekeeper_logs[:10],
            "auto_questions_this_stretch": auto_q_stretch,
            "growth_stage": growth_stage,
            "sharing_consented": sharing_consented,
            "updated_at": utcnow_iso(),
        }
        await ctx.storage_set("student_pedagogy", new_state, student_id=student_id)

        if not alerts and triage_group == "recheck":
            alerts.append(
                {
                    "student_id": student_id,
                    "severity": "recheck",
                    "badge": "구절 재확인",
                    "preview": f"'{sem.ending_marker}' · {sem.attitude_label}",
                    "event_id": event.get("id"),
                }
            )

        return PluginResult(
            teacher_cards=cards,
            teacher_alerts=alerts,
            student_feedbacks=directives,
        )

    async def on_writing_paused(self, ctx: PluginContext, event: dict[str, Any]) -> PluginResult | None:
        """
        Releases a held question ONLY when:
        - The student has paused or closed a paragraph (`WRITING_PAUSED` / `CONTENT_COMPLETED`)
        - No newer video segment is queued (`ctx.pending_queue_depth == 0`)
        - Recording is not turned off (`ctx.student_capture_status != 'stopped'`)
        - No duplicate question was already sent, and auto-questions in this stretch == 0
        """
        student_id = str(event.get("student_id") or ctx.student_id or "")
        if not student_id:
            return None

        state = await ctx.storage_get("student_pedagogy", student_id=student_id)
        if not state:
            return None

        held_q = state.get("held_question")
        if not held_q:
            return None

        if ctx.pending_queue_depth > 0 or ctx.student_capture_status == "stopped":
            return None

        teacher_fbs = await ctx.get_teacher_feedbacks(student_id)
        ai_fbs = await ctx.get_ai_feedbacks(student_id)
        existing_msgs = [
            f["message"] for f in (teacher_fbs + ai_fbs) if f.get("status") != "cancelled"
        ]
        focus_dim = str(held_q.get("focus_dimension") or state.get("focus_dimension") or "사실과 까닭 · 관찰 근거")
        candidate_q = str(held_q.get("question") or "")

        if not candidate_q:
            return None

        if int(state.get("auto_questions_this_stretch", 0)) >= 1 or _questions_overlap(
            existing_msgs, focus_dim, candidate_q
        ):
            state["held_question"] = None
            state["gatekeeper_status"] = "suppressed_duplicate"
            state["gatekeeper_note"] = "이전에 같은 취지의 질문이 전달되어 멈춤 시점 자동 발문을 생략했습니다."
            await ctx.storage_set("student_pedagogy", state, student_id=student_id)
            return None

        # Release concise 1-line `AI 질문` with visual comparison metadata for the Android banner!
        scores = state.get("semantic_scores") or {}
        directive = StudentFeedbackDirective(
            action="create",
            student_id=student_id,
            feedback_type="ai_question",
            title="AI 질문",
            message=candidate_q,
            target_event_id=event.get("id"),
            target_excerpt=str(held_q.get("target_excerpt") or state.get("ending_marker") or ""),
            metadata={
                "plugin_name": self.metadata.name,
                "focus_dimension": focus_dim,
                "attitude_label": str(state.get("attitude_label") or ""),
                "before_excerpt": str(held_q.get("before_excerpt") or state.get("before_excerpt") or ""),
                "after_excerpt": str(held_q.get("after_excerpt") or state.get("after_excerpt") or ""),
                "specificity_score": str(scores.get("specificity_score", 0.4)),
                "comparison_score": str(scores.get("comparison_score", 0.3)),
                "openness_score": str(scores.get("openness_score", 0.5)),
            },
        )

        logs = list(state.get("gatekeeper_logs") or [])
        logs.insert(
            0,
            {
                "at": utcnow_iso(),
                "status": "sent_ai_question",
                "note": f"필기 멈춤 및 최신 구간 확인 완료 → 한 줄 AI 질문 전달: \"{candidate_q}\"",
            },
        )
        state["held_question"] = None
        state["gatekeeper_status"] = "sent_ai_question"
        state["gatekeeper_note"] = "문단 마무리 후 멈춤을 확인하여 한 줄 AI 질문을 전달했습니다."
        state["auto_questions_this_stretch"] = int(state.get("auto_questions_this_stretch", 0)) + 1
        state["gatekeeper_logs"] = logs[:10]
        await ctx.storage_set("student_pedagogy", state, student_id=student_id)
        await self._bump_stat(ctx, "sent_question_count")

        return PluginResult(student_feedbacks=[directive])

    async def generate_feedback(
        self, ctx: PluginContext, trigger: dict[str, Any]
    ) -> StudentFeedbackDirective | None:
        student_id = str(trigger.get("student_id") or ctx.student_id or "")
        if not student_id:
            return None

        state = await ctx.storage_get("student_pedagogy", student_id=student_id) or {}
        st_info = await ctx.get_current_content(student_id)
        current_text = (st_info.get("current_content") or "").strip()
        sem = analyze_korean_passage(current_text)

        custom_msg = (trigger.get("message") or "").strip()
        message = custom_msg or str(state.get("interview_prompt") or sem.teacher_question)
        scores = state.get("semantic_scores") or {
            "specificity_score": sem.specificity_score,
            "comparison_score": sem.comparison_score,
            "openness_score": sem.openness_score,
        }
        return StudentFeedbackDirective(
            action="create",
            student_id=student_id,
            feedback_type="ai_question",
            title="AI 질문",
            message=message,
            target_event_id=trigger.get("target_event_id"),
            target_excerpt=str(state.get("ending_marker") or sem.ending_marker),
            metadata={
                "plugin_name": self.metadata.name,
                "focus_dimension": str(state.get("focus_dimension") or sem.focus_dimension),
                "attitude_label": str(state.get("attitude_label") or sem.attitude_label),
                "before_excerpt": str(state.get("before_excerpt") or ""),
                "after_excerpt": str(state.get("after_excerpt") or ""),
                "specificity_score": str(scores.get("specificity_score", 0.5)),
                "comparison_score": str(scores.get("comparison_score", 0.5)),
                "openness_score": str(scores.get("openness_score", 0.5)),
            },
        )

    async def on_session_end(self, ctx: PluginContext) -> PluginResult | None:
        stats = await ctx.storage_get("session_gatekeeper_stats") or {}
        return PluginResult(
            post_session_report={
                "plugin_id": self.metadata.plugin_id,
                "plugin_name": self.metadata.name,
                "ended_at": utcnow_iso(),
                "gatekeeper_stats": stats,
                "note": (
                    f"수업 종료: 보류 {stats.get('held_count', 0)}건 · "
                    f"문장 이동 자동 취소 {stats.get('cancelled_count', 0)}건 · "
                    f"중복 발문 거둠 {stats.get('suppressed_duplicate_count', 0)}건 · "
                    f"AI 질문 전달 {stats.get('sent_question_count', 0)}건. 임시 의미 벡터가 정리되었습니다."
                ),
            }
        )

    async def _bump_stat(self, ctx: PluginContext, field: str) -> None:
        stats = await ctx.storage_get("session_gatekeeper_stats") or {}
        stats[field] = int(stats.get(field, 0)) + 1
        await ctx.storage_set("session_gatekeeper_stats", stats)

    @staticmethod
    def _compute_triage(
        connection_status: str,
        needs_attention: bool,
        has_prior_teacher_or_peer: bool,
        sem_attitude: str,
        teacher_resolved: bool,
    ) -> str:
        if connection_status != "online":
            return "sync_wait"
        if teacher_resolved or not needs_attention:
            return "writing"
        if has_prior_teacher_or_peer or sem_attitude in {"intensifier_without_scene", "referent_mixed"}:
            return "interview"
        return "recheck"

    @staticmethod
    def _compute_growth_stage(
        prev_stage: str | None,
        resolved_gap: bool,
        needs_attention: bool,
        has_teacher_fb: bool,
        has_peer_fb: bool,
        has_ai_fb: bool,
    ) -> str:
        if prev_stage in {"before_help", "after_ai", "after_peer", "after_teacher"} and resolved_gap:
            return prev_stage
        if needs_attention:
            return "recheck"
        if resolved_gap:
            if has_teacher_fb:
                return "after_teacher"
            if has_peer_fb:
                return "after_peer"
            if has_ai_fb:
                return "after_ai"
            return "before_help"
        return prev_stage or "before_help"
