from __future__ import annotations

import hashlib
import logging
import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

import httpx

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)

InputType = Literal["document", "query"]

# Default teacher-reviewed exemplars & counter-examples for the 90-min Korean writing lesson plan
# (폭염에 대비할 그늘막 하나, 가장 많은 표를 얻은 곳에 놓을까? / 내 글만 읽고도 학생회가 무엇을 먼저 할지 알 수 있을까?)
DEFAULT_EXEMPLAR_CORPUS: list[dict[str, Any]] = [
    {
        "id": "ex_obs_public_criterion",
        "kind": "exemplar",
        "label": "예시 · 관찰 사실과 공개 제안 기준 연결",
        "text": "낮 12시 30분 관찰표에서 급식실 앞 처음 열두 명은 3분 안에 들어갔지만 운동장 옆 벤치 네 명은 10분 내내 볕을 받았다. 경남교육청 제안처럼 햇볕이 드는 정도를 기준으로 삼아 벤치를 먼저 살펴야 한다.",
        "focus_dimension": "사실과 까닭 · 관찰 근거",
        "note": "관찰표의 시간·인원 차이와 경남교육청 공개 제안(햇볕 정도) 기준을 연결해 한 곳을 먼저 살필 까닭을 분명히 밝혔습니다.",
    },
    {
        "id": "ex_procedure_sequence",
        "kind": "exemplar",
        "label": "예시 · 투표 전 의견 수렴·첫 행동 명료화",
        "text": "울산교육청 제안처럼 학생회는 투표하기 전에 벤치 이용 학생과 급식실 이용 학생의 의견을 먼저 모아 게시판에 공개하고, 전교생이 읽은 뒤에 투표를 진행해야 한다.",
        "focus_dimension": "독자 첫 행동 · 결정 순서",
        "note": "누구의 의견을 언제 듣고 무엇을 먼저 할지('의견 공개 → 읽기 → 투표') 순서를 밝혀 독자가 첫 행동을 오해 없이 읽습니다.",
    },
    {
        "id": "ex_verifiable_scope",
        "kind": "exemplar",
        "label": "예시 · 관찰 범위 구분과 추가 확인 제안",
        "text": "급식실 앞에 처음 열두 명이 줄을 섰지만 그늘막 하나에 열두 명이 다 들어갈지는 줄 길이와 그림자 폭을 직접 재어 확인한 뒤 결정해야 한다.",
        "focus_dimension": "사실과 까닭 · 관찰 근거",
        "note": "관찰표에서 확인한 인원과 추가로 측정해야 할 수용 범위를 문장 끝 어미에서 정확히 구분했습니다.",
    },
    {
        "id": "cx_subject_order_error",
        "kind": "counter_example",
        "label": "반례 · 사람·자리 혼동과 결정 순서 모순",
        "text": "급식실 앞에는 처음 열두 명이 10분 내내 그대로 서 있었으므로 투표로 급식실 앞을 먼저 결정하고, 그 뒤에 벤치 쪽 다른 의견도 들어 보자.",
        "focus_dimension": "독자 첫 행동 · 결정 순서",
        "note": "'처음 12명'(3분 이동)을 10분 내내 서 있었다고 혼동했고, '먼저 결정하고 뒤에 의견 듣기'로 순서가 모순되어 독자가 투표가 끝난 줄 오해합니다.",
    },
    {
        "id": "cx_overclaim_vote_only",
        "kind": "counter_example",
        "label": "반례 · 득표수·수용량 단정과 소수 의견 배제",
        "text": "예비투표 표가 많고 인원도 열두 명이니 추가 조사 없이 급식실 앞에 바로 설치하면 열두 명이 전부 그늘에 들어가 확실하게 해결된다.",
        "focus_dimension": "다른 의견 · 규칙과 절차",
        "note": "득표수와 관찰 인원만으로 수용량을 단정하고, 10분 내내 볕에 남은 벤치 네 명의 걱정을 살필 절차를 생략했습니다.",
    },
    {
        "id": "cx_vague_intensifier",
        "kind": "counter_example",
        "label": "반례 · 정도 부사·막연한 다짐만 반복",
        "text": "운동장 옆 벤치의 10분은 아주 긴 시간이다. 학생회는 다른 의견을 정말 충분히 듣자. 그래서 거기에 그늘막을 먼저 설치해야 한다.",
        "focus_dimension": "표현 구체화 · 의미 퇴고",
        "note": "'아주 긴 시간'·'정말 충분히 듣자'·'거기'처럼 표층 표현만 반복해, 누구의 의견을 언제 듣고 어디에 설치할지 독자가 알 수 없습니다.",
    },
]

# Semantic concept groups for deterministic Korean discourse + subword embedding (aligned to 90-min lesson plan)
_CONCEPT_GROUPS: list[tuple[str, list[str], float]] = [
    ("shade_heat", ["그늘", "볕", "햇볕", "더위", "폭염", "땀", "그늘막", "차양", "직사광선"], 1.35),
    ("bench_place", ["벤치", "운동장", "앉아", "쉬는", "휴식", "다섯 명", "네 명"], 1.25),
    ("cafeteria_place", ["급식실", "줄", "대기", "입구", "점심", "배식"], 1.25),
    ("public_proposal", ["울산교육청", "경남교육청", "공개 제안", "이용 빈도", "햇볕이 드는 정도", "교직원", "학부모"], 1.45),
    ("headcount_metric", ["열두 명", "12명", "네 명", "4명", "다섯 명", "인원", "전교생"], 1.3),
    ("duration_metric", ["10분", "3분", "12시 30분", "오래", "내내", "사흘", "일주일", "시간"], 1.35),
    ("capacity_fit", ["들어간다", "들어갈지", "들어갈 수", "수용", "넓이", "그림자 폭", "전부", "다 들어"], 1.45),
    ("rotation_use", ["돌려 쓴다", "돌려", "순서대로", "새로 온 학생", "다시 줄", "이용 빈도", "나눠"], 1.4),
    ("fairness_frame", ["공평", "기회", "우선", "먼저", "기준", "소수", "민주주의", "필요"], 1.4),
    ("exposure_frame", ["노출", "피하지", "계속 볕", "오래 머문", "남았다", "남은", "건강"], 1.35),
    ("democratic_procedure", ["투표하기 전에", "읽은 뒤에", "먼저 모아", "게시판", "공개", "청문회", "설문", "인터뷰", "기준표", "절차", "규칙"], 1.55),
    ("contrast_connective", ["하지만", "그러나", "반면", "물론", "맞지만", "들어갔지만", "걱정도", "불편함도"], 1.3),
    ("causal_connective", ["때문에", "까닭", "이유", "따라서", "그러므로", "그래서"], 1.2),
    ("assertive_modality", ["전부", "무조건", "확실하게", "추가 조사 없이", "즉시 설치", "바로 설치", "필요 없이"], 1.5),
    ("tentative_modality", ["확인해야", "들어갈지는", "재어", "측정", "실측", "살피", "검토"], 1.5),
    ("intensifier_vague", ["아주 긴", "정말 긴", "너무 긴", "참 긴", "충분히 듣자", "충분히 들어야", "충분히 들은"], 1.45),
    ("order_contradiction", ["먼저 결정하고", "결정하고", "그 뒤에", "나중에", "처음 열두 명이 10분"], 1.55),
    ("ambiguous_deixis", ["거기", "그곳", "그거"], 1.35),
    ("vote_rule", ["다수결", "투표", "득표수", "예비투표", "표 수", "표가 많"], 1.4),
    ("need_vs_want", ["요구", "필요", "절충안", "보완책", "처마", "파라솔"], 1.3),
]


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def split_sentences(text: str) -> list[str]:
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if not cleaned:
        return []
    if re.search(r"[.?!]", cleaned):
        parts = re.split(r"(?<=[.?!])\s+", cleaned)
    else:
        parts = re.split(r"(?<!보)(?<!마)(?<!바)(?<=[다요])\s+", cleaned)
    return [p.strip() for p in parts if p.strip()]


