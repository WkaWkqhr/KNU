import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  ChevronDown,
  ChevronUp,
  Bookmark,
  Sparkles,
  Send,
  X,
  ShieldCheck,
  CheckCircle2,
  Trash2,
  UserCheck,
  BrainCircuit,
  ArrowRight,
  History,
  MessageSquare,
} from "lucide-react";
import { api } from "../api/client";
import type {
  DiffLine,
  LearningEvent,
  SnapshotAtVersion,
  StudentCard,
  StudentDetail,
  StudentPedagogy,
  StudentVectorProfileResponse,
} from "../types/domain";
import type { ToastNotice } from "../App";

const FOCUS_DIMENSIONS = [
  "사실과 까닭 · 관찰 근거",
  "다른 의견 · 규칙과 절차",
  "독자 첫 행동 · 결정 순서",
  "표현 구체화 · 의미 퇴고",
];

const EVENT_TYPE_LABEL: Record<string, { label: string; style: string }> = {
  WRITING_STARTED: { label: "작성 시작", style: "bg-[#E8FAF3] text-[#0A7B56]" },
  CONTENT_ADDED: { label: "내용 추가", style: "bg-[#FFE1EC] text-[#C22659]" },
  CONTENT_MODIFIED: { label: "고쳐쓰기", style: "bg-[#FFF4DF] text-[#B45309]" },
  CONTENT_DELETED: { label: "내용 지움", style: "bg-[#FDE8EF] text-[#9F1239]" },
  CONTENT_MOVED: { label: "위치 이동", style: "bg-[#F3E8FF] text-[#6B21A8]" },
  WRITING_PAUSED: { label: "잠시 멈춤", style: "bg-[#F1F3F6] text-[#5C6675]" },
  WRITING_RESUMED: { label: "다시 작성", style: "bg-[#E8FAF3] text-[#0A7B56]" },
  CONTENT_COMPLETED: { label: "작성 마무리", style: "bg-[#E8FAF3] text-[#0A7B56]" },
  OBSERVATION_UNCERTAIN: { label: "가림 · 확인 필요", style: "bg-[#F1F3F6] text-[#5C6675]" },
};

const TRIAGE_BADGE: Record<string, { label: string; dot: string; bg: string; text: string }> = {
  interview: { label: "지금 면담", dot: "bg-[#F59E0B]", bg: "bg-[#FFF4DF]", text: "text-[#B45309]" },
  recheck: { label: "구절 재확인", dot: "bg-[#3B82F6]", bg: "bg-[#EBF4FF]", text: "text-[#1D4ED8]" },
  writing: { label: "쓰기 계속", dot: "bg-[#10B981]", bg: "bg-[#E8FAF3]", text: "text-[#0A7B56]" },
  sync_wait: { label: "동기화 대기", dot: "bg-[#94A3B8]", bg: "bg-[#F1F3F6]", text: "text-[#5C6675]" },
};

/** Highlight newly inserted tokens between initial/before and revised/after sentences */
function renderInlineDiffHighlight(before: string, after: string) {
  if (!before || !after || before === after) return after;
  const beforeTokens = new Set(before.split(/\s+/).filter(Boolean));
  const tokens = after.split(/(\s+)/);
  return tokens.map((tok, i) => {
    const clean = tok.trim();
    if (clean && !beforeTokens.has(clean)) {
      return (
        <span
          key={i}
          className="px-1.5 py-0.5 rounded-md bg-[#D6F5E8] text-[#0A6648] font-bold"
        >
          {tok}
        </span>
      );
    }
    return <React.Fragment key={i}>{tok}</React.Fragment>;
  });
}

interface Props {
  sessionId: string;
  studentId: string;
  students: StudentCard[];
  returnLabel: string;
  onBack: () => void;
  onNavigateStudent: (nextStudentId: string) => void;
  onUpdated: () => Promise<void>;
  onNotify: (n: ToastNotice) => void;
}

