from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AppServices, get_services, require_teacher_auth
from app.core.ai.lesson_plan_roster import (
    LESSON_PLAN_CLASS_METADATA,
    LESSON_PLAN_CLASS_ROSTER as PROPOSAL_CLASS_ROSTER,
)
from app.core.ai.vector_analyst_ai import (
    PEDAGOGICAL_VECTOR_FRAMEWORK,
    PERSONA_CATALOG,
    classify_sentence_role,
    compute_5d_style_fingerprint,
    determine_student_persona,
)
from app.core.ai.voyage_embeddings import (
    analyze_korean_passage,
    compute_korean_semantic_vector,
    cosine_similarity,
    split_sentences,
)
from app.db.database import get_db
from app.db.models import (
    ClassSession,
    FeedbackMessage,
    LearningEvent,
    PluginKVStore,
    PluginOutput,
    SessionPlugin,
    StudentParticipant,
)

router = APIRouter(prefix="/api/sessions/{session_id}/edtech", tags=["edtech"])

DIMENSIONS = [
    "사실과 까닭 · 관찰 근거",
    "다른 의견 · 규칙과 절차",
    "독자 첫 행동 · 결정 순서",
    "표현 구체화 · 의미 퇴고",
]

STAGES = [
    ("before_help", "도움 전"),
    ("after_ai", "AI 이후"),
    ("after_peer", "짝 이후"),
    ("after_teacher", "교사 이후"),
    ("recheck", "재확인"),
]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SemanticSearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=500)
    top_k: int = Field(default=8, ge=1, le=25)


class UpdatePedagogyRequest(BaseModel):
    focus_dimension: str | None = None
    interview_completed: bool | None = None
    sharing_consented: bool | None = None
    peer_feedback_note: str | None = None
    student_reflection: str | None = None
    triage_override: Literal["interview", "recheck", "writing", "sync_wait"] | None = None


class SavePeerPairsRequest(BaseModel):
    pairs: list[dict[str, Any]]


class DispatchPeerPromptRequest(BaseModel):
    pair_id: str
    student_a_id: str
    student_b_id: str
    prompt_message: str


def _compute_fast_student_vector_telemetry(
    current_text: str,
    evs: list[LearningEvent],
    attitude: str,
) -> dict[str, Any]:
    cur_clean = (current_text or "").strip()
    snaps: list[str] = []
    for ev in evs:
        txt = (ev.full_document_snapshot or ev.current_content or "").strip()
        if txt and (not snaps or snaps[-1] != txt):
            snaps.append(txt)
    if cur_clean and (not snaps or snaps[-1] != cur_clean):
        snaps.append(cur_clean)

    snap_vecs = [compute_korean_semantic_vector(t) for t in snaps]
    cum_path = 0.0
    for idx in range(1, len(snap_vecs)):
        cum_path += 1.0 - cosine_similarity(snap_vecs[idx - 1], snap_vecs[idx])
    cum_path = round(cum_path, 3)
    net_shift = (
        round(1.0 - cosine_similarity(snap_vecs[0], snap_vecs[-1]), 3)
        if len(snap_vecs) >= 2
        else 0.0
    )
    if len(snap_vecs) >= 2 and cum_path > 0.008:
        efficiency = round(min(1.0, net_shift / cum_path), 2)
    else:
        efficiency = 1.0 if net_shift == 0.0 else 0.85

    sents = split_sentences(cur_clean)
    sent_vecs = [compute_korean_semantic_vector(s) for s in sents]
    roles = [classify_sentence_role(s)["role"] for s in sents]
    redundancy_cnt = 0
    gap_cnt = 0
    for idx in range(len(sents) - 1):
        sim = cosine_similarity(sent_vecs[idx], sent_vecs[idx + 1])
        r1, r2 = roles[idx], roles[idx + 1]
        s1, s2 = sents[idx], sents[idx + 1]
        has_adv = any(k in s2 for k in ("하지만", "그러나", "그래도"))
        has_deixis = any(k in s2 for k in ("거기", "그곳", "그것"))
        same_vague_dur = (
            ("시간" in s1 and "시간" in s2 and any(k in s1 for k in ("긴", "길게")) and any(k in s2 for k in ("긴", "길게")))
            or ("충분히" in s1 and "충분히" in s2)
        )
        has_order_gap = r2 == "order_contradiction" or (
            r1 == "order_contradiction" and any(k in s2 for k in ("의견", "들으면", "공정"))
        )
        if (
            sim >= 0.65
            or same_vague_dur
            or (r1 == r2 and r1 in {"intensifier_emphasis", "claim_conclusion"} and sim >= 0.14)
            or (r1 == "intensifier_emphasis" and "충분히" in s2)
        ):
            redundancy_cnt += 1
        elif (
            has_order_gap
            or (has_adv and r2 == "claim_conclusion" and r1 not in {"comparative_evidence", "counterpart_ack"})
            or (sim < 0.24 and (has_adv or has_deixis))
        ):
            gap_cnt += 1

    fp = compute_5d_style_fingerprint(
        current_text=cur_clean,
        sentences=sents,
        sentence_roles=roles,
        progression_efficiency=efficiency,
        net_shift=net_shift,
        redundancy_count=redundancy_cnt,
    )
    pkey = determine_student_persona(
        current_text=cur_clean,
        attitude=attitude,
        fingerprint=fp,
        net_shift=net_shift,
        cumulative_path=cum_path,
        progression_efficiency=efficiency,
        redundancy_count=redundancy_cnt,
        gap_count=gap_cnt,
    )
    pmeta = PERSONA_CATALOG[pkey]
    return {
        "version_count": max(1, len(snaps)),
        "sentence_count": len(sents),
        "char_count": len(cur_clean),
        "persona_key": pkey,
        "persona_label": pmeta["label"],
        "persona_short_label": pmeta["short_label"],
        "persona_theory": pmeta["theory"],
        "fingerprint_5d": fp,
        "trajectory_summary": {
            "cumulative_path": cum_path,
            "net_shift": net_shift,
            "progression_efficiency": efficiency,
            "looping_index": round(max(0.0, 1.0 - efficiency), 2),
            "redundancy_count": redundancy_cnt,
            "gap_count": gap_cnt,
        },
    }


