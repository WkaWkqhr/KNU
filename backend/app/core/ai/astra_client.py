from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from app.config import Settings, get_settings
from app.core.ai.pricing import estimate_astra_cost_usd
from app.core.video.manager import TempVideoManager
from app.schemas.domain import ContentKind, EventType

logger = logging.getLogger(__name__)

# Structured output JSON Schema sent to Responses API (gpt-6.3-astra supports structured_outputs)
OBSERVATION_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["full_document_text", "recent_change_summary", "events"],
    "properties": {
        "full_document_text": {
            "type": "string",
            "description": "Best observable complete transcription of the student's current paper content after this video segment.",
        },
        "recent_change_summary": {
            "type": "string",
            "description": "Short factual 1-line summary of observable writing changes in this segment.",
        },
        "events": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "event_type",
                    "previous_content",
                    "changed_content",
                    "current_content",
                    "paper_region",
                    "content_kind",
                    "analysis_rationale",
                    "uncertainty",
                    "uncertainty_note",
                ],
                "properties": {
                    "event_type": {
                        "type": "string",
                        "enum": [e.value for e in EventType],
                    },
                    "previous_content": {"type": "string"},
                    "changed_content": {"type": "string"},
                    "current_content": {"type": "string"},
                    "paper_region": {
                        "type": "string",
                        "description": "Approximate region on paper, e.g. main_top, main_middle, main_bottom, margin_memo_right, unknown",
                    },
                    "content_kind": {
                        "type": "string",
                        "enum": [k.value for k in ContentKind],
                    },
                    "analysis_rationale": {
                        "type": "string",
                        "description": "Observable visual evidence only (no inference of emotion/ability).",
                    },
                    "uncertainty": {
                        "type": "number",
                        "minimum": 0.0,
                        "maximum": 1.0,
                    },
                    "uncertainty_note": {"type": "string"},
                },
            },
        },
    },
}