def extract_public_excerpt(text: str, max_sentences: int = 3) -> str:
    """Privacy guard for peer matching: only 2-3 sentences are shared."""
    sents = split_sentences(text)
    if not sents:
        return ""
    return " ".join(sents[:max_sentences])[:240]


@dataclass
class PassageSemanticAnalysis:
    attitude: str
    attitude_label: str
    ending_marker: str
    target_place: str
    criterion: str
    focus_dimension: str
    acknowledges_counterpart: bool
    reader_perception: str
    teacher_question: str
    specificity_score: float
    comparison_score: float
    openness_score: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "attitude": self.attitude,
            "attitude_label": self.attitude_label,
            "ending_marker": self.ending_marker,
            "target_place": self.target_place,
            "criterion": self.criterion,
            "focus_dimension": self.focus_dimension,
            "acknowledges_counterpart": self.acknowledges_counterpart,
            "reader_perception": self.reader_perception,
            "teacher_question": self.teacher_question,
            "specificity_score": round(self.specificity_score, 2),
            "comparison_score": round(self.comparison_score, 2),
            "openness_score": round(self.openness_score, 2),
        }


def analyze_korean_passage(text: str, previous_text: str = "") -> PassageSemanticAnalysis:
    t = (text or "").strip()
    prev = (previous_text or "").strip()

    # Target place detection
    has_bench = any(k in t for k in ("벤치", "운동장", "앉아", "쉬는"))
    has_cafe = any(k in t for k in ("급식실", "대기", "줄"))
    if has_bench and has_cafe:
        target_place = "급식실 앞 ↔ 운동장 벤치 비교"
    elif has_bench:
        target_place = "운동장 벤치"
    elif has_cafe:
        target_place = "급식실 앞 대기 공간"
    else:
        target_place = "학교 공간 일반"

    # Priority criterion detection (aligned with 90-min Korean+Social Studies lesson plan)
    if any(k in t for k in ("돌려 쓴다", "돌려", "기회를 나눠", "기회", "순서대로", "여러 사람")):
        criterion = "기회 균등 · 순환 이용"
    elif any(k in t for k in ("10분 내내", "오래 노출", "오래 머문", "볕을 받", "계속 볕", "피하지 못", "햇볕이 드는 정도")):
        criterion = "햇볕 노출 · 시급성"
    elif any(k in t for k in ("투표하기 전에", "의견을 먼저", "의견을 읽은 뒤에", "기준표", "절차", "청문회")):
        criterion = "투표 전 의견 수렴 · 절차"
    elif any(k in t for k in ("편안히 쉬", "휴식", "쉬어야", "지친", "건강", "피해")):
        criterion = "건강·휴식 필요"
    elif any(k in t for k in ("열두 명", "12명", "사람이 더 많", "인원", "득표", "표 수", "표가 많")):
        criterion = "이용 인원 · 다수 득표"
    elif any(k in t for k in ("긴 시간", "10분")):
        criterion = "체류 시간"
    else:
        criterion = "선택 기준 구체화 전"

    # Counterpart acknowledgement & democratic procedure signals
    acknowledges_counterpart = bool(
        (has_bench and has_cafe and any(k in t for k in ("3분", "금방", "맞다", "물론", "들어갔지만", "반면", "걱정", "불편함도")))
        or any(k in t for k in ("맞다", "물론", "인정", "들어갔지만", "반대편", "다른 의견"))
    )
    has_clear_procedure = any(
        k in t
        for k in (
            "투표하기 전에",
            "의견을 읽은 뒤에",
            "먼저 모아",
            "먼저 조사",
            "먼저 공개",
            "게시판에",
            "실측",
            "재어 확인",
            "기준표",
            "청문회",
            "인터뷰",
            "사흘 동안",
        )
    )
    has_public_proposal = any(k in t for k in ("울산교육청", "경남교육청", "공개 제안", "이용 빈도", "햇볕이 드는 정도"))

    # Attitude & reader perception rules (aligned with Pages 1, 2, 4 of the 90-min lesson plan)
    has_tentative = any(
        k in t for k in ("들어갈지는", "확인해야", "재 보", "재어", "살펴야", "알아봐야", "검토해야", "측정한 뒤")
    )
    has_order_contradiction = bool(
        ("먼저 결정하고" in t or ("결정하고" in t and any(k in t for k in ("뒤에", "나중에", "그 뒤"))))
        and not any(k in t for k in ("투표하기 전에", "의견을 읽은 뒤에", "먼저 모아"))
    )
    has_subject_mix = bool(
        re.search(r"처음\s*(열두|12)\s*명[^.]{0,18}(10분\s*내내|그대로\s*서|계속\s*서|계속\s*있)", t)
    )
    has_overclaim = (
        any(k in t for k in ("전부 그늘에 들어간다", "전부 들어간다", "모두 들어간다", "추가 조사 없이", "바로 설치", "확실하게 해결"))
        and not has_tentative
    )
    has_rotation = any(k in t for k in ("돌려 쓴다", "순서대로", "번갈아", "새로 온 학생"))
    has_deictic_ambiguity = ("거기" in t or "그곳" in t) and not (has_bench and has_cafe)
    has_preference_tail = bool(
        (
            re.search(r"(하지만|그래도)[^.]{0,24}(좋다|낫다|먼저 설치하자|먼저 놓자)\.?$", t)
            or ("하지만" in t and ("벤치가 좋다" in t or "벤치가 더 좋다" in t))
        )
        and not ("10분 내내" in t and "3분" in t)
    )
    has_vague_pledge = (
        any(k in t for k in ("아주 긴 시간", "정말 긴 시간", "충분히 듣자", "충분히 들어야", "정말 충분히"))
        and not has_clear_procedure
    )
    has_intensifier_edit = bool(
        (
            prev
            and any(adv in t and adv not in prev for adv in ("아주", "정말", "매우", "충분히"))
            and not has_clear_procedure
            and not any(scene in t for scene in ("볕을 받", "땀", "그늘막", "피하지"))
        )
        or has_vague_pledge
    )
    has_grounded_comparison = bool(
        ("3분" in t and "10분" in t and (has_clear_procedure or acknowledges_counterpart))
        or (has_bench and has_cafe and any(k in t for k in ("들어갔지만", "반면", "달리")) and any(k in t for k in ("볕", "남았", "머문", "공개")))
    )

    if has_overclaim:
        attitude = "assertive"
        attitude_label = "득표수·수용량 단정 (근거 범위 점검)"
        ending_marker = "전부 들어간다 / 추가 조사 없이" if "전부" in t else "바로 설치 단정"
        focus_dimension = "사실과 까닭 · 관찰 근거"
        reader_perception = "예비투표 표 수나 관찰 인원만으로 수용량과 결정을 단정해, 벤치 네 명의 불편을 살필 절차가 빠진 글로 읽힙니다."
        teacher_question = "관찰표의 열두 명은 3분 안에 들어갔는데, 표 수만으로 바로 정하면 10분 내내 남은 네 명의 불편은 어디에 드러날까?"
    elif has_order_contradiction or has_subject_mix:
        attitude = "referent_mixed"
        attitude_label = "결정 순서 모순 · 사람/자리 혼동"
        ending_marker = "먼저 결정하고 / 처음 12명"
        focus_dimension = "독자 첫 행동 · 결정 순서"
        reader_perception = "'먼저 결정하고' 때문에 학생회가 이미 투표를 끝낸 뒤 형식적으로 의견을 듣는 것처럼 읽히며, 처음 열두 명이 10분 내내 서 있던 것으로 혼동됩니다."
        teacher_question = "먼저 결정하면 뒤에 들은 의견으로 무엇을 바꿀 수 있지요? 또 관찰표에서 3분 뒤에도 같은 열두 명이 서 있었을까요?"
    elif has_deictic_ambiguity:
        attitude = "ambiguous_reference"
        attitude_label = "장소·주체 공백 ('거기')"
        ending_marker = "거기" if "거기" in t else "그곳"
        focus_dimension = "표현 구체화 · 의미 퇴고"
        reader_perception = "'거기'가 급식실 앞인지 벤치인지, 누가 의견을 모을지 독자가 바로 특정하기 어렵습니다."
        teacher_question = "'거기' 자리에 두 장소 이름을 직접 넣어 읽으면 학생회가 어느 곳부터 살피게 될까?"
    elif has_preference_tail:
        attitude = "preference_only"
        attitude_label = "비교·절차 징검다리 생략"
        ending_marker = "하지만 벤치가 좋다" if "하지만" in t else "비교 근거 생략"
        focus_dimension = "다른 의견 · 규칙과 절차"
        reader_perception = "'하지만' 뒤에 두 장소의 시간 비교나 학생회가 먼저 할 행동이 빠져 개인 선호처럼 읽힙니다."
        teacher_question = "3분 안에 들어간 열두 명과 10분 내내 남은 네 명을 나란히 두고, 학생회가 먼저 할 행동을 한 문장으로 이어 볼까?"
    elif has_intensifier_edit or ("긴 시간이다" in t and not has_clear_procedure):
        attitude = "intensifier_without_scene"
        attitude_label = "표층 강조 · 막연한 다짐"
        ending_marker = "아주 긴 시간 / 충분히 듣자"
        focus_dimension = "표현 구체화 · 의미 퇴고"
        reader_perception = "'아주'·'충분히' 같은 강조어만 늘어났을 뿐, 학생회가 누구의 의견을 언제 듣고 무엇을 먼저 할지 독자가 알기 어렵습니다."
        teacher_question = "'아주'와 '충분히'를 가려도 10분인 건 같네. 누구의 말을 투표 전에 어떻게 듣자는 뜻이었니?"
    elif has_tentative:
        attitude = "tentative_verifiable"
        attitude_label = "관찰 범위 검증 · 실측 유보"
        ending_marker = "들어갈지는 확인해야 한다" if "들어갈지는" in t else "재어 확인한 뒤"
        focus_dimension = "사실과 까닭 · 관찰 근거"
        reader_perception = "관찰표로 확인된 사실과 직접 재어 확인해야 할 수용 범위를 문장 끝에서 정확히 구분한 신중한 제안입니다."
        teacher_question = "학생회가 실제 설치 전에 무엇을 먼저 재어 공개하면 좋을지 첫 행동 순서를 함께 확인해 볼까?"
    elif has_grounded_comparison:
        attitude = "comparative_grounded"
        attitude_label = "다른 의견 반영 · 첫 행동 명료화"
        ending_marker = "의견을 읽은 뒤에 투표 / 3분↔10분"
        focus_dimension = "독자 첫 행동 · 결정 순서" if has_clear_procedure else "다른 의견 · 규칙과 절차"
        reader_perception = "관찰표의 두 장소 차이와 반대편 걱정을 함께 인정하고, 학생회가 투표 전에 먼저 할 행동을 분명한 순서로 제시했습니다."
        teacher_question = "짝이 네 글을 읽고 학생회의 첫 행동을 그대로 짚어 냈구나. 어떤 표현이 순서를 잘 보여 주었니?"
    elif has_rotation:
        attitude = "concrete_operational"
        attitude_label = "관찰 장면 · 공개 제안 연결"
        ending_marker = "돌려 쓴다 / 새로 온 학생"
        focus_dimension = "사실과 까닭 · 관찰 근거"
        reader_perception = "새로 온 학생이 같은 자리를 차례로 돌려 쓰는 실제 장면과 공개 제안 기준이 생생하게 그려집니다."
        teacher_question = "'차례로 돌려 쓴다'는 장면을 읽은 독자가 어떤 기준을 떠올릴지 짝과 나누어 볼까?"
    else:
        attitude = "developing"
        attitude_label = "관찰 근거 · 첫 행동 전개 중"
        sents = split_sentences(t)
        ending_marker = sents[-1][-16:] if sents else "작성 중"
        focus_dimension = "사실과 까닭 · 관찰 근거"
        reader_perception = "관찰 사실에서 주장으로 나아가고 있으며, 학생회의 첫 행동과 반대편 의견 반영을 구체화하는 단계입니다."
        teacher_question = "이 글을 읽은 학생회가 내일 가장 먼저 할 행동 한 가지가 바로 드러나도록 다듬어 볼까?"

    # Compute 3 interpretable lesson-plan visual scores in [0.08, 0.98]:
    # X (specificity_score): 관찰 사실 · 공개 제안 근거
    # Y (openness_score): 학생회 첫 행동 · 절차 명료성
    # Z (comparison_score): 다른 의견 반영 · 규칙 조정
    spec = 0.22
    if any(k in t for k in ("10분", "3분", "열두 명", "12명", "네 명", "4명", "다섯 명", "12시 30분")):
        spec += 0.28
    if any(k in t for k in ("볕", "땀", "그늘", "돌려 쓴다", "순서대로", "새로 온 학생", "앉아")):
        spec += 0.22
    if has_public_proposal:
        spec += 0.18
    if has_intensifier_edit or has_subject_mix:
        spec = min(spec, 0.44)
    if has_deictic_ambiguity:
        spec -= 0.14

    comp = 0.18
    if has_bench and has_cafe:
        comp += 0.28
    if acknowledges_counterpart:
        comp += 0.28
    if any(k in t for k in ("다수결", "규칙", "소수", "절충안", "보완책", "반대편", "공평")):
        comp += 0.18
    if has_preference_tail or has_overclaim:
        comp = min(comp, 0.34)

    openness = 0.44
    if has_clear_procedure and has_tentative:
        openness = 0.94
    elif has_clear_procedure:
        openness = 0.86
    elif has_tentative:
        openness = 0.88
    elif has_order_contradiction:
        openness = 0.18
    elif has_overclaim:
        openness = 0.14
    elif has_intensifier_edit:
        openness = 0.28
    elif has_preference_tail or has_deictic_ambiguity:
        openness = 0.30
    elif has_rotation:
        openness = 0.72

    return PassageSemanticAnalysis(
        attitude=attitude,
        attitude_label=attitude_label,
        ending_marker=ending_marker,
        target_place=target_place,
        criterion=criterion,
        focus_dimension=focus_dimension,
        acknowledges_counterpart=acknowledges_counterpart,
        reader_perception=reader_perception,
        teacher_question=teacher_question,
        specificity_score=max(0.08, min(0.98, spec)),
        comparison_score=max(0.08, min(0.98, comp)),
        openness_score=max(0.08, min(0.98, openness)),
    )


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 1e-12:
        return [0.0 for _ in vec]
    return [v / norm for v in vec]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na <= 1e-12 or nb <= 1e-12:
        return 0.0
    return max(-1.0, min(1.0, dot / (na * nb)))


