from __future__ import annotations

import hashlib
import json
import logging
import math
import re
from typing import Any, Literal

import httpx

from app.config import Settings, get_settings
from app.core.ai.voyage_embeddings import (
    VoyageVectorService,
    _deoverlap_3d,
    analyze_korean_passage,
    cosine_similarity,
    project_vectors_3d,
    split_sentences,
    utcnow_iso,
)

logger = logging.getLogger(__name__)

PersonaKey = Literal[
    "knowledge_transformer",
    "scene_narrator",
    "empirical_verifier",
    "surface_looper",
    "intuitive_overclaimer",
    "claim_jumper",
]

PERSONA_CATALOG: dict[PersonaKey, dict[str, str]] = {
    "knowledge_transformer": {
        "label": "지식 변환 · 비교 재조직형",
        "short_label": "비교 재조직형",
        "theory": "Bereiter & Scardamalia(1987) 지식 변환(Knowledge-Transforming) 모형",
        "description": "반대 장소의 조건까지 비교 축으로 끌어안고 문장 순서를 재구성해 독자 설득 기준을 세우는 글쓰기 스타일입니다.",
        "complementary_style": "장면 몰입 · 감각 구체화형 (생생한 현장 묘사를 더하면 설득력이 완성됨)",
        "pedagogical_need": "자율 퇴고 흐름을 보호하고, 결론 선행형이나 상이한 공평성 기준 동료와 상호 읽기 파트너로 배치합니다.",
        "color": "#059669",
    },
    "scene_narrator": {
        "label": "장면 몰입 · 감각 구체화형",
        "short_label": "장면 구체화형",
        "theory": "구체적 상황 모델링(Situation Model) 기반 서사·묘사 중심 논증",
        "description": "쉬는 시간 학생들의 실제 행동과 감각 장면에서 출발해 독자가 현장을 생생히 떠올리게 만드는 스타일입니다.",
        "complementary_style": "관찰 검증 · 신중 유보형 (수치 비교와 설치 조건 검증을 결합하면 균형 잡힘)",
        "pedagogical_need": "구체적 장면 묘사의 강점을 살리고 반대 장소를 지지하는 독자 질문에 수치 비교 한 문장을 덧붙이게 합니다.",
        "color": "#0284c7",
    },
    "empirical_verifier": {
        "label": "관찰 검증 · 신중 유보형",
        "short_label": "관찰 검증형",
        "theory": "인식론적 신중성(Epistemic Stance) · 근거 범위 구분 모형",
        "description": "관찰표에서 확인된 수치와 추가로 측정해야 할 조건을 문장 끝 어미에서 엄밀하게 구분하는 탐구형 스타일입니다.",
        "complementary_style": "직관 단정 · 일반화 비약형 (단정형 표현이 독자에게 주는 위험을 함께 대조 읽기 적합)",
        "pedagogical_need": "신중한 어미 선택을 격려하고 과잉 일반화 단정형 동료와 회의록 기록 차이를 함께 비교하게 합니다.",
        "color": "#0d9488",
    },
    "surface_looper": {
        "label": "표면 반복 · 제자리 맴돌기형",
        "short_label": "제자리 맴돌기형",
        "theory": "Faigley & Witte(1981) 표층 고쳐쓰기(Surface Revision) & 동어반복 응집 과잉",
        "description": "문장 수와 수정 횟수는 많지만 정도 부사나 유사한 감상 문장만 반복 수정해 핵심 의미 반경 안에 머무는 스타일입니다.",
        "complementary_style": "장면 몰입 · 감각 구체화형 ('아주 길다' 대신 실제 겪은 구체적 장면을 찾도록 자극)",
        "pedagogical_need": "추가 자동 질문을 멈추고 교사가 2분 면담으로 실제 관찰 장면을 말로 먼저 꺼내게 돕습니다.",
        "color": "#e11d48",
    },
    "intuitive_overclaimer": {
        "label": "직관 단정 · 일반화 비약형",
        "short_label": "일반화 단정형",
        "theory": "논증 타당성(Toulmin Warrant/Qualifier) 결여 · 관찰 범위 과잉 일반화",
        "description": "관찰한 대기 인원수를 시설 전체 수용 능력으로 곧장 연결해 단정형 어미로 강하게 주장하는 스타일입니다.",
        "complementary_style": "관찰 검증 · 신중 유보형 (같은 수치를 두고 어미 태도에 따른 회의록 기록 차이를 비교)",
        "pedagogical_need": "관찰표의 숫자가 무엇을 센 값인지 다시 확인하게 하고 검증 유보형 동료와 문장 끝을 대조해 읽힙니다.",
        "color": "#d97706",
    },
    "claim_jumper": {
        "label": "결론 선행 · 징검다리 생략형",
        "short_label": "징검다리 생략형",
        "theory": "Graesser & McNamara(Coh-Metrix) 인접 문장 응집 단절(Local Cohesion Gap)",
        "description": "머릿속에는 선택 이유가 있으나 종이 위에서는 중간 비교 문장이나 구체 장소를 생략하고 결론·지시어로 건너뛰는 스타일입니다.",
        "complementary_style": "지식 변환 · 비교 재조직형 (두 장소를 나란히 견주는 징검다리 문장 배열 학습)",
        "pedagogical_need": "문장을 다른 줄로 옮겨 쓰는 중인지 먼저 확인한 뒤, 관찰과 결론 사이를 잇는 비교 문장 한 줄을 묻습니다.",
        "color": "#7c3aed",
    },
}

FINGERPRINT_LABELS: dict[str, str] = {
    "scene_specificity": "관찰 사실 · 현장 장면",
    "empirical_grounding": "공개 제안 · 근거 활용",
    "comparative_balance": "다른 의견 · 규칙 조정",
    "epistemic_openness": "첫 행동 · 절차 명료성",
    "revision_productivity": "고쳐쓰기 의미 도약도",
}