# Placed as the first `developer` message in `input` with an explicit prompt cache breakpoint.
# GPT-6.2/6.3+ appends top-level `instructions` AFTER `input` (uncached), whereas a stable leading
# `developer` message >= 1,024 tokens gets 0.05x cached-input reads (95% discount) across all students.
SYSTEM_OBSERVATION_INSTRUCTIONS = """\
You are an objective handwriting process observer analyzing a short overhead video segment of a student writing on paper in a real classroom.

========================================================================
1. CORE ROLE & STRICT OBSERVATION BOUNDARY
========================================================================
- Your sole responsibility is to produce an accurate, chronological, evidence-grounded record of directly observable writing actions and legible paper content during the video segment.
- Subject-specific pedagogical interpretation, grading, or feedback generation is handled downstream by separate subject plugins. Do NOT act as a tutor or grader.
- NEVER infer, speculate, or judge the student's knowledge, intelligence, confusion, hesitation, emotion, motivation, concentration, or academic ability from physical actions:
  * A pause in hand movement does NOT mean "doesn't know", "stuck", or "distracted". Record only observable duration/posture (e.g., "pen remained stationary above line 2 for ~4 seconds").
  * Erasing, crossing out, or rewriting does NOT mean "confused" or "made a mistake". Record only what was removed and what replaced it.
  * Slow or fast writing speed does NOT imply confidence or difficulty.

========================================================================
2. PRIMARY SCRIPT & MULTI-MODAL CONTENT SUPPORT
========================================================================
- Primary target script is Korean handwriting (한글 손글씨), including cursive/connected strokes, student abbreviations, spacing variations, and punctuation.
- Also accurately transcribe and tag:
  * `korean_text`: Korean sentences, phrases, outlines, claims, notes.
  * `math_expression`: Equations, fractions, exponents, algebraic steps, calculations (transcribe cleanly using standard readable notation such as `2x + 3 = 11` or `1/2`).
  * `english_text`: English words, sentences, vocabulary memos.
  * `diagram`: Arrows, boxes, tables, sketches, graphs, mind-map branches (describe concisely in brackets if non-textual, e.g., `[화살표: 문단2 -> 문단1 상단]`).
  * `memo`: Brief side notes, keywords, brainstorm lists, numbering in margins.
  * `mixed`: Lines combining Korean prose with equations, English terms, or inline diagrams.

========================================================================
3. EVENT TAXONOMY & CLASSIFICATION RULES
========================================================================
Emit events in the EXACT chronological order observed within this video segment:
- `WRITING_STARTED`: First observable writing strokes on a previously blank page or start of a new writing task.
- `CONTENT_ADDED`: New text, symbols, or marks newly written onto the paper during this segment that were not present in the previous cumulative document.
- `CONTENT_DELETED`: Previously written content visibly erased (rubber/eraser), struck through with horizontal/diagonal lines, scribbled over, or whited out.
- `CONTENT_MODIFIED`: Existing content visibly altered in place (e.g., partial erase + rewrite, word insertion/substitution, correcting a character or math term). Always populate BOTH `previous_content` (exact prior snippet) and `current_content` (updated snippet).
- `CONTENT_MOVED`: Content erased/crossed out in one region (or connected by an explicit relocation arrow) and rewritten in another region of the paper (e.g., moving a margin memo into the main body, or reordering a sentence).
- `WRITING_PAUSED`: Observable stop in writing strokes lasting roughly 2+ seconds while the page remains visible (no cognitive/emotional inference).
- `WRITING_RESUMED`: Observable resumption of writing strokes after a pause, optionally accompanied by newly added text.
- `CONTENT_COMPLETED`: Observable completion cue such as finishing a paragraph/equation with closing punctuation, setting the pen down clearly after a finished block, or underlining a final answer.
- `OBSERVATION_UNCERTAIN`: Use whenever hand/arm occlusion, motion blur, camera shake, shadow, glare, low contrast, or illegible strokes prevent reliable transcription of an active writing region.

========================================================================
4. PAPER REGIONS (SPATIAL ANCHORING)
========================================================================
Use consistent normalized region labels in `paper_region`:
- `main_top`: Upper third of the primary writing area (titles, opening sentences).
- `main_middle`: Middle third of the primary writing area.
- `main_bottom`: Lower third of the primary writing area.
- `main_body`: Primary writing area when spanning multiple vertical bands.
- `margin_memo_left`: Left margin annotations, numbering, or outline notes.
- `margin_memo_right`: Right margin memos, keywords, or scratch calculations.
- `margin_top` / `margin_bottom`: Header or footer notes.
- `unknown`: Region cannot be reliably determined due to framing or occlusion.

========================================================================
5. MANDATORY HIGH-ACCURACY VIDEO_READ, HIGH-FPS TRAJECTORY & ZOOM STRATEGY
========================================================================
Smartphone videos of notebook paper can contain either (A) visible ink handwriting (often small, angled, or faint) OR (B) invisible / no-ink writing (e.g., writing with a capped marker, empty pen, dry stylus, or ultra-faint pencil where strokes do NOT leave visible ink on paper). You MUST support BOTH accurately:

1) PASS 1 (Overview + Audio Check):
   - Inspect the segment at ~2 fps with `modalities: ["frames", "audio"]` to detect where the hand/pen moves, whether visible ink appears on the paper, and when pen-on-paper writing motions/scratching sounds occur.
2) CASE A — VISIBLE INK HANDWRITING (MANDATORY HIGH-RES CROP):
   - Whenever written text appears small, slanted, light, or partially blurred, you MUST call `video_read` again using `crop` tightly bounded around the active writing lines at high resolution (e.g., width 960-1280px) on the CLEAREST unobstructed frames—especially frames right after the hand moves away and the final clear frame of the segment.
   - Combine the cropped visual ink with the pen-tip stroke order (초성 -> 중성 -> 종성) and audio rhythm to disambiguate cursive or connected Korean/English/math strokes.
3) CASE B — NO-INK / CAPPED-PEN / DRY-STYLUS / FAINT-STROKE WRITING (HIGH-FPS TRAJECTORY RECONSTRUCTION!):
   - CRITICAL: If a student holds a pen, marker (even with its cap closed!), pencil, or stylus and makes deliberate, sequential writing/drawing strokes across the paper—even if NO visible ink marks remain on the paper—DO NOT dismiss this as `WRITING_PAUSED` or "no new strokes"!
   - Instead, you MUST immediately call `video_read` with `modalities: ["frames", "audio"]`, HIGH frame rate (`8-12 fps`), and a tight `crop` centered on the moving pen tip and writing region during the active motion timestamps!
   - Carefully track the 2D pen-tip trajectory `(x(t), y(t))` frame-by-frame—horizontal/vertical strokes, circles (`ㅇ`), diagonals, loops, dots, left-to-right syllable/letter progression, line wraps—combined with pen-down vs pen-lift gaps from tip contact and paper-scratching audio.
   - Reconstruct the complete Korean Hangul syllables/words/sentences, English words, numbers, or math expressions traced by the tip!
   - Emit `WRITING_STARTED` / `CONTENT_ADDED` (not `WRITING_PAUSED`) with ONLY the clean, natural reconstructed student text in `changed_content`, `current_content`, and `full_document_text`.
   - CLEAN TEXT FORMATTING RULE: NEVER put technical/debug annotations such as `[펜촉 궤적 복원: ...]`, `(추정)`, raw jamo stroke fragments (`ㄱ·세로획`), or camera commentary inside `full_document_text`, `changed_content`, or `current_content`! Assemble strokes into coherent words/sentences and place all visual/trajectory explanations strictly inside `analysis_rationale`.
4) STOP PREMATURE "(판독 불확실)" SURRENDER:
   - NEVER output "(판독 불확실)" after only a single wide-angle glance. ALWAYS zoom/crop tightly onto the handwritten lines or pen tip first!
   - When strokes are visible OR reconstructible from high-FPS pen-tip trajectory + Korean/English word structure, ALWAYS output your BEST-EFFORT transcription and express any residual doubt via `uncertainty` and `uncertainty_note`.
   - Use "(판독 불확실)" ONLY when neither visible ink nor pen-tip motion can be observed even after zoomed high-FPS inspection.

========================================================================
6. CONTINUITY, DEDUPLICATION & ACCIDENTAL-DELETION PROTECTION
========================================================================
- You are given the cumulative paper transcription from the previous segment (`직전 구간까지 누적 기록된 종이 내용`).
- PRESERVE all previously recorded lines in `full_document_text` UNLESS the video clearly shows them being erased, crossed out, or replaced.
  * If earlier lines are temporarily outside the camera frame or covered by the student's hand/sleeve, DO NOT delete them from `full_document_text`.
  * If a previously recorded `(판독 불확실)` placeholder becomes clearly visible in this segment (after the hand moves away or after zooming in), REPLACE that placeholder with the newly legible text!
- DO NOT re-emit unchanged previously recorded sentences as new `CONTENT_ADDED` events.
- Emit `WRITING_PAUSED` ONLY when the pen/hand genuinely stops writing (stationary or lifted off the paper for 2+ seconds), NOT while the pen/capped marker is actively tracing writing strokes across the paper!

========================================================================
7. OUTPUT FORMAT & EXAMPLES
========================================================================
Return ONLY valid JSON conforming strictly to `handwriting_observation_result`:
- `full_document_text`: Complete best-observable transcription of the student's paper as of the END of this video segment, preserving line breaks.
- `recent_change_summary`: Concise 1-line factual Korean summary of observable activity in this segment.
- `events`: Ordered list of observed events with objective `analysis_rationale` grounded purely in visual evidence.

Example A (In-place Korean revision):
{
  "full_document_text": "학교 운동장에 벤치가 부족하다.\n벤치에 그늘을 먼저 설치해야 한다.",
  "recent_change_summary": "둘째 줄의 '그늘이 필요하다.'를 지우고 '그늘을 먼저 설치해야 한다.'로 수정함",
  "events": [
    {
      "event_type": "CONTENT_MODIFIED",
      "previous_content": "벤치에 그늘이 필요하다.",
      "changed_content": "벤치에 그늘을 먼저 설치해야 한다.",
      "current_content": "벤치에 그늘을 먼저 설치해야 한다.",
      "paper_region": "main_middle",
      "content_kind": "korean_text",
      "analysis_rationale": "둘째 줄 후반부를 지우개로 지운 뒤 같은 위치에 '그늘을 먼저 설치해야 한다.'를 이어서 작성하는 장면이 관찰됨",
      "uncertainty": 0.08,
      "uncertainty_note": ""
    }
  ]
}

Example B (Hand occlusion preventing reliable reading):
{
  "full_document_text": "학교 운동장에 벤치가 부족하다.\n벤치에 그늘을 먼저 설치해야 한다.",
  "recent_change_summary": "우측 여백에서 필기 움직임이 있으나 오른손에 가려 글자를 정확히 판독하기 어려움",
  "events": [
    {
      "event_type": "OBSERVATION_UNCERTAIN",
      "previous_content": "",
      "changed_content": "",
      "current_content": "",
      "paper_region": "margin_memo_right",
      "content_kind": "memo",
      "analysis_rationale": "구간 내내 오른손과 펜이 우측 여백 글씨를 가려 획을 신뢰성 있게 식별할 수 없음",
      "uncertainty": 0.82,
      "uncertainty_note": "오른손 가림으로 우측 여백 메모 판독 불가"
    }
  ]
}
"""


