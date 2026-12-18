import React, { useCallback, useEffect, useState } from "react";
import {
  Download,
  Users,
  ClipboardCheck,
  FileCheck2,
  CheckCircle2,
  ChevronRight,
  ChevronDown,
  ChevronUp,
  BookOpen,
  BrainCircuit,
  MessageSquareQuote,
  ArrowRight,
  X,
  Circle,
} from "lucide-react";
import { api } from "../api/client";
import type {
  EdtechOverview,
  GrowthMatrixResponse,
  GrowthStudentCard,
  SessionSummary,
  StudentCard,
} from "../types/domain";
import type { ToastNotice } from "../App";

interface Props {
  session: SessionSummary;
  students: StudentCard[];
  edtechOverview?: EdtechOverview | null;
  onRefresh: () => Promise<void>;
  onSessionDeleted: () => Promise<void>;
  onSelectStudent?: (studentId: string) => void;
  onNotify: (n: ToastNotice) => void;
}

function renderWithUnderlines(text: string, underlined: string[]) {
  if (!underlined || underlined.length === 0) return text;
  let parts: Array<{ text: string; highlight: boolean }> = [{ text, highlight: false }];
  for (const phrase of underlined) {
    if (!phrase) continue;
    const nextParts: Array<{ text: string; highlight: boolean }> = [];
    for (const chunk of parts) {
      if (chunk.highlight || !chunk.text.includes(phrase)) {
        nextParts.push(chunk);
        continue;
      }
      const split = chunk.text.split(phrase);
      split.forEach((seg, idx) => {
        if (seg) nextParts.push({ text: seg, highlight: false });
        if (idx < split.length - 1) nextParts.push({ text: phrase, highlight: true });
      });
    }
    parts = nextParts;
  }
  return parts.map((p, i) =>
    p.highlight ? (
      <span
        key={i}
        className="underline decoration-2 decoration-[#C22659] underline-offset-4 bg-[#FFE1EC]/85 font-bold text-[#201A24] px-0.5 rounded"
      >
        {p.text}
      </span>
    ) : (
      <React.Fragment key={i}>{p.text}</React.Fragment>
    )
  );
}