PEDAGOGICAL_VECTOR_FRAMEWORK: list[dict[str, str]] = [
    {
        "id": "anti_illusion_revision",
        "step": "원리 1 · 2차시 2분 면담 선별",
        "title": "분량·수정 횟수 착시를 깨고 '표층 반복·순서 모순' 학생만 즉시 선별",
        "theory": "Faigley & Witte(1981) 표층 vs 의미 수정 분류 · 시계열 궤적 기하학(ICLR 2026)",
        "problem_without_vector": "5~6문장을 채우고 여러 번 고친 글도 '아주 긴 시간'·'충분히 듣자'(02번)나 '먼저 결정하고'(08번)에 머물면 짝이 첫 행동을 오해하지만, 교사가 20명 원고를 동시에 읽어 찾아내기 어렵습니다.",
        "how_vector_solves": "버전별 벡터의 누적 이동거리(L) 대비 순 의미 도약(Δ) 비율인 '전진 효율(Δ/L)'을 계산해, 많이 고쳤지만 핵심 의미 좌표가 제자리인 학생(02·08번)을 교사 2분 면담 우선 대상으로 즉시 연결합니다.",
        "classroom_use": "2차시 고쳐쓰기 시간에 교사가 20명 중 누구 자리로 먼저 걸어가 2분 면담을 진행할지 한눈에 결정합니다.",
    },
    {
        "id": "sentence_cohesion_scan",
        "step": "원리 2 · 활동지 ③ 첫 행동 단절 진단",
        "title": "한 학생의 글 안에서 '막연한 다짐 반복'과 '결정 순서·비교 단절' 위치 정밀 탐지",
        "theory": "Graesser & McNamara(Coh-Metrix) 문장 간 국소 응집성(Local Semantic Cohesion)",
        "problem_without_vector": "초고가 5~7문장으로 길어지면 어디서 같은 다짐을 되풀이했고 어느 문장에서 '하지만' 뒤 비교 징검다리가 빠졌는지 학생 스스로 찾기 어렵습니다.",
        "how_vector_solves": "학생 한 명의 글을 문장 단위 벡터(S1→S2→…→S6)로 분해해 동어반복 구간은 '의미 중복', 비교 생략·결정 순서 모순 구간은 '논리 단절'로 정확히 짚어 줍니다.",
        "classroom_use": "짝이 활동지 ③을 가리고 짚어 준 '독자가 읽은 첫 행동'이 글쓴이의 의도와 왜 어긋났는지 문장 번호로 바로 확인합니다.",
    },
    {
        "id": "zpd_misconception_radar",
        "step": "원리 3 · 무점수 형성평가 레이더",
        "title": "점수(80점) 대신 '교사 예시·반례 근접도'로 관찰표·공개 제안 재확인 시점 포착",
        "theory": "Vygotsky 근접발달영역(ZPD) & Sadler(1989) 준거 참조 형성평가",
        "problem_without_vector": "제안문에 점수를 매기면 학생은 고쳐쓰기를 멈추고, 단순 키워드 검색은 '득표수만으로 바로 설치'(07번)나 '거기'(15번) 같은 논리 허점을 놓칩니다.",
        "how_vector_solves": "교사가 등록한 모범 예시(경남·울산 공개 제안 연결, 투표 전 의견 공개)와 반례(수용량·득표수 단정, 막연한 다짐) 벡터 유사도로 구절 재확인 대상(07·11·15번)을 포착합니다.",
        "classroom_use": "평가 점수 없이 2차시 고쳐쓰기 전략(보탤 근거 · 옮길 문장 · 바꿀 표현) 중 학생에게 꼭 맞는 한 가지를 선택하도록 돕습니다.",
    },
    {
        "id": "cscl_cognitive_pairing",
        "step": "원리 4 · 상보 기준 짝 읽기 매칭",
        "title": "개인별 5차원 글쓰기 지문으로 '같은 공평함, 다른 기준' 짝 독자 연결",
        "theory": "Piaget 사회인지적 갈등 & Mercer 탐색적 대화(CSCL 협력학습)",
        "problem_without_vector": "같은 장소를 고른 친구끼리만 묶으면 글의 빈틈이 안 보이고, 무작위로 묶으면 서로의 기준 차이를 짚어 주기 어렵습니다.",
        "how_vector_solves": "주제 벡터는 가깝지만 5차원 스타일 지문(관찰 사실·공개 제안·다른 의견·첫 행동 명료성)이 대비되는 두 학생(03↔14, 07↔17)을 매칭해 활동지 ③ 짝 관찰 효과를 극대화합니다.",
        "classroom_use": "2차시 '짝 독자 관찰' 직전, 서로의 첫 행동과 판단 기준을 가장 잘 비춰 줄 짝과 대화 질문을 즉시 배부합니다.",
    },
]


def classify_sentence_role(sentence: str) -> dict[str, str]:
    s = (sentence or "").strip()
    has_order_err = "먼저 결정하고" in s or ("결정하고" in s and any(k in s for k in ("뒤에", "나중에", "그 뒤")))
    has_procedure = any(
        k in s
        for k in (
            "투표하기 전에",
            "의견을 읽은 뒤에",
            "먼저 모아",
            "게시판에",
            "실측",
            "재어 확인",
            "청문회",
            "인터뷰",
            "기준표",
            "사흘 동안",
        )
    )
    has_tentative = any(k in s for k in ("들어갈지는", "확인해야", "재 보", "재어", "살펴야", "검토해야", "측정한 뒤"))
    has_public = any(k in s for k in ("울산교육청", "경남교육청", "공개 제안", "이용 빈도", "햇볕이 드는 정도"))
    has_compare = any(k in s for k in ("들어갔지만", "반면", "달리", "맞다", "불편함도", "비해", "걱정도", "다른 의견"))
    has_metric = any(k in s for k in ("12명", "열두 명", "4명", "네 명", "다섯 명", "3분", "10분", "12시 30분"))
    has_scene = any(
        k in s
        for k in ("땀", "볕", "햇볕", "직사광선", "돌려 쓴다", "순서대로", "새로 온 학생", "앉아", "줄을 서", "그늘로")
    )
    has_claim = any(
        k in s
        for k in ("설치해야", "제안한다", "먼저다", "좋다", "공평하다", "필요하다", "설치하자", "돕고 싶다", "진행해야", "결정하자")
    )
    has_intensifier = any(k in s for k in ("아주", "정말", "매우", "너무", "충분히 듣자", "충분히 들어야"))

    if has_order_err:
        return {"role": "order_contradiction", "label": "결정 순서 모순"}
    if has_procedure:
        return {"role": "procedure_action", "label": "학생회 첫 행동·절차"}
    if has_tentative:
        return {"role": "verification", "label": "검증·실측 유보"}
    if has_public:
        return {"role": "public_proposal", "label": "공개 제안 기준 연결"}
    if has_compare and has_metric:
        return {"role": "comparative_evidence", "label": "비교·관찰 근거"}
    if has_compare:
        return {"role": "counterpart_ack", "label": "다른 의견 고려·비교"}
    if has_intensifier and not has_scene and not has_procedure:
        return {"role": "intensifier_emphasis", "label": "표층 강조·막연한 다짐"}
    if has_scene and has_metric:
        return {"role": "grounded_scene", "label": "관찰 수치·장면 근거"}
    if has_scene:
        return {"role": "vivid_scene", "label": "현장 장면 묘사"}
    if has_metric and not has_claim:
        return {"role": "observation_fact", "label": "관찰표 사실 제시"}
    if has_claim:
        return {"role": "claim_conclusion", "label": "주장·제안 결론"}
    return {"role": "elaboration", "label": "배경·부연 설명"}