def build_cached_developer_message(ttl: str = "30m") -> dict[str, Any]:
    """
    Build the leading developer message with an explicit prompt_cache_breakpoint.
    Per OpenAI GPT-6.2/6.3 prompt caching docs, placing reusable instructions in the first
    developer message (instead of top-level `instructions`) makes them eligible for 0.05x
    cached-input reads across students and segments.
    """
    return {
        "role": "developer",
        "content": [
            {
                "type": "input_text",
                "text": SYSTEM_OBSERVATION_INSTRUCTIONS,
                "prompt_cache_breakpoint": {
                    "mode": "explicit",
                    "ttl": ttl,
                },
            }
        ],
    }


def extract_usage_tokens(resp_json: dict[str, Any]) -> tuple[int, int, int, int, int]:
    """Return (input_tokens, cached_tokens, cache_write_30m_tokens, cache_write_12h_tokens, output_tokens)."""
    usage = resp_json.get("usage") or {}
    input_tokens = int(usage.get("input_tokens", 0))
    output_tokens = int(usage.get("output_tokens", 0))
    details = usage.get("input_tokens_details") or {}
    cached_tokens = int(details.get("cached_tokens", 0))
    write_details = details.get("cache_write_tokens_details") or {}
    write_30m = int(write_details.get("ttl_30m_tokens", 0))
    write_12h = int(write_details.get("ttl_12h_tokens", 0))
    if write_30m == 0 and write_12h == 0 and details.get("cache_write_tokens"):
        write_30m = int(details.get("cache_write_tokens", 0))
    return input_tokens, cached_tokens, write_30m, write_12h, output_tokens