def compute_korean_semantic_vector(text: str, input_type: InputType = "document", dim: int = 128) -> list[float]:
    """
    Fast, deterministic 128-D Korean semantic + discourse + character n-gram vector.
    Preserves asymmetric document/query retrieval behavior when Voyage API key is absent.
    """
    vec = [0.0] * dim
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if not cleaned:
        return vec

    # First 24 dimensions: structured Korean writing semantic & modality channels
    for idx, (_, keywords, weight) in enumerate(_CONCEPT_GROUPS):
        if idx >= 24:
            break
        hits = sum(1 for kw in keywords if kw in cleaned)
        if hits > 0:
            # Queries boost topical recall on core concepts; documents encode full discourse profile
            asym = 1.12 if (input_type == "query" and idx < 11) else 1.0
            vec[idx] = weight * asym * (1.0 + 0.35 * min(hits - 1, 3))

    # Remaining dimensions: character 2-gram and word-stem hashed subword projections
    compact = re.sub(r"[^0-9A-Za-z가-힣]", " ", cleaned)
    tokens = [tok for tok in compact.split() if tok]
    ngrams: list[tuple[str, float]] = []
    for tok in tokens:
        stem = re.sub(r"(은|는|이|가|을|를|에|에서|으로|로|도|만|까지|부터)$", "", tok)
        if len(stem) >= 2:
            ngrams.append((f"w:{stem}", 0.75))
        for n in (2, 3):
            for i in range(max(0, len(tok) - n + 1)):
                ngrams.append((f"c{n}:{tok[i:i+n]}", 0.42 if n == 2 else 0.55))

    span = dim - 24
    for gram, w in ngrams:
        digest = hashlib.blake2b(gram.encode("utf-8"), digest_size=4).digest()
        h = int.from_bytes(digest, "little")
        slot = 24 + (h % span)
        sign = 1.0 if ((h >> 16) & 1) == 0 else -1.0
        vec[slot] += sign * w

    return _l2_normalize(vec)