def compute_5d_style_fingerprint(
    current_text: str,
    sentences: list[str],
    sentence_roles: list[str],
    progression_efficiency: float,
    net_shift: float,
    redundancy_count: int,
) -> dict[str, float]:
    sem = analyze_korean_passage(current_text)
    t = (current_text or "").strip()

    # 1. 관찰 사실 · 현장 장면
    scene_hits = sum(
        1
        for kw in ("땀", "볕", "햇볕", "직사광선", "돌려 쓴다", "순서대로", "새로 온 학생", "네 명", "열두 명", "3분", "10분")
        if kw in t
    )
    scene_score = min(
        0.96,
        max(
            0.12,
            0.22 + scene_hits * 0.11 + (0.12 if "vivid_scene" in sentence_roles or "grounded_scene" in sentence_roles else 0.0),
        ),
    )
    if sem.attitude in {"intensifier_without_scene", "ambiguous_reference"}:
        scene_score = min(scene_score, 0.38)

    # 2. 공개 제안 · 근거 활용
    public_hits = sum(
        1
        for kw in ("울산교육청", "경남교육청", "공개 제안", "이용 빈도", "햇볕이 드는 정도", "관찰표", "12시 30분", "요구", "필요")
        if kw in t
    )
    empirical_score = min(0.96, max(0.14, 0.24 + public_hits * 0.14))

    # 3. 다른 의견 · 규칙 조정
    comparative_score = float(sem.comparison_score)
    if any(r in ("comparative_evidence", "counterpart_ack") for r in sentence_roles):
        comparative_score = min(0.96, comparative_score + 0.10)

    # 4. 첫 행동 · 절차 명료성
    openness_score = float(sem.openness_score)
    if "procedure_action" in sentence_roles:
        openness_score = min(0.96, openness_score + 0.08)

    # 5. 고쳐쓰기 의미 도약도
    if net_shift <= 0.01:
        rev_prod = 0.28
    else:
        rev_prod = min(0.96, max(0.12, net_shift * 2.1 * (0.45 + 0.55 * progression_efficiency)))
    if redundancy_count > 0:
        rev_prod = max(0.12, rev_prod - 0.14 * redundancy_count)

    return {
        "scene_specificity": round(scene_score, 2),
        "empirical_grounding": round(empirical_score, 2),
        "comparative_balance": round(comparative_score, 2),
        "epistemic_openness": round(openness_score, 2),
        "revision_productivity": round(rev_prod, 2),
    }


def determine_student_persona(
    current_text: str,
    attitude: str,
    fingerprint: dict[str, float],
    net_shift: float,
    cumulative_path: float,
    progression_efficiency: float,
    redundancy_count: int,
    gap_count: int,
) -> PersonaKey:
    if attitude == "assertive":
        return "intuitive_overclaimer"
    if attitude == "tentative_verifiable":
        return "empirical_verifier"
    if attitude in {"preference_only", "ambiguous_reference"} or (
        gap_count >= 1 and fingerprint["comparative_balance"] < 0.58
    ):
        return "claim_jumper"
    if (
        attitude == "referent_mixed"
        or (
            attitude == "intensifier_without_scene"
            and fingerprint["comparative_balance"] < 0.62
            and net_shift < 0.45
        )
        or (
            attitude not in {"comparative_grounded", "tentative_verifiable"}
            and (
                (cumulative_path >= 0.10 and progression_efficiency < 0.48 and net_shift < 0.36)
                or redundancy_count >= 2
            )
        )
    ):
        return "surface_looper"
    if attitude == "comparative_grounded" or fingerprint["comparative_balance"] >= 0.65 or any(
        k in current_text for k in ("이동하지만", "불편함도 있지만", "서쪽 벤치는", "세 배 이상 긴")
    ):
        return "knowledge_transformer"
    if fingerprint["epistemic_openness"] >= 0.86:
        return "empirical_verifier"
    if fingerprint["scene_specificity"] >= 0.52:
        return "scene_narrator"
    if net_shift >= 0.14:
        return "knowledge_transformer"
    return "claim_jumper" if len(split_sentences(current_text)) <= 2 else "scene_narrator"