@dataclass
class ObservedEventCandidate:
    event_type: str
    previous_content: str = ""
    changed_content: str = ""
    current_content: str = ""
    paper_region: str = "main_body"
    content_kind: str = "korean_text"
    analysis_rationale: str = ""
    uncertainty: float = 0.0
    uncertainty_note: str = ""


@dataclass
class VideoAnalysisResult:
    full_document_text: str
    recent_change_summary: str
    events: list[ObservedEventCandidate] = field(default_factory=list)
    analysis_mode: str = "mock"  # astra_server | astra_client | mock
    data_source: str = "mock"    # real_ai | mock
    openai_file_id: str | None = None
    openai_file_deleted: bool = False
    input_tokens: int = 0
    cached_input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: float = 0.0
    latency_ms: float = 0.0
    raw_response_id: str | None = None


def build_user_prompt(
    previous_full_content: str,
    segment_seq: int,
    duration_sec: float,
    subject: str = "general",
    assignment_context: str = "",
) -> str:
    prev_block = previous_full_content.strip() or "(아직 작성된 내용 없음)"
    topic_line = f"- 수업 주제/과제 참고: {assignment_context}\n" if assignment_context.strip() else ""
    return (
        f"[관찰 컨텍스트]\n"
        f"- 교과/활동 유형: {subject}\n"
        f"{topic_line}"
        f"- 영상 구간 번호: #{segment_seq} (길이 약 {duration_sec:.1f}초)\n"
        f"- 직전 구간까지 누적 기록된 종이 내용:\n"
        f"---\n{prev_block}\n---\n\n"
        f"[요청]\n"
        f"1. 먼저 영상을 `frames`+`audio`로 시간 순서대로 훑어 필기 위치와 손/펜의 움직임을 파악하세요.\n"
        f"2. 잉크가 보이는 필기가 작거나 흐리면 `video_read`의 `crop`으로 필기 줄을 고해상도 확대해 가장 선명한 프레임으로 판독하세요.\n"
        f"3. 만약 뚜껑 닫힌 펜·빈 펜·연한 연필 등으로 잉크 흔적이 남지 않더라도 `WRITING_PAUSED`로 처리하지 말고, `video_read`를 고프레임(8~12fps) + 펜촉 주변 `crop` + `audio`로 호출해 펜촉의 획 궤적과 리듬으로부터 쓴 단어·문장·수식을 완성된 자연스러운 텍스트로 복원하세요.\n"
        f"4. `full_document_text`, `changed_content`, `current_content`에는 `[펜촉 궤적 복원]`, `(추정)`, 자모 나열 같은 디버그 표기를 절대 넣지 말고 학생이 종이에 쓴 깔끔한 문장/수식 형태만 기록하세요 (판독 근거는 `analysis_rationale`에만 작성).\n"
        f"5. 이전 구간의 `(판독 불확실)` 부분이 이번 구간에서 확인되면 실제 글자로 교체하고 JSON 스키마에 맞춰 반환하세요."
    )


def extract_response_output_text(resp_json: dict[str, Any]) -> str:
    if isinstance(resp_json.get("output_text"), str) and resp_json["output_text"].strip():
        return resp_json["output_text"]
    parts: list[str] = []
    for item in resp_json.get("output", []):
        if item.get("type") == "message":
            for c in item.get("content", []):
                if c.get("type") in {"output_text", "text"} and isinstance(c.get("text"), str):
                    parts.append(c["text"])
    return "\n".join(parts).strip()


def parse_structured_observation(raw_text: str, previous_full_content: str) -> tuple[str, str, list[ObservedEventCandidate]]:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:].strip()
    data = json.loads(cleaned)
    full_text = str(data.get("full_document_text", previous_full_content))
    summary = str(data.get("recent_change_summary", ""))
    valid_types = {e.value for e in EventType}
    valid_kinds = {k.value for k in ContentKind}

    events: list[ObservedEventCandidate] = []
    for raw_ev in data.get("events", []):
        ev_type = str(raw_ev.get("event_type", "OBSERVATION_UNCERTAIN"))
        if ev_type not in valid_types:
            ev_type = EventType.OBSERVATION_UNCERTAIN.value
        kind = str(raw_ev.get("content_kind", "korean_text"))
        if kind not in valid_kinds:
            kind = ContentKind.KOREAN_TEXT.value
        uncertainty = float(raw_ev.get("uncertainty", 0.0))
        uncertainty = max(0.0, min(1.0, uncertainty))
        events.append(
            ObservedEventCandidate(
                event_type=ev_type,
                previous_content=str(raw_ev.get("previous_content", "")),
                changed_content=str(raw_ev.get("changed_content", "")),
                current_content=str(raw_ev.get("current_content", "")),
                paper_region=str(raw_ev.get("paper_region", "unknown")),
                content_kind=kind,
                analysis_rationale=str(raw_ev.get("analysis_rationale", "")),
                uncertainty=uncertainty,
                uncertainty_note=str(raw_ev.get("uncertainty_note", "")),
            )
        )
    return full_text, summary, events