def project_vectors_2d(vectors: list[list[float]]) -> list[tuple[float, float]]:
    """
    Exact dual Gram-matrix 2D Principal Component projection in pure Python.
    Works identically for 1024-D Voyage vectors, 1536-D OpenAI vectors, or 128-D local vectors.
    """
    n = len(vectors)
    if n == 0:
        return []
    if n == 1:
        return [(0.0, 0.0)]

    dim = len(vectors[0])
    mean = [sum(v[d] for v in vectors) / n for d in range(dim)]
    centered = [[v[d] - mean[d] for d in range(dim)] for v in vectors]

    # N x N symmetric Gram matrix K_ij = <c_i, c_j>
    gram = [[0.0] * n for _ in range(n)]
    for i in range(n):
        ci = centered[i]
        for j in range(i, n):
            s = sum(ci[d] * centered[j][d] for d in range(dim))
            gram[i][j] = s
            gram[j][i] = s

    def top_eigenvector(mat: list[list[float]], seed_idx: int) -> tuple[float, list[float]]:
        u = [math.sin((i + 1) * (seed_idx + 1.7)) for i in range(n)]
        u = _l2_normalize(u)
        eigval = 0.0
        for _ in range(36):
            nxt = [sum(mat[i][j] * u[j] for j in range(n)) for i in range(n)]
            norm = math.sqrt(sum(x * x for x in nxt))
            if norm <= 1e-12:
                return 0.0, [0.0] * n
            u = [x / norm for x in nxt]
            eigval = norm
        return eigval, u

    lam1, u1 = top_eigenvector(gram, 0)
    gram_deflated = [
        [gram[i][j] - lam1 * u1[i] * u1[j] for j in range(n)]
        for i in range(n)
    ]
    lam2, u2 = top_eigenvector(gram_deflated, 1)

    s1 = math.sqrt(max(lam1, 1e-12))
    s2 = math.sqrt(max(lam2, 1e-12))
    raw_coords = [(u1[i] * s1, u2[i] * s2) for i in range(n)]

    max_abs_x = max(max(abs(x) for x, _ in raw_coords), 1e-6)
    max_abs_y = max(max(abs(y) for _, y in raw_coords), 1e-6)
    return [
        (round(max(-0.95, min(0.95, x / max_abs_x * 0.86)), 4),
         round(max(-0.95, min(0.95, y / max_abs_y * 0.86)), 4))
        for x, y in raw_coords
    ]


def project_vectors_3d(vectors: list[list[float]]) -> list[tuple[float, float, float]]:
    """
    Exact dual Gram-matrix 3D Principal Component projection (PC1, PC2, PC3) in pure Python.
    Works identically for 1024-D Voyage vectors or 128-D local semantic vectors.
    """
    n = len(vectors)
    if n == 0:
        return []
    if n == 1:
        return [(0.0, 0.0, 0.0)]

    dim = len(vectors[0])
    mean = [sum(v[d] for v in vectors) / n for d in range(dim)]
    centered = [[v[d] - mean[d] for v in vectors] for d in range(dim)]
    centered_rows = [[centered[d][i] for d in range(dim)] for i in range(n)]

    gram = [[0.0] * n for _ in range(n)]
    for i in range(n):
        ci = centered_rows[i]
        for j in range(i, n):
            s = sum(ci[d] * centered_rows[j][d] for d in range(dim))
            gram[i][j] = s
            gram[j][i] = s

    def top_eigenvector(mat: list[list[float]], seed_idx: int) -> tuple[float, list[float]]:
        u = [math.sin((i + 1) * (seed_idx + 1.7) + seed_idx * 0.9) for i in range(n)]
        u = _l2_normalize(u)
        eigval = 0.0
        for _ in range(40):
            nxt = [sum(mat[i][j] * u[j] for j in range(n)) for i in range(n)]
            norm = math.sqrt(sum(x * x for x in nxt))
            if norm <= 1e-12:
                return 0.0, [0.0] * n
            u = [x / norm for x in nxt]
            eigval = norm
        return eigval, u

    lam1, u1 = top_eigenvector(gram, 0)
    gram2 = [
        [gram[i][j] - lam1 * u1[i] * u1[j] for j in range(n)]
        for i in range(n)
    ]
    lam2, u2 = top_eigenvector(gram2, 1)
    gram3 = [
        [gram2[i][j] - lam2 * u2[i] * u2[j] for j in range(n)]
        for i in range(n)
    ]
    lam3, u3 = top_eigenvector(gram3, 2)

    s1 = math.sqrt(max(lam1, 1e-12))
    s2 = math.sqrt(max(lam2, 1e-12))
    s3 = math.sqrt(max(lam3, 1e-12))
    raw_coords = [(u1[i] * s1, u2[i] * s2, u3[i] * s3) for i in range(n)]

    max_abs_x = max(max(abs(x) for x, _, _ in raw_coords), 1e-6)
    max_abs_y = max(max(abs(y) for _, y, _ in raw_coords), 1e-6)
    max_abs_z = max(max(abs(z) for _, _, z in raw_coords), 1e-6)
    return [
        (
            round(max(-0.92, min(0.92, x / max_abs_x * 0.84)), 4),
            round(max(-0.92, min(0.92, y / max_abs_y * 0.84)), 4),
            round(max(-0.92, min(0.92, z / max_abs_z * 0.84)), 4),
        )
        for x, y, z in raw_coords
    ]


def _deoverlap_3d(
    coords: list[tuple[float, float, float]],
    min_dist: float = 0.23,
    iterations: int = 28,
) -> list[tuple[float, float, float]]:
    """
    Deterministic 3D repulsion pass so nearby student/exemplar points never sit
    directly on top of each other while preserving neighborhood topology.
    """
    n = len(coords)
    if n <= 1:
        return list(coords)

    pts = [[x, y, z] for x, y, z in coords]
    anchors = [[x, y, z] for x, y, z in coords]

    for _ in range(iterations):
        disp = [[0.0, 0.0, 0.0] for _ in range(n)]
        for i in range(n):
            xi, yi, zi = pts[i]
            for j in range(i + 1, n):
                xj, yj, zj = pts[j]
                dx = xi - xj
                dy = yi - yj
                dz = zi - zj
                dist = math.sqrt(dx * dx + dy * dy + dz * dz)
                if dist < 1e-5:
                    angle = (i * 2.39996) + (j * 0.71)
                    dx = math.cos(angle) * 0.01
                    dy = math.sin(angle) * 0.01
                    dz = math.sin(angle * 1.7) * 0.01
                    dist = math.sqrt(dx * dx + dy * dy + dz * dz)
                if dist < min_dist:
                    push = (min_dist - dist) * 0.42
                    ux, uy, uz = dx / dist, dy / dist, dz / dist
                    disp[i][0] += ux * push
                    disp[i][1] += uy * push
                    disp[i][2] += uz * push
                    disp[j][0] -= ux * push
                    disp[j][1] -= uy * push
                    disp[j][2] -= uz * push

        for i in range(n):
            # Gentle spring back toward true semantic anchor
            pts[i][0] = max(-0.92, min(0.92, pts[i][0] + disp[i][0] + (anchors[i][0] - pts[i][0]) * 0.14))
            pts[i][1] = max(-0.92, min(0.92, pts[i][1] + disp[i][1] + (anchors[i][1] - pts[i][1]) * 0.14))
            pts[i][2] = max(-0.92, min(0.92, pts[i][2] + disp[i][2] + (anchors[i][2] - pts[i][2]) * 0.14))

    return [(round(p[0], 4), round(p[1], 4), round(p[2], 4)) for p in pts]