class VectorPedagogicalAnalystAI:
    """
    Dedicated AI Interpreter for Student & Classroom Semantic Vectors.
    Combines exact geometric trajectory + sentence cohesion telemetry with
    educational writing theory (and optional live OpenAI synthesis when requested).
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._ai_cache: dict[str, dict[str, Any]] = {}

    async def build_student_vector_profile(
        self,
        voyage_service: VoyageVectorService,
        session_id: str,
        student_id: str,
        student_code: str,
        display_label: str,
        current_text: str,
        version_events: list[dict[str, Any]],
        triage_group: str = "writing",
        use_live_llm: bool = False,
    ) -> dict[str, Any]:
        await voyage_service.ensure_session_exemplars(session_id)
        bucket = voyage_service._sessions.get(session_id, {})
        exemplars = [e for e in bucket.values() if e.kind in {"exemplar", "counter_example"}]

        # 1. Deduplicate chronological document snapshots (v1 .. vT)
        snapshots: list[dict[str, Any]] = []
        seen_texts: list[str] = []
        for ev in version_events:
            snap_txt = (ev.get("full_document_snapshot") or ev.get("current_content") or "").strip()
            if not snap_txt:
                continue
            # Keep distinct snapshots OR structural pause/move milestones
            if not snapshots or snap_txt != seen_texts[-1]:
                snapshots.append(
                    {
                        "version": int(ev.get("document_version") or (len(snapshots) + 1)),
                        "event_type": str(ev.get("event_type") or "CONTENT_MODIFIED"),
                        "paper_region": str(ev.get("paper_region") or "main_body"),
                        "text": snap_txt,
                        "changed_content": str(ev.get("changed_content") or snap_txt[:60]),
                        "rationale": str(ev.get("analysis_rationale") or ""),
                        "occurred_at": str(ev.get("occurred_at") or ""),
                    }
                )
                seen_texts.append(snap_txt)

        cur_clean = (current_text or "").strip()
        if cur_clean and (not snapshots or snapshots[-1]["text"] != cur_clean):
            snapshots.append(
                {
                    "version": (snapshots[-1]["version"] + 1) if snapshots else 1,
                    "event_type": "CONTENT_MODIFIED" if snapshots else "WRITING_STARTED",
                    "paper_region": "main_body",
                    "text": cur_clean,
                    "changed_content": cur_clean[:60],
                    "rationale": "현재 최신 작성본",
                    "occurred_at": utcnow_iso(),
                }
            )

        sentences = split_sentences(cur_clean)
        all_texts_to_embed = [s["text"] for s in snapshots] + sentences
        vecs, provider = await voyage_service.embed_texts(all_texts_to_embed, input_type="document")

        snap_vecs = vecs[: len(snapshots)]
        sent_vecs = vecs[len(snapshots) :]

        # Project [exemplars + snapshots + sentences] jointly into a unified personal 3D PCA space!
        ex_vecs = [e.vector for e in exemplars if not snap_vecs or len(e.vector) == len(snap_vecs[0])]
        valid_exemplars = [e for e in exemplars if not snap_vecs or len(e.vector) == len(snap_vecs[0])]
        combined_vecs = ex_vecs + snap_vecs + sent_vecs
        combined_pca = project_vectors_3d(combined_vecs) if combined_vecs else []

        n_ex = len(valid_exemplars)
        n_snap = len(snapshots)
        ex_pca = combined_pca[:n_ex]
        snap_pca = combined_pca[n_ex : n_ex + n_snap]
        sent_pca = combined_pca[n_ex + n_snap :]

        # De-overlap personal 3D nodes slightly if multiple snapshots/sentences sit literally on the same coordinate
        def disc_coords(txt: str, prev_txt: str = "") -> tuple[float, float, float, dict[str, Any]]:
            sem = analyze_korean_passage(txt, previous_text=prev_txt)
            dx = round((sem.specificity_score - 0.5) * 1.72, 4)
            dy = round((sem.openness_score - 0.5) * 1.72, 4)
            dz = round((sem.comparison_score - 0.5) * 1.72, 4)
            return dx, dy, dz, sem.to_dict()

        # Build exemplar reference nodes for the personal 3D space
        anchor_nodes: list[dict[str, Any]] = []
        cur_vec = snap_vecs[-1] if snap_vecs else None
        for ex, (px, py, pz) in zip(valid_exemplars, ex_pca):
            ana = ex.analysis or {}
            dx = round((float(ana.get("specificity_score", 0.5)) - 0.5) * 1.72, 4)
            dy = round((float(ana.get("openness_score", 0.5)) - 0.5) * 1.72, 4)
            dz = round((float(ana.get("comparison_score", 0.5)) - 0.5) * 1.72, 4)
            sim_to_cur = round(cosine_similarity(cur_vec, ex.vector), 3) if cur_vec else 0.0
            anchor_nodes.append(
                {
                    "node_id": f"anchor_{ex.entry_id}",
                    "entry_id": ex.entry_id,
                    "kind": ex.kind,
                    "label": ex.label,
                    "text": ex.text,
                    "note": ex.note,
                    "pca": [px, py, pz],
                    "discourse": [dx, dy, dz],
                    "pca_x": px,
                    "pca_y": py,
                    "pca_z": pz,
                    "discourse_x": dx,
                    "discourse_y": dy,
                    "discourse_z": dz,
                    "cosine_to_student": sim_to_cur,
                }
            )
        anchor_nodes.sort(key=lambda x: x["cosine_to_student"], reverse=True)

        # 2. Build chronological version trajectory nodes + step geometry
        version_nodes: list[dict[str, Any]] = []
        cumulative_path = 0.0
        raw_v_disc: list[tuple[float, float, float]] = []
        for idx, (snap, vec) in enumerate(zip(snapshots, snap_vecs)):
            prev_txt = snapshots[idx - 1]["text"] if idx > 0 else ""
            dx, dy, dz, sem_dict = disc_coords(snap["text"], prev_txt)
            raw_v_disc.append((dx, dy, dz))
            step_delta = 0.0
            if idx > 0:
                step_delta = round(1.0 - cosine_similarity(snap_vecs[idx - 1], vec), 3)
                cumulative_path += step_delta
            cos_init = round(cosine_similarity(snap_vecs[0], vec), 3) if snap_vecs else 1.0

            ev_type = snap["event_type"]
            if idx == 0:
                step_kind = "initial_seed"
                step_badge = "v1 초안 출발"
            elif ev_type in {"CONTENT_DELETED", "CONTENT_MOVED"}:
                step_kind = "structural_reorg"
                step_badge = f"구조 재배열 (Δ {step_delta:.2f})"
            elif step_delta < 0.075:
                step_kind = "surface_polish"
                step_badge = f"표면적 손질 (Δ {step_delta:.2f})"
            else:
                step_kind = "meaning_expansion"
                step_badge = f"의미 확장 (Δ {step_delta:.2f})"

            px, py, pz = snap_pca[idx] if idx < len(snap_pca) else (0.0, 0.0, 0.0)
            version_nodes.append(
                {
                    "node_id": f"ver_{idx + 1}",
                    "kind": "version_step",
                    "step_index": idx + 1,
                    "version": snap["version"],
                    "label": f"v{idx + 1}",
                    "event_type": ev_type,
                    "paper_region": snap["paper_region"],
                    "rationale": snap.get("rationale", ""),
                    "text": snap["text"],
                    "changed_content": snap["changed_content"],
                    "char_count": len(snap["text"]),
                    "step_delta": step_delta,
                    "step_shift_from_prev": step_delta,
                    "cosine_with_initial": cos_init,
                    "step_kind": step_kind,
                    "step_badge": step_badge,
                    "pca": [px, py, pz],
                    "discourse": [dx, dy, dz],
                    "pca_x": px,
                    "pca_y": py,
                    "pca_z": pz,
                    "discourse_x": dx,
                    "discourse_y": dy,
                    "discourse_z": dz,
                    "analysis": sem_dict,
                }
            )

        # Gently separate version nodes in 3D display if surface edits literally overlap
        if len(version_nodes) > 1:
            sep_disc = _deoverlap_3d(raw_v_disc, min_dist=0.19, iterations=25)
            sep_pca = _deoverlap_3d([tuple(v["pca"]) for v in version_nodes], min_dist=0.19, iterations=25)  # type: ignore[arg-type]
            for v_node, (dx, dy, dz), (px, py, pz) in zip(version_nodes, sep_disc, sep_pca):
                v_node["discourse"] = [dx, dy, dz]
                v_node["pca"] = [px, py, pz]
                v_node["discourse_x"], v_node["discourse_y"], v_node["discourse_z"] = dx, dy, dz
                v_node["pca_x"], v_node["pca_y"], v_node["pca_z"] = px, py, pz

        net_shift = (
            round(1.0 - cosine_similarity(snap_vecs[0], snap_vecs[-1]), 3)
            if len(snap_vecs) >= 2
            else 0.0
        )
        cumulative_path = round(cumulative_path, 3)
        if len(snap_vecs) >= 2 and cumulative_path > 0.008:
            progression_efficiency = round(min(1.0, net_shift / cumulative_path), 2)
        else:
            progression_efficiency = 1.0 if net_shift == 0.0 else 0.85
        looping_index = round(max(0.0, 1.0 - progression_efficiency), 2)

        # 3. Build sentence-by-sentence cohesion chain (S1 -> S2 -> ... -> SM)
        sentence_nodes: list[dict[str, Any]] = []
        sentence_transitions: list[dict[str, Any]] = []
        sentence_roles: list[str] = []
        redundancy_count = 0
        gap_count = 0

        raw_s_disc: list[tuple[float, float, float]] = []
        for idx, (sent, s_vec) in enumerate(zip(sentences, sent_vecs)):
            role_info = classify_sentence_role(sent)
            sentence_roles.append(role_info["role"])
            dx, dy, dz, sem_dict = disc_coords(sent)
            raw_s_disc.append((dx, dy, dz))
            px, py, pz = sent_pca[idx] if idx < len(sent_pca) else (0.0, 0.0, 0.0)
            sentence_nodes.append(
                {
                    "node_id": f"sent_{idx + 1}",
                    "kind": "sentence_unit",
                    "sentence_index": idx + 1,
                    "label": f"문장 {idx + 1}",
                    "text": sent,
                    "role": role_info["role"],
                    "role_label": role_info["label"],
                    "pca": [px, py, pz],
                    "discourse": [dx, dy, dz],
                    "pca_x": px,
                    "pca_y": py,
                    "pca_z": pz,
                    "discourse_x": dx,
                    "discourse_y": dy,
                    "discourse_z": dz,
                    "analysis": sem_dict,
                }
            )

        if len(sentence_nodes) > 1:
            sep_s_disc = _deoverlap_3d(raw_s_disc, min_dist=0.22, iterations=25)
            sep_s_pca = _deoverlap_3d([tuple(s["pca"]) for s in sentence_nodes], min_dist=0.22, iterations=25)  # type: ignore[arg-type]
            for s_node, (dx, dy, dz), (px, py, pz) in zip(sentence_nodes, sep_s_disc, sep_s_pca):
                s_node["discourse"] = [dx, dy, dz]
                s_node["pca"] = [px, py, pz]
                s_node["discourse_x"], s_node["discourse_y"], s_node["discourse_z"] = dx, dy, dz
                s_node["pca_x"], s_node["pca_y"], s_node["pca_z"] = px, py, pz

        for idx in range(len(sentences) - 1):
            sim = round(cosine_similarity(sent_vecs[idx], sent_vecs[idx + 1]), 3)
            r1 = sentence_nodes[idx]["role"]
            r2 = sentence_nodes[idx + 1]["role"]
            s1_txt = sentences[idx]
            s2_txt = sentences[idx + 1]

            has_adversative = any(k in s2_txt for k in ("하지만", "그러나", "그래도"))
            has_deictic = any(k in s2_txt for k in ("거기", "그곳", "그것"))
            same_vague_duration = (
                ("시간" in s1_txt and "시간" in s2_txt and any(k in s1_txt for k in ("긴", "길게")) and any(k in s2_txt for k in ("긴", "길게")))
                or ("충분히" in s1_txt and "충분히" in s2_txt)
            )
            has_order_gap = r2 == "order_contradiction" or (
                r1 == "order_contradiction" and any(k in s2_txt for k in ("의견", "들으면", "공정"))
            )

            if (
                sim >= 0.65
                or same_vague_duration
                or (r1 == r2 and r1 in {"intensifier_emphasis", "claim_conclusion"} and sim >= 0.14)
                or (r1 == "intensifier_emphasis" and "충분히" in s2_txt)
            ):
                t_type = "redundant_loop"
                t_label = "의미 중복 · 표층 다짐 반복"
                t_note = f"문장 {idx + 1}과 문장 {idx + 2}가 구체적 첫 행동 없이 '{sentence_nodes[idx]['role_label']}'에 머물며(유사도 {sim:.2f}) 같은 인상·다짐을 되풀이했습니다."
                redundancy_count += 1
            elif (
                has_order_gap
                or (has_adversative and r2 == "claim_conclusion" and r1 not in {"comparative_evidence", "counterpart_ack"})
                or (sim < 0.24 and (has_adversative or has_deictic))
            ):
                t_type = "cohesion_gap"
                t_label = "결정 순서 모순 · 징검다리 단절" if has_order_gap else "논리 징검다리 단절"
                t_note = (
                    f"문장 {idx + 1}→{idx + 2}에서 '먼저 결정하고 뒤에 의견을 듣는다'는 순서 모순이 생겨 독자가 이미 투표가 끝난 것으로 오해할 수 있습니다."
                    if has_order_gap
                    else f"문장 {idx + 1}에서 문장 {idx + 2}로 넘어갈 때 비교 기준이나 지시 대상이 생략되어(유사도 {sim:.2f}) 독자의 첫 행동이 흐려집니다."
                )
                gap_count += 1
            else:
                t_type = "productive_flow"
                t_label = "유기적 논증 확장"
                t_note = f"'{sentence_nodes[idx]['role_label']}'에서 '{sentence_nodes[idx + 1]['role_label']}'으로 역할이 분화되며(유사도 {sim:.2f}) 논증이 자연스럽게 전진합니다."

            sentence_transitions.append(
                {
                    "from_node_id": f"sent_{idx + 1}",
                    "to_node_id": f"sent_{idx + 2}",
                    "from_index": idx + 1,
                    "to_index": idx + 2,
                    "from_sentence": idx + 1,
                    "to_sentence": idx + 2,
                    "from_role_label": sentence_nodes[idx]["role_label"],
                    "to_role_label": sentence_nodes[idx + 1]["role_label"],
                    "cosine_similarity": sim,
                    "semantic_distance": round(1.0 - sim, 3),
                    "relation_type": t_type,
                    "transition_type": t_type,
                    "relation_badge": t_label,
                    "transition_label": t_label,
                    "pedagogical_note": t_note,
                    "diagnosis": t_note,
                }
            )

        mean_cohesion = (
            round(
                sum(t["cosine_similarity"] for t in sentence_transitions) / len(sentence_transitions),
                3,
            )
            if sentence_transitions
            else 0.0
        )

        # 4. Compute 5D Writing Style Fingerprint & Cognitive Persona
        cur_sem = analyze_korean_passage(
            cur_clean,
            previous_text=snapshots[0]["text"] if len(snapshots) >= 2 else "",
        )
        fingerprint = compute_5d_style_fingerprint(
            current_text=cur_clean,
            sentences=sentences,
            sentence_roles=sentence_roles,
            progression_efficiency=progression_efficiency,
            net_shift=net_shift,
            redundancy_count=redundancy_count,
        )
        persona_key = determine_student_persona(
            current_text=cur_clean,
            attitude=cur_sem.attitude,
            fingerprint=fingerprint,
            net_shift=net_shift,
            cumulative_path=cumulative_path,
            progression_efficiency=progression_efficiency,
            redundancy_count=redundancy_count,
            gap_count=gap_count,
        )
        persona_meta = PERSONA_CATALOG[persona_key]
        nearest_anchor = anchor_nodes[0] if anchor_nodes else None

        # 5. Run Vector Pedagogical Analyst AI (deterministic research-backed + optional live LLM)
        ai_report = await self._synthesize_student_ai_interpretation(
            student_code=student_code,
            current_text=cur_clean,
            snapshots=version_nodes,
            sentences=sentence_nodes,
            transitions=sentence_transitions,
            metrics={
                "version_count": len(version_nodes),
                "sentence_count": len(sentence_nodes),
                "char_count": len(cur_clean),
                "cumulative_path": cumulative_path,
                "net_shift": net_shift,
                "progression_efficiency": progression_efficiency,
                "looping_index": looping_index,
                "mean_local_cohesion": mean_cohesion,
                "redundancy_count": redundancy_count,
                "gap_count": gap_count,
                "role_diversity": len(set(sentence_roles)),
            },
            fingerprint=fingerprint,
            persona_key=persona_key,
            persona_meta=persona_meta,
            nearest_anchor=nearest_anchor,
            cur_sem=cur_sem.to_dict(),
            triage_group=triage_group,
            use_live_llm=use_live_llm,
        )

        return {
            "session_id": session_id,
            "student_id": student_id,
            "student_code": student_code,
            "display_label": display_label,
            "triage_group": triage_group,
            "provider": provider,
            "persona": {
                "key": persona_key,
                **persona_meta,
            },
            "fingerprint_5d": fingerprint,
            "fingerprint_labels": FINGERPRINT_LABELS,
            "trajectory_metrics": {
                "version_count": len(version_nodes),
                "sentence_count": len(sentence_nodes),
                "char_count": len(cur_clean),
                "cumulative_path": cumulative_path,
                "net_shift": net_shift,
                "progression_efficiency": progression_efficiency,
                "looping_index": looping_index,
                "mean_local_cohesion": mean_cohesion,
                "redundancy_count": redundancy_count,
                "gap_count": gap_count,
                "role_diversity": len(set(sentence_roles)),
                "nearest_anchor": {
                    "node_id": nearest_anchor["node_id"],
                    "label": nearest_anchor["label"],
                    "kind": nearest_anchor["kind"],
                    "cosine_similarity": nearest_anchor["cosine_to_student"],
                }
                if nearest_anchor
                else None,
            },
            "version_nodes": version_nodes,
            "sentence_nodes": sentence_nodes,
            "sentence_transitions": sentence_transitions,
            "anchor_nodes": anchor_nodes,
            "ai_interpretation": ai_report,
            "pedagogical_framework": PEDAGOGICAL_VECTOR_FRAMEWORK,
        }

    async def _synthesize_student_ai_interpretation(
        self,
        student_code: str,
        current_text: str,
        snapshots: list[dict[str, Any]],
        sentences: list[dict[str, Any]],
        transitions: list[dict[str, Any]],
        metrics: dict[str, Any],
        fingerprint: dict[str, float],
        persona_key: PersonaKey,
        persona_meta: dict[str, str],
        nearest_anchor: dict[str, Any] | None,
        cur_sem: dict[str, Any],
        triage_group: str,
        use_live_llm: bool = False,
    ) -> dict[str, Any]:
        v_cnt = metrics["version_count"]
        s_cnt = metrics["sentence_count"]
        ch_cnt = metrics["char_count"]
        cum_l = metrics["cumulative_path"]
        net_d = metrics["net_shift"]
        eff_pct = int(round(metrics["progression_efficiency"] * 100))
        red_cnt = metrics["redundancy_count"]
        gap_cnt = metrics["gap_count"]
        anchor_lbl = nearest_anchor["label"] if nearest_anchor else "기준 문단"
        anchor_sim = nearest_anchor["cosine_to_student"] if nearest_anchor else 0.0
        anchor_is_cx = bool(nearest_anchor and nearest_anchor["kind"] == "counter_example")

        # Construct precise, non-generic explanation grounded in this student's exact numbers
        if persona_key == "surface_looper":
            headline = (
                f"{v_cnt}단계 고쳐쓰기·{s_cnt}문장({ch_cnt}자) 분량이지만, "
                f"벡터 전진 효율이 {eff_pct}%(순 이동 Δ {net_d:.2f} / 총 이동 {cum_l:.2f})에 그쳐 '표면적 맴돌기'가 확인됩니다."
            )
            what_text_alone_misses = (
                f"글자 수({ch_cnt}자)와 수정 횟수({max(1, v_cnt - 1)}회)만 보면 스스로 활발히 퇴고하는 학생처럼 보입니다. "
                "단순 OCR이나 분량 지표로는 이 학생이 도움을 필요로 한다는 사실을 놓치기 쉽습니다."
            )
            what_vector_reveals = (
                f"버전별 벡터가 좁은 반경 안에서 맴돌고(전진 효율 {eff_pct}%), "
                + (
                    f"문장 간 중복 구간({red_cnt}곳)에서 같은 감상·강조 표현만 반복되었습니다. "
                    if red_cnt > 0
                    else "어휘 손질 뒤에도 핵심 주어·구체 장면 축 좌표가 거의 변하지 않았습니다. "
                )
                + f"기준점 중 '{anchor_lbl}'(유사도 {anchor_sim:.2f}) 인근에 머물러 있습니다."
            )
            prescription = (
                f"자동 AI 질문을 추가로 보내면 또다시 부사만 바꿀 가능성이 높습니다. "
                f"교사가 자리로 다가가 2분 면담으로 실제 장면을 먼저 말하게 한 뒤 종이에 옮기도록 지도하세요: “{cur_sem.get('teacher_question', '')}”"
            )
        elif persona_key == "intuitive_overclaimer":
            headline = (
                f"{s_cnt}문장({ch_cnt}자)으로 주장이 또렷하나, 오개념 반례('{anchor_lbl}')와의 벡터 유사도가 "
                f"{anchor_sim:.2f}로 높고 검증 개방성 지문({int(fingerprint['epistemic_openness'] * 100)}%)이 낮습니다."
            )
            what_text_alone_misses = (
                "관찰표 수치('열두 명')를 정확히 인용했고 문장 완결성도 높아 겉보기에는 잘 쓴 제안문처럼 읽힙니다."
            )
            what_vector_reveals = (
                f"문장 끝 양태(Modality) 벡터가 단정 축으로 크게 기울어 반례 앵커('{anchor_lbl}', cos {anchor_sim:.2f})와 밀착해 있습니다. "
                "관찰 인원을 시설 수용량으로 과잉 일반화한 논리 구조임이 벡터 위치로 드러납니다."
            )
            prescription = (
                f"점수를 깎는 대신 '관찰 검증 · 신중 유보형' 짝(예: 17번·09번)과 문장 끝 어미를 나란히 비교하게 하고, "
                f"다음 발문으로 범위를 점검하세요: “{cur_sem.get('teacher_question', '')}”"
            )
        elif persona_key == "claim_jumper":
            headline = (
                f"문장 체인에서 논리 징검다리 단절({gap_cnt}곳)이 감지되어, 관찰 사실에서 곧바로 결론·지시어로 건너뛰는 패턴입니다."
            )
            what_text_alone_misses = (
                f"{s_cnt}문장이 자연스럽게 이어져 보여도 학생회 독자가 읽을 때 '왜 그 장소가 먼저인지' 혹은 '거기가 어디인지' 알 수 없는 빈틈이 숨어 있습니다."
            )
            what_vector_reveals = (
                "문장별 벡터 체인(S1→S2→…)을 추적하면 관찰 문장과 결론 문장 사이에 있어야 할 '두 장소 체류 시간 비교' 벡터 영역이 비어 있습니다. "
                + (
                    f"다만 누적 이동거리({cum_l:.2f})가 잡혀 있어 다른 줄로 문장을 옮겨 적는 과정일 가능성도 함께 열려 있습니다."
                    if cum_l >= 0.08
                    else "아직 초안 구상 단계에서 중간 이유 문장을 종이에 꺼내지 못한 상태입니다."
                )
            )
            prescription = (
                f"학생이 지운 문장을 다른 줄에 옮겨 적고 있는지 먼저 살핀 뒤, 멈춘 상태라면 두 문장 사이에 들어갈 비교 징검다리를 질문하세요: “{cur_sem.get('teacher_question', '')}”"
            )
        elif persona_key == "empirical_verifier":
            headline = (
                f"관찰 근거 활용({int(fingerprint['empirical_grounding'] * 100)}%)과 검증 개방성({int(fingerprint['epistemic_openness'] * 100)}%)이 모두 높은 '관찰 검증형' 논증 궤적입니다."
            )
            what_text_alone_misses = (
                "'확인해야 한다'는 유보적 표현만 얼핏 보면 주장이 약한 것처럼 오해할 수 있으나, 제안문에서는 오히려 신뢰도를 높이는 핵심 자질입니다."
            )
            what_vector_reveals = (
                f"초안에서 최종본으로 갈수록 모범 예시('{anchor_lbl}', 유사도 {anchor_sim:.2f}) 방향으로 벡터가 일관되게 전진(효율 {eff_pct}%, 순 도약 Δ {net_d:.2f})하며, "
                f"{s_cnt}개 문장이 서로 다른 담화 역할({metrics['role_diversity']}종)을 분담해 중복 없이 맞물려 있습니다."
            )
            prescription = (
                "작성 흐름을 방해하지 않도록 자동 알림을 억제하고, 동료 읽기 단계에서 단정형 서술 학생과 짝지어 회의록 기록 방식을 함께 토의하게 하세요."
            )
        elif persona_key == "knowledge_transformer":
            headline = (
                f"반대 장소 조건 인정부터 우선 기준 도출까지 순 의미 도약(Δ {net_d:.2f}, 전진 효율 {eff_pct}%)이 뚜렷한 '지식 변환형' 퇴고입니다."
            )
            what_text_alone_misses = (
                "단순 첨삭 도구는 문법·맞춤법만 보지만, 이 학생의 핵심 성장은 문장 순서를 재배열해 반대편 근거('3분 이동' 등)를 자기 논증 안으로 통합한 데 있습니다."
            )
            what_vector_reveals = (
                f"버전 궤적이 단일 장소 주장에서 3D 비교·견주기 축(Z+) 상단으로 크게 도약(Δ {net_d:.2f})했고, "
                f"문장 간 평균 응집도({metrics['mean_local_cohesion']:.2f})가 과잉 중복 없이 유기적으로 이어집니다."
            )
            prescription = (
                "개입 없이 자율 퇴고를 보호하고, 결론 선행형이나 다른 우선 기준(기회 균등 ↔ 노출 시급성)을 가진 동료와 상호 읽기 파트너로 배치하세요."
            )
        else:  # scene_narrator
            headline = (
                f"현장 장면 구체성({int(fingerprint['scene_specificity'] * 100)}%)이 돋보이며 초안 대비 의미 도약(Δ {net_d:.2f})으로 독자 공감력을 확보했습니다."
            )
            what_text_alone_misses = (
                "수치 비교가 적다고 낮게 평가하기 쉬우나, 실제 공간 이용 장면('땀을 닦으며', '돌려 쓴다' 등)을 구체화해 제안의 실효성을 설득하는 강점이 있습니다."
            )
            what_vector_reveals = (
                f"버전이 진행될수록 추상적 바람에서 구체 장면 축(X+)으로 벡터가 선명히 이동(전진 효율 {eff_pct}%)했고, "
                f"'{anchor_lbl}'(유사도 {anchor_sim:.2f})과 가까운 실천적 논증 영역에 자리 잡았습니다."
            )
            prescription = (
                "현재 강점인 현장 묘사를 살려 둔 채, 수치 비교형·검증형 짝과 글을 나누어 읽으며 반대 장소를 고른 독자의 질문까지 한 줄 덧붙이도록 확장하세요."
            )

        base_report: dict[str, Any] = {
            "engine": "vector_pedagogical_interpreter_v2",
            "used_live_llm": False,
            "headline": headline,
            "what_text_alone_misses": what_text_alone_misses,
            "what_vector_reveals": what_vector_reveals,
            "educational_theory": persona_meta["theory"],
            "pedagogical_prescription": prescription,
            "complementary_peer_style": persona_meta["complementary_style"],
            "anchor_warning": anchor_is_cx,
        }

        if not use_live_llm or not self.settings.has_openai_api_key:
            return base_report

        cache_key = hashlib.sha256(
            f"{student_code}:{current_text}:{net_d}:{eff_pct}".encode("utf-8")
        ).hexdigest()[:24]
        if cache_key in self._ai_cache:
            return self._ai_cache[cache_key]

        try:
            live = await self._call_openai_vector_interpreter(
                student_code=student_code,
                current_text=current_text,
                snapshots=snapshots,
                transitions=transitions,
                metrics=metrics,
                fingerprint=fingerprint,
                persona_meta=persona_meta,
                nearest_anchor=nearest_anchor,
                fallback=base_report,
            )
            self._ai_cache[cache_key] = live
            return live
        except Exception as exc:
            logger.warning("Live OpenAI vector interpretation fell back cleanly: %s", type(exc).__name__)
            return base_report

    async def _call_openai_vector_interpreter(
        self,
        student_code: str,
        current_text: str,
        snapshots: list[dict[str, Any]],
        transitions: list[dict[str, Any]],
        metrics: dict[str, Any],
        fingerprint: dict[str, float],
        persona_meta: dict[str, str],
        nearest_anchor: dict[str, Any] | None,
        fallback: dict[str, Any],
    ) -> dict[str, Any]:
        schema = {
            "type": "object",
            "additionalProperties": False,
            "required": [
                "headline",
                "what_text_alone_misses",
                "what_vector_reveals",
                "pedagogical_prescription",
            ],
            "properties": {
                "headline": {"type": "string"},
                "what_text_alone_misses": {"type": "string"},
                "what_vector_reveals": {"type": "string"},
                "pedagogical_prescription": {"type": "string"},
            },
        }
        telemetry_summary = {
            "student_code": student_code,
            "persona": persona_meta["label"],
            "theory": persona_meta["theory"],
            "trajectory_metrics": metrics,
            "fingerprint_5d": fingerprint,
            "nearest_anchor": nearest_anchor,
            "version_history": [
                {"v": s["label"], "event": s["event_type"], "delta": s["step_delta"], "text": s["text"]}
                for s in snapshots
            ],
            "sentence_transitions": transitions,
            "current_text": current_text,
        }
        payload = {
            "model": self.settings.openai_model,
            "store": False,
            "input": [
                {
                    "role": "developer",
                    "content": (
                        "당신은 국어 글쓰기 교육학 및 학습분석학(Writing Analytics) 전문 AI입니다. "
                        "학생의 지능이나 감정을 추측하지 말고, 오직 제공된 '시계열 의미 벡터 궤적 지표(순 이동 Δ, 전진 효율, 문장 간 응집도, 5차원 스타일 지문, 반례 유사도)'와 "
                        "실제 문장 변화를 근거로 교사에게 1) 한 줄 핵심 진단(headline), 2) 글자수·단순 텍스트만 볼 때 놓치는 착시(what_text_alone_misses), "
                        "3) 벡터 궤적과 문장 응집성이 밝혀낸 사고 특징(what_vector_reveals), 4) 구체적 지도 처방(pedagogical_prescription)을 한국어로 간결하고 명확하게 작성하세요. "
                        "코사인 유사도를 점수로 해석하지 마세요."
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(telemetry_summary, ensure_ascii=False),
                },
            ],
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "vector_pedagogical_interpretation",
                    "strict": True,
                    "schema": schema,
                }
            },
        }
        url = f"{self.settings.openai_base_url.rstrip('/')}/responses"
        headers = {
            "Authorization": f"Bearer {self.settings.openai_api_key.strip()}",
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=22.0) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()

        out_txt = ""
        for item in data.get("output", []):
            for c in item.get("content", []):
                if c.get("type") in {"output_text", "text"} and c.get("text"):
                    out_txt += c["text"]
        parsed = json.loads(out_txt)
        return {
            **fallback,
            "engine": f"openai_live ({self.settings.openai_model})",
            "used_live_llm": True,
            "headline": parsed.get("headline") or fallback["headline"],
            "what_text_alone_misses": parsed.get("what_text_alone_misses") or fallback["what_text_alone_misses"],
            "what_vector_reveals": parsed.get("what_vector_reveals") or fallback["what_vector_reveals"],
            "pedagogical_prescription": parsed.get("pedagogical_prescription") or fallback["pedagogical_prescription"],
        }

    def summarize_classroom_personas(
        self,
        profiles: list[dict[str, Any]],
    ) -> dict[str, Any]:
        counts: dict[str, dict[str, Any]] = {}
        for key, meta in PERSONA_CATALOG.items():
            counts[key] = {
                "persona_key": key,
                "label": meta["label"],
                "short_label": meta["short_label"],
                "theory": meta["theory"],
                "description": meta["description"],
                "count": 0,
                "student_codes": [],
            }
        total_versions = 0
        total_sentences = 0
        surface_illusion_codes: list[str] = []
        cohesion_gap_codes: list[str] = []

        for prof in profiles:
            pk = prof["persona"]["key"]
            if pk in counts:
                counts[pk]["count"] += 1
                counts[pk]["student_codes"].append(prof["student_code"])
            m = prof["trajectory_metrics"]
            total_versions += int(m["version_count"])
            total_sentences += int(m["sentence_count"])
            if pk == "surface_looper":
                surface_illusion_codes.append(prof["student_code"])
            if int(m["gap_count"]) > 0:
                cohesion_gap_codes.append(prof["student_code"])

        n = max(1, len(profiles))
        return {
            "total_students": len(profiles),
            "avg_versions_per_student": round(total_versions / n, 1),
            "avg_sentences_per_student": round(total_sentences / n, 1),
            "total_embedded_units": total_versions + total_sentences + 6,
            "surface_illusion_students": surface_illusion_codes,
            "cohesion_gap_students": cohesion_gap_codes,
            "persona_distribution": [v for v in counts.values() if v["count"] > 0],
            "pedagogical_framework": PEDAGOGICAL_VECTOR_FRAMEWORK,
        }
