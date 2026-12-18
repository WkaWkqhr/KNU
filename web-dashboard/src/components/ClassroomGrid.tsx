import React, { useEffect, useMemo, useState } from "react";
import {
  Pause,
  Play,
  Square,
  ChevronLeft,
  ChevronRight,
  ChevronDown,
  ChevronUp,
  BrainCircuit,
  Loader2,
  ShieldCheck,
  X,
} from "lucide-react";
import { api } from "../api/client";
import type {
  EdtechOverview,
  SessionSummary,
  StudentCard,
  StudentPedagogy,
  TriageGroup,
} from "../types/domain";
import type { ToastNotice } from "../App";

interface Props {
  session: SessionSummary;
  students: StudentCard[];
  edtechOverview?: EdtechOverview | null;
  filterGroup: "all" | TriageGroup;
  onChangeFilter: (g: "all" | TriageGroup) => void;
  onSelectStudent: (studentId: string) => void;
  onSessionMutated: () => Promise<void>;
  onNotify: (n: ToastNotice) => void;
}

const PAGE_SIZE = 8;

const TRIAGE_STYLE: Record<
  TriageGroup,
  {
    label: string;
    dot: string;
    badgeBg: string;
    badgeText: string;
    cardRing: string;
  }
> = {
  interview: {
    label: "지금 면담",
    dot: "bg-[#F59E0B]",
    badgeBg: "bg-[#FFF4DF]",
    badgeText: "text-[#B45309]",
    cardRing: "border-[#F3C669] ring-1 ring-[#F9DC9C]",
  },
  recheck: {
    label: "구절 재확인",
    dot: "bg-[#3B82F6]",
    badgeBg: "bg-[#EBF4FF]",
    badgeText: "text-[#1D4ED8]",
    cardRing: "border-[#ECD9E2]",
  },
  writing: {
    label: "쓰기 계속",
    dot: "bg-[#10B981]",
    badgeBg: "bg-[#E8FAF3]",
    badgeText: "text-[#0A7B56]",
    cardRing: "border-[#EFE0E7]",
  },
  sync_wait: {
    label: "동기화 대기",
    dot: "bg-[#94A3B8]",
    badgeBg: "bg-[#F1F3F6]",
    badgeText: "text-[#5C6675]",
    cardRing: "border-[#E6E0E5] opacity-90",
  },
};