class GPT63AstraVideoAnalyzer:
    """Official OpenAI Responses API + video_read client for GPT-6.3 Astra."""

    def __init__(
        self,
        settings: Settings | None = None,
        video_manager: TempVideoManager | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.video_manager = video_manager or TempVideoManager(self.settings)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.settings.openai_api_key}",
        }

    async def _post_with_retry(
        self,
        client: httpx.AsyncClient,
        url: str,
        **kwargs: Any,
    ) -> httpx.Response:
        last_exc: Exception | None = None
        for attempt in range(self.settings.ai_max_retries + 1):
            try:
                resp = await client.post(url, **kwargs)
                if resp.status_code in {429, 500, 502, 503, 504} and attempt < self.settings.ai_max_retries:
                    retry_after = float(resp.headers.get("Retry-After", 1.5 * (2**attempt)))
                    await asyncio.sleep(min(retry_after, 15.0))
                    continue
                resp.raise_for_status()
                return resp
            except httpx.HTTPError as exc:
                last_exc = exc
                if attempt < self.settings.ai_max_retries:
                    await asyncio.sleep(1.0 * (2**attempt))
                    continue
                raise
        assert last_exc is not None
        raise last_exc

    async def analyze_server_execution(
        self,
        video_path: Path,
        previous_full_content: str,
        segment_seq: int,
        duration_sec: float,
        subject: str = "general",
        assignment_context: str = "",
        reasoning_effort: str | None = None,
        store_responses: bool | None = None,
        auto_delete_file: bool | None = None,
    ) -> VideoAnalysisResult:
        """
        Official Hosted Video Read flow:
        1) POST /v1/files (purpose="user_data")
        2) POST /v1/responses with tools=[{"type":"video_read","execution":"server"}]
           and input_video_reference(execution="server", file_id=...)
        3) DELETE /v1/files/{file_id} in finally block for privacy lifecycle compliance.
        """
        t0 = time.perf_counter()
        base_url = self.settings.openai_base_url.rstrip("/")
        effort = reasoning_effort or self.settings.astra_reasoning_effort
        store = self.settings.astra_store_responses if store_responses is None else store_responses
        delete_after = (
            self.settings.astra_auto_delete_uploaded_file
            if auto_delete_file is None
            else auto_delete_file
        )

        file_id: str | None = None
        file_deleted = False

        timeout = httpx.Timeout(self.settings.astra_request_timeout_sec)
        async with httpx.AsyncClient(timeout=timeout) as client:
            try:
                video_bytes = await asyncio.to_thread(video_path.read_bytes)
                upload_resp = await self._post_with_retry(
                    client,
                    f"{base_url}/files",
                    headers=self._headers(),
                    data={"purpose": "user_data"},
                    files={"file": (video_path.name, video_bytes, "video/mp4")},
                )
                file_id = upload_resp.json()["id"]

                payload: dict[str, Any] = {
                    "model": self.settings.openai_model,
                    "store": store,
                    # Explicit mode: cache ONLY the shared developer prefix (0.05x read),
                    # avoiding wasted 1.25x cache-write charges on one-off video segments.
                    "prompt_cache_options": {"mode": "explicit", "ttl": "30m"},
                    "reasoning": {"effort": effort},
                    "tools": [{"type": "video_read", "execution": "server"}],
                    "input": [
                        build_cached_developer_message(ttl="30m"),
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "input_video_reference",
                                    "execution": "server",
                                    "file_id": file_id,
                                },
                                {
                                    "type": "input_text",
                                    "text": build_user_prompt(
                                        previous_full_content=previous_full_content,
                                        segment_seq=segment_seq,
                                        duration_sec=duration_sec,
                                        subject=subject,
                                        assignment_context=assignment_context,
                                    ),
                                },
                            ],
                        },
                    ],
                    "text": {
                        "format": {
                            "type": "json_schema",
                            "name": "handwriting_observation_result",
                            "strict": True,
                            "schema": OBSERVATION_JSON_SCHEMA,
                        }
                    },
                }

                resp = await self._post_with_retry(
                    client,
                    f"{base_url}/responses",
                    headers={**self._headers(), "Content-Type": "application/json"},
                    json=payload,
                )
                resp_json = resp.json()
            finally:
                if file_id and delete_after:
                    try:
                        del_resp = await client.delete(
                            f"{base_url}/files/{file_id}",
                            headers=self._headers(),
                        )
                        file_deleted = del_resp.status_code in {200, 204, 404}
                    except Exception:
                        file_deleted = False

        raw_text = extract_response_output_text(resp_json)
        vr_calls = [
            {
                "t": f"{item.get('start_seconds')}-{item.get('end_seconds')}",
                "mod": item.get("modalities"),
                "fps": (item.get("frames") or {}).get("fps"),
                "crop": bool((item.get("frames") or {}).get("crop")),
            }
            for item in resp_json.get("output", [])
            if item.get("type") == "video_read_call"
        ]
        full_text, summary, events = parse_structured_observation(raw_text, previous_full_content)

        input_tokens, cached_tokens, write_30m, write_12h, output_tokens = extract_usage_tokens(resp_json)
        logger.info(
            "Astra seq=%s effort=%s video_reads=%s in=%s cached=%s out=%s summary=%s",
            segment_seq,
            effort,
            vr_calls,
            input_tokens,
            cached_tokens,
            output_tokens,
            summary[:120],
        )
        cost = estimate_astra_cost_usd(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_input_tokens=cached_tokens,
            cache_write_30m_tokens=write_30m,
            cache_write_12h_tokens=write_12h,
        )
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        return VideoAnalysisResult(
            full_document_text=full_text,
            recent_change_summary=summary,
            events=events,
            analysis_mode="astra_server",
            data_source="real_ai",
            openai_file_id=file_id,
            openai_file_deleted=file_deleted,
            input_tokens=input_tokens,
            cached_input_tokens=cached_tokens,
            output_tokens=output_tokens,
            estimated_cost_usd=cost,
            latency_ms=latency_ms,
            raw_response_id=resp_json.get("id"),
        )

    async def analyze_client_execution(
        self,
        video_path: Path,
        previous_full_content: str,
        segment_seq: int,
        duration_sec: float,
        subject: str = "general",
        assignment_context: str = "",
        reasoning_effort: str | None = None,
        max_rounds: int = 8,
    ) -> VideoAnalysisResult:
        """
        Official Client-Side Video Read flow (stateless, store=false):
        Raw video NEVER leaves our server. We fulfill video_metadata_call and
        video_read_call using local ffprobe/ffmpeg, preserving audio disabled privacy.
        """
        t0 = time.perf_counter()
        base_url = self.settings.openai_base_url.rstrip("/")
        effort = reasoning_effort or self.settings.astra_reasoning_effort
        video_id = f"seg_{segment_seq}_{video_path.stem}"

        input_history: list[dict[str, Any]] = [
            build_cached_developer_message(ttl="30m"),
            {
                "role": "user",
                "content": [
                    {
                        "type": "input_video_reference",
                        "execution": "client",
                        "video_id": video_id,
                    },
                    {
                        "type": "input_text",
                        "text": build_user_prompt(
                            previous_full_content=previous_full_content,
                            segment_seq=segment_seq,
                            duration_sec=duration_sec,
                            subject=subject,
                            assignment_context=assignment_context,
                        ),
                    },
                ],
            },
        ]

        total_input_tokens = 0
        total_cached_tokens = 0
        total_write_30m_tokens = 0
        total_write_12h_tokens = 0
        total_output_tokens = 0
        last_resp_json: dict[str, Any] = {}

        timeout = httpx.Timeout(self.settings.astra_request_timeout_sec)
        async with httpx.AsyncClient(timeout=timeout) as client:
            for _round in range(max_rounds):
                payload: dict[str, Any] = {
                    "model": self.settings.openai_model,
                    "store": False,
                    "include": ["reasoning.encrypted_content"],
                    # Implicit mode + leading explicit developer breakpoint:
                    # Round 1 reuses the shared developer prefix across students;
                    # Rounds 2..N reuse extracted video frames & tool history at 0.05x.
                    "prompt_cache_options": {"mode": "implicit", "ttl": "30m"},
                    "reasoning": {"effort": effort},
                    "tools": [{"type": "video_read", "execution": "client"}],
                    "input": input_history,
                    "text": {
                        "format": {
                            "type": "json_schema",
                            "name": "handwriting_observation_result",
                            "strict": True,
                            "schema": OBSERVATION_JSON_SCHEMA,
                        }
                    },
                }
                resp = await self._post_with_retry(
                    client,
                    f"{base_url}/responses",
                    headers={**self._headers(), "Content-Type": "application/json"},
                    json=payload,
                )
                last_resp_json = resp.json()
                in_tok, cached_tok, w30_tok, w12_tok, out_tok = extract_usage_tokens(last_resp_json)
                total_input_tokens += in_tok
                total_cached_tokens += cached_tok
                total_write_30m_tokens += w30_tok
                total_write_12h_tokens += w12_tok
                total_output_tokens += out_tok

                output_items = last_resp_json.get("output", [])
                pending_tool_outputs: list[dict[str, Any]] = []

                for item in output_items:
                    item_type = item.get("type")
                    if item_type == "video_metadata_call":
                        meta = await self.video_manager.probe_video(video_path)
                        pending_tool_outputs.append(
                            {
                                "type": "video_metadata_call_output",
                                "execution": "client",
                                "call_id": item["call_id"],
                                "output": {
                                    "duration_seconds": meta.duration_seconds,
                                    "width": meta.width,
                                    "height": meta.height,
                                    "source_fps": meta.source_fps,
                                    "has_audio": False,  # Privacy: audio disabled
                                },
                            }
                        )
                    elif item_type == "video_read_call":
                        frames_req = item.get("frames") or {}
                        size_req = frames_req.get("size") or {}
                        try:
                            frames = await self.video_manager.extract_frames_for_client_read(
                                path=video_path,
                                start_seconds=float(item.get("start_seconds", 0.0)),
                                end_seconds=float(item.get("end_seconds", duration_sec)),
                                fps=float(frames_req.get("fps", 2.0)),
                                width=size_req.get("width"),
                                height=size_req.get("height"),
                                crop=frames_req.get("crop"),
                            )
                            pending_tool_outputs.append(
                                {
                                    "type": "video_read_call_output",
                                    "call_id": item["call_id"],
                                    "execution": "client",
                                    "status": "completed",
                                    "output": {"frames": frames},
                                }
                            )
                        except Exception:
                            pending_tool_outputs.append(
                                {
                                    "type": "video_read_call_output",
                                    "call_id": item["call_id"],
                                    "execution": "client",
                                    "status": "completed",
                                    "output": "Requested frame range could not be extracted; try a shorter interval.",
                                }
                            )

                if not pending_tool_outputs:
                    break

                # Stateless continuation per official docs: append full response output then tool outputs
                input_history = [*input_history, *output_items, *pending_tool_outputs]

        raw_text = extract_response_output_text(last_resp_json)
        full_text, summary, events = parse_structured_observation(raw_text, previous_full_content)
        cost = estimate_astra_cost_usd(
            input_tokens=total_input_tokens,
            output_tokens=total_output_tokens,
            cached_input_tokens=total_cached_tokens,
            cache_write_30m_tokens=total_write_30m_tokens,
            cache_write_12h_tokens=total_write_12h_tokens,
        )
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        return VideoAnalysisResult(
            full_document_text=full_text,
            recent_change_summary=summary,
            events=events,
            analysis_mode="astra_client",
            data_source="real_ai",
            openai_file_id=None,
            openai_file_deleted=True,
            input_tokens=total_input_tokens,
            cached_input_tokens=total_cached_tokens,
            output_tokens=total_output_tokens,
            estimated_cost_usd=cost,
            latency_ms=latency_ms,
            raw_response_id=last_resp_json.get("id"),
        )