export const StudentDetailView: React.FC<Props> = ({
  sessionId,
  studentId,
  students,
  returnLabel,
  onBack,
  onNavigateStudent,
  onUpdated,
  onNotify,
}) => {
  const [detail, setDetail] = useState<StudentDetail | null>(null);
  const [pedagogy, setPedagogy] = useState<StudentPedagogy | null>(null);
  const [vectorProfile, setVectorProfile] = useState<StudentVectorProfileResponse | null>(null);
  const [activeTab, setActiveTab] = useState<"process" | "feedbacks" | "alerts" | "vector">("process");
  const [selectedVersion, setSelectedVersion] = useState<number>(0);
  const [snapshot, setSnapshot] = useState<SnapshotAtVersion | null>(null);
  const [rationaleOpen, setRationaleOpen] = useState(false);
  const [interpretingVector, setInterpretingVector] = useState(false);

  // Pinned phrase + Slide-over Question Drawer (05_질문 보내기)
  const [anchoredEvent, setAnchoredEvent] = useState<LearningEvent | null>(null);
  const [anchoredExcerpt, setAnchoredExcerpt] = useState("");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [draftsByStudent, setDraftsByStudent] = useState<Record<string, string>>({});
  const [examplesOpen, setExamplesOpen] = useState(false);
  const [pastFbOpen, setPastFbOpen] = useState(false);
  const [sending, setSending] = useState(false);
  const openDrawerBtnRef = useRef<HTMLButtonElement | null>(null);

  const currentIdx = useMemo(
    () => students.findIndex((s) => s.id === studentId),
    [students, studentId]
  );
  const prevStudent = currentIdx > 0 ? students[currentIdx - 1] : null;
  const nextStudent =
    currentIdx >= 0 && currentIdx < students.length - 1 ? students[currentIdx + 1] : null;

  const loadDetail = async () => {
    const [d, ov, vp] = await Promise.all([
      api.getStudentDetail(sessionId, studentId),
      api.getEdtechOverview(sessionId).catch(() => null),
      api.getStudentVectorProfile(sessionId, studentId).catch(() => null),
    ]);
    setDetail(d);
    setVectorProfile(vp);
    const ped = ov?.students.find((s) => s.student_id === studentId) || null;
    setPedagogy(ped);

    const maxVer = d.student.current_document_version;
    setSelectedVersion(maxVer);
    if (maxVer > 0) {
      const snap = await api.getSnapshotAtVersion(sessionId, studentId, maxVer);
      setSnapshot(snap);
    } else {
      setSnapshot(null);
    }

    // Isolate question draft per student (Robo Spec: 학생 전환 중에는 작성하던 질문을 다른 학생에게 넘기지 않는다)
    setDraftsByStudent((prev) => {
      if (prev[studentId] !== undefined) return prev;
      return {
        ...prev,
        [studentId]: ped?.interview_prompt || "",
      };
    });
    setAnchoredExcerpt((prev) => prev || ped?.after_excerpt || d.full_content.split("\n")[0] || "");
  };

  useEffect(() => {
    setDetail(null);
    setAnchoredEvent(null);
    setAnchoredExcerpt("");
    setDrawerOpen(false);
    setRationaleOpen(false);
    loadDetail();
  }, [sessionId, studentId]);

  const handleSelectVersion = async (ver: number) => {
    setSelectedVersion(ver);
    if (ver > 0) {
      const snap = await api.getSnapshotAtVersion(sessionId, studentId, ver);
      setSnapshot(snap);
    }
  };

  const handleCloseDrawer = () => {
    setDrawerOpen(false);
    window.setTimeout(() => openDrawerBtnRef.current?.focus(), 30);
  };

  const currentQuestionDraft = draftsByStudent[studentId] ?? pedagogy?.interview_prompt ?? "";

  const setCurrentQuestionDraft = (val: string) => {
    setDraftsByStudent((prev) => ({ ...prev, [studentId]: val }));
  };

  const handleSendFeedback = async (e?: React.FormEvent) => {
    e?.preventDefault();
    const message = currentQuestionDraft.trim();
    if (!message || sending) return;
    setSending(true);
    try {
      await api.sendTeacherFeedback(sessionId, {
        student_id: studentId,
        title: "선생님 의견",
        message,
        target_event_id: anchoredEvent?.id || null,
        target_excerpt: anchoredExcerpt,
      });
      setDraftsByStudent((prev) => ({ ...prev, [studentId]: "" }));
      setDrawerOpen(false);
      await loadDetail();
      await onUpdated();
      onNotify({
        message: `${detail?.student.display_label || "학생"}에게 보냈어요`,
        tone: "success",
      });
    } catch {
      onNotify({
        message: "질문을 보내지 못했어요",
        tone: "error",
        persistent: true,
        actionLabel: "다시 보내기",
        onAction: () => {
          handleSendFeedback();
        },
      });
    } finally {
      setSending(false);
    }
  };

  const handleCancelFeedback = async (feedbackId: string) => {
    await api.updateFeedback(sessionId, feedbackId, { status: "cancelled" });
    await loadDetail();
    onNotify({ message: "보낸 질문을 취소했어요", tone: "info" });
  };

  const handleRunVectorAiInterpret = async () => {
    setInterpretingVector(true);
    try {
      const res = await api.runStudentVectorAiInterpret(sessionId, studentId);
      setVectorProfile(res);
    } finally {
      setInterpretingVector(false);
    }
  };

  if (!detail) {
    return (
      <div className="space-y-4">
        <div className="h-10 w-64 rounded-xl bg-[#F6E4EC] animate-pulse" />
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          <div className="lg:col-span-7 h-[420px] rounded-3xl bg-white border border-[#F1DCE5] animate-pulse" />
          <div className="lg:col-span-5 h-[420px] rounded-3xl bg-white border border-[#F1DCE5] animate-pulse" />
        </div>
      </div>
    );
  }

  const maxVer = detail.student.current_document_version;
  const activeDiff: DiffLine[] = snapshot ? snapshot.diff_from_previous : detail.latest_diff;
  const activeContent = snapshot ? snapshot.content : detail.full_content;
  const triage = pedagogy?.triage_group || "writing";
  const tMeta = TRIAGE_BADGE[triage] || TRIAGE_BADGE.writing;

  const firstEventTime = detail.events[0]?.occurred_at
    ? new Date(detail.events[0].occurred_at).toLocaleTimeString("ko-KR", {
        hour: "2-digit",
        minute: "2-digit",
      })
    : "";
  const lastEventTime = detail.events[detail.events.length - 1]?.occurred_at
    ? new Date(detail.events[detail.events.length - 1].occurred_at).toLocaleTimeString("ko-KR", {
        hour: "2-digit",
        minute: "2-digit",
      })
    : "";

  const questionSuggestions = [
    pedagogy?.interview_prompt,
    "학생회가 이 문장을 읽고 가장 먼저 어떤 행동을 하게 될까요?",
    "관찰표의 숫자나 시간을 어느 문장에 넣으면 이유가 더 분명해질까요?",
  ].filter(Boolean) as string[];

  return (
    <div className="space-y-5">
      {/* Top Bar: ← 학급 현황 | 02번 학생 [● 지금 면담]     < 이전 학생   다음 학생 > */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={onBack}
            className="inline-flex items-center gap-1.5 text-sm font-bold text-[#4C3F4E] hover:text-[#C22659] transition"
          >
            <ArrowLeft className="w-4 h-4" />
            <span>{returnLabel}</span>
          </button>
          <span className="text-[#DFC6D1]">|</span>
          <h1 className="text-xl sm:text-[24px] font-extrabold text-[#201A24] tracking-tight">
            {detail.student.display_label} 학생
          </h1>
          <span
            className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-bold ${tMeta.bg} ${tMeta.text}`}
          >
            <span className={`w-1.5 h-1.5 rounded-full ${tMeta.dot}`} />
            {tMeta.label}
          </span>
        </div>

        <div className="flex items-center gap-3 text-xs sm:text-[13px] font-bold">
          <button
            type="button"
            disabled={!prevStudent}
            onClick={() => prevStudent && onNavigateStudent(prevStudent.id)}
            className="inline-flex items-center gap-1 text-[#6E6070] hover:text-[#C22659] disabled:opacity-35 transition"
          >
            <ChevronLeft className="w-4 h-4" /> 이전 학생
          </button>
          <button
            type="button"
            disabled={!nextStudent}
            onClick={() => nextStudent && onNavigateStudent(nextStudent.id)}
            className="inline-flex items-center gap-1 text-[#201A24] hover:text-[#C22659] disabled:opacity-35 transition"
          >
            다음 학생 <ChevronRight className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Underline Tabs (only one open at a time, 120ms fade) */}
      <div className="flex items-center gap-6 border-b border-[#EFE0E7] overflow-x-auto">
        {(
          [
            { key: "process", label: "작성 과정" },
            { key: "feedbacks", label: `피드백 내역 (${detail.feedbacks.length})` },
            { key: "alerts", label: `관찰 알림 (${detail.events.length})` },
            { key: "vector", label: "개인 벡터 AI" },
          ] as const
        ).map((t) => (
          <button
            key={t.key}
            type="button"
            onClick={() => setActiveTab(t.key)}
            className={`pb-3 text-sm font-bold border-b-2 transition whitespace-nowrap ${
              activeTab === t.key
                ? "border-[#C22659] text-[#C22659]"
                : "border-transparent text-[#6E6070] hover:text-[#201A24]"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {/* 6:4 Split Layout */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* LEFT 7 cols: Tab Content */}
        <div key={activeTab} className="lg:col-span-7 robo-fade space-y-4">
          {activeTab === "process" && (
            <div className="robo-card rounded-3xl p-5 sm:p-6 space-y-5">
              {/* Real Text-Centered Paper Canvas (click any sentence to pin with Bookmark) */}
              <div className="robo-paper rounded-2xl p-5 space-y-2">
                <div className="flex items-center justify-between gap-2 text-[11.5px] text-[#7D6C7C]">
                  <span className="font-semibold">
                    문장을 누르면 별표 구절로 고정되어 ‘질문 다듬기’에 바로 불러와요
                  </span>
                  {maxVer > 0 && (
                    <span className="font-mono font-bold text-[#C22659]">
                      v{selectedVersion} / v{maxVer}
                    </span>
                  )}
                </div>

                <div className="space-y-1.5 pt-1">
                  {activeContent ? (
                    activeContent.split("\n").map((line, i) => {
                      const pinned = anchoredExcerpt === line;
                      return (
                        <button
                          key={i}
                          type="button"
                          onClick={() => setAnchoredExcerpt(line)}
                          className={`w-full text-left px-3 py-2 rounded-xl text-[15px] leading-relaxed transition flex items-start justify-between gap-2 ${
                            pinned
                              ? "bg-[#FFE1EC] text-[#201A24] font-bold"
                              : "hover:bg-white/80 text-[#201A24] font-medium"
                          }`}
                        >
                          <span>{line}</span>
                          <Bookmark
                            className={`w-4 h-4 shrink-0 mt-1 transition ${
                              pinned ? "fill-[#C22659] text-[#C22659]" : "text-[#C5B1BD]"
                            }`}
                          />
                        </button>
                      );
                    })
                  ) : (
                    <p className="text-sm text-[#8C7C8C] py-4">아직 작성된 필기 내용이 없어요.</p>
                  )}
                </div>
              </div>

              {/* Deep Rose Timeline Scrubber (초고 ─────── 수정본) */}
              {maxVer > 1 && (
                <div className="space-y-2 px-1">
                  <div className="relative flex items-center">
                    <input
                      type="range"
                      min={1}
                      max={maxVer}
                      value={Math.max(1, selectedVersion)}
                      onChange={(e) => handleSelectVersion(Number(e.target.value))}
                      aria-label="작성 단계 시간축"
                      className="w-full accent-[#C22659] cursor-pointer"
                    />
                  </div>
                  <div className="flex items-center justify-between text-xs font-bold">
                    <span className="text-[#4C3F4E]">
                      초고 <span className="font-mono text-[#8C7C8C] ml-1">{firstEventTime}</span>
                    </span>
                    <span className="text-[#6E6070] font-mono">
                      {selectedVersion} / {maxVer}단계
                    </span>
                    <span className="text-[#C22659]">
                      수정본 <span className="font-mono ml-1">{lastEventTime}</span>
                    </span>
                  </div>
                </div>
              )}

              {/* Draft vs Revised Side-by-Side Comparison Rows (초고 / 수정본 with Mint highlight) */}
              {pedagogy && (pedagogy.before_excerpt || pedagogy.after_excerpt) && (
                <div className="space-y-2.5 pt-2 border-t border-[#F4E6EC]">
                  {pedagogy.before_excerpt && (
                    <div className="flex items-start gap-3 text-sm">
                      <span className="shrink-0 px-2.5 py-1 rounded-lg bg-[#F5EEF2] text-[#6E6070] text-xs font-bold">
                        초고
                      </span>
                      <p className="text-[#4C3F4E] leading-relaxed pt-0.5">
                        {pedagogy.before_excerpt}
                      </p>
                    </div>
                  )}
                  {pedagogy.after_excerpt && (
                    <div className="flex items-start justify-between gap-3 text-sm">
                      <div className="flex items-start gap-3">
                        <span className="shrink-0 px-2.5 py-1 rounded-lg bg-[#FFE1EC] text-[#C22659] text-xs font-bold">
                          수정본
                        </span>
                        <p className="text-[#201A24] font-semibold leading-relaxed pt-0.5">
                          {renderInlineDiffHighlight(
                            pedagogy.before_excerpt || pedagogy.initial_excerpt,
                            pedagogy.after_excerpt
                          )}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => setAnchoredExcerpt(pedagogy.after_excerpt)}
                        title="이 구절을 질문 대상으로 고정"
                        className="p-1.5 rounded-lg hover:bg-[#FFF0F5] text-[#6E6070] hover:text-[#C22659] shrink-0"
                      >
                        <Bookmark
                          className={`w-4 h-4 ${
                            anchoredExcerpt === pedagogy.after_excerpt
                              ? "fill-[#C22659] text-[#C22659]"
                              : ""
                          }`}
                        />
                      </button>
                    </div>
                  )}
                </div>
              )}

              {/* Diff from Previous Version */}
              {activeDiff.some((d) => d.op !== "equal") && (
                <div className="rounded-2xl bg-[#FFF7FA] border border-[#F2DDE6] p-3.5 space-y-1.5 text-xs">
                  <div className="font-bold text-[#6E6070] flex items-center gap-1.5">
                    <History className="w-3.5 h-3.5 text-[#C22659]" />
                    직전 단계와 달라진 부분
                  </div>
                  {activeDiff.map((d, idx) => (
                    <div key={idx}>
                      {d.op === "added" && (
                        <div className="bg-[#E6F9F2] text-[#0A6648] px-2.5 py-1 rounded-lg font-medium">
                          + {d.current}
                        </div>
                      )}
                      {d.op === "deleted" && (
                        <div className="bg-[#FDE8EF] text-[#9F1239] line-through px-2.5 py-1 rounded-lg">
                          - {d.previous}
                        </div>
                      )}
                      {d.op === "modified" && (
                        <div className="space-y-1">
                          <div className="bg-[#FDE8EF] text-[#9F1239] line-through px-2.5 py-1 rounded-lg">
                            이전: {d.previous}
                          </div>
                          <div className="bg-[#E6F9F2] text-[#0A6648] px-2.5 py-1 rounded-lg font-semibold">
                            수정: {d.current}
                          </div>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}

              {/* 활동지 ③ 의도 ↔ 짝 독자 첫 행동 대조 */}
              {pedagogy && (pedagogy.intended_first_action || pedagogy.peer_first_read_action) && (
                <div className="rounded-2xl bg-[#FFF7FA] border border-[#EED6E1] p-4 space-y-2.5 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-extrabold text-[#201A24]">
                      활동지 ③ · 의도 ↔ 짝 독자의 첫 행동 대조
                    </span>
                    {pedagogy.peer_pointed_phrase && (
                      <span className="px-2.5 py-0.5 rounded-full bg-[#FFE1EC] text-[#C22659] font-bold">
                        짝이 짚은 표현 “{pedagogy.peer_pointed_phrase}”
                      </span>
                    )}
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                    <div className="rounded-xl bg-white p-3 border border-[#F2E0E8]">
                      <div className="font-bold text-[#6E6070] mb-1">글쓴이가 바란 첫 행동</div>
                      <p className="text-[#201A24] leading-relaxed">
                        {pedagogy.intended_first_action || "—"}
                      </p>
                    </div>
                    <div className="rounded-xl bg-[#FFF8EB] p-3 border border-[#F7DFAC]">
                      <div className="font-bold text-[#B45309] mb-1">짝이 처음 읽은 행동</div>
                      <p className="text-[#201A24] leading-relaxed">
                        {pedagogy.peer_first_read_action || "—"}
                      </p>
                    </div>
                    <div className="rounded-xl bg-[#ECFAF4] p-3 border border-[#BEEAD7]">
                      <div className="font-bold text-[#0A7B56] mb-1">고친 뒤 짝 재독 확인</div>
                      <p className="text-[#201A24] leading-relaxed">
                        {pedagogy.peer_reread_action || "—"}
                      </p>
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}

          {activeTab === "feedbacks" && (
            <div className="robo-card rounded-3xl p-6 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-base font-extrabold text-[#201A24]">보낸 피드백 내역</h2>
                <button
                  type="button"
                  onClick={() => setDrawerOpen(true)}
                  className="text-xs font-bold text-[#C22659] hover:underline"
                >
                  + 새 질문 보내기
                </button>
              </div>
              {detail.feedbacks.length === 0 ? (
                <p className="text-xs text-[#6E6070] py-8 text-center">
                  아직 보낸 피드백이 없어요. 오른쪽 ‘질문 다듬기’에서 첫 질문을 보내 보세요.
                </p>
              ) : (
                <div className="space-y-2.5">
                  {detail.feedbacks.map((fb) => (
                    <div
                      key={fb.id}
                      className={`rounded-2xl border p-4 text-xs space-y-1.5 ${
                        fb.status === "cancelled"
                          ? "bg-[#F8F6F7] border-[#E8E1E5] opacity-60"
                          : fb.source === "teacher"
                          ? "bg-[#FFF7FA] border-[#F3D1DF]"
                          : "bg-white border-[#EFE0E7]"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="inline-flex items-center gap-1.5 font-bold text-[#201A24]">
                          {fb.source === "teacher" ? (
                            <>
                              <UserCheck className="w-3.5 h-3.5 text-[#C22659]" /> 선생님 의견
                            </>
                          ) : (
                            <>
                              <Sparkles className="w-3.5 h-3.5 text-[#9D2E54]" /> AI 질문
                            </>
                          )}
                        </span>
                        <div className="flex items-center gap-2">
                          <span className="text-[11px] text-[#8C7C8C]">
                            {new Date(fb.created_at).toLocaleTimeString("ko-KR", {
                              hour: "2-digit",
                              minute: "2-digit",
                            })}
                          </span>
                          {fb.status !== "cancelled" && (
                            <button
                              type="button"
                              onClick={() => handleCancelFeedback(fb.id)}
                              className="text-[#8C7C8C] hover:text-[#C22659]"
                              title="전송 취소"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          )}
                        </div>
                      </div>
                      {fb.target_excerpt && (
                        <div className="text-[11px] text-[#6E6070] bg-white px-2.5 py-1 rounded-lg border border-[#F1DCE5]">
                          구절: “{fb.target_excerpt}”
                        </div>
                      )}
                      <p className="text-[13px] text-[#201A24] leading-relaxed font-medium">
                        {fb.message}
                      </p>
                      {fb.status === "cancelled" && (
                        <span className="text-[11px] font-bold text-[#8C7C8C]">취소됨</span>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {activeTab === "alerts" && (
            <div className="robo-card rounded-3xl p-6 space-y-3">
              <h2 className="text-base font-extrabold text-[#201A24]">시간순 관찰 알림</h2>
              {detail.events.length === 0 ? (
                <p className="text-xs text-[#6E6070] py-8 text-center">
                  아직 기록된 관찰 과정이 없어요.
                </p>
              ) : (
                <div className="space-y-2.5 max-h-[520px] overflow-y-auto pr-1">
                  {detail.events.map((ev) => {
                    const evMeta = EVENT_TYPE_LABEL[ev.event_type] || {
                      label: ev.event_type,
                      style: "bg-[#F1F3F6] text-[#5C6675]",
                    };
                    return (
                      <button
                        key={ev.id}
                        type="button"
                        onClick={() => {
                          handleSelectVersion(ev.document_version);
                          setAnchoredEvent(ev);
                          if (ev.changed_content || ev.current_content) {
                            setAnchoredExcerpt(ev.changed_content || ev.current_content);
                          }
                          setActiveTab("process");
                        }}
                        className="w-full text-left rounded-2xl border border-[#EFE0E7] hover:border-[#C22659] bg-white p-3.5 text-xs space-y-1.5 transition"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className={`px-2.5 py-0.5 rounded-full font-bold ${evMeta.style}`}>
                            {evMeta.label}
                          </span>
                          <span className="text-[#8C7C8C] font-mono">
                            v{ev.document_version} ·{" "}
                            {new Date(ev.occurred_at).toLocaleTimeString("ko-KR", {
                              hour: "2-digit",
                              minute: "2-digit",
                            })}
                          </span>
                        </div>
                        {ev.previous_content && (
                          <div className="text-[#9F1239] line-through">이전: {ev.previous_content}</div>
                        )}
                        {ev.changed_content && (
                          <div className="text-[#201A24] font-semibold">{ev.changed_content}</div>
                        )}
                        {ev.analysis_rationale && (
                          <div className="text-[11px] text-[#6E6070]">{ev.analysis_rationale}</div>
                        )}
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {activeTab === "vector" && vectorProfile && (
            <div className="rounded-3xl bg-[#281926] text-[#F9EEF4] border border-[#452B42] p-6 space-y-4 shadow-md">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <div className="inline-flex items-center gap-1.5 text-xs font-extrabold text-[#FFB7C5]">
                    <BrainCircuit className="w-4 h-4" />
                    전담 벡터 해석 AI · {vectorProfile.persona.label}
                  </div>
                  <p className="text-[11px] text-[#CBB5C7] mt-0.5">
                    {vectorProfile.trajectory_metrics.version_count}단계 ·{" "}
                    {vectorProfile.trajectory_metrics.sentence_count}문장 · 전진 효율{" "}
                    {Math.round(vectorProfile.trajectory_metrics.progression_efficiency * 100)}%
                  </p>
                </div>
                <button
                  type="button"
                  onClick={handleRunVectorAiInterpret}
                  disabled={interpretingVector}
                  className="px-3.5 py-2 rounded-xl bg-[#C22659] hover:bg-[#A91E4B] text-white text-xs font-bold transition disabled:opacity-50"
                >
                  {interpretingVector ? "벡터 해석 중..." : "벡터 AI 심층 분석"}
                </button>
              </div>

              <p className="text-sm font-bold text-white leading-relaxed">
                {vectorProfile.ai_interpretation.headline}
              </p>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                <div className="rounded-2xl bg-white/5 border border-white/10 p-3.5 space-y-1">
                  <div className="font-bold text-[#FFD584]">글자수만 보면 놓치는 착시</div>
                  <p className="text-[#EAE0E7] leading-relaxed">
                    {vectorProfile.ai_interpretation.what_text_alone_misses}
                  </p>
                </div>
                <div className="rounded-2xl bg-white/5 border border-[#FFB7C5]/30 p-3.5 space-y-1">
                  <div className="font-bold text-[#FFB7C5]">개인 벡터가 보여준 사고 과정</div>
                  <p className="text-[#EAE0E7] leading-relaxed">
                    {vectorProfile.ai_interpretation.what_vector_reveals}
                  </p>
                </div>
              </div>

              <div className="rounded-2xl bg-white/5 border border-[#34D399]/30 p-3.5 text-xs space-y-1">
                <div className="font-bold text-[#6EE7B7]">맞춤 지도 처방</div>
                <p className="text-white leading-relaxed">
                  {vectorProfile.ai_interpretation.pedagogical_prescription}
                </p>
                <p className="text-[11px] text-[#CBB5C7] pt-1">
                  근거 이론: {vectorProfile.ai_interpretation.educational_theory}
                </p>
              </div>
            </div>
          )}
        </div>

        {/* RIGHT 5 cols: 면담 준비 Card (Matches 04_학생 상세.png) */}
        <aside className="lg:col-span-5 robo-card rounded-3xl p-6 space-y-5">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-[19px] font-extrabold text-[#201A24] flex items-center gap-2">
              <Sparkles className="w-5 h-5 text-[#C22659]" />
              <span>면담 준비</span>
            </h2>
            {pedagogy && (
              <label className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#6E6070] cursor-pointer">
                <input
                  type="checkbox"
                  checked={pedagogy.sharing_consented}
                  onChange={async (e) => {
                    await api.updateStudentPedagogy(sessionId, studentId, {
                      sharing_consented: e.target.checked,
                    });
                    await loadDetail();
                    await onUpdated();
                  }}
                  className="rounded accent-[#C22659]"
                />
                <span>짝 공개 동의</span>
              </label>
            )}
          </div>

          {/* 지원 초점 Dropdown (#12) */}
          {pedagogy && (
            <div className="flex items-center gap-2.5">
              <span className="shrink-0 px-3 py-1.5 rounded-xl bg-[#FFF0F5] text-[#C22659] text-xs font-bold">
                지원 초점
              </span>
              <select
                value={pedagogy.focus_dimension}
                onChange={async (e) => {
                  await api.updateStudentPedagogy(sessionId, studentId, {
                    focus_dimension: e.target.value,
                  });
                  await loadDetail();
                  await onUpdated();
                }}
                aria-label="지원 초점"
                className="flex-1 min-w-0 rounded-xl border border-[#E8CFD9] bg-white px-3 py-2 text-xs sm:text-[13px] font-bold text-[#201A24] focus:outline-none focus:ring-2 focus:ring-[#C22659]"
              >
                {FOCUS_DIMENSIONS.map((dim) => (
                  <option key={dim} value={dim}>
                    {dim}
                  </option>
                ))}
              </select>
            </div>
          )}

          {/* AI 관찰 + Expandable 분석 근거 Accordion (#09) */}
          <div className="space-y-2.5 pt-2 border-t border-[#F4E6EC]">
            <div className="text-sm font-extrabold text-[#201A24]">AI 관찰</div>
            <p className="text-sm text-[#4C3F4E] leading-relaxed">
              {pedagogy?.reader_perception ||
                "최근 필기 변화와 문장 흐름을 관찰하고 있어요."}
            </p>

            {pedagogy?.gatekeeper_note && (
              <div className="flex items-start gap-2 rounded-xl bg-[#FFF8EB] border border-[#F7DFAC] px-3 py-2 text-xs text-[#92400E]">
                <ShieldCheck className="w-4 h-4 shrink-0 mt-0.5 text-[#D97706]" />
                <span>{pedagogy.gatekeeper_note}</span>
              </div>
            )}

            <button
              type="button"
              onClick={() => setRationaleOpen((v) => !v)}
              className="w-full flex items-center justify-between px-4 py-2.5 rounded-xl bg-[#FFF5F9] hover:bg-[#FFE9F1] border border-[#F4D9E5] text-xs sm:text-[13px] font-bold text-[#201A24] transition"
            >
              <span>분석 근거</span>
              {rationaleOpen ? (
                <ChevronUp className="w-4 h-4 text-[#6E6070]" />
              ) : (
                <ChevronDown className="w-4 h-4 text-[#6E6070]" />
              )}
            </button>

            {rationaleOpen && (
              <div className="robo-fade rounded-2xl bg-[#FFF7FA] border border-[#F1DCE5] p-3.5 space-y-2 text-xs text-[#4C3F4E]">
                {pedagogy?.ai_assist && (
                  <>
                    <div>
                      <span className="font-bold text-[#C22659]">
                        {pedagogy.ai_assist.signal_badge}
                      </span>
                      {pedagogy.ai_assist.nearest_anchor_label && (
                        <span className="text-[#6E6070] ml-2 font-mono text-[11px]">
                          최근접: {pedagogy.ai_assist.nearest_anchor_label} (
                          {pedagogy.ai_assist.nearest_anchor_similarity.toFixed(2)})
                        </span>
                      )}
                    </div>
                    <p className="leading-relaxed">{pedagogy.ai_assist.why_classified}</p>
                    <p className="text-[#201A24] font-semibold">
                      교사 확인 제안: {pedagogy.ai_assist.teacher_action_guide}
                    </p>
                  </>
                )}
                {vectorProfile && (
                  <p className="text-[11px] text-[#6E6070] pt-1 border-t border-[#F1DCE5]">
                    개인 벡터 전진 효율:{" "}
                    <strong>
                      {Math.round(vectorProfile.trajectory_metrics.progression_efficiency * 100)}%
                    </strong>{" "}
                    (순 이동 Δ {vectorProfile.trajectory_metrics.net_shift.toFixed(2)} / 누적{" "}
                    {vectorProfile.trajectory_metrics.cumulative_path.toFixed(2)})
                  </p>
                )}
              </div>
            )}
          </div>

          {/* 추천 질문 */}
          <div className="space-y-2 pt-2 border-t border-[#F4E6EC]">
            <div className="text-sm font-extrabold text-[#201A24]">추천 질문</div>
            <div className="rounded-2xl bg-[#FFF1F6] border border-[#F7D3E1] p-4 text-sm font-bold text-[#201A24] leading-relaxed">
              {pedagogy?.interview_prompt || "이 문장에서 독자가 가장 먼저 떠올릴 장면은 무엇일까요?"}
            </div>
          </div>

          {/* Primary CTA: 질문 다듬기 → (Opens 05_질문 보내기 Drawer) + Explicit 면담 완료 */}
          <div className="space-y-2.5">
            <button
              ref={openDrawerBtnRef}
              type="button"
              onClick={() => setDrawerOpen(true)}
              className="w-full inline-flex items-center justify-center gap-2 rounded-2xl bg-[#C22659] hover:bg-[#A91E4B] text-white py-3.5 text-[15px] font-bold shadow-sm transition duration-100"
            >
              <span>질문 다듬기</span>
              <ArrowRight className="w-4 h-4" />
            </button>

            {pedagogy && (
              <button
                type="button"
                onClick={async () => {
                  const nextDone = !pedagogy.interview_completed;
                  await api.updateStudentPedagogy(sessionId, studentId, {
                    interview_completed: nextDone,
                  });
                  await loadDetail();
                  await onUpdated();
                  onNotify({
                    message: nextDone
                      ? `${detail.student.display_label} 면담을 완료로 표시했어요`
                      : "면담 완료 표시를 해제했어요",
                    tone: "success",
                  });
                }}
                className={`w-full inline-flex items-center justify-center gap-1.5 rounded-2xl py-2.5 text-xs sm:text-[13px] font-bold border transition ${
                  pedagogy.interview_completed
                    ? "bg-[#E6F9F2] text-[#0A7B56] border-[#B2EAD6]"
                    : "bg-white hover:bg-[#FFF7FA] text-[#4C3F4E] border-[#E8CFD9]"
                }`}
              >
                <CheckCircle2 className="w-4 h-4" />
                <span>{pedagogy.interview_completed ? "면담 완료됨" : "면담 완료"}</span>
              </button>
            )}
          </div>
        </aside>
      </div>

      {/* 05_질문 보내기 Right Slide-Over Drawer (220ms slide, Robo Spec #11, #23) */}
      {drawerOpen && (
        <div
          className="fixed inset-0 z-50 bg-[#201A24]/40 flex justify-end"
          onClick={handleCloseDrawer}
        >
          <form
            onSubmit={handleSendFeedback}
            onClick={(e) => e.stopPropagation()}
            className="robo-drawer w-full max-w-[460px] h-full bg-white shadow-2xl border-l border-[#F1DCE5] flex flex-col justify-between"
          >
            <div className="p-6 space-y-5 overflow-y-auto">
              {/* Drawer Header */}
              <div className="flex items-center justify-between">
                <h2 className="text-[22px] font-extrabold text-[#201A24]">질문 보내기</h2>
                <button
                  type="button"
                  onClick={handleCloseDrawer}
                  className="p-1.5 rounded-xl text-[#6E6070] hover:bg-[#FFF0F5]"
                  aria-label="질문 보내기 닫기"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>

              {/* 받는 학생 */}
              <div className="flex items-center gap-3">
                <span className="text-sm font-bold text-[#201A24]">받는 학생</span>
                <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-xl bg-[#FFE1EC] text-[#C22659] text-sm font-extrabold">
                  <UserCheck className="w-4 h-4" />
                  {detail.student.display_label}
                </span>
              </div>

              {/* 선택한 구절 (Deep Rose left accent bar) */}
              <div className="space-y-1.5">
                <div className="text-sm font-bold text-[#201A24]">선택한 구절</div>
                <div className="rounded-2xl bg-[#FFF1F6] border-l-4 border-[#C22659] px-4 py-3 text-sm font-semibold text-[#201A24] leading-relaxed">
                  {anchoredExcerpt || pedagogy?.after_excerpt || detail.full_content.split("\n")[0] || "선택된 구절 없음"}
                </div>
              </div>

              {/* 면담 질문 (Editable textarea, Deep Rose border) */}
              <div className="space-y-1.5">
                <label htmlFor="robo-question-input" className="block text-sm font-bold text-[#201A24]">
                  면담 질문
                </label>
                <textarea
                  id="robo-question-input"
                  rows={4}
                  value={currentQuestionDraft}
                  onChange={(e) => setCurrentQuestionDraft(e.target.value)}
                  placeholder="학생에게 건넬 짧은 질문을 입력하세요..."
                  className="w-full rounded-2xl border-2 border-[#C22659] bg-white px-4 py-3 text-[15px] font-semibold text-[#201A24] focus:outline-none focus:ring-2 focus:ring-[#FFE1EC] leading-relaxed"
                />
              </div>

              {/* 질문 예시 Accordion */}
              <div className="border-t border-[#F3E3EA] pt-3">
                <button
                  type="button"
                  onClick={() => setExamplesOpen((v) => !v)}
                  className="w-full flex items-center justify-between py-1.5 text-sm font-bold text-[#201A24]"
                >
                  <span>질문 예시</span>
                  {examplesOpen ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                </button>
                {examplesOpen && (
                  <div className="robo-fade mt-2 space-y-1.5">
                    {questionSuggestions.map((q, idx) => (
                      <button
                        key={idx}
                        type="button"
                        onClick={() => setCurrentQuestionDraft(q)}
                        className="w-full text-left rounded-xl bg-[#FFF7FA] hover:bg-[#FFE1EC] border border-[#F2DDE6] px-3 py-2 text-xs text-[#201A24] font-medium transition"
                      >
                        {q}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {/* 이전 피드백 Accordion */}
              <div className="border-t border-[#F3E3EA] pt-3">
                <button
                  type="button"
                  onClick={() => setPastFbOpen((v) => !v)}
                  className="w-full flex items-center justify-between py-1.5 text-sm font-bold text-[#201A24]"
                >
                  <span>이전 피드백 ({detail.feedbacks.length})</span>
                  {pastFbOpen ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                </button>
                {pastFbOpen && (
                  <div className="robo-fade mt-2 space-y-1.5 max-h-40 overflow-y-auto">
                    {detail.feedbacks.length === 0 ? (
                      <p className="text-xs text-[#8C7C8C]">이전 피드백이 없어요.</p>
                    ) : (
                      detail.feedbacks.map((fb) => (
                        <div
                          key={fb.id}
                          className="rounded-xl bg-[#FFF7FA] border border-[#F2DDE6] p-2.5 text-xs text-[#4C3F4E]"
                        >
                          <div className="font-bold text-[#201A24] mb-0.5 flex items-center gap-1">
                            <MessageSquare className="w-3 h-3 text-[#C22659]" />
                            {fb.source === "teacher" ? "선생님 의견" : "AI 질문"}
                          </div>
                          {fb.message}
                        </div>
                      ))
                    )}
                  </div>
                )}
              </div>
            </div>

            {/* Drawer Footer */}
            <div className="px-6 py-4 border-t border-[#F1DCE5] bg-[#FFFBFD] flex items-center justify-between gap-3">
              <span className="inline-flex items-center gap-1.5 text-xs font-bold text-[#0A7B56]">
                <ShieldCheck className="w-4 h-4 text-[#10B981]" />
                {detail.student.display_label}에게만 전송
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={handleCloseDrawer}
                  className="px-4 py-2.5 rounded-xl border border-[#E8CFD9] bg-white hover:bg-[#FFF7FA] text-xs font-bold text-[#4C3F4E]"
                >
                  취소
                </button>
                <button
                  type="submit"
                  disabled={sending || !currentQuestionDraft.trim()}
                  className="inline-flex items-center gap-1.5 px-5 py-2.5 rounded-xl bg-[#C22659] hover:bg-[#A91E4B] text-white text-xs sm:text-[13px] font-bold shadow-sm transition disabled:opacity-45"
                >
                  <Send className="w-3.5 h-3.5" />
                  <span>{sending ? "보내는 중..." : "질문 보내기"}</span>
                </button>
              </div>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