export const ClassroomGrid: React.FC<Props> = ({
  session,
  students,
  edtechOverview,
  filterGroup,
  onChangeFilter,
  onSelectStudent,
  onSessionMutated,
  onNotify,
}) => {
  const [page, setPage] = useState(1);
  const [showAllRows, setShowAllRows] = useState(false);
  const [showAiBriefing, setShowAiBriefing] = useState(false);
  const [endConfirmOpen, setEndConfirmOpen] = useState(false);
  const [busyAction, setBusyAction] = useState(false);

  const pedByStudentId = useMemo(() => {
    const map: Record<string, StudentPedagogy> = {};
    for (const item of edtechOverview?.students || []) {
      map[item.student_id] = item;
    }
    return map;
  }, [edtechOverview]);

  const counts = edtechOverview?.triage_counts || {
    interview: 0,
    recheck: 0,
    writing: students.length,
    sync_wait: 0,
  };

  // Preserve original student ordering during live refreshes (Robo Spec)
  const filteredStudents = useMemo(() => {
    return students.filter((st) => {
      if (filterGroup === "all") return true;
      const ped = pedByStudentId[st.id];
      const grp: TriageGroup =
        ped?.triage_group || (st.connection_status === "online" ? "writing" : "sync_wait");
      return grp === filterGroup;
    });
  }, [students, filterGroup, pedByStudentId]);

  useEffect(() => {
    setPage(1);
  }, [filterGroup]);

  const totalPages = Math.max(1, Math.ceil(filteredStudents.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);
  const displayedStudents = showAllRows
    ? filteredStudents
    : filteredStudents.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);

  const rangeStart = filteredStudents.length === 0 ? 0 : showAllRows ? 1 : (safePage - 1) * PAGE_SIZE + 1;
  const rangeEnd = showAllRows
    ? filteredStudents.length
    : Math.min(safePage * PAGE_SIZE, filteredStudents.length);

  const handlePauseToggle = async () => {
    setBusyAction(true);
    try {
      if (session.status === "active") {
        await api.pauseSession(session.id);
        onNotify({ message: "수업을 일시정지했어요", tone: "info" });
      } else if (session.status === "paused" || session.status === "created") {
        await api.startSession(session.id);
        onNotify({ message: "수업을 다시 시작했어요", tone: "success" });
      }
      await onSessionMutated();
    } finally {
      setBusyAction(false);
    }
  };

  const handleConfirmEnd = async () => {
    setBusyAction(true);
    try {
      await api.endSession(session.id);
      await onSessionMutated();
      setEndConfirmOpen(false);
      onNotify({ message: "수업을 종료했어요", tone: "info" });
    } finally {
      setBusyAction(false);
    }
  };

  return (
    <div className="space-y-4">
      {/* Header Row: 학급 현황 + Status Pill + Connected Count | Pause & End Buttons */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-2xl sm:text-[26px] font-extrabold text-[#201A24] tracking-tight">
            학급 현황
          </h1>

          <span
            className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-bold ${
              session.status === "active"
                ? "bg-[#E6F9F2] text-[#0A7B56]"
                : session.status === "paused"
                ? "bg-[#FFF3DC] text-[#B45309]"
                : "bg-[#F1EEF2] text-[#5F5563]"
            }`}
          >
            <span
              className={`w-2 h-2 rounded-full ${
                session.status === "active"
                  ? "bg-[#10B981]"
                  : session.status === "paused"
                  ? "bg-[#F59E0B]"
                  : "bg-[#94A3B8]"
              }`}
            />
            {session.status === "active"
              ? "수업 중"
              : session.status === "paused"
              ? "일시정지"
              : session.status === "ended"
              ? "수업 종료"
              : "준비 중"}
          </span>

          <span className="text-sm font-semibold text-[#6E6070] tabular-nums">
            {session.online_count}명 접속
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {session.status !== "ended" && (
            <>
              <button
                type="button"
                disabled={busyAction}
                onClick={handlePauseToggle}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-white hover:bg-[#FFF0F5] border border-[#E6B8C9] text-[#C22659] text-xs sm:text-[13px] font-bold transition duration-100 disabled:opacity-50"
              >
                {session.status === "active" ? (
                  <>
                    <Pause className="w-3.5 h-3.5" /> 일시정지
                  </>
                ) : (
                  <>
                    <Play className="w-3.5 h-3.5" /> 다시 시작
                  </>
                )}
              </button>
              <button
                type="button"
                disabled={busyAction}
                onClick={() => setEndConfirmOpen(true)}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-white hover:bg-[#FFF0F5] border border-[#E6B8C9] text-[#C22659] text-xs sm:text-[13px] font-bold transition duration-100 disabled:opacity-50"
              >
                <Square className="w-3.5 h-3.5" /> 수업 종료
              </button>
            </>
          )}
        </div>
      </div>

      {/* Filter Chips Row (#39) + Collapsible AI Briefing Toggle */}
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => onChangeFilter("all")}
            className={`px-3.5 py-2 rounded-xl text-xs sm:text-[13px] font-bold border transition duration-100 tabular-nums ${
              filterGroup === "all"
                ? "bg-[#FFE1EC] text-[#C22659] border-[#F6C4D7]"
                : "bg-white text-[#201A24] border-[#EFE0E7] hover:border-[#DFB8C8]"
            }`}
          >
            전체 {students.length}
          </button>

          {(
            [
              { key: "interview", count: counts.interview },
              { key: "recheck", count: counts.recheck },
              { key: "writing", count: counts.writing },
              { key: "sync_wait", count: counts.sync_wait },
            ] as const
          ).map(({ key, count }) => {
            const st = TRIAGE_STYLE[key];
            const active = filterGroup === key;
            return (
              <button
                key={key}
                type="button"
                onClick={() => onChangeFilter(active ? "all" : key)}
                className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs sm:text-[13px] font-bold border transition duration-100 tabular-nums ${
                  active
                    ? "bg-[#FFE1EC] text-[#C22659] border-[#F6C4D7]"
                    : "bg-white text-[#201A24] border-[#EFE0E7] hover:border-[#DFB8C8]"
                }`}
              >
                <span className={`w-2 h-2 rounded-full ${st.dot}`} />
                <span>{st.label}</span>
                <span>{count}</span>
              </button>
            );
          })}
        </div>

        {edtechOverview?.ai_briefing && (
          <button
            type="button"
            onClick={() => setShowAiBriefing((v) => !v)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-white hover:bg-[#FFF0F5] border border-[#EFE0E7] text-xs font-bold text-[#6E6070] hover:text-[#C22659] transition"
          >
            <BrainCircuit className="w-3.5 h-3.5 text-[#C22659]" />
            <span>AI 판독 요약</span>
            {showAiBriefing ? (
              <ChevronUp className="w-3.5 h-3.5" />
            ) : (
              <ChevronDown className="w-3.5 h-3.5" />
            )}
          </button>
        )}
      </div>

      {/* Collapsible AI Classroom Decision Briefing (Preserves all real AI vector signals) */}
      {showAiBriefing && edtechOverview?.ai_briefing && (
        <div className="robo-fade robo-card rounded-2xl p-4 space-y-2.5">
          <div className="flex items-center gap-2 text-xs font-extrabold text-[#201A24]">
            <BrainCircuit className="w-4 h-4 text-[#C22659] shrink-0" />
            <span>{edtechOverview.ai_briefing.headline}</span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-2.5">
            {edtechOverview.ai_briefing.pillars.map((pil) => (
              <div
                key={pil.label}
                className="rounded-xl bg-[#FFF7FA] border border-[#F3DFE8] px-3 py-2.5 space-y-0.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11.5px] font-bold text-[#201A24]">{pil.label}</span>
                  <span className="text-[11.5px] font-extrabold text-[#C22659] shrink-0">
                    {pil.value}
                  </span>
                </div>
                <p className="text-[11px] text-[#6E6070] leading-snug">{pil.detail}</p>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Empty states */}
      {students.length === 0 ? (
        <div className="robo-card rounded-3xl p-12 text-center space-y-2 text-sm text-[#6E6070]">
          <p className="font-bold text-[#201A24]">아직 입장한 학생이 없어요</p>
          <p className="text-xs">
            학생 앱에서 QR코드로 입장하거나 [수업 준비]에서 20명 학급 예시를 불러오세요.
          </p>
        </div>
      ) : filteredStudents.length === 0 ? (
        <div className="robo-card rounded-3xl p-12 text-center space-y-3">
          <p className="text-sm font-bold text-[#201A24]">해당 학생이 없어요</p>
          <button
            type="button"
            onClick={() => onChangeFilter("all")}
            className="px-4 py-2 rounded-xl bg-[#FFE1EC] text-[#C22659] text-xs font-bold hover:bg-[#FFD0E1] transition"
          >
            전체 보기
          </button>
        </div>
      ) : (
        <>
          {/* 4x2 Responsive Student Cards Grid (Text-Centered Real Writing Cards, Robo Spec #02, #03, #18, #40) */}
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
            {displayedStudents.map((st) => {
              const isOnline = st.connection_status === "online";
              const isUpdating = st.ai_status === "analyzing" || st.ai_status === "queued";
              const ped = pedByStudentId[st.id];
              const triage: TriageGroup =
                ped?.triage_group || (isOnline ? "writing" : "sync_wait");
              const tStyle = TRIAGE_STYLE[triage];
              const hasComparison =
                ped &&
                ped.before_excerpt &&
                ped.after_excerpt &&
                ped.before_excerpt.trim() !== ped.after_excerpt.trim() &&
                triage === "interview";

              return (
                <button
                  key={st.id}
                  type="button"
                  onClick={() => onSelectStudent(st.id)}
                  className={`group text-left bg-white rounded-2xl border ${tStyle.cardRing} hover:border-[#C22659] p-4 flex flex-col justify-between gap-3 shadow-sm transition-colors duration-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-[#C22659]`}
                >
                  {/* Card Top: Student Number + Status Pill (Dot + Text together) */}
                  <div className="w-full space-y-2.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[16px] font-extrabold text-[#201A24] tracking-tight">
                        {st.display_label}
                      </span>
                      <span
                        className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-bold ${tStyle.badgeBg} ${tStyle.badgeText}`}
                      >
                        <span className={`w-1.5 h-1.5 rounded-full ${tStyle.dot}`} />
                        {tStyle.label}
                      </span>
                    </div>

                    {/* Real Text-Centered Paper Excerpt (NOT fake camera photos!) */}
                    {hasComparison ? (
                      <div className="robo-paper rounded-xl p-3 space-y-1.5 min-h-[112px]">
                        <div className="text-[10.5px] font-bold text-[#C22659]">
                          두 구절 나란히 보기
                        </div>
                        <div className="text-xs text-[#7E707F] line-through line-clamp-2 leading-relaxed">
                          {ped!.before_excerpt}
                        </div>
                        <div className="text-[13px] font-semibold text-[#201A24] line-clamp-3 leading-relaxed">
                          {ped!.after_excerpt}
                        </div>
                      </div>
                    ) : (
                      <div className="robo-paper rounded-xl p-3 min-h-[112px] flex flex-col justify-between gap-2">
                        <p className="text-[13px] text-[#201A24] whitespace-pre-wrap line-clamp-4 leading-relaxed">
                          {st.current_content_preview || (
                            <span className="text-[#8E7E8F]">
                              종이에 쓰기 시작하면 최근 구절이 여기에 나타나요.
                            </span>
                          )}
                        </p>
                        {triage === "sync_wait" && (
                          <div className="text-[10.5px] font-semibold text-[#6E6070]">
                            마지막 수신{" "}
                            {st.last_analyzed_at
                              ? new Date(st.last_analyzed_at).toLocaleTimeString("ko-KR", {
                                  hour: "2-digit",
                                  minute: "2-digit",
                                })
                              : "대기 중"}
                          </div>
                        )}
                      </div>
                    )}
                  </div>

                  {/* Card Footer: Vector Progression & Persona Meta */}
                  <div className="w-full space-y-2">
                    {ped?.trajectory_summary && ped.version_count && ped.version_count >= 2 && (
                      <div className="space-y-1">
                        <div className="flex items-center justify-between text-[10.5px] text-[#6E6070]">
                          <span className="truncate font-medium">
                            {ped.persona_short_label || ped.focus_dimension}
                          </span>
                          <span
                            className={`font-mono font-bold shrink-0 ${
                              ped.trajectory_summary.progression_efficiency < 0.48
                                ? "text-[#C22659]"
                                : "text-[#0A7B56]"
                            }`}
                          >
                            전진 {Math.round(ped.trajectory_summary.progression_efficiency * 100)}%
                          </span>
                        </div>
                        <div className="h-1.5 w-full rounded-full bg-[#F3E6EC] overflow-hidden">
                          <div
                            className={`h-full rounded-full ${
                              ped.trajectory_summary.progression_efficiency < 0.48
                                ? "bg-[#C22659]"
                                : ped.trajectory_summary.progression_efficiency < 0.72
                                ? "bg-[#F59E0B]"
                                : "bg-[#10B981]"
                            }`}
                            style={{
                              width: `${Math.max(
                                10,
                                Math.round(ped.trajectory_summary.progression_efficiency * 100)
                              )}%`,
                            }}
                          />
                        </div>
                      </div>
                    )}

                    <div className="flex items-center justify-between gap-2 pt-1 border-t border-[#F6E9EF] text-[11px]">
                      <span className="inline-flex items-center gap-1.5 text-[#6E6070] truncate">
                        {isUpdating ? (
                          <>
                            <Loader2 className="w-3 h-3 animate-spin text-[#C22659]" />
                            <span className="text-[#C22659] font-semibold">기록 중</span>
                          </>
                        ) : ped?.gatekeeper_status === "suppressed_duplicate" ? (
                          <>
                            <ShieldCheck className="w-3 h-3 text-[#B45309]" />
                            <span className="text-[#B45309] font-semibold">중복 발문 거둠</span>
                          </>
                        ) : (
                          <span>
                            {ped?.version_count || st.current_document_version}단계 ·{" "}
                            {ped?.sentence_count || 1}문장
                          </span>
                        )}
                      </span>
                      <span className="font-bold text-[#C22659] opacity-80 group-hover:opacity-100 shrink-0">
                        글 보기
                      </span>
                    </div>
                  </div>
                </button>
              );
            })}
          </div>

          {/* Bottom Pagination Bar (8 per page: 8 / 8 / 4 for 20 students, matching 02_학급 현황.png) */}
          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <div className="flex items-center gap-3 text-xs sm:text-[13px] text-[#6E6070] font-semibold tabular-nums">
              <span>
                {rangeStart}–{rangeEnd} / {filteredStudents.length}명
              </span>
              {filteredStudents.length > PAGE_SIZE && (
                <button
                  type="button"
                  onClick={() => setShowAllRows((v) => !v)}
                  className="text-xs font-bold text-[#C22659] hover:underline"
                >
                  {showAllRows ? "8명씩 보기" : "20명 한 번에 보기"}
                </button>
              )}
            </div>

            {!showAllRows && totalPages > 1 && (
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  disabled={safePage <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  className="w-8 h-8 rounded-xl bg-white border border-[#EFE0E7] hover:border-[#C22659] flex items-center justify-center text-[#201A24] disabled:opacity-35 transition"
                  aria-label="이전 페이지"
                >
                  <ChevronLeft className="w-4 h-4" />
                </button>
                {Array.from({ length: totalPages }, (_, idx) => idx + 1).map((n) => (
                  <button
                    key={n}
                    type="button"
                    onClick={() => setPage(n)}
                    className={`w-8 h-8 rounded-xl text-xs font-extrabold transition tabular-nums ${
                      safePage === n
                        ? "bg-[#C22659] text-white shadow-sm"
                        : "bg-white border border-[#EFE0E7] text-[#201A24] hover:border-[#C22659]"
                    }`}
                  >
                    {n}
                  </button>
                ))}
                <button
                  type="button"
                  disabled={safePage >= totalPages}
                  onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                  className="w-8 h-8 rounded-xl bg-white border border-[#EFE0E7] hover:border-[#C22659] flex items-center justify-center text-[#201A24] disabled:opacity-35 transition"
                  aria-label="다음 페이지"
                >
                  <ChevronRight className="w-4 h-4" />
                </button>
              </div>
            )}
          </div>
        </>
      )}

      {/* Session End Confirmation Modal (Robo Spec: 수업을 종료할까요?) */}
      {endConfirmOpen && (
        <div
          className="fixed inset-0 z-50 bg-[#201A24]/45 flex items-center justify-center p-4"
          onClick={() => setEndConfirmOpen(false)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="robo-scale bg-white rounded-3xl border border-[#F1DCE5] shadow-2xl p-6 max-w-sm w-full space-y-4"
          >
            <div className="flex items-center justify-between">
              <h2 className="text-base font-extrabold text-[#201A24]">수업을 종료할까요?</h2>
              <button
                type="button"
                onClick={() => setEndConfirmOpen(false)}
                className="p-1 rounded-lg text-[#6E6070] hover:bg-[#FFF0F5]"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <p className="text-xs text-[#6E6070] leading-relaxed">
              수업을 종료하면 임시 의미 벡터가 정리되고, 최종 글과 변화 기록은{" "}
              <strong className="text-[#201A24]">수업 기록</strong>에서 확인할 수 있어요.
            </p>
            <div className="flex items-center justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={() => setEndConfirmOpen(false)}
                className="px-4 py-2 rounded-xl border border-[#E8CFD9] text-xs font-bold text-[#6E6070] hover:bg-[#FFF7FA]"
              >
                취소
              </button>
              <button
                type="button"
                disabled={busyAction}
                onClick={handleConfirmEnd}
                className="px-4 py-2 rounded-xl bg-[#C22659] hover:bg-[#A91E4B] text-white text-xs font-bold transition disabled:opacity-50"
              >
                수업 종료
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