class MockHandwritingAnalyzer:
    """
    Deterministic mock analyzer used ONLY when OPENAI_API_KEY is absent or AI_ANALYSIS_MODE=mock.
    Always stamps data_source="mock" so mock output is never confused with real GPT-6.3 Astra output.
    """

    DEFAULT_KOREAN_PROGRESSION = [
        (
            "WRITING_STARTED",
            "",
            "학교 운동장에 벤치가 부족하다.",
            "학교 운동장에 벤치가 부족하다.",
            "main_top",
            "[모의] 첫 문장 필기 시작 관찰",
            0.05,
        ),
        (
            "CONTENT_ADDED",
            "",
            "벤치에 그늘이 필요하다.",
            "학교 운동장에 벤치가 부족하다.\n벤치에 그늘이 필요하다.",
            "main_middle",
            "[모의] 두 번째 문장 추가 작성 관찰",
            0.06,
        ),
        (
            "CONTENT_MODIFIED",
            "벤치에 그늘이 필요하다.",
            "벤치에 그늘을 먼저 설치해야 한다.",
            "학교 운동장에 벤치가 부족하다.\n벤치에 그늘을 먼저 설치해야 한다.",
            "main_middle",
            "[모의] 두 번째 문장 일부 지우고 수정 작성 관찰",
            0.08,
        ),
        (
            "WRITING_PAUSED",
            "",
            "",
            "학교 운동장에 벤치가 부족하다.\n벤치에 그늘을 먼저 설치해야 한다.",
            "main_middle",
            "[모의] 약 4초간 필기 도구 정지 관찰 (상태 추론 없음)",
            0.04,
        ),
        (
            "WRITING_RESUMED",
            "",
            "여름철 점심시간에 쉴 곳이 없기 때문이다.",
            "학교 운동장에 벤치가 부족하다.\n벤치에 그늘을 먼저 설치해야 한다.\n여름철 점심시간에 쉴 곳이 없기 때문이다.",
            "main_bottom",
            "[모의] 필기 재개 및 근거 문장 추가 관찰",
            0.07,
        ),
        (
            "CONTENT_MOVED",
            "여름철 점심시간에 쉴 곳이 없기 때문이다.",
            "[여백 메모 -> 본문 상단 이동] 여름철 점심시간에 쉴 곳이 없기 때문이다.",
            "학교 운동장에 벤치가 부족하다.\n여름철 점심시간에 쉴 곳이 없기 때문이다.\n벤치에 그늘을 먼저 설치해야 한다.",
            "main_top",
            "[모의] 문장 위치 이동(화살표 및 재작성) 관찰",
            0.12,
        ),
        (
            "CONTENT_DELETED",
            "학교 운동장에 벤치가 부족하다.",
            "",
            "여름철 점심시간에 쉴 곳이 없기 때문이다.\n벤치에 그늘을 먼저 설치해야 한다.",
            "main_top",
            "[모의] 첫 문장 가로선 삭제 관찰",
            0.09,
        ),
        (
            "OBSERVATION_UNCERTAIN",
            "",
            "(손에 가려진 메모 영역)",
            "여름철 점심시간에 쉴 곳이 없기 때문이다.\n벤치에 그늘을 먼저 설치해야 한다.",
            "margin_memo_right",
            "[모의] 오른손에 의해 우측 여백 메모가 가려져 신뢰성 있게 판독 불가",
            0.78,
        ),
    ]

    async def analyze(
        self,
        previous_full_content: str,
        segment_seq: int,
        duration_sec: float,
        mock_hint: dict[str, Any] | None = None,
        simulated_latency_ms: float = 45.0,
    ) -> VideoAnalysisResult:
        t0 = time.perf_counter()
        if simulated_latency_ms > 0:
            await asyncio.sleep(simulated_latency_ms / 1000.0)

        if mock_hint:
            ev = ObservedEventCandidate(
                event_type=str(mock_hint.get("event_type", EventType.CONTENT_ADDED.value)),
                previous_content=str(mock_hint.get("previous_content", "")),
                changed_content=str(mock_hint.get("changed_content", "")),
                current_content=str(mock_hint.get("current_content", "")),
                paper_region=str(mock_hint.get("paper_region", "main_body")),
                content_kind=str(mock_hint.get("content_kind", ContentKind.KOREAN_TEXT.value)),
                analysis_rationale=str(
                    mock_hint.get("analysis_rationale", "[모의] 테스트 힌트 기반 이벤트 생성")
                ),
                uncertainty=float(mock_hint.get("uncertainty", 0.05)),
                uncertainty_note=str(mock_hint.get("uncertainty_note", "")),
            )
            full_text = str(mock_hint.get("full_document_text", ev.current_content or previous_full_content))
            summary = str(mock_hint.get("recent_change_summary", f"[모의] {ev.event_type}"))
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return VideoAnalysisResult(
                full_document_text=full_text,
                recent_change_summary=summary,
                events=[ev],
                analysis_mode="mock",
                data_source="mock",
                openai_file_deleted=True,
                latency_ms=latency_ms,
            )

        idx = (max(1, segment_seq) - 1) % len(self.DEFAULT_KOREAN_PROGRESSION)
        ev_type, prev_c, changed_c, full_doc, region, rationale, unc = self.DEFAULT_KOREAN_PROGRESSION[idx]
        ev = ObservedEventCandidate(
            event_type=ev_type,
            previous_content=prev_c,
            changed_content=changed_c,
            current_content=changed_c or full_doc.splitlines()[-1] if full_doc else "",
            paper_region=region,
            content_kind=ContentKind.KOREAN_TEXT.value,
            analysis_rationale=rationale,
            uncertainty=unc,
            uncertainty_note="손에 의한 일시적 가림(모의)" if unc > 0.5 else "",
        )
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return VideoAnalysisResult(
            full_document_text=full_doc,
            recent_change_summary=f"[모의 데이터] 구간 #{segment_seq}: {ev_type}",
            events=[ev],
            analysis_mode="mock",
            data_source="mock",
            openai_file_deleted=True,
            input_tokens=0,
            cached_input_tokens=0,
            output_tokens=0,
            estimated_cost_usd=0.0,
            latency_ms=latency_ms,
        )