export const PostSessionArchive: React.FC<Props> = ({
  session,
  students,
  edtechOverview,
  onRefresh,
  onSessionDeleted,
  onSelectStudent,
  onNotify,
}) => {
  const [busy, setBusy] = useState(false);
  const [tableTab, setTableTab] = useState<"all" | "approved">("all");
  const [exportOptionsOpen, setExportOptionsOpen] = useState(false);
  const [deleteConfirmOpen, setDeleteConfirmOpen] = useState(false);
  const [matrix, setMatrix] = useState<GrowthMatrixResponse | null>(null);
  const [selectedCell, setSelectedCell] = useState<{ dim: string; stage: string } | null>(null);
  const [selectedCard, setSelectedCard] = useState<GrowthStudentCard | null>(null);

  const loadMatrix = useCallback(async () => {
    try {
      const m = await api.getGrowthMatrix(session.id);
      setMatrix(m);
      const preferredRow = m.rows.find((r) => r.dimension === "독자 첫 행동 · 결정 순서");
      if (preferredRow && (preferredRow.students_by_stage["after_teacher"] || []).length > 0) {
        setSelectedCell({ dim: "독자 첫 행동 · 결정 순서", stage: "after_teacher" });
        setSelectedCard(preferredRow.students_by_stage["after_teacher"][0]);
      } else {
        for (const r of m.rows) {
          for (const stg of m.stages) {
            const list = r.students_by_stage[stg.key] || [];
            if (list.length > 0) {
              setSelectedCell({ dim: r.dimension, stage: stg.key });
              setSelectedCard(list[0]);
              return;
            }
          }
        }
      }
    } catch {
      // ignore
    }
  }, [session.id]);

  useEffect(() => {
    loadMatrix();
  }, [loadMatrix, students.length]);

  const approvedStudents = students.filter((s) => s.export_approved);
  const interviewCompletedCount = (edtechOverview?.students || []).filter(
    (s) => s.interview_completed
  ).length;

  const visibleRows = tableTab === "approved" ? approvedStudents : students;

  const handleToggleApprove = async (st: StudentCard) => {
    await api.setExportApproval(session.id, st.id, !st.export_approved);
    await onRefresh();
  };

  const handleDownloadExport = async (includeUnapproved: boolean) => {
    setBusy(true);
    try {
      const data = await api.exportSession(session.id, includeUnapproved);
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `robo_${session.join_code}_${includeUnapproved ? "all" : "approved"}.json`;
      a.click();
      URL.revokeObjectURL(url);
      onNotify({
        message: includeUnapproved
          ? `전체 기록 ${students.length}건을 저장했어요`
          : `승인본 ${approvedStudents.length}건을 저장했어요`,
        tone: "success",
      });
    } catch {
      onNotify({
        message: "기록을 저장하지 못했어요",
        tone: "error",
        persistent: true,
        actionLabel: "다시 저장",
        onAction: () => handleDownloadExport(includeUnapproved),
      });
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteSession = async () => {
    setBusy(true);
    try {
      await api.deleteSession(session.id);
      setDeleteConfirmOpen(false);
      await onSessionDeleted();
    } finally {
      setBusy(false);
    }
  };

  const activeCellList: GrowthStudentCard[] =
    matrix && selectedCell
      ? matrix.rows.find((r) => r.dimension === selectedCell.dim)?.students_by_stage[
          selectedCell.stage
        ] || []
      : [];

  return (
    <div className="space-y-6">
      {/* Header Row matching 06_수업 기록.png */}
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl sm:text-[26px] font-extrabold text-[#201A24] tracking-tight">
          수업 기록
        </h1>
        <span className="px-3 py-1 rounded-full bg-[#EFE9EE] text-[#5F5563] text-xs font-bold">
          {session.status === "ended"
            ? "수업 종료"
            : session.status === "active"
            ? "수업 중"
            : "준비 중"}
        </span>
      </div>

      {/* 3-Column Summary Card (Matches 06_수업 기록.png) */}
      <div className="robo-card rounded-3xl p-5 sm:p-6 grid grid-cols-1 sm:grid-cols-3 divide-y sm:divide-y-0 sm:divide-x divide-[#F3E2EA]">
        <div className="flex items-center gap-4 py-2 sm:py-0 sm:pr-6">
          <div className="w-11 h-11 rounded-2xl bg-[#FFF0F5] flex items-center justify-center shrink-0">
            <Users className="w-5 h-5 text-[#C22659]" />
          </div>
          <div>
            <div className="text-xs font-semibold text-[#6E6070]">참여 학생</div>
            <div className="text-2xl font-extrabold text-[#201A24] tabular-nums">
              {students.length}명
            </div>
          </div>
        </div>

        <div className="flex items-center gap-4 py-3 sm:py-0 sm:px-6">
          <div className="w-11 h-11 rounded-2xl bg-[#FFF0F5] flex items-center justify-center shrink-0">
            <ClipboardCheck className="w-5 h-5 text-[#C22659]" />
          </div>
          <div>
            <div className="text-xs font-semibold text-[#6E6070]">면담 완료</div>
            <div className="text-2xl font-extrabold text-[#201A24] tabular-nums">
              {interviewCompletedCount}명
            </div>
          </div>
        </div>

        <div className="flex items-center gap-4 pt-3 sm:pt-0 sm:pl-6">
          <div className="w-11 h-11 rounded-2xl bg-[#FFF0F5] flex items-center justify-center shrink-0">
            <FileCheck2 className="w-5 h-5 text-[#C22659]" />
          </div>
          <div>
            <div className="text-xs font-semibold text-[#6E6070]">승인된 기록</div>
            <div className="text-2xl font-extrabold text-[#201A24] tabular-nums">
              {approvedStudents.length}건
            </div>
          </div>
        </div>
      </div>

      {/* Main Records Table Card (Matches 06_수업 기록.png) */}
      <div className="robo-card rounded-3xl overflow-hidden">
        <div className="px-6 pt-5 pb-3 flex flex-wrap items-center justify-between gap-3 border-b border-[#F3E2EA]">
          <div className="flex items-center gap-6">
            <button
              type="button"
              onClick={() => setTableTab("all")}
              className={`pb-2.5 text-sm font-extrabold border-b-2 transition tabular-nums ${
                tableTab === "all"
                  ? "border-[#C22659] text-[#C22659]"
                  : "border-transparent text-[#6E6070] hover:text-[#201A24]"
              }`}
            >
              전체 {students.length}
            </button>
            <button
              type="button"
              onClick={() => setTableTab("approved")}
              className={`pb-2.5 text-sm font-extrabold border-b-2 transition tabular-nums ${
                tableTab === "approved"
                  ? "border-[#C22659] text-[#C22659]"
                  : "border-transparent text-[#6E6070] hover:text-[#201A24]"
              }`}
            >
              승인 {approvedStudents.length}
            </button>
          </div>

          <button
            type="button"
            disabled={busy || approvedStudents.length === 0}
            onClick={() => handleDownloadExport(false)}
            className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl bg-[#C22659] hover:bg-[#A91E4B] text-white text-xs sm:text-[13px] font-bold shadow-sm transition disabled:opacity-40"
          >
            <Download className="w-4 h-4" />
            <span>승인본 저장</span>
          </button>
        </div>

        {visibleRows.length === 0 ? (
          <div className="py-12 text-center space-y-3">
            <p className="text-sm font-bold text-[#201A24]">
              {tableTab === "approved" ? "승인된 기록이 없어요" : "기록된 학생 데이터가 없어요"}
            </p>
            {tableTab === "approved" && (
              <button
                type="button"
                onClick={() => setTableTab("all")}
                className="px-4 py-2 rounded-xl bg-[#FFE1EC] text-[#C22659] text-xs font-bold"
              >
                전체 보기
              </button>
            )}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs sm:text-[13.5px]">
              <thead className="bg-[#FFF9FB] border-b border-[#F3E2EA] text-[#6E6070] font-bold">
                <tr>
                  <th className="px-6 py-3">학생</th>
                  <th className="px-4 py-3">최종 구절</th>
                  <th className="px-4 py-3 whitespace-nowrap">작성 단계</th>
                  <th className="px-4 py-3 whitespace-nowrap">상태</th>
                  <th className="px-4 py-3 w-10" />
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F6E8EE]">
                {visibleRows.map((st) => (
                  <tr
                    key={st.id}
                    className="hover:bg-[#FFF7FA] transition-colors"
                  >
                    <td className="px-6 py-3.5 font-extrabold text-[#201A24] whitespace-nowrap">
                      {st.display_label}
                    </td>
                    <td className="px-4 py-3.5 text-[#201A24] max-w-md truncate">
                      {st.current_content_preview || "—"}
                    </td>
                    <td className="px-4 py-3.5 text-[#6E6070] font-semibold whitespace-nowrap">
                      {st.current_document_version >= 2
                        ? `고쳐쓰기 (${st.current_document_version}단계)`
                        : `${st.current_document_version}단계`}
                    </td>
                    <td className="px-4 py-3.5 whitespace-nowrap">
                      <button
                        type="button"
                        onClick={() => handleToggleApprove(st)}
                        className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-bold transition ${
                          st.export_approved
                            ? "bg-[#E6F9F2] text-[#0A7B56] hover:bg-[#D4F4E7]"
                            : "bg-[#F3EEF1] text-[#6E6070] hover:bg-[#FFE1EC] hover:text-[#C22659]"
                        }`}
                      >
                        {st.export_approved ? (
                          <CheckCircle2 className="w-3.5 h-3.5 text-[#10B981]" />
                        ) : (
                          <Circle className="w-3.5 h-3.5 text-[#A596A6]" />
                        )}
                        <span>{st.export_approved ? "승인" : "승인 대기"}</span>
                      </button>
                    </td>
                    <td className="px-4 py-3.5 text-right">
                      {onSelectStudent && (
                        <button
                          type="button"
                          onClick={() => onSelectStudent(st.id)}
                          className="p-1.5 rounded-lg text-[#8C7C8C] hover:text-[#C22659] hover:bg-[#FFF0F5]"
                          aria-label={`${st.display_label} 글 보기`}
                        >
                          <ChevronRight className="w-4 h-4" />
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {/* Footer: 내보내기 옵션 ∨  |  수업 기록 삭제 (Separated per Robo Spec) */}
        <div className="px-6 py-4 bg-[#FFFBFD] border-t border-[#F3E2EA] flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={() => setExportOptionsOpen((v) => !v)}
              className="inline-flex items-center gap-1 text-xs font-bold text-[#4C3F4E] hover:text-[#C22659]"
            >
              <span>내보내기 옵션</span>
              {exportOptionsOpen ? (
                <ChevronUp className="w-4 h-4" />
              ) : (
                <ChevronDown className="w-4 h-4" />
              )}
            </button>

            {exportOptionsOpen && (
              <button
                type="button"
                disabled={busy}
                onClick={() => handleDownloadExport(true)}
                className="robo-fade inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-[#E8CFD9] bg-white hover:bg-[#FFF0F5] text-xs font-bold text-[#201A24]"
              >
                <Download className="w-3.5 h-3.5 text-[#C22659]" />
                전체 기록 저장 ({students.length}명)
              </button>
            )}
          </div>

          <button
            type="button"
            disabled={busy}
            onClick={() => setDeleteConfirmOpen(true)}
            className="text-xs font-bold text-[#D92D53] hover:text-[#A91E4B] hover:underline"
          >
            수업 기록 삭제
          </button>
        </div>
      </div>

      {/* 4×5 Growth Matrix ("글에서 어떤 변화가 읽혔나?") — 100% preserved in Robo styling */}
      {matrix && matrix.total_students > 0 && (
        <div className="robo-card rounded-3xl p-6 space-y-5">
          <div className="space-y-2">
            <h2 className="text-base sm:text-lg font-extrabold text-[#201A24] flex items-center gap-2">
              <BookOpen className="w-5 h-5 text-[#C22659]" />
              글에서 어떤 변화가 읽혔나? (초고 · 고쳐쓰기 시점 분포)
            </h2>
            <p className="text-xs text-[#6E6070]">{matrix.interpretation_notice}</p>
            <div className="rounded-2xl bg-[#FFF3F7] border border-[#F6D6E2] px-4 py-2.5 text-xs text-[#4C3F4E] flex items-center gap-2">
              <BrainCircuit className="w-4 h-4 text-[#C22659] shrink-0" />
              <span>
                <strong className="text-[#201A24]">AI 수업 후 정리 보조:</strong> 필기 타임라인·피드백 수신 시각·초고→최종 의미 벡터 이동폭(Δ)을 대조해 목표 표현이 처음 나타난 시점을 정리해요.
              </span>
            </div>
          </div>

          <div className="overflow-x-auto rounded-2xl border border-[#F1DCE5]">
            <table className="w-full text-xs text-center">
              <thead className="bg-[#FFF7FA] border-b border-[#F1DCE5] text-[#4C3F4E] font-bold">
                <tr>
                  <th className="px-4 py-3 text-left">살펴본 점</th>
                  {matrix.stages.map((stg) => (
                    <th key={stg.key} className="px-4 py-3">
                      {stg.label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F6E8EE]">
                {matrix.rows.map((row) => (
                  <tr key={row.dimension} className="hover:bg-[#FFFBFD]">
                    <td className="px-4 py-3 text-left font-extrabold text-[#201A24]">
                      {row.dimension}
                    </td>
                    {matrix.stages.map((stg) => {
                      const cnt = row.counts[stg.key] || 0;
                      const isSelected =
                        selectedCell?.dim === row.dimension && selectedCell?.stage === stg.key;
                      return (
                        <td key={stg.key} className="px-3 py-2.5">
                          <button
                            type="button"
                            disabled={cnt === 0}
                            onClick={() => {
                              setSelectedCell({ dim: row.dimension, stage: stg.key });
                              const list = row.students_by_stage[stg.key] || [];
                              setSelectedCard(list[0] || null);
                            }}
                            className={`min-w-[44px] px-3 py-1.5 rounded-xl font-extrabold transition tabular-nums ${
                              cnt === 0
                                ? "text-[#D9C7D0] cursor-default"
                                : isSelected
                                ? "bg-[#C22659] text-white shadow-sm"
                                : stg.key === "recheck"
                                ? "bg-[#FFF4DF] text-[#B45309] hover:bg-[#FDE8C1] border border-[#F7DA9E]"
                                : "bg-[#FFE1EC] text-[#C22659] hover:bg-[#FFD0E1]"
                            }`}
                          >
                            {cnt}
                          </button>
                        </td>
                      );
                    })}
                  </tr>
                ))}
                <tr className="bg-[#FFF7FA] font-extrabold text-[#201A24] border-t border-[#F1DCE5]">
                  <td className="px-4 py-3 text-left">합계 {matrix.total_students}명</td>
                  {matrix.stages.map((stg) => (
                    <td key={stg.key} className="px-4 py-3 tabular-nums">
                      {matrix.column_totals[stg.key] || 0}
                    </td>
                  ))}
                </tr>
              </tbody>
            </table>
          </div>

          {/* Drill-down Case Reader ("교사가 다시 읽은 글") */}
          {selectedCard && (
            <div className="rounded-3xl border border-[#F3D1DF] bg-[#FFF7FA] p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="text-sm font-extrabold text-[#201A24]">
                    교사가 다시 읽은 {selectedCard.display_label}의 글
                  </span>
                  <span className="px-2.5 py-0.5 rounded-full bg-[#FFE1EC] text-[#C22659] text-[11px] font-bold">
                    {selectedCard.focus_dimension}
                  </span>
                </div>

                {activeCellList.length > 1 && (
                  <div className="flex flex-wrap gap-1.5">
                    {activeCellList.map((c) => (
                      <button
                        key={c.student_id}
                        type="button"
                        onClick={() => setSelectedCard(c)}
                        className={`px-2.5 py-1 rounded-xl text-xs font-bold border transition ${
                          selectedCard.student_id === c.student_id
                            ? "bg-[#C22659] text-white border-[#C22659]"
                            : "bg-white text-[#201A24] border-[#EED3DF] hover:bg-[#FFF0F5]"
                        }`}
                      >
                        {c.display_label}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {selectedCard.ai_growth_note && (
                <div className="rounded-2xl bg-white border border-[#F1DCE5] px-4 py-2.5 text-xs flex flex-wrap items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 text-[#201A24] font-semibold">
                    <BrainCircuit className="w-3.5 h-3.5 text-[#C22659] shrink-0" />
                    {selectedCard.ai_growth_note}
                  </span>
                  {typeof selectedCard.semantic_shift === "number" && (
                    <span className="px-2.5 py-0.5 rounded-lg bg-[#FFE1EC] text-[#C22659] font-mono font-bold text-[11px]">
                      벡터 변화 Δ {selectedCard.semantic_shift.toFixed(2)}
                    </span>
                  )}
                </div>
              )}

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs sm:text-sm">
                <div className="rounded-2xl bg-white border border-[#EFE0E7] p-4 space-y-1.5">
                  <div className="text-xs font-bold text-[#6E6070]">초고</div>
                  <p className="text-[#4C3F4E] leading-relaxed">{selectedCard.initial_excerpt}</p>
                </div>
                <div className="rounded-2xl bg-white border border-[#F3C8D9] p-4 space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold text-[#C22659]">
                      고친 글 (밑줄: 인정·기준 연결)
                    </span>
                    {onSelectStudent && (
                      <button
                        type="button"
                        onClick={() => onSelectStudent(selectedCard.student_id)}
                        className="inline-flex items-center gap-1 text-[11px] font-bold text-[#C22659] hover:underline"
                      >
                        전체 타임라인 <ArrowRight className="w-3 h-3" />
                      </button>
                    )}
                  </div>
                  <p className="text-[#201A24] leading-relaxed font-medium">
                    {renderWithUnderlines(selectedCard.final_excerpt, selectedCard.underlined_phrases)}
                  </p>
                </div>
              </div>

              {(selectedCard.intended_first_action || selectedCard.peer_first_read_action) && (
                <div className="rounded-2xl bg-white border border-[#CBEAD9] p-4 grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
                  <div>
                    <div className="text-[11px] font-bold text-[#6E6070] mb-0.5">
                      활동지 ③ · 글쓴이가 바란 첫 행동
                    </div>
                    <p className="text-[#201A24] leading-relaxed">{selectedCard.intended_first_action}</p>
                  </div>
                  <div>
                    <div className="text-[11px] font-bold text-[#B45309] mb-0.5">
                      짝이 처음 읽은 행동 (
                      {selectedCard.peer_pointed_phrase ? `“${selectedCard.peer_pointed_phrase}”` : "첫 읽기"})
                    </div>
                    <p className="text-[#201A24] leading-relaxed">{selectedCard.peer_first_read_action}</p>
                  </div>
                  <div>
                    <div className="text-[11px] font-bold text-[#0A7B56] mb-0.5">
                      고친 뒤 짝 재독 확인
                    </div>
                    <p className="text-[#201A24] leading-relaxed">{selectedCard.peer_reread_action}</p>
                  </div>
                </div>
              )}

              {(selectedCard.peer_feedback_note ||
                selectedCard.teacher_question_note ||
                selectedCard.student_reflection) && (
                <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
                  {selectedCard.peer_feedback_note && (
                    <div className="rounded-2xl bg-white border border-[#EFE0E7] p-3.5">
                      <div className="font-bold text-[#0A7B56] mb-1">짝과 나눈 말</div>
                      <p className="text-[#4C3F4E] leading-relaxed">{selectedCard.peer_feedback_note}</p>
                    </div>
                  )}
                  {selectedCard.teacher_question_note && (
                    <div className="rounded-2xl bg-white border border-[#EFE0E7] p-3.5">
                      <div className="font-bold text-[#C22659] mb-1">선생님 질문</div>
                      <p className="text-[#4C3F4E] leading-relaxed">
                        “{selectedCard.teacher_question_note}”
                      </p>
                    </div>
                  )}
                  {selectedCard.student_reflection && (
                    <div className="rounded-2xl bg-[#FFF8EB] border border-[#F7DFAC] p-3.5">
                      <div className="font-bold text-[#92400E] mb-1 flex items-center gap-1">
                        <MessageSquareQuote className="w-3.5 h-3.5" /> 학생이 남긴 말
                      </div>
                      <p className="text-[#201A24] leading-relaxed">
                        “{selectedCard.student_reflection}”
                      </p>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {/* 활동지 ④ Next Lesson Starter */}
          <div className="rounded-2xl bg-[#FFF0F5] border border-[#F6D3E1] p-4">
            <div className="text-xs font-extrabold text-[#C22659]">
              {matrix.next_lesson_starter.title}
            </div>
            <p className="text-xs text-[#201A24] mt-1 leading-relaxed">
              {matrix.next_lesson_starter.prompt}
            </p>
          </div>
        </div>
      )}

      {/* Session Delete Confirmation Modal (Verifies session name & count per Robo Spec) */}
      {deleteConfirmOpen && (
        <div
          className="fixed inset-0 z-50 bg-[#201A24]/45 flex items-center justify-center p-4"
          onClick={() => setDeleteConfirmOpen(false)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="robo-scale bg-white rounded-3xl border border-[#F1DCE5] shadow-2xl p-6 max-w-md w-full space-y-4"
          >
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-extrabold text-[#201A24]">수업 기록을 삭제할까요?</h2>
              <button
                type="button"
                onClick={() => setDeleteConfirmOpen(false)}
                className="p-1 rounded-lg text-[#6E6070] hover:bg-[#FFF0F5]"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <p className="text-xs sm:text-[13px] text-[#4C3F4E] leading-relaxed">
              <strong className="text-[#201A24]">{session.title}</strong>의 학생 기록{" "}
              <strong className="text-[#C22659]">{students.length}명</strong>과 피드백 내역이 영구 삭제되며 되돌릴 수 없어요.
            </p>
            <div className="flex items-center justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={() => setDeleteConfirmOpen(false)}
                className="px-4 py-2.5 rounded-xl border border-[#E8CFD9] text-xs font-bold text-[#4C3F4E]"
              >
                취소
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={handleDeleteSession}
                className="px-4 py-2.5 rounded-xl bg-[#D92D53] hover:bg-[#A91E4B] text-white text-xs font-bold transition disabled:opacity-50"
              >
                영구 삭제
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