async def _get_or_build_pedagogy(
    db: AsyncSession,
    services: AppServices,
    session: ClassSession,
    st: StudentParticipant,
    events_by_student: dict[str, list[LearningEvent]],
    fbs_by_student: dict[str, list[FeedbackMessage]],
) -> dict[str, Any]:
    kv = await db.scalar(
        select(PluginKVStore).where(
            PluginKVStore.session_id == session.id,
            PluginKVStore.plugin_id == "korean_writing",
            PluginKVStore.student_id == st.id,
            PluginKVStore.store_key == "student_pedagogy",
        )
    )
    saved = dict(kv.value_json or {}) if kv else {}
    evs = events_by_student.get(st.id, [])
    fbs = fbs_by_student.get(st.id, [])

    initial_text = saved.get("initial_excerpt") or (evs[0].full_document_snapshot if evs else "")
    current_text = st.current_content or ""
    prev_text = saved.get("before_excerpt") or (evs[-1].previous_content if evs else "")
    sem = analyze_korean_passage(current_text, previous_text=prev_text)

    sharing_consented = bool(saved.get("sharing_consented", True))
    focus_dim = str(saved.get("teacher_override_focus") or saved.get("focus_dimension") or sem.focus_dimension)
    if focus_dim not in DIMENSIONS:
        focus_dim = sem.focus_dimension

    # Determine triage
    if st.connection_status != "online":
        triage = "sync_wait"
    elif saved.get("triage_override"):
        triage = str(saved["triage_override"])
    elif saved.get("triage_group"):
        triage = str(saved["triage_group"])
    else:
        needs_att = sem.attitude in {
            "assertive",
            "preference_only",
            "intensifier_without_scene",
            "ambiguous_reference",
            "referent_mixed",
        }
        has_teacher = any(f.source == "teacher" and f.status != "cancelled" for f in fbs)
        if not needs_att or saved.get("interview_completed"):
            triage = "writing"
        elif has_teacher:
            triage = "interview"
        else:
            triage = "recheck"

    # Determine growth stage
    growth_stage = saved.get("growth_stage")
    if not growth_stage:
        has_teacher = any(f.source == "teacher" and f.status != "cancelled" for f in fbs)
        has_ai = any(f.source == "ai_plugin" and f.status != "cancelled" for f in fbs)
        resolved = sem.attitude in {"comparative_grounded", "tentative_verifiable", "concrete_operational"}
        if not resolved and sem.attitude in {
            "assertive",
            "preference_only",
            "intensifier_without_scene",
            "ambiguous_reference",
            "referent_mixed",
        }:
            growth_stage = "recheck"
        elif has_teacher:
            growth_stage = "after_teacher"
        elif saved.get("peer_feedback_note"):
            growth_stage = "after_peer"
        elif has_ai:
            growth_stage = "after_ai"
        else:
            growth_stage = "before_help"

    resolved_att = saved.get("attitude") or sem.attitude
    vec_tel = _compute_fast_student_vector_telemetry(current_text, evs, resolved_att)

    return {
        "student_id": st.id,
        "student_code": st.student_code,
        "display_label": st.display_label,
        "connection_status": st.connection_status,
        "capture_status": st.capture_status,
        "triage_group": triage,
        "focus_dimension": focus_dim,
        "attitude": resolved_att,
        "attitude_label": saved.get("attitude_label") or sem.attitude_label,
        "ending_marker": saved.get("ending_marker") or sem.ending_marker,
        "target_place": saved.get("target_place") or sem.target_place,
        "criterion": saved.get("criterion") or sem.criterion,
        "reader_perception": saved.get("reader_perception") or sem.reader_perception,
        "interview_prompt": saved.get("interview_prompt") or sem.teacher_question,
        "initial_excerpt": initial_text,
        "before_excerpt": prev_text,
        "after_excerpt": saved.get("after_excerpt") or current_text,
        "post_session_final_text": saved.get("post_session_final_text") or current_text,
        "intended_first_action": saved.get("intended_first_action") or "",
        "peer_pointed_phrase": saved.get("peer_pointed_phrase") or "",
        "peer_first_read_action": saved.get("peer_first_read_action") or "",
        "peer_reread_action": saved.get("peer_reread_action") or "",
        "peer_feedback_note": saved.get("peer_feedback_note") or "",
        "teacher_question_note": saved.get("teacher_question_note")
        or next((f.message for f in fbs if f.source == "teacher" and f.status != "cancelled"), ""),
        "student_reflection": saved.get("student_reflection") or "",
        "underlined_phrases": saved.get("underlined_phrases") or [],
        "gatekeeper_status": saved.get("gatekeeper_status") or "idle",
        "gatekeeper_note": saved.get("gatekeeper_note") or "",
        "gatekeeper_logs": saved.get("gatekeeper_logs") or [],
        "interview_completed": bool(saved.get("interview_completed", False)),
        "sharing_consented": sharing_consented,
        "growth_stage": growth_stage,
        "semantic_scores": saved.get("semantic_scores")
        or {
            "specificity_score": sem.specificity_score,
            "comparison_score": sem.comparison_score,
            "openness_score": sem.openness_score,
        },
        **vec_tel,
    }