@dataclass
class VectorEntry:
    entry_id: str
    kind: Literal["exemplar", "counter_example", "student_initial", "student_current"]
    label: str
    text: str
    vector: list[float]
    provider: str
    student_id: str | None = None
    student_code: str | None = None
    sharing_consented: bool = True
    shared_excerpt: str = ""
    analysis: dict[str, Any] = field(default_factory=dict)
    note: str = ""
    updated_at: str = field(default_factory=utcnow_iso)


class VoyageVectorService:
    """
    Voyage AI Embedding & Pedagogical Vector Analytics Engine.
    - Uses official Voyage `/v1/embeddings` with `input_type="document"` for exemplars/passages
      and `input_type="query"` for search queries when `VOYAGE_API_KEY` is configured.
    - Falls back seamlessly to Korean discourse + subword semantic embeddings when offline or unconfigured.
    - Maintains an isolated per-session ephemeral vector store that is purged when the session ends.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._cache: dict[str, tuple[list[float], str]] = {}
        self._sessions: dict[str, dict[str, VectorEntry]] = {}
        self._custom_pairs: dict[str, list[dict[str, Any]]] = {}

    @property
    def active_provider_name(self) -> str:
        if self.settings.has_voyage_api_key:
            return f"voyage ({self.settings.voyage_model})"
        return "korean_discourse_vector"

    def purge_session(self, session_id: str) -> int:
        """Delete all temporary student & exemplar vectors for a session (privacy lifecycle)."""
        removed = len(self._sessions.pop(session_id, {}))
        self._custom_pairs.pop(session_id, None)
        return removed

    async def embed_texts(
        self,
        texts: list[str],
        input_type: InputType = "document",
    ) -> tuple[list[list[float]], str]:
        cleaned_texts = [(t or "").strip() for t in texts]
        if not cleaned_texts:
            return [], self.active_provider_name

        provider_key = "voyage" if self.settings.has_voyage_api_key else "local_semantic"
        results: list[list[float] | None] = [None] * len(cleaned_texts)
        missing_indices: list[int] = []
        missing_inputs: list[str] = []

        for idx, txt in enumerate(cleaned_texts):
            if not txt:
                results[idx] = compute_korean_semantic_vector("", input_type=input_type)
                continue
            digest = hashlib.sha256(f"{provider_key}:{input_type}:{txt}".encode("utf-8")).hexdigest()[:32]
            cached = self._cache.get(digest)
            if cached is not None:
                results[idx] = cached[0]
            else:
                missing_indices.append(idx)
                missing_inputs.append(txt)

        used_provider = provider_key
        if missing_inputs and self.settings.has_voyage_api_key:
            try:
                vecs = await self._call_voyage_api(missing_inputs, input_type=input_type)
                for idx, txt, vec in zip(missing_indices, missing_inputs, vecs):
                    normed = _l2_normalize(vec)
                    digest = hashlib.sha256(f"voyage:{input_type}:{txt}".encode("utf-8")).hexdigest()[:32]
                    self._cache[digest] = (normed, "voyage")
                    results[idx] = normed
                missing_indices = []
            except Exception as exc:
                logger.warning("Voyage API call failed, falling back to local semantic vector: %s", type(exc).__name__)
                used_provider = "local_semantic"

        for idx in missing_indices:
            txt = cleaned_texts[idx]
            vec = compute_korean_semantic_vector(txt, input_type=input_type)
            digest = hashlib.sha256(f"local_semantic:{input_type}:{txt}".encode("utf-8")).hexdigest()[:32]
            self._cache[digest] = (vec, "local_semantic")
            results[idx] = vec

        return [r if r is not None else [0.0] * 128 for r in results], used_provider

    async def _call_voyage_api(self, texts: list[str], input_type: InputType) -> list[list[float]]:
        url = f"{self.settings.voyage_base_url.rstrip('/')}/embeddings"
        headers = {
            "Authorization": f"Bearer {self.settings.voyage_api_key.strip()}",
            "Content-Type": "application/json",
        }
        payload = {
            "input": texts,
            "model": self.settings.voyage_model,
            "input_type": input_type,
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            body = resp.json()
        data = sorted(body.get("data", []), key=lambda item: int(item.get("index", 0)))
        return [list(map(float, item["embedding"])) for item in data]

    async def ensure_session_exemplars(
        self,
        session_id: str,
        reference_materials: list[str] | None = None,
    ) -> None:
        bucket = self._sessions.setdefault(session_id, {})
        has_exemplars = any(e.kind in {"exemplar", "counter_example"} for e in bucket.values())
        if has_exemplars and not reference_materials:
            return

        # Combine default exemplars with any custom teacher-registered exemplars (`예시:` / `반례:`)
        items: list[dict[str, Any]] = list(DEFAULT_EXEMPLAR_CORPUS)
        for idx, raw in enumerate(reference_materials or []):
            line = (raw or "").strip()
            if not line or line.startswith("[관찰표]") or line.startswith("[독자질문]"):
                continue
            is_counter = line.startswith("반례:") or line.startswith("[반례]")
            clean_txt = re.sub(r"^(\[?(예시|반례)\]?:?\s*)", "", line).strip()
            if not clean_txt:
                continue
            items.append(
                {
                    "id": f"custom_ref_{idx}",
                    "kind": "counter_example" if is_counter else "exemplar",
                    "label": f"{'반례' if is_counter else '예시'} · 교사 등록 {idx + 1}",
                    "text": clean_txt,
                    "focus_dimension": analyze_korean_passage(clean_txt).focus_dimension,
                    "note": "수업 준비 단계에서 교사가 등록한 비교 문단입니다.",
                }
            )

        vecs, provider = await self.embed_texts([it["text"] for it in items], input_type="document")
        for it, vec in zip(items, vecs):
            sem = analyze_korean_passage(it["text"])
            bucket[it["id"]] = VectorEntry(
                entry_id=it["id"],
                kind=it["kind"],
                label=it["label"],
                text=it["text"],
                vector=vec,
                provider=provider,
                sharing_consented=True,
                shared_excerpt=it["text"],
                analysis=sem.to_dict(),
                note=it.get("note", ""),
            )

    async def upsert_student_writing(
        self,
        session_id: str,
        student_id: str,
        student_code: str,
        display_label: str,
        current_text: str,
        initial_text: str | None = None,
        sharing_consented: bool = True,
    ) -> dict[str, Any]:
        """
        Embeds student's initial draft (if distinct) and current writing as `document` vectors.
        Note: Real names are never sent externally; indexed by anonymous student_code/student_id.
        """
        bucket = self._sessions.setdefault(session_id, {})
        cur = (current_text or "").strip()
        if not cur:
            return {}

        init = (initial_text or "").strip()
        texts_to_embed = [cur]
        has_distinct_init = bool(init and init != cur)
        if has_distinct_init:
            texts_to_embed.append(init)

        vecs, provider = await self.embed_texts(texts_to_embed, input_type="document")
        cur_sem = analyze_korean_passage(cur, previous_text=init if has_distinct_init else "")

        cur_key = f"student_cur:{student_id}"
        bucket[cur_key] = VectorEntry(
            entry_id=cur_key,
            kind="student_current",
            label=display_label or student_code,
            text=cur,
            vector=vecs[0],
            provider=provider,
            student_id=student_id,
            student_code=student_code,
            sharing_consented=sharing_consented,
            shared_excerpt=extract_public_excerpt(cur, max_sentences=3),
            analysis=cur_sem.to_dict(),
            updated_at=utcnow_iso(),
        )

        init_key = f"student_init:{student_id}"
        if has_distinct_init:
            init_sem = analyze_korean_passage(init)
            bucket[init_key] = VectorEntry(
                entry_id=init_key,
                kind="student_initial",
                label=f"{display_label or student_code} (초고)",
                text=init,
                vector=vecs[1],
                provider=provider,
                student_id=student_id,
                student_code=student_code,
                sharing_consented=sharing_consented,
                shared_excerpt=extract_public_excerpt(init, max_sentences=2),
                analysis=init_sem.to_dict(),
                updated_at=utcnow_iso(),
            )

        return cur_sem.to_dict()

    def build_semantic_map(self, session_id: str) -> dict[str, Any]:
        """
        Builds 3D visual semantic vector space + AI pedagogical judgment diagnostics:
        - `pca_x`, `pca_y`, `pca_z`: 3D PCA projection of Voyage/semantic vectors
        - `discourse_x`, `discourse_y`, `discourse_z`:
            X = 장면·수치 구체성, Y = 어미·검증 개방성, Z = 두 대상 비교·견주기
        - Anti-overlap 3D relaxation on visible points so nodes never collide
        - `trajectories`: 3D Initial draft -> Revised draft vector shift arrows + surface/deep diagnosis
        - `nearest_links`: Top exemplar/counter-example cosine similarity edges
        - `peer_links`: Consented peer-pair 3D connection arcs
        - `ai_cluster_insights`: Actionable classroom-wide vector findings for teacher judgment
        """
        bucket = self._sessions.get(session_id, {})
        entries = list(bucket.values())
        if not entries:
            return {
                "provider": self.active_provider_name,
                "total_student_vectors": 0,
                "points": [],
                "trajectories": [],
                "nearest_links": [],
                "peer_links": [],
                "ai_cluster_insights": [],
                "similarity_notice": "코사인 유사도는 같은 과제의 관련 구절을 찾는 값이며, '0.8이면 80점'과 같은 점수 해석은 성립하지 않습니다.",
            }

        target_dim = len(entries[0].vector)
        aligned = [e for e in entries if len(e.vector) == target_dim]
        pca_coords_3d = project_vectors_3d([e.vector for e in aligned])

        raw_pca_by_id: dict[str, tuple[float, float, float]] = {}
        raw_disc_by_id: dict[str, tuple[float, float, float]] = {}
        points_by_id: dict[str, dict[str, Any]] = {}
        points: list[dict[str, Any]] = []

        for entry, (px, py, pz) in zip(aligned, pca_coords_3d):
            ana = entry.analysis or {}
            spec = float(ana.get("specificity_score", 0.4))
            comp = float(ana.get("comparison_score", 0.3))
            openness = float(ana.get("openness_score", 0.5))
            # 3 orthogonal pedagogical axes in [-0.88, 0.88]
            disc_x = round((spec - 0.5) * 1.72, 4)
            disc_y = round((openness - 0.5) * 1.72, 4)
            disc_z = round((comp - 0.5) * 1.72, 4)

            raw_pca_by_id[entry.entry_id] = (px, py, pz)
            raw_disc_by_id[entry.entry_id] = (disc_x, disc_y, disc_z)

            pt = {
                "entry_id": entry.entry_id,
                "kind": entry.kind,
                "student_id": entry.student_id,
                "student_code": entry.student_code,
                "label": entry.label,
                "excerpt": entry.shared_excerpt or entry.text[:180],
                "full_text": entry.text if entry.kind in {"exemplar", "counter_example"} else entry.shared_excerpt,
                "pca_x": px,
                "pca_y": py,
                "pca_z": pz,
                "discourse_x": disc_x,
                "discourse_y": disc_y,
                "discourse_z": disc_z,
                "analysis": ana,
                "note": entry.note,
                "sharing_consented": entry.sharing_consented,
                "semantic_shift": 0.0,
                "revision_type": "steady_draft",
                "revision_badge": "",
                "ai_vector_insight": "",
                "nearest_anchor": None,
            }
            points.append(pt)
            points_by_id[entry.entry_id] = pt

        # De-overlap all visible nodes (exemplars, counter-examples, student_current) in 3D
        visible_pts = [p for p in points if p["kind"] != "student_initial"]
        if len(visible_pts) > 1:
            relaxed_disc = _deoverlap_3d(
                [(p["discourse_x"], p["discourse_y"], p["discourse_z"]) for p in visible_pts],
                min_dist=0.35,
                iterations=45,
            )
            relaxed_pca = _deoverlap_3d(
                [(p["pca_x"], p["pca_y"], p["pca_z"]) for p in visible_pts],
                min_dist=0.34,
                iterations=45,
            )
            for p, (dx, dy, dz), (rx, ry, rz) in zip(visible_pts, relaxed_disc, relaxed_pca):
                p["discourse_x"], p["discourse_y"], p["discourse_z"] = dx, dy, dz
                p["pca_x"], p["pca_y"], p["pca_z"] = rx, ry, rz

        # Shift student_initial points by the same nudge applied to student_current so
        # true semantic delta (to - from) is preserved faithfully in 3D space.
        for p in points:
            if p["kind"] == "student_initial" and p["student_id"]:
                cur_id = f"student_cur:{p['student_id']}"
                if cur_id in points_by_id:
                    cur_pt = points_by_id[cur_id]
                    raw_cur_d = raw_disc_by_id[cur_id]
                    raw_init_d = raw_disc_by_id[p["entry_id"]]
                    raw_cur_p = raw_pca_by_id[cur_id]
                    raw_init_p = raw_pca_by_id[p["entry_id"]]
                    p["discourse_x"] = round(max(-0.94, min(0.94, cur_pt["discourse_x"] + (raw_init_d[0] - raw_cur_d[0]))), 4)
                    p["discourse_y"] = round(max(-0.94, min(0.94, cur_pt["discourse_y"] + (raw_init_d[1] - raw_cur_d[1]))), 4)
                    p["discourse_z"] = round(max(-0.94, min(0.94, cur_pt["discourse_z"] + (raw_init_d[2] - raw_cur_d[2]))), 4)
                    p["pca_x"] = round(max(-0.94, min(0.94, cur_pt["pca_x"] + (raw_init_p[0] - raw_cur_p[0]))), 4)
                    p["pca_y"] = round(max(-0.94, min(0.94, cur_pt["pca_y"] + (raw_init_p[1] - raw_cur_p[1]))), 4)
                    p["pca_z"] = round(max(-0.94, min(0.94, cur_pt["pca_z"] + (raw_init_p[2] - raw_cur_p[2]))), 4)

        # Build nearest exemplar/counter-example link for each current student passage
        exemplars = [e for e in aligned if e.kind in {"exemplar", "counter_example"}]
        nearest_links: list[dict[str, Any]] = []
        for entry in aligned:
            if entry.kind != "student_current" or not exemplars:
                continue
            best_ex = max(exemplars, key=lambda ex: cosine_similarity(entry.vector, ex.vector))
            sim = round(cosine_similarity(entry.vector, best_ex.vector), 3)
            anchor_info = {
                "entry_id": best_ex.entry_id,
                "label": best_ex.label,
                "kind": best_ex.kind,
                "cosine_similarity": sim,
            }
            points_by_id[entry.entry_id]["nearest_anchor"] = anchor_info
            if sim >= 0.25:
                nearest_links.append(
                    {
                        "from_id": entry.entry_id,
                        "to_id": best_ex.entry_id,
                        "student_id": entry.student_id,
                        "exemplar_label": best_ex.label,
                        "exemplar_kind": best_ex.kind,
                        "cosine_similarity": sim,
                    }
                )

        # Build 3D revision trajectory arrows + AI vector shift diagnosis
        trajectories: list[dict[str, Any]] = []
        surface_ids: list[str] = []
        overclaim_ids: list[str] = []
        logic_gap_ids: list[str] = []

        for entry in aligned:
            if entry.kind != "student_current" or not entry.student_id:
                continue
            p_to = points_by_id[entry.entry_id]
            att = str((entry.analysis or {}).get("attitude", ""))
            anchor = p_to.get("nearest_anchor") or {}

            init_id = f"student_init:{entry.student_id}"
            init_entry = bucket.get(init_id)
            drift = 0.0
            has_text_edit = False
            if init_entry and init_id in points_by_id:
                drift = round(1.0 - cosine_similarity(init_entry.vector, entry.vector), 3)
                has_text_edit = init_entry.text.strip() != entry.text.strip()
            p_to["semantic_shift"] = drift

            if has_text_edit and (drift < 0.085 or att in {"intensifier_without_scene", "referent_mixed"}):
                rev_type = "surface_edit"
                rev_badge = (
                    f"표면적 수정 · 제자리 (Δ {drift:.2f})"
                    if drift < 0.15
                    else "어휘 변경 · 핵심 논점 유지"
                )
                insight = (
                    f"문장 표현은 수정했으나 의미 벡터 이동폭(Δ {drift:.2f})이 거의 없습니다. "
                    "같은 AI 질문을 반복하지 않고 교사 2분 대면 면담으로 전환하도록 판단했습니다."
                    if drift < 0.15
                    else "어휘는 바뀌었으나 핵심 논증 축(주어·대상 구분)은 그대로 남아 중복 자동 질문 대신 교사 대면 면담으로 전환했습니다."
                )
                surface_ids.append(entry.entry_id)
            elif att in {"preference_only", "ambiguous_reference"}:
                rev_type = "incomplete_logic"
                rev_badge = "비교·지시 대상 공백 감지"
                insight = (
                    "3D 비교·구체성 축에서 근거 벡터가 비어 있습니다. 지운 문장을 다른 위치로 옮기는 중인지 먼저 확인한 뒤 구절을 점검하도록 보류했습니다."
                )
                logic_gap_ids.append(entry.entry_id)
            elif att == "assertive" or (anchor.get("kind") == "counter_example" and anchor.get("cosine_similarity", 0) >= 0.58):
                rev_type = "overclaim_risk"
                rev_badge = f"반례 근접 · 단정 감지 (cos {anchor.get('cosine_similarity', 0):.2f})"
                insight = (
                    f"교사 반례('{anchor.get('label', '범위 단정')}') 벡터와 가까워 관찰 인원을 전체 수용량으로 일반화한 흐름입니다. "
                    "관찰표 수치의 의미를 다시 묻는 점검 대상으로 분류했습니다."
                )
                overclaim_ids.append(entry.entry_id)
            elif drift >= 0.12:
                rev_type = "conceptual_leap"
                rev_badge = f"근거 확장 · 의미 도약 (Δ {drift:.2f})"
                insight = (
                    f"초고 대비 구체적 시간·비교 근거 영역으로 의미 벡터가 뚜렷하게 이동(Δ {drift:.2f})했습니다. "
                    "학생의 작성 흐름을 끊지 않도록 자동 개입을 억제했습니다."
                )
            else:
                rev_type = "steady_draft"
                rev_badge = "논증 전개 중 · 흐름 보호"
                insight = (
                    "구체적 장면·비교 기준이 안정적으로 형성되고 있어 불필요한 알림 없이 글쓰기를 이어가도록 두었습니다."
                )

            p_to["revision_type"] = rev_type
            p_to["revision_badge"] = rev_badge
            p_to["ai_vector_insight"] = insight

            if init_entry and init_id in points_by_id:
                p_from = points_by_id[init_id]
                trajectories.append(
                    {
                        "student_id": entry.student_id,
                        "student_code": entry.student_code,
                        "label": entry.label,
                        "from_pca": [p_from["pca_x"], p_from["pca_y"], p_from["pca_z"]],
                        "to_pca": [p_to["pca_x"], p_to["pca_y"], p_to["pca_z"]],
                        "from_discourse": [p_from["discourse_x"], p_from["discourse_y"], p_from["discourse_z"]],
                        "to_discourse": [p_to["discourse_x"], p_to["discourse_y"], p_to["discourse_z"]],
                        "initial_excerpt": p_from["excerpt"],
                        "current_excerpt": p_to["excerpt"],
                        "semantic_shift": drift,
                        "revision_type": rev_type,
                        "revision_badge": rev_badge,
                    }
                )

        # Build 3D peer-pair arcs so teacher sees why pairs were matched in 3D space
        recommended_pairs = self.recommend_peer_pairs(session_id)
        peer_links: list[dict[str, Any]] = []
        peer_focus_ids: list[str] = []
        for pair in recommended_pairs[:6]:
            aid = f"student_cur:{pair['student_a']['student_id']}"
            bid = f"student_cur:{pair['student_b']['student_id']}"
            if aid in points_by_id and bid in points_by_id:
                peer_links.append(
                    {
                        "pair_id": pair["pair_id"],
                        "from_id": aid,
                        "to_id": bid,
                        "label_a": pair["student_a"]["label"],
                        "label_b": pair["student_b"]["label"],
                        "pair_type": pair.get("pair_type", "관점 대비 짝"),
                        "reason": pair.get("reason") or pair.get("pair_reason", ""),
                        "cosine_similarity": pair["cosine_similarity"],
                    }
                )
                if len(peer_focus_ids) < 6:
                    peer_focus_ids.extend([aid, bid])

        ai_cluster_insights = [
            {
                "id": "surface_revision",
                "title": "① 표층 강조·순서 모순 → 2분 면담",
                "count": len(surface_ids),
                "summary": "'아주 긴 시간'·'충분히 듣자' 반복이나 '먼저 결정하고' 순서 모순으로 의미 이동폭(Δ)이 제자리인 글을 가려내 2차시 교사 2분 면담으로 연결했습니다.",
                "focus_entry_ids": surface_ids,
                "camera_preset": {"yaw": -32, "pitch": 22, "zoom": 1.25},
            },
            {
                "id": "overclaim_cluster",
                "title": "② 반례 근접 · 득표수·수용량 단정",
                "count": len(overclaim_ids),
                "summary": "교사 반례 벡터와 유사도가 높아 표 수나 12명 관찰 인원만으로 바로 설치를 단정한 글을 찾아 관찰 근거 재확인으로 묶었습니다.",
                "focus_entry_ids": overclaim_ids,
                "camera_preset": {"yaw": 26, "pitch": -18, "zoom": 1.25},
            },
            {
                "id": "logic_gap_cluster",
                "title": "③ 비교·장소 생략 · 구절 재확인",
                "count": len(logic_gap_ids),
                "summary": "비교 징검다리나 지시 대상('거기')이 비어 학생회의 첫 행동이 흐려진 글을 감지해 짝 독자 재독·구절 재확인 대상으로 분류했습니다.",
                "focus_entry_ids": logic_gap_ids,
                "camera_preset": {"yaw": -58, "pitch": 28, "zoom": 1.25},
            },
            {
                "id": "peer_synergy",
                "title": "④ 활동지 ③ 상보 기준 짝 매칭",
                "count": len(peer_links),
                "summary": "같은 쟁점(공평함·관찰표 12명)을 다루지만 판단 기준과 첫 행동 절차가 대비되는 두 학생을 3D 공간에서 연결해 2차시 짝 읽기 효과를 높였습니다.",
                "focus_entry_ids": peer_focus_ids,
                "camera_preset": {"yaw": 18, "pitch": 24, "zoom": 1.15},
            },
        ]

        return {
            "provider": aligned[0].provider if aligned else self.active_provider_name,
            "total_student_vectors": sum(1 for p in points if p["kind"] == "student_current"),
            "points": points,
            "trajectories": trajectories,
            "nearest_links": nearest_links,
            "peer_links": peer_links,
            "ai_cluster_insights": ai_cluster_insights,
            "similarity_notice": "코사인 유사도는 같은 과제의 관련 구절을 찾는 값이며, '0.8이면 80점'과 같은 점수 해석은 성립하지 않습니다.",
        }

    async def search_similar_passages(
        self,
        session_id: str,
        query_text: str,
        top_k: int = 8,
    ) -> dict[str, Any]:
        """
        Asymmetric Voyage search:
        - `query_text` is embedded with `input_type="query"`
        - Exemplars & approved student passages are embedded with `input_type="document"`
        """
        q = (query_text or "").strip()
        if not q:
            return {"query": "", "query_analysis": {}, "matches": []}

        q_vecs, provider = await self.embed_texts([q], input_type="query")
        q_vec = q_vecs[0]
        q_ana = analyze_korean_passage(q).to_dict()

        bucket = self._sessions.get(session_id, {})
        candidates = [
            e
            for e in bucket.values()
            if e.kind in {"exemplar", "counter_example", "student_current"}
            and e.sharing_consented
            and len(e.vector) == len(q_vec)
        ]

        scored: list[dict[str, Any]] = []
        for entry in candidates:
            sim = cosine_similarity(q_vec, entry.vector)
            scored.append(
                {
                    "entry_id": entry.entry_id,
                    "kind": entry.kind,
                    "student_id": entry.student_id,
                    "student_code": entry.student_code,
                    "label": entry.label,
                    "excerpt": entry.shared_excerpt or entry.text,
                    "cosine_similarity": round(sim, 3),
                    "analysis": entry.analysis,
                    "note": entry.note,
                }
            )

        scored.sort(key=lambda x: x["cosine_similarity"], reverse=True)
        return {
            "query": q,
            "provider": provider,
            "input_type_used": {"query": "query", "candidates": "document"},
            "query_analysis": q_ana,
            "similarity_notice": "코사인 유사도는 관련 구절을 찾는 값입니다. 문장 끝과 앞뒤 문맥을 다시 읽어 글쓴이의 태도를 확인하세요.",
            "matches": scored[:top_k],
        }

    def recommend_peer_pairs(self, session_id: str) -> list[dict[str, Any]]:
        """
        Recommends peer reading pairs using ONLY consented 2-3 sentence excerpts.
        Prioritizes pairs discussing a related issue/concept (`high vector similarity`)
        from contrasting criteria or complementary stances.
        """
        if session_id in self._custom_pairs and self._custom_pairs[session_id]:
            return self._custom_pairs[session_id]

        bucket = self._sessions.get(session_id, {})
        students = [
            e
            for e in bucket.values()
            if e.kind == "student_current" and e.sharing_consented and e.shared_excerpt
        ]
        if len(students) < 2:
            return []

        used: set[str] = set()
        pairs: list[dict[str, Any]] = []

        # Score all candidate pairs
        candidate_edges: list[tuple[float, VectorEntry, VectorEntry, str, str]] = []
        for i in range(len(students)):
            for j in range(i + 1, len(students)):
                a, b = students[i], students[j]
                if len(a.vector) != len(b.vector):
                    continue
                sim = cosine_similarity(a.vector, b.vector)
                ca = a.analysis.get("criterion", "")
                cb = b.analysis.get("criterion", "")
                pa = a.analysis.get("target_place", "")
                pb = b.analysis.get("target_place", "")
                aa = a.analysis.get("attitude", "")
                ab = b.analysis.get("attitude", "")

                # Pedagogical pairing bonus
                bonus = 0.0
                pair_type = "유사 쟁점 비교"
                pair_reason = ""
                activity_prompt = ""
                if ("공평" in a.text and "공평" in b.text) and ca != cb:
                    bonus = 0.68
                    pair_type = "같은 '공평함' · 다른 기준"
                    pair_reason = "같은 '공평함' 개념으로 순환 이용 기회 균등과 오래 노출된 소수 우선 기준을 대비한 두 글"
                    activity_prompt = "활동지 ③을 가리고 서로의 첫 행동을 짚은 뒤, '공평하다' 앞에 어떤 기준 말을 넣어야 독자가 바로 이해하는지 써 보세요."
                elif aa != ab and ("열두 명" in a.text or "12명" in a.text) and ("열두 명" in b.text or "12명" in b.text):
                    bonus = 0.38
                    pair_type = "같은 관찰 사실 · 태도 대비"
                    pair_reason = "같은 관찰 인원(12명)을 두고 득표수·수용량 단정과 실측·유보 서술이 대비되는 두 글"
                    activity_prompt = "문장 끝 표현이 달라지면 학생회 독자가 바로 설치할지, 먼저 줄 길이를 재어 볼지 어떻게 다르게 읽는지 비교해 보세요."
                elif pa == pb and ca != cb and pa != "학교 공간 일반":
                    bonus = 0.32
                    pair_type = "같은 장소 · 보완 근거"
                    pair_reason = f"같은 대상({pa})을 지지하면서 서로 다른 이유({ca} ↔ {cb})와 첫 행동을 든 두 글"
                    activity_prompt = "두 글이 제안한 '학생회의 첫 행동'을 나란히 놓고, 어떤 표현이 순서를 더 또렷하게 보여 주는지 골라 보세요."
                elif ca != cb:
                    bonus = 0.18
                    pair_type = "우선 기준 · 규칙 비교"
                    pair_reason = f"우선 기준 비교 ({ca} ↔ {cb})"
                    activity_prompt = "서로의 글에서 독자의 첫 행동을 결정짓는 표현에 밑줄을 긋고, 내가 의도한 행동과 같았는지 나누어 보세요."
                else:
                    pair_reason = "유사 쟁점 비교 읽기"
                    activity_prompt = "짝의 제안문을 읽고 학생회가 가장 먼저 할 행동 한 가지를 짚어 말해 보세요."

                score = sim + bonus
                candidate_edges.append((score, a, b, pair_type, pair_reason, activity_prompt))

        candidate_edges.sort(key=lambda item: item[0], reverse=True)
        for score, a, b, pair_type, reason, prompt in candidate_edges:
            if a.entry_id in used or b.entry_id in used:
                continue
            used.add(a.entry_id)
            used.add(b.entry_id)
            pairs.append(
                {
                    "pair_id": f"pair_{a.student_code}_{b.student_code}",
                    "pair_type": pair_type,
                    "cosine_similarity": round(cosine_similarity(a.vector, b.vector), 3),
                    "reason": reason,
                    "pair_reason": reason,
                    "discussion_prompt": prompt,
                    "activity_prompt": prompt,
                    "student_a": {
                        "student_id": a.student_id,
                        "student_code": a.student_code,
                        "label": a.label,
                        "shared_excerpt": a.shared_excerpt,
                        "target_place": a.analysis.get("target_place", ""),
                        "criterion": a.analysis.get("criterion", ""),
                        "attitude_label": a.analysis.get("attitude_label", ""),
                    },
                    "student_b": {
                        "student_id": b.student_id,
                        "student_code": b.student_code,
                        "label": b.label,
                        "shared_excerpt": b.shared_excerpt,
                        "target_place": b.analysis.get("target_place", ""),
                        "criterion": b.analysis.get("criterion", ""),
                        "attitude_label": b.analysis.get("attitude_label", ""),
                    },
                }
            )
            if len(pairs) >= 6:
                break

        return pairs

    def save_custom_pairs(self, session_id: str, pairs: list[dict[str, Any]]) -> None:
        self._custom_pairs[session_id] = pairs