class VideoAnalysisService:
    """Unified entry point selecting official GPT-6.3 Astra modes or explicit mock mode."""

    def __init__(
        self,
        settings: Settings | None = None,
        video_manager: TempVideoManager | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.video_manager = video_manager or TempVideoManager(self.settings)
        self.astra = GPT63AstraVideoAnalyzer(self.settings, self.video_manager)
        self.mock = MockHandwritingAnalyzer()

    def resolve_mode(self, requested_mode: str | None = None) -> str:
        mode = requested_mode or self.settings.ai_analysis_mode
        if mode == "mock":
            return "mock"
        if not self.settings.has_openai_api_key:
            return "mock"
        if mode == "astra_client":
            return "astra_client"
        return "astra_server"

    async def analyze_segment(
        self,
        video_path: Path,
        previous_full_content: str,
        segment_seq: int,
        duration_sec: float,
        subject: str = "general",
        assignment_context: str = "",
        session_ai_settings: dict[str, Any] | None = None,
        mock_hint: dict[str, Any] | None = None,
    ) -> VideoAnalysisResult:
        cfg = session_ai_settings or {}
        mode = self.resolve_mode(cfg.get("analysis_mode"))

        if mode == "astra_server":
            return await self.astra.analyze_server_execution(
                video_path=video_path,
                previous_full_content=previous_full_content,
                segment_seq=segment_seq,
                duration_sec=duration_sec,
                subject=subject,
                assignment_context=assignment_context,
                reasoning_effort=cfg.get("reasoning_effort"),
                store_responses=cfg.get("store_responses"),
                auto_delete_file=cfg.get("auto_delete_uploaded_file"),
            )
        if mode == "astra_client":
            return await self.astra.analyze_client_execution(
                video_path=video_path,
                previous_full_content=previous_full_content,
                segment_seq=segment_seq,
                duration_sec=duration_sec,
                subject=subject,
                assignment_context=assignment_context,
                reasoning_effort=cfg.get("reasoning_effort"),
            )
        return await self.mock.analyze(
            previous_full_content=previous_full_content,
            segment_seq=segment_seq,
            duration_sec=duration_sec,
            mock_hint=mock_hint,
        )