async def _sync_session_vectors(
    db: AsyncSession,
    services: AppServices,
    session: ClassSession,
    index_vectors: bool = True,
) -> tuple[list[StudentParticipant], dict[str, dict[str, Any]]]:
    should_index = index_vectors and session.status != "ended"
    if should_index:
        await services.voyage_service.ensure_session_exemplars(
            session.id,
            reference_materials=list(session.reference_materials_json or []),
        )
    students = list(
        (
            await db.scalars(
                select(StudentParticipant)
                .where(StudentParticipant.session_id == session.id)
                .order_by(StudentParticipant.student_code.asc())
            )
        ).all()
    )
    all_events = list(
        (
            await db.scalars(
                select(LearningEvent)
                .where(LearningEvent.session_id == session.id)
                .order_by(LearningEvent.document_version.asc())
            )
        ).all()
    )
    all_fbs = list(
        (
            await db.scalars(
                select(FeedbackMessage)
                .where(FeedbackMessage.session_id == session.id)
                .order_by(FeedbackMessage.created_at.desc())
            )
        ).all()
    )

    events_by_st: dict[str, list[LearningEvent]] = {}
    for ev in all_events:
        events_by_st.setdefault(ev.student_id, []).append(ev)

    fbs_by_st: dict[str, list[FeedbackMessage]] = {}
    for fb in all_fbs:
        fbs_by_st.setdefault(fb.student_id, []).append(fb)

    pedagogy_map: dict[str, dict[str, Any]] = {}
    for st in students:
        ped = await _get_or_build_pedagogy(db, services, session, st, events_by_st, fbs_by_st)
        pedagogy_map[st.id] = ped
        if should_index:
            text_for_vec = st.current_content or ""
            if text_for_vec.strip():
                await services.voyage_service.upsert_student_writing(
                    session_id=session.id,
                    student_id=st.id,
                    student_code=st.student_code,
                    display_label=st.display_label,
                    current_text=text_for_vec,
                    initial_text=ped.get("initial_excerpt") or "",
                    sharing_consented=ped["sharing_consented"],
                )

    return students, pedagogy_map


def _build_student_ai_assist(
    ped: dict[str, Any],
    map_pt: dict[str, Any] | None,
) -> dict[str, Any]:
    triage = ped.get("triage_group", "writing")
    att = ped.get("attitude", "")
    shift = float((map_pt or {}).get("semantic_shift") or 0.0)
    if shift == 0.0 and ped.get("initial_excerpt") and ped.get("after_excerpt"):
        init_txt = str(ped["initial_excerpt"]).strip()
        cur_txt = str(ped["after_excerpt"]).strip()
        if init_txt and cur_txt and init_txt != cur_txt:
            v1 = compute_korean_semantic_vector(init_txt)
            v2 = compute_korean_semantic_vector(cur_txt)
            shift = round(1.0 - cosine_similarity(v1, v2), 3)

    anchor = (map_pt or {}).get("nearest_anchor") or {}
    anchor_label = str(anchor.get("label") or "")
    anchor_kind = str(anchor.get("kind") or "")
    anchor_sim = float(anchor.get("cosine_similarity") or 0.0)
    tsum = ped.get("trajectory_summary") or {}
    eff_pct = int(round(float(tsum.get("progression_efficiency", 1.0)) * 100))
    v_cnt = int(ped.get("version_count") or 1)
    s_cnt = int(ped.get("sentence_count") or 1)
    red_cnt = int(tsum.get("redundancy_count") or 0)
    gap_cnt = int(tsum.get("gap_count") or 0)

    if triage == "sync_wait":
        signal_badge = f"{s_cnt}문장 확인 · 동기화 대기"
        why_classified = "통신이 잠시 끊겨 최신 필기 구간 수신을 기다리고 있습니다. 연결 상태는 평가에서 제외합니다."
        gatekeeper_decision = ped.get("gatekeeper_note") or "뒤늦게 도착할 수 있는 자동 질문은 폐기하고 교사가 직접 종이를 읽도록 전환했습니다."
        teacher_action_guide = "스마트폰 조작을 요청하지 않고 종이에 작성 중인 문장을 직접 눈으로 확인합니다."
    elif triage == "interview":
        signal_badge = f"{v_cnt}단계 수정 · 전진효율 {eff_pct}% (맴돌기)"
        why_classified = (
            f"{v_cnt}단계 퇴고·{s_cnt}문장으로 분량은 늘었으나 벡터 전진 효율이 {eff_pct}%"
            + (f"이고 문장 중복({red_cnt}곳)이 감지되어 " if red_cnt > 0 else "에 머물고 핵심 주어·장면 축이 그대로여서 ")
            + "글자수 착시에 속지 않고 교사 2분 대면 면담 대상으로 선별했습니다."
        )
        gatekeeper_decision = (
            ped.get("gatekeeper_note")
            or "이미 같은 취지의 발문이 전달되었으므로 학생 앱에 중복 AI 질문을 보내지 않고 거두었습니다."
        )
        teacher_action_guide = f"자리로 다가가 글쓴이의 설명을 먼저 들은 뒤 질문하세요: “{ped.get('interview_prompt', '')}”"
    elif triage == "recheck":
        if att == "assertive":
            signal_badge = f"반례 유사도 {anchor_sim:.2f} · 범위 단정"
            why_classified = (
                f"{s_cnt}문장 논증 중 오개념 반례('{anchor_label or '관찰 인원으로 수용량 단정'}') 벡터와 밀착({anchor_sim:.2f})되어, "
                "관찰 인원을 시설 수용량으로 과잉 일반화한 구절을 포착했습니다."
            )
        elif att == "ambiguous_reference":
            signal_badge = f"{s_cnt}문장 · 지시 대상 공백"
            why_classified = f"{s_cnt}문장 분량은 갖췄으나 핵심 지시어('거기')가 가리키는 장소 의미 벡터가 비어 있어 독자가 설치 위치를 특정할 수 없습니다."
        else:
            signal_badge = (
                f"문장 단절 {max(1, gap_cnt)}곳 · 비교 생략"
                if gap_cnt > 0 or anchor_kind != "counter_example"
                else f"반례 유사도 {anchor_sim:.2f} · 비교 생략"
            )
            why_classified = (
                f"문장 체인에서 관찰 문장 뒤 '하지만' 결론으로 곧장 건너뛰는 논리 징검다리 단절({max(1, gap_cnt)}곳)이 감지되었습니다."
            )
        gatekeeper_decision = (
            ped.get("gatekeeper_note")
            or "학생이 지운 문장을 다른 줄에 옮겨 쓰는 중일 수 있어 즉시 알림을 보류하고 구절 재확인으로 분류했습니다."
        )
        teacher_action_guide = f"원문 앞뒤 줄에 이어 쓰는 문장이 있는지 확인한 뒤 발문하세요: “{ped.get('interview_prompt', '')}”"
    else:
        if shift >= 0.12:
            signal_badge = f"{v_cnt}단계 · 의미도약 Δ {shift:.2f} (효율 {eff_pct}%)"
            why_classified = (
                f"초안 대비 {s_cnt}문장 구조로 확장되며 의미 벡터가 구체 장면·비교 영역으로 뚜렷하게 전진(Δ {shift:.2f}, 효율 {eff_pct}%)했습니다."
            )
        else:
            signal_badge = f"{s_cnt}문장 · 논증 전개 안정"
            why_classified = "문장 간 과잉 중복 없이 관찰 근거와 선택 기준이 유기적으로 이어지고 있어 작성 흐름을 보호했습니다."
        gatekeeper_decision = (
            ped.get("gatekeeper_note")
            or "학생이 집중해 글을 확장하는 중이므로 불필요한 AI 자동 질문을 발송하지 않았습니다."
        )
        teacher_action_guide = "개입 없이 작성을 지켜보며, 문단 마무리 후 의미 대조 짝 읽기 활동으로 연결합니다."

    return {
        "signal_badge": signal_badge,
        "vector_shift": shift,
        "nearest_anchor_label": anchor_label,
        "nearest_anchor_kind": anchor_kind,
        "nearest_anchor_similarity": anchor_sim,
        "why_classified": why_classified,
        "gatekeeper_decision": gatekeeper_decision,
        "teacher_action_guide": teacher_action_guide,
    }


