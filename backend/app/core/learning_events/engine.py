from __future__ import annotations

import difflib
import hashlib
import re
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ai.astra_client import ObservedEventCandidate, VideoAnalysisResult
from app.db.models import LearningEvent, StudentParticipant
from app.schemas.domain import DiffLine, EventType


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def make_event_fingerprint(ev: ObservedEventCandidate) -> str:
    raw = "|".join(
        [
            ev.event_type,
            normalize_text(ev.previous_content),
            normalize_text(ev.changed_content),
            normalize_text(ev.current_content),
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def compute_diff(previous_text: str, current_text: str) -> list[DiffLine]:
    prev_lines = [ln for ln in (previous_text or "").splitlines()]
    curr_lines = [ln for ln in (current_text or "").splitlines()]
    matcher = difflib.SequenceMatcher(a=prev_lines, b=curr_lines)
    diff: list[DiffLine] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for ln in prev_lines[i1:i2]:
                diff.append(DiffLine(op="equal", previous=ln, current=ln))
        elif tag == "insert":
            for ln in curr_lines[j1:j2]:
                diff.append(DiffLine(op="added", previous="", current=ln))
        elif tag == "delete":
            for ln in prev_lines[i1:i2]:
                diff.append(DiffLine(op="deleted", previous=ln, current=""))
        elif tag == "replace":
            p_chunk = prev_lines[i1:i2]
            c_chunk = curr_lines[j1:j2]
            pair_len = max(len(p_chunk), len(c_chunk))
            for idx in range(pair_len):
                p_ln = p_chunk[idx] if idx < len(p_chunk) else ""
                c_ln = c_chunk[idx] if idx < len(c_chunk) else ""
                if p_ln and c_ln:
                    diff.append(DiffLine(op="modified", previous=p_ln, current=c_ln))
                elif c_ln:
                    diff.append(DiffLine(op="added", previous="", current=c_ln))
                elif p_ln:
                    diff.append(DiffLine(op="deleted", previous=p_ln, current=""))
    return diff


class LearningEventEngine:
    """
    Validates & normalizes AI observations into an ordered, deduplicated event log,
    while preserving both:
      1) Current complete document state
      2) Full revision history with point-in-time reconstruction
    """

    async def apply_analysis_result(
        self,
        db: AsyncSession,
        student: StudentParticipant,
        segment_seq: int,
        analysis: VideoAnalysisResult,
    ) -> list[LearningEvent]:
        # Guard against stale / out-of-order application
        if segment_seq <= student.last_segment_seq:
            return []

        previous_full = student.current_content or ""

        # Fetch recent fingerprints to prevent boundary duplication across segments
        recent_events = list(
            (
                await db.scalars(
                    select(LearningEvent)
                    .where(LearningEvent.student_id == student.id)
                    .order_by(LearningEvent.document_version.desc())
                    .limit(12)
                )
            ).all()
        )
        recent_fingerprints = {ev.content_fingerprint for ev in recent_events if ev.content_fingerprint}
        existing_norm_lines = {normalize_text(ln) for ln in previous_full.splitlines() if ln.strip()}

        # Protect against accidental deletion when an AI segment returns empty text without an explicit delete event
        has_explicit_delete_or_modify = any(
            c.event_type in {EventType.CONTENT_DELETED.value, EventType.CONTENT_MODIFIED.value}
            for c in analysis.events
        )
        candidate_full = (analysis.full_document_text or "").strip()
        if not candidate_full and previous_full and not has_explicit_delete_or_modify:
            candidate_full = previous_full

        # Also protect against unexpected massive truncation without explicit deletion
        if (
            previous_full
            and candidate_full
            and len(candidate_full) < int(len(previous_full) * 0.4)
            and not has_explicit_delete_or_modify
        ):
            # Merge missing lines rather than silently losing previously confirmed handwriting
            merged_lines = list(previous_full.splitlines())
            for ln in candidate_full.splitlines():
                if normalize_text(ln) not in existing_norm_lines:
                    merged_lines.append(ln)
            candidate_full = "\n".join(merged_lines)

        created_events: list[LearningEvent] = []
        version = student.current_document_version

        for cand in analysis.events:
            fp = make_event_fingerprint(cand)
            # Skip exact duplicate of a recently recorded content event
            if fp in recent_fingerprints and cand.event_type in {
                EventType.CONTENT_ADDED.value,
                EventType.WRITING_STARTED.value,
                EventType.CONTENT_MODIFIED.value,
            }:
                continue

            # Skip CONTENT_ADDED if that exact normalized line already existed in previous_full
            if (
                cand.event_type == EventType.CONTENT_ADDED.value
                and cand.changed_content
                and normalize_text(cand.changed_content) in existing_norm_lines
            ):
                continue

            version += 1
            ev = LearningEvent(
                session_id=student.session_id,
                student_id=student.id,
                student_code=student.student_code,
                occurred_at=utcnow(),
                segment_seq=segment_seq,
                event_type=cand.event_type,
                previous_content=cand.previous_content,
                changed_content=cand.changed_content,
                current_content=cand.current_content or candidate_full,
                paper_region=cand.paper_region or "unknown",
                content_kind=cand.content_kind or "korean_text",
                analysis_rationale=cand.analysis_rationale,
                uncertainty=cand.uncertainty,
                uncertainty_note=cand.uncertainty_note,
                document_version=version,
                full_document_snapshot=candidate_full,
                content_fingerprint=fp,
                data_source=analysis.data_source,
            )
            db.add(ev)
            created_events.append(ev)
            recent_fingerprints.add(fp)

        # Update student's current state
        student.last_segment_seq = segment_seq
        student.last_analyzed_at = utcnow()
        student.data_source = analysis.data_source
        if created_events:
            student.current_document_version = version
            student.current_content = candidate_full
            student.recent_change_summary = (
                analysis.recent_change_summary
                or f"{created_events[-1].event_type}: {created_events[-1].changed_content[:80]}"
            )[:500]
        elif candidate_full and candidate_full != previous_full:
            student.current_content = candidate_full

        await db.flush()
        return created_events

    async def get_student_events(self, db: AsyncSession, student_id: str) -> list[LearningEvent]:
        res = await db.scalars(
            select(LearningEvent)
            .where(LearningEvent.student_id == student_id)
            .order_by(LearningEvent.document_version.asc(), LearningEvent.occurred_at.asc())
        )
        return list(res.all())

    async def get_snapshot_at_version(
        self, db: AsyncSession, student_id: str, document_version: int
    ) -> tuple[LearningEvent | None, str, list[DiffLine]]:
        target = await db.scalar(
            select(LearningEvent).where(
                LearningEvent.student_id == student_id,
                LearningEvent.document_version <= document_version,
            ).order_by(LearningEvent.document_version.desc()).limit(1)
        )
        if target is None:
            return None, "", []

        prev = await db.scalar(
            select(LearningEvent).where(
                LearningEvent.student_id == student_id,
                LearningEvent.document_version < target.document_version,
            ).order_by(LearningEvent.document_version.desc()).limit(1)
        )
        prev_text = prev.full_document_snapshot if prev else ""
        diff = compute_diff(prev_text, target.full_document_snapshot)
        return target, target.full_document_snapshot, diff