@router.get("/overview")
async def get_edtech_overview(
    session_id: str,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> dict[str, Any]:
    session = await db.get(ClassSession, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")

    students, pedagogy_map = await _sync_session_vectors(db, services, session)
    vec_map = services.voyage_service.build_semantic_map(session.id) if session.status != "ended" else {"points": [], "peer_links": []}
    pt_by_student_id = {
        pt["student_id"]: pt
        for pt in vec_map.get("points", [])
        if pt.get("kind") == "student_current" and pt.get("student_id")
    }

    counts = {"interview": 0, "recheck": 0, "writing": 0, "sync_wait": 0}
    items: list[dict[str, Any]] = []
    interview_codes: list[str] = []
    recheck_codes: list[str] = []
    suppressed_count = 0

    for st in students:
        ped = pedagogy_map[st.id]
        grp = ped["triage_group"]
        if grp in counts:
            counts[grp] += 1
        if grp == "interview":
            interview_codes.append(st.student_code)
        elif grp == "recheck":
            recheck_codes.append(st.student_code)
        if grp in {"writing", "interview"} or ped.get("gatekeeper_status") in {"suppressed_duplicate", "hold_moving"}:
            suppressed_count += 1
        ped["ai_assist"] = _build_student_ai_assist(ped, pt_by_student_id.get(st.id))
        items.append(ped)

    refs = list(session.reference_materials_json or [])
    observation_sheet = next(
        (r.replace("[관찰표]", "").strip() for r in refs if r.startswith("[관찰표]")),
        LESSON_PLAN_CLASS_METADATA["observation_sheet"],
    )
    reader_question = next(
        (r.replace("[독자질문]", "").strip() for r in refs if r.startswith("[독자질문]")),
        LESSON_PLAN_CLASS_METADATA["reader_question"],
    )

    ai_briefing = {
        "headline": "중2 국어·사회 90분 연강(그늘막 제안문 · 활동지 ①~④)의 필기 궤적과 3D 의미 벡터를 결합해 2차시 교사 2분 면담·짝 독자 읽기·구절 재확인을 지원합니다.",
        "pillars": [
            {
                "label": "표층 반복·순서 모순 → 2분 면담",
                "value": f"{counts['interview']}명" + (f" ({', '.join(interview_codes[:3])})" if interview_codes else ""),
                "detail": "'아주 긴 시간·충분히 듣자' 반복(02번)과 '먼저 결정하고' 순서 모순(08번)을 포착해 2차시 교사 2분 면담으로 연결",
            },
            {
                "label": "반례 근접 · 첫 행동 공백 포착",
                "value": f"{counts['recheck']}명" + (f" ({', '.join(recheck_codes[:4])})" if recheck_codes else ""),
                "detail": "득표수·수용량 단정(07번), 비교 생략(11번), 장소 공백 '거기'(15번)를 벡터 축에서 감지해 구절 재확인으로 분류",
            },
            {
                "label": "자율 퇴고 보호 · 중복 발문 차단",
                "value": f"{suppressed_count}명 보호",
                "detail": "관찰표·울산/경남 공개 제안을 스스로 연결하거나 문장을 옮겨 쓰는 중에는 불필요한 알림을 억제",
            },
            {
                "label": "활동지 ③ 상보 기준 짝 구성",
                "value": f"{len(vec_map.get('peer_links', []))}쌍 추천",
                "detail": "같은 쟁점('공평함'·12명 관찰)에서 기준과 첫 행동이 대비되는 짝을 매칭해 독자 재독 효과를 극대화",
            },
        ],
    }

    return {
        "session_id": session.id,
        "total_students": len(students),
        "triage_counts": counts,
        "observation_sheet": observation_sheet,
        "reader_question": reader_question,
        "ai_briefing": ai_briefing,
        "students": items,
    }


@router.get("/semantic-map")
async def get_semantic_map(
    session_id: str,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> dict[str, Any]:
    session = await db.get(ClassSession, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")

    _, pedagogy_map = await _sync_session_vectors(db, services, session)
    vec_map = services.voyage_service.build_semantic_map(session_id)
    persona_buckets: dict[str, dict[str, Any]] = {
        k: {
            "persona_key": k,
            "label": m["label"],
            "short_label": m["short_label"],
            "theory": m["theory"],
            "description": m["description"],
            "count": 0,
            "student_codes": [],
        }
        for k, m in PERSONA_CATALOG.items()
    }
    for pt in vec_map.get("points", []):
        sid = pt.get("student_id")
        if sid and sid in pedagogy_map:
            ped = pedagogy_map[sid]
            pt["triage_group"] = ped["triage_group"]
            pt["focus_dimension"] = ped["focus_dimension"]
            pt["growth_stage"] = ped["growth_stage"]
            pt["persona_key"] = ped.get("persona_key", "")
            pt["persona_label"] = ped.get("persona_label", "")
            pt["persona_short_label"] = ped.get("persona_short_label", "")
            pt["version_count"] = ped.get("version_count", 1)
            pt["sentence_count"] = ped.get("sentence_count", 1)
            pt["char_count"] = ped.get("char_count", 0)
            pt["fingerprint_5d"] = ped.get("fingerprint_5d", {})
            pt["trajectory_summary"] = ped.get("trajectory_summary", {})
            if pt.get("kind") == "student_current":
                pk = ped.get("persona_key", "")
                if pk in persona_buckets:
                    persona_buckets[pk]["count"] += 1
                    persona_buckets[pk]["student_codes"].append(ped["student_code"])

    vec_map["persona_distribution"] = [v for v in persona_buckets.values() if v["count"] > 0]
    vec_map["pedagogical_framework"] = PEDAGOGICAL_VECTOR_FRAMEWORK
    return vec_map


async def _build_student_profile_payload(
    session_id: str,
    student_id: str,
    db: AsyncSession,
    services: AppServices,
    use_live_llm: bool = False,
) -> dict[str, Any]:
    session = await db.get(ClassSession, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    st = await db.get(StudentParticipant, student_id)
    if st is None or st.session_id != session_id:
        raise HTTPException(status_code=404, detail="Student not found in session")

    evs = list(
        (
            await db.scalars(
                select(LearningEvent)
                .where(
                    LearningEvent.session_id == session_id,
                    LearningEvent.student_id == student_id,
                )
                .order_by(LearningEvent.document_version.asc(), LearningEvent.occurred_at.asc())
            )
        ).all()
    )
    fbs = list(
        (
            await db.scalars(
                select(FeedbackMessage)
                .where(
                    FeedbackMessage.session_id == session_id,
                    FeedbackMessage.student_id == student_id,
                )
                .order_by(FeedbackMessage.created_at.desc())
            )
        ).all()
    )
    ped = await _get_or_build_pedagogy(db, services, session, st, {st.id: evs}, {st.id: fbs})
    ev_dicts = [
        {
            "document_version": e.document_version,
            "event_type": e.event_type,
            "paper_region": e.paper_region,
            "full_document_snapshot": e.full_document_snapshot,
            "current_content": e.current_content,
            "changed_content": e.changed_content,
            "analysis_rationale": e.analysis_rationale,
            "occurred_at": e.occurred_at.isoformat() if e.occurred_at else "",
        }
        for e in evs
    ]
    return await services.vector_analyst_ai.build_student_vector_profile(
        voyage_service=services.voyage_service,
        session_id=session_id,
        student_id=st.id,
        student_code=st.student_code,
        display_label=st.display_label,
        current_text=st.current_content or "",
        version_events=ev_dicts,
        triage_group=ped["triage_group"],
        use_live_llm=use_live_llm,
    )


@router.get("/students/{student_id}/vector-profile")
async def get_student_vector_profile(
    session_id: str,
    student_id: str,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> dict[str, Any]:
    return await _build_student_profile_payload(session_id, student_id, db, services, use_live_llm=False)


@router.post("/students/{student_id}/vector-ai-interpret")
async def run_student_vector_ai_interpret(
    session_id: str,
    student_id: str,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> dict[str, Any]:
    return await _build_student_profile_payload(session_id, student_id, db, services, use_live_llm=True)


@router.post("/semantic-search")
async def search_semantic_passages(
    session_id: str,
    req: SemanticSearchRequest,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> dict[str, Any]:
    session = await db.get(ClassSession, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")

    await _sync_session_vectors(db, services, session)
    return await services.voyage_service.search_similar_passages(
        session_id=session_id,
        query_text=req.query,
        top_k=req.top_k,
    )


@router.get("/peer-pairs")
async def get_peer_pairs(
    session_id: str,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> dict[str, Any]:
    session = await db.get(ClassSession, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")

    students, pedagogy_map = await _sync_session_vectors(db, services, session)
    pairs = services.voyage_service.recommend_peer_pairs(session_id)
    consented_count = sum(1 for p in pedagogy_map.values() if p.get("sharing_consented"))
    return {
        "session_id": session_id,
        "total_students": len(students),
        "consented_students": consented_count,
        "privacy_notice": "학생이 공개에 동의한 두세 문장만 비교하며, 교사가 원문을 확인해 짝을 자유롭게 조정할 수 있습니다.",
        "pairs": pairs,
    }


@router.put("/peer-pairs")
async def update_peer_pairs(
    session_id: str,
    req: SavePeerPairsRequest,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> dict[str, Any]:
    session = await db.get(ClassSession, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    services.voyage_service.save_custom_pairs(session_id, req.pairs)
    return {"saved": True, "pairs": req.pairs}


@router.post("/peer-pairs/dispatch")
async def dispatch_peer_reading_prompt(
    session_id: str,
    req: DispatchPeerPromptRequest,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> dict[str, Any]:
    session = await db.get(ClassSession, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")

    from app.schemas.domain import FeedbackSource

    sent_ids: list[str] = []
    for sid in (req.student_a_id, req.student_b_id):
        st = await db.get(StudentParticipant, sid)
        if st is None or st.session_id != session_id:
            continue
        fb = await services.feedback_service.create_feedback(
            db=db,
            session_id=session_id,
            student_id=sid,
            source=FeedbackSource.AI_PLUGIN,
            plugin_id="korean_writing",
            feedback_type="peer_prompt",
            title="짝과 함께 읽기",
            message=req.prompt_message,
            metadata={"pair_id": req.pair_id},
        )
        payload = {
            "id": fb.id,
            "session_id": fb.session_id,
            "student_id": fb.student_id,
            "source": fb.source,
            "plugin_id": fb.plugin_id,
            "feedback_type": fb.feedback_type,
            "title": fb.title,
            "message": fb.message,
            "target_event_id": None,
            "target_excerpt": "",
            "status": fb.status,
            "metadata": fb.metadata_json,
            "created_at": fb.created_at.isoformat(),
        }
        await services.realtime_hub.send_to_student(session_id, sid, "feedback_created", payload)
        await services.realtime_hub.broadcast_teachers(session_id, "feedback_created", payload)
        sent_ids.append(fb.id)

    return {"sent_count": len(sent_ids), "feedback_ids": sent_ids}


@router.patch("/students/{student_id}/pedagogy")
async def update_student_pedagogy(
    session_id: str,
    student_id: str,
    req: UpdatePedagogyRequest,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> dict[str, Any]:
    st = await db.get(StudentParticipant, student_id)
    if st is None or st.session_id != session_id:
        raise HTTPException(status_code=404, detail="Student not found in session")

    kv = await db.scalar(
        select(PluginKVStore).where(
            PluginKVStore.session_id == session_id,
            PluginKVStore.plugin_id == "korean_writing",
            PluginKVStore.student_id == student_id,
            PluginKVStore.store_key == "student_pedagogy",
        )
    )
    data = dict(kv.value_json or {}) if kv else {}
    if req.focus_dimension is not None:
        data["teacher_override_focus"] = req.focus_dimension
        data["focus_dimension"] = req.focus_dimension
    if req.interview_completed is not None:
        data["interview_completed"] = req.interview_completed
        if req.interview_completed:
            data["triage_override"] = "writing"
            data["triage_group"] = "writing"
    if req.triage_override is not None:
        data["triage_override"] = req.triage_override
        data["triage_group"] = req.triage_override
    if req.sharing_consented is not None:
        data["sharing_consented"] = req.sharing_consented
    if req.peer_feedback_note is not None:
        data["peer_feedback_note"] = req.peer_feedback_note
    if req.student_reflection is not None:
        data["student_reflection"] = req.student_reflection

    if kv is None:
        kv = PluginKVStore(
            session_id=session_id,
            plugin_id="korean_writing",
            student_id=student_id,
            store_key="student_pedagogy",
            value_json=data,
        )
        db.add(kv)
    else:
        kv.value_json = data
        kv.updated_at = utcnow()

    await db.commit()
    await services.realtime_hub.broadcast_teachers(
        session_id, "plugin_output", {"plugin_id": "korean_writing", "student_id": student_id}
    )
    return {"updated": True, "student_id": student_id, "pedagogy": data}


@router.get("/growth-matrix")
async def get_post_session_growth_matrix(
    session_id: str,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> dict[str, Any]:
    session = await db.get(ClassSession, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")

    students, pedagogy_map = await _sync_session_vectors(db, services, session)

    matrix: dict[str, dict[str, list[dict[str, Any]]]] = {
        dim: {stage_key: [] for stage_key, _ in STAGES} for dim in DIMENSIONS
    }
    totals = {stage_key: 0 for stage_key, _ in STAGES}

    for st in students:
        ped = pedagogy_map[st.id]
        dim = ped["focus_dimension"] if ped["focus_dimension"] in matrix else DIMENSIONS[0]
        stage = ped.get("post_session_stage") or ped["growth_stage"]
        if stage not in totals:
            stage = "before_help"

        init_ex = ped.get("initial_excerpt") or st.current_content or ""
        final_ex = ped.get("post_session_final_text") or st.current_content or ""
        shift = 0.0
        if init_ex.strip() and final_ex.strip() and init_ex.strip() != final_ex.strip():
            shift = round(
                1.0
                - cosine_similarity(
                    compute_korean_semantic_vector(init_ex),
                    compute_korean_semantic_vector(final_ex),
                ),
                3,
            )

        if stage == "recheck":
            ai_growth_note = f"의미 이동폭 Δ {shift:.2f} — 핵심 근거·범위 보완이 아직 글에 드러나지 않아 다음 수업 초반 확인 대상입니다."
        elif shift >= 0.12:
            ai_growth_note = f"의미 이동폭 Δ {shift:.2f} — 초고의 단순 주장에서 구체적 비교·근거 문장으로 의미 구조가 뚜렷이 확장되었습니다."
        else:
            ai_growth_note = f"의미 이동폭 Δ {shift:.2f} — 초고부터 설정한 기준과 대상 표현을 안정적으로 유지·정돈했습니다."

        card = {
            "student_id": st.id,
            "student_code": st.student_code,
            "display_label": st.display_label,
            "focus_dimension": dim,
            "stage": stage,
            "initial_excerpt": init_ex,
            "final_excerpt": final_ex,
            "semantic_shift": shift,
            "ai_growth_note": ai_growth_note,
            "intended_first_action": ped.get("intended_first_action") or "",
            "peer_pointed_phrase": ped.get("peer_pointed_phrase") or "",
            "peer_first_read_action": ped.get("peer_first_read_action") or "",
            "peer_reread_action": ped.get("peer_reread_action") or "",
            "peer_feedback_note": ped.get("peer_feedback_note") or "",
            "teacher_question_note": ped.get("teacher_question_note") or "",
            "student_reflection": ped.get("student_reflection") or "",
            "underlined_phrases": ped.get("underlined_phrases") or [],
            "reader_perception": ped.get("reader_perception") or "",
        }
        matrix[dim][stage].append(card)
        totals[stage] += 1

    rows = []
    for dim in DIMENSIONS:
        counts = {stage_key: len(matrix[dim][stage_key]) for stage_key, _ in STAGES}
        rows.append(
            {
                "dimension": dim,
                "counts": counts,
                "row_total": sum(counts.values()),
                "students_by_stage": matrix[dim],
            }
        )

    return {
        "session_id": session.id,
        "total_students": len(students),
        "stages": [{"key": k, "label": lbl} for k, lbl in STAGES],
        "rows": rows,
        "column_totals": totals,
        "interpretation_notice": (
            "각 학생에게서 살펴본 한 가지가 처음 글에 나타난 때를 표시합니다. "
            "시간 순서만으로 도움의 효과를 단정할 수 없으며, '재확인'은 아직 글에서 근거·첫 행동이 드러나지 않았다는 뜻입니다."
        ),
        "next_lesson_starter": {
            "title": "활동지 ④ 혼자 쓰기 · 전이 과제 (체육대회 급수대 1대)",
            "prompt": LESSON_PLAN_CLASS_METADATA["transfer_prompt"],
        },
    }


@router.post("/seed-proposal-class")
async def seed_proposal_classroom_scenario(
    session_id: str,
    force_refresh: bool = True,
    _: None = Depends(require_teacher_auth),
    db: AsyncSession = Depends(get_db),
    services: AppServices = Depends(get_services),
) -> dict[str, Any]:
    """
    Populates or upgrades the 20-student Korean proposal-writing classroom scenario ("학생회 그늘막 제안문")
    with rich multi-step (3-4 versions), multi-sentence (3-4 sentences) individual student histories,
    diverse cognitive writing personas, 4-group triage (2 interview / 3 recheck / 14 writing / 1 sync_wait),
    per-student semantic trajectories, sentence cohesion chains, peer pairing, and 4x5 growth matrix.
    """
    session = await db.get(ClassSession, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")

    sp = await db.scalar(
        select(SessionPlugin).where(
            SessionPlugin.session_id == session_id,
            SessionPlugin.plugin_id == "korean_writing",
        )
    )
    if sp is None:
        db.add(SessionPlugin(session_id=session_id, plugin_id="korean_writing", enabled=True, config_json={}))
    else:
        sp.enabled = True

    if force_refresh or not session.reference_materials_json:
        session.title = LESSON_PLAN_CLASS_METADATA["title"]
        session.learning_goal = LESSON_PLAN_CLASS_METADATA["learning_goal"]
        session.assignment_prompt = LESSON_PLAN_CLASS_METADATA["assignment_prompt"]
        session.reference_materials_json = [
            f"[관찰표] {LESSON_PLAN_CLASS_METADATA['observation_sheet']}",
            f"[독자질문] {LESSON_PLAN_CLASS_METADATA['reader_question']}",
        ]

    now = utcnow()
    created_count = 0
    for idx, item in enumerate(PROPOSAL_CLASS_ROSTER):
        code = item["code"]
        steps: list[dict[str, str]] = list(item["steps"])
        initial_text = steps[0]["text"]
        before_text = steps[-2]["text"] if len(steps) >= 2 else initial_text
        current_text = steps[-1]["text"]
        is_online = item.get("online", True)
        change_summary = (
            f"{len(steps)}단계 퇴고: {current_text[:52]}"
            if len(steps) >= 2
            else f"초고 작성: {current_text[:52]}"
        )

        existing = await db.scalar(
            select(StudentParticipant).where(
                StudentParticipant.session_id == session_id,
                StudentParticipant.student_code == code,
            )
        )
        if existing is not None:
            if not force_refresh:
                continue
            await db.execute(
                delete(LearningEvent).where(
                    LearningEvent.session_id == session_id,
                    LearningEvent.student_id == existing.id,
                )
            )
            await db.execute(
                delete(FeedbackMessage).where(
                    FeedbackMessage.session_id == session_id,
                    FeedbackMessage.student_id == existing.id,
                )
            )
            await db.execute(
                delete(PluginKVStore).where(
                    PluginKVStore.session_id == session_id,
                    PluginKVStore.student_id == existing.id,
                )
            )
            await db.execute(
                delete(PluginOutput).where(
                    PluginOutput.session_id == session_id,
                    PluginOutput.student_id == existing.id,
                )
            )
            st = existing
            st.connection_status = "online" if is_online else "offline"
            st.capture_status = "recording" if is_online else "paused"
            st.ai_status = "idle"
            st.last_seen_at = now - timedelta(seconds=idx * 5)
            st.last_analyzed_at = now - timedelta(seconds=idx * 4)
            st.last_segment_seq = len(steps)
            st.current_document_version = len(steps)
            st.current_content = current_text
            st.recent_change_summary = change_summary
            st.data_source = "real_ai"
            st.export_approved = True
            await db.flush()
            created_count += 1
        else:
            st = StudentParticipant(
                session_id=session_id,
                student_code=code,
                display_label=code,
                access_token=secrets.token_urlsafe(32),
                connection_status="online" if is_online else "offline",
                capture_status="recording" if is_online else "paused",
                ai_status="idle",
                last_seen_at=now - timedelta(seconds=idx * 5),
                last_analyzed_at=now - timedelta(seconds=idx * 4),
                last_segment_seq=len(steps),
                current_document_version=len(steps),
                current_content=current_text,
                recent_change_summary=change_summary,
                data_source="real_ai",
                export_approved=True,
            )
            db.add(st)
            await db.flush()
            created_count += 1

        for s_idx, step in enumerate(steps):
            ver = s_idx + 1
            prev_txt = steps[s_idx - 1]["text"] if s_idx > 0 else ""
            cur_txt = step["text"]
            minutes_ago = max(1, 18 - s_idx * 4)
            db.add(
                LearningEvent(
                    session_id=session_id,
                    student_id=st.id,
                    student_code=code,
                    occurred_at=now - timedelta(minutes=minutes_ago, seconds=idx * 2),
                    segment_seq=ver,
                    event_type=step.get("event_type", "CONTENT_MODIFIED"),
                    previous_content=prev_txt,
                    changed_content=cur_txt,
                    current_content=cur_txt,
                    paper_region=step.get("region", "main_middle"),
                    content_kind="korean_text",
                    analysis_rationale=step.get("rationale", "필기 구간 변화 확인"),
                    uncertainty=0.03,
                    document_version=ver,
                    full_document_snapshot=cur_txt,
                    content_fingerprint=f"seed_{code}_v{ver}",
                    data_source="real_ai",
                )
            )

        teacher_q = item.get("teacher_msg") or item.get("teacher_q")
        ai_q = item.get("ai_msg") or item.get("ai_q")
        focus_dim = item.get("dim") or item.get("focus") or DIMENSIONS[0]
        gk_status = item.get("gatekeeper_status") or item.get("gk_status") or "idle"
        gk_note = item.get("gatekeeper_note") or item.get("gk_note") or ""

        if teacher_q:
            db.add(
                FeedbackMessage(
                    session_id=session_id,
                    student_id=st.id,
                    source="teacher",
                    title="선생님 의견",
                    message=teacher_q,
                    target_excerpt=item.get("peer_pointed_phrase") or initial_text[:90],
                    status="active",
                    metadata_json={"starred": True},
                )
            )

        if ai_q:
            db.add(
                FeedbackMessage(
                    session_id=session_id,
                    student_id=st.id,
                    source="ai_plugin",
                    plugin_id="korean_writing",
                    feedback_type="ai_question",
                    title="AI 질문",
                    message=ai_q,
                    target_excerpt=initial_text[:64],
                    status="active",
                    metadata_json={"focus_dimension": focus_dim},
                )
            )

        sem = analyze_korean_passage(current_text, previous_text=before_text)
        gk_logs = []
        if gk_note:
            gk_logs.append(
                {
                    "at": (now - timedelta(minutes=4)).isoformat(),
                    "status": gk_status,
                    "note": gk_note,
                }
            )

        ped_payload = {
            "student_id": st.id,
            "student_code": code,
            "triage_group": item["triage"],
            "triage_override": item["triage"],
            "focus_dimension": focus_dim,
            "teacher_override_focus": focus_dim,
            "attitude": sem.attitude,
            "attitude_label": sem.attitude_label,
            "ending_marker": sem.ending_marker,
            "target_place": sem.target_place,
            "criterion": sem.criterion,
            "reader_perception": item.get("reader_perception") or sem.reader_perception,
            "interview_prompt": item.get("interview_prompt") or teacher_q or sem.teacher_question,
            "initial_excerpt": initial_text,
            "before_excerpt": before_text,
            "after_excerpt": current_text,
            "post_session_final_text": item.get("post_session_final_text") or item.get("post_final") or current_text,
            "post_session_stage": item["stage"],
            "growth_stage": item["stage"],
            "intended_first_action": item.get("intended_first_action") or "",
            "peer_pointed_phrase": item.get("peer_pointed_phrase") or "",
            "peer_first_read_action": item.get("peer_first_read_action") or "",
            "peer_reread_action": item.get("peer_reread_action") or "",
            "peer_feedback_note": item.get("peer_note") or "",
            "teacher_question_note": teacher_q or "",
            "student_reflection": item.get("student_reflection") or item.get("reflection") or "",
            "underlined_phrases": item.get("underlined") or [],
            "gatekeeper_status": gk_status,
            "gatekeeper_note": gk_note,
            "gatekeeper_logs": gk_logs,
            "sharing_consented": True,
            "semantic_scores": {
                "specificity_score": sem.specificity_score,
                "comparison_score": sem.comparison_score,
                "openness_score": sem.openness_score,
            },
        }
        db.add(
            PluginKVStore(
                session_id=session_id,
                plugin_id="korean_writing",
                student_id=st.id,
                store_key="student_pedagogy",
                value_json=ped_payload,
            )
        )

        if item["triage"] in {"interview", "recheck"}:
            badge = "지금 면담" if item["triage"] == "interview" else "구절 재확인"
            db.add(
                PluginOutput(
                    session_id=session_id,
                    plugin_id="korean_writing",
                    student_id=st.id,
                    output_kind="teacher_alert",
                    payload_json={
                        "student_id": st.id,
                        "severity": item["triage"],
                        "badge": badge,
                        "preview": (item.get("reader_perception") or sem.reader_perception)[:60],
                    },
                )
            )
            db.add(
                PluginOutput(
                    session_id=session_id,
                    plugin_id="korean_writing",
                    student_id=st.id,
                    output_kind="teacher_card",
                    payload_json={
                        "student_id": st.id,
                        "student_code": code,
                        "card_kind": "side_by_side_comparison",
                        "title": f"{badge} · {focus_dim}",
                        "before_excerpt": before_text,
                        "after_excerpt": current_text,
                        "excerpt": f"{before_text} → {current_text}"
                        if before_text != current_text
                        else current_text,
                        "reader_perception": item.get("reader_perception") or sem.reader_perception,
                        "interview_prompt": item.get("interview_prompt") or teacher_q or sem.teacher_question,
                        "gatekeeper_note": gk_note,
                    },
                )
            )

    await db.commit()
    await _sync_session_vectors(db, services, session)
    await services.realtime_hub.broadcast_teachers(session_id, "student_joined", {"seeded": created_count})
    return {"seeded_students": created_count, "session_id": session_id}
