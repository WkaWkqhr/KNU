import React, { useMemo, useState } from "react";
import {
  Plus,
  ClipboardList,
  MessageCircle,
  ChevronRight,
  ChevronDown,
  Copy,
  Check,
  Users,
  X,
  ZoomIn,
  ArrowRight,
  Play,
} from "lucide-react";
import { api } from "../api/client";
import type { AISettings, SessionSummary } from "../types/domain";
import type { ToastNotice } from "../App";

interface Props {
  sessions: SessionSummary[];
  activeSession: SessionSummary | null;
  onSelectSession: (s: SessionSummary) => void;
  onOpenClassroom: () => void;
  onSessionMutated: () => Promise<void>;
  onNotify: (n: ToastNotice) => void;
}

const DEFAULT_AI: AISettings = {
  analysis_mode: "auto",
  segment_duration_sec: 12,
  max_concurrent_requests: 6,
  reasoning_effort: "high",
  store_responses: false,
  auto_delete_uploaded_file: true,
};

const SUBJECT_TAG: Record<string, string> = {
  korean: "국어 · 제안하는 글쓰기",
  math: "수학 · 풀이 과정 관찰",
  english: "영어 · 영작 과정 관찰",
  general: "공통 · 글쓰기 관찰",
};

/** Clean custom SVG hero decoration inspired by Robo Cherry Blossom + Schoolyard Canopy theme */
const CanopyHeroArt: React.FC = () => (
  <svg
    viewBox="0 0 360 190"
    className="w-full h-full object-contain pointer-events-none select-none"
    aria-hidden="true"
  >
    <defs>
      <linearGradient id="skyWash" x1="0%" y1="0%" x2="100%" y2="100%">
        <stop offset="0%" stopColor="#FFE9F0" stopOpacity="0" />
        <stop offset="100%" stopColor="#FFD3E2" stopOpacity="0.55" />
      </linearGradient>
      <linearGradient id="canopyGrad" x1="0%" y1="0%" x2="100%" y2="100%">
        <stop offset="0%" stopColor="#F25C8B" />
        <stop offset="100%" stopColor="#C22659" />
      </linearGradient>
      <linearGradient id="lawnGrad" x1="0%" y1="0%" x2="100%" y2="0%">
        <stop offset="0%" stopColor="#D7F3E7" />
        <stop offset="100%" stopColor="#B8EBD6" />
      </linearGradient>
    </defs>
    <rect x="0" y="0" width="360" height="190" fill="url(#skyWash)" />

    {/* Soft School Building */}
    <g opacity="0.92">
      <rect x="178" y="24" width="166" height="96" rx="10" fill="#FFFFFF" stroke="#EED6E0" strokeWidth="1.5" />
      <rect x="178" y="24" width="166" height="14" rx="5" fill="#F8E7EE" />
      {/* Windows */}
      {[194, 224, 254, 294, 318].map((wx) => (
        <React.Fragment key={wx}>
          <rect x={wx} y="48" width="18" height="22" rx="3" fill="#DFF2F6" stroke="#C5E2E9" />
          <rect x={wx} y="80" width="18" height="22" rx="3" fill="#DFF2F6" stroke="#C5E2E9" />
        </React.Fragment>
      ))}
      {/* School Clock */}
      <circle cx="282" cy="40" r="10" fill="#FFFFFF" stroke="#E5B8C8" strokeWidth="1.5" />
      <line x1="282" y1="40" x2="282" y2="34" stroke="#C22659" strokeWidth="1.6" strokeLinecap="round" />
      <line x1="282" y1="40" x2="286" y2="41" stroke="#C22659" strokeWidth="1.6" strokeLinecap="round" />
    </g>

    {/* Ground & Track */}
    <ellipse cx="215" cy="156" rx="155" ry="30" fill="url(#lawnGrad)" />
    <path d="M 35 182 Q 190 156 355 178" stroke="#FFB7C5" strokeWidth="12" fill="none" opacity="0.55" />

    {/* Soft Trees */}
    <g>
      <rect x="78" y="102" width="8" height="44" rx="4" fill="#9D7A68" />
      <circle cx="82" cy="84" r="24" fill="#8CD9B6" />
      <circle cx="67" cy="94" r="16" fill="#A5E4C7" />
      <circle cx="96" cy="94" r="15" fill="#77CCA5" />
      <circle cx="78" cy="76" r="5" fill="#FFE1EC" />
      <circle cx="91" cy="88" r="4" fill="#FFB7C5" />
    </g>

    {/* Wooden Bench under Pink Shade Canopy */}
    <g>
      {/* Canopy Shadow */}
      <ellipse cx="182" cy="154" rx="54" ry="12" fill="#281926" opacity="0.12" />
      {/* Bench */}
      <rect x="148" y="136" width="66" height="8" rx="3" fill="#B58059" />
      <rect x="152" y="126" width="58" height="7" rx="2.5" fill="#C9936B" />
      <rect x="156" y="144" width="5" height="10" rx="1.5" fill="#7D563B" />
      <rect x="201" y="144" width="5" height="10" rx="1.5" fill="#7D563B" />
      {/* Canopy Poles */}
      <line x1="128" y1="108" x2="128" y2="154" stroke="#7A6A74" strokeWidth="3" strokeLinecap="round" />
      <line x1="236" y1="108" x2="236" y2="154" stroke="#7A6A74" strokeWidth="3" strokeLinecap="round" />
      {/* Cherry Blossom Shade Canopy */}
      <path d="M 118 106 L 182 82 L 246 106 L 182 122 Z" fill="url(#canopyGrad)" />
      <path d="M 118 106 L 182 82 L 182 122 Z" fill="#FFB7C5" opacity="0.35" />
    </g>

    {/* Blossom Petals */}
    <circle cx="136" cy="54" r="4" fill="#FFB7C5" opacity="0.8" />
    <circle cx="154" cy="40" r="3" fill="#F48FB1" opacity="0.7" />
    <circle cx="48" cy="64" r="3.5" fill="#FFB7C5" opacity="0.75" />
  </svg>
);

export const SessionSetupPanel: React.FC<Props> = ({
  sessions,
  activeSession,
  onSelectSession,
  onOpenClassroom,
  onSessionMutated,
  onNotify,
}) => {
  const [createOpen, setCreateOpen] = useState(false);
  const [qrZoomOpen, setQrZoomOpen] = useState(false);
  const [expandedMaterial, setExpandedMaterial] = useState<"obs" | "reader" | null>(null);
  const [copiedCode, setCopiedCode] = useState(false);
  const [busy, setBusy] = useState(false);
  const [seeding, setSeeding] = useState(false);

  // Create session form fields (aligned with 90-min lesson plan Pages 1, 2, 4)
  const [title, setTitle] = useState("그늘막을 어디에 세울까? · 학생회 제안문 (90분 연강)");
  const [subject, setSubject] = useState("korean");
  const [learningGoal, setLearningGoal] = useState(
    "관찰한 사실과 다른 의견을 반영해 독자(학생회)의 첫 행동이 드러나는 제안문을 써요."
  );
  const [assignmentPrompt, setAssignmentPrompt] = useState(
    "낮 12시 30분 관찰 기록과 울산·경남 공개 제안을 바탕으로 그늘막 1개 설치 위치·규칙을 제안하는 5~7문장 제안문을 쓰고, 짝과 활동지 ③(의도↔독자 첫 행동)을 대조해 고쳐 씁니다."
  );
  const [observationSheet, setObservationSheet] = useState(
    "낮 12시 30분 10분 관찰: 급식실 앞 처음 12명(평균 3분 내 입장, 새로 온 학생이 같은 자리에 계속 줄 섬) / 운동장 옆 벤치 5명 중 4명(10분 내내 볕에 노출) · 공개 제안: 울산교육청(학생·교직원 의견 수렴), 경남교육청(이용 빈도·햇볕 정도)"
  );
  const [readerQuestion, setReaderQuestion] = useState(
    "학생회가 이 글을 읽고 가장 먼저 하게 될 행동은 무엇인가요? 투표 전에 누구의 의견을 언제 듣고 무엇을 공개할지 순서가 분명한가요?"
  );

  const parsedMaterials = useMemo(() => {
    const refs = activeSession?.reference_materials || [];
    const obsRaw =
      refs.find((r) => r.startsWith("[관찰표]"))?.replace("[관찰표]", "").trim() ||
      "급식실 앞 12명 · 평균 3분 | 운동장 벤치 4명 · 10분";
    const readerRaw =
      refs.find((r) => r.startsWith("[독자질문]"))?.replace("[독자질문]", "").trim() ||
      "어느 곳에 그늘이 더 필요할까요? 학생회가 가장 먼저 하게 될 행동은 무엇인가요?";
    return { obsRaw, readerRaw };
  }, [activeSession]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const refs: string[] = [];
      if (observationSheet.trim()) refs.push(`[관찰표] ${observationSheet.trim()}`);
      if (readerQuestion.trim()) refs.push(`[독자질문] ${readerQuestion.trim()}`);

      const created = await api.createSession({
        title,
        subject,
        learning_goal: learningGoal,
        assignment_prompt: assignmentPrompt,
        reference_materials: refs,
        ai_settings: DEFAULT_AI,
        enabled_plugins:
          subject === "korean" ? ["korean_writing", "example_observer"] : ["example_observer"],
      });
      await onSessionMutated();
      onSelectSession(created);
      setCreateOpen(false);
      onNotify({ message: "새 수업을 개설했어요", tone: "success" });
    } finally {
      setBusy(false);
    }
  };

  const handleCopyCode = async () => {
    if (!activeSession) return;
    try {
      await navigator.clipboard.writeText(activeSession.join_code);
    } catch {
      // ignore
    }
    setCopiedCode(true);
    onNotify({ message: "복사했어요", tone: "success" });
    window.setTimeout(() => setCopiedCode(false), 1800);
  };

  const handleSeedProposalClass = async () => {
    if (!activeSession) return;
    setSeeding(true);
    try {
      if (activeSession.status === "created") {
        await api.startSession(activeSession.id);
      }
      await api.seedProposalClass(activeSession.id);
      await onSessionMutated();
      onNotify({ message: "20명 제안문 학급을 불러왔어요", tone: "success" });
      onOpenClassroom();
    } finally {
      setSeeding(false);
    }
  };

  const handlePrimaryCta = async () => {
    if (!activeSession) return;
    if (activeSession.status === "created" || activeSession.status === "paused") {
      setBusy(true);
      try {
        await api.startSession(activeSession.id);
        await onSessionMutated();
      } finally {
        setBusy(false);
      }
    }
    onOpenClassroom();
  };

  const progressPct = activeSession
    ? Math.min(100, Math.round((activeSession.online_count / Math.max(1, activeSession.student_count || 20)) * 100))
    : 0;

  return (
    <div className="space-y-5">
      {/* Top Heading Row */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <h1 className="text-2xl sm:text-[26px] font-extrabold text-[#201A24] tracking-tight">
            수업 준비
          </h1>
          {sessions.length > 1 && activeSession && (
            <select
              value={activeSession.id}
              onChange={(e) => {
                const found = sessions.find((s) => s.id === e.target.value);
                if (found) onSelectSession(found);
              }}
              aria-label="수업 선택"
              className="rounded-xl border border-[#F1DCE5] bg-white px-3 py-1.5 text-xs font-semibold text-[#201A24] focus:outline-none focus:ring-2 focus:ring-[#C22659]"
            >
              {sessions.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.title} ({s.join_code})
                </option>
              ))}
            </select>
          )}
        </div>

        <button
          type="button"
          onClick={() => setCreateOpen(true)}
          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-white hover:bg-[#FFF0F5] border border-[#EED3DF] text-[#201A24] text-xs sm:text-[13px] font-bold shadow-sm transition duration-100"
        >
          <Plus className="w-4 h-4 text-[#C22659]" />
          <span>새 수업</span>
        </button>
      </div>

      {!activeSession ? (
        <div className="robo-card rounded-3xl p-12 text-center space-y-4">
          <img
            src="/robo-wolf.png"
            alt="로보"
            className="h-16 w-16 mx-auto object-contain opacity-90"
          />
          <div className="space-y-1">
            <h2 className="text-lg font-extrabold text-[#201A24]">수업을 만들어 주세요</h2>
            <p className="text-xs sm:text-sm text-[#6E6070]">
              새 수업을 만들면 학생 참여 코드와 QR코드가 바로 준비돼요.
            </p>
          </div>
          <button
            type="button"
            onClick={() => setCreateOpen(true)}
            className="inline-flex items-center gap-1.5 px-5 py-2.5 rounded-xl bg-[#C22659] hover:bg-[#A91E4B] text-white text-sm font-bold transition duration-100"
          >
            <Plus className="w-4 h-4" /> 새 수업
          </button>
        </div>
      ) : (
        <>
          {/* 01 Hero Section (Cherry Blossom Banner) */}
          <section className="relative overflow-hidden rounded-3xl border border-[#F6D6E2] bg-gradient-to-r from-[#FFF0F5] via-[#FFE6EF] to-[#FFDCE9] px-6 sm:px-8 py-6 sm:py-7 shadow-sm">
            <div className="grid grid-cols-1 md:grid-cols-12 gap-4 items-center">
              <div className="md:col-span-7 space-y-2.5 relative z-10">
                <div className="text-xs sm:text-[13px] font-bold text-[#9D2E54]">
                  {SUBJECT_TAG[activeSession.subject] || "국어 · 제안하는 글쓰기"}
                </div>
                <h2 className="text-2xl sm:text-[32px] font-extrabold text-[#201A24] leading-tight tracking-tight">
                  {activeSession.title.includes("그늘막")
                    ? "그늘막을 어디에 세울까?"
                    : activeSession.title}
                </h2>
                <p className="text-sm sm:text-[15px] text-[#4C3F4E] font-medium leading-relaxed max-w-xl">
                  {activeSession.learning_goal || "관찰한 사실로 선택한 이유를 써요."}
                </p>
              </div>
              <div className="md:col-span-5 h-[145px] sm:h-[168px] flex items-center justify-end">
                <CanopyHeroArt />
              </div>
            </div>
          </section>

          {/* 04 Bento Grid: Left Lesson Materials | Right Student Participation */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
            {/* Left Card: 수업 자료 */}
            <div className="lg:col-span-7 robo-card rounded-3xl p-6 flex flex-col justify-between gap-4">
              <div className="space-y-4">
                <div className="flex items-center justify-between">
                  <h3 className="text-[18px] font-extrabold text-[#201A24]">수업 자료</h3>
                  {activeSession.assignment_prompt && (
                    <span className="text-[11px] font-semibold px-2.5 py-1 rounded-full bg-[#FFF0F5] text-[#C22659]">
                      90분 연강 제안문 활동
                    </span>
                  )}
                </div>

                <div className="divide-y divide-[#F5E6EC]">
                  {/* Row 1: 관찰표 */}
                  <div className="py-3.5 first:pt-1">
                    <button
                      type="button"
                      onClick={() =>
                        setExpandedMaterial((v) => (v === "obs" ? null : "obs"))
                      }
                      className="w-full flex items-center justify-between gap-3 text-left group"
                    >
                      <div className="flex items-start gap-3.5 min-w-0">
                        <div className="w-10 h-10 rounded-xl bg-[#FFF0F5] border border-[#F8D6E4] flex items-center justify-center shrink-0">
                          <ClipboardList className="w-5 h-5 text-[#C22659]" />
                        </div>
                        <div className="min-w-0">
                          <div className="text-[15px] font-bold text-[#201A24]">관찰표</div>
                          <p className="text-xs sm:text-[13px] text-[#6E6070] mt-0.5 line-clamp-1">
                            급식실 앞 12명 · 평균 3분 &nbsp;|&nbsp; 운동장 벤치 4명 · 10분
                          </p>
                        </div>
                      </div>
                      {expandedMaterial === "obs" ? (
                        <ChevronDown className="w-4 h-4 text-[#8C7C8C] shrink-0" />
                      ) : (
                        <ChevronRight className="w-4 h-4 text-[#8C7C8C] group-hover:text-[#C22659] shrink-0" />
                      )}
                    </button>
                    {expandedMaterial === "obs" && (
                      <div className="robo-fade mt-3 ml-[54px] rounded-2xl bg-[#FFF7FA] border border-[#F3DCE6] p-3.5 text-xs text-[#3C303F] leading-relaxed">
                        {parsedMaterials.obsRaw}
                      </div>
                    )}
                  </div>

                  {/* Row 2: 학생회 질문 */}
                  <div className="py-3.5">
                    <button
                      type="button"
                      onClick={() =>
                        setExpandedMaterial((v) => (v === "reader" ? null : "reader"))
                      }
                      className="w-full flex items-center justify-between gap-3 text-left group"
                    >
                      <div className="flex items-start gap-3.5 min-w-0">
                        <div className="w-10 h-10 rounded-xl bg-[#FFF0F5] border border-[#F8D6E4] flex items-center justify-center shrink-0">
                          <MessageCircle className="w-5 h-5 text-[#C22659]" />
                        </div>
                        <div className="min-w-0">
                          <div className="text-[15px] font-bold text-[#201A24]">학생회 질문</div>
                          <p className="text-xs sm:text-[13px] text-[#6E6070] mt-0.5 line-clamp-1">
                            {parsedMaterials.readerRaw}
                          </p>
                        </div>
                      </div>
                      {expandedMaterial === "reader" ? (
                        <ChevronDown className="w-4 h-4 text-[#8C7C8C] shrink-0" />
                      ) : (
                        <ChevronRight className="w-4 h-4 text-[#8C7C8C] group-hover:text-[#C22659] shrink-0" />
                      )}
                    </button>
                    {expandedMaterial === "reader" && (
                      <div className="robo-fade mt-3 ml-[54px] rounded-2xl bg-[#FFF7FA] border border-[#F3DCE6] p-3.5 text-xs text-[#3C303F] leading-relaxed space-y-1.5">
                        <p className="font-semibold text-[#201A24]">{parsedMaterials.readerRaw}</p>
                        {activeSession.assignment_prompt && (
                          <p className="text-[#6E6070]">{activeSession.assignment_prompt}</p>
                        )}
                      </div>
                    )}
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-[#F6E8EE]">
                <button
                  type="button"
                  onClick={() => setCreateOpen(true)}
                  className="text-xs sm:text-[13px] font-bold text-[#C22659] hover:text-[#A91E4B] hover:underline"
                >
                  자료 수정 · 새 수업 만들기
                </button>

                {activeSession.status !== "ended" && (
                  <button
                    type="button"
                    disabled={seeding}
                    onClick={handleSeedProposalClass}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-[#FFF0F5] hover:bg-[#FFE1EC] text-[#C22659] text-xs font-bold transition disabled:opacity-50"
                  >
                    <Users className="w-3.5 h-3.5" />
                    {seeding ? "학급 불러오는 중..." : "20명 학급 예시 불러오기"}
                  </button>
                )}
              </div>
            </div>

            {/* Right Card: 학생 참여 */}
            <div className="lg:col-span-5 robo-card rounded-3xl p-6 flex flex-col justify-between gap-5">
              <div className="space-y-4">
                <h3 className="text-[18px] font-extrabold text-[#201A24]">학생 참여</h3>

                <div className="flex items-center gap-5">
                  {/* Clickable QR -> Scale Modal (98% -> 100%, 150ms) */}
                  <button
                    type="button"
                    onClick={() => setQrZoomOpen(true)}
                    className="group relative shrink-0 rounded-2xl border border-[#EFE0E7] bg-white p-2.5 shadow-sm hover:border-[#C22659] transition"
                    title="눌러서 QR 크게 보기"
                  >
                    <img
                      src={api.qrUrl(activeSession.id)}
                      alt="수업 참여 QR 코드"
                      className="w-[104px] h-[104px] sm:w-[116px] sm:h-[116px] object-contain"
                    />
                    <span className="absolute bottom-1.5 right-1.5 p-1 rounded-lg bg-[#201A24]/75 text-white opacity-0 group-hover:opacity-100 transition">
                      <ZoomIn className="w-3.5 h-3.5" />
                    </span>
                  </button>

                  {/* Join Code + Connected Count + Mint Progress */}
                  <div className="flex-1 min-w-0 space-y-2.5">
                    <button
                      type="button"
                      onClick={handleCopyCode}
                      className="inline-flex items-center gap-2 text-left group focus:outline-none"
                      title="참여 코드 복사"
                    >
                      <span className="text-3xl sm:text-[34px] font-mono font-extrabold tracking-wider text-[#C22659] leading-none">
                        {activeSession.join_code}
                      </span>
                      <span className="p-1.5 rounded-lg bg-[#FFF0F5] group-hover:bg-[#FFE1EC] text-[#C22659] transition">
                        {copiedCode ? (
                          <Check className="w-4 h-4 text-[#0A7B56]" />
                        ) : (
                          <Copy className="w-4 h-4" />
                        )}
                      </span>
                    </button>

                    <div className="text-sm font-semibold text-[#201A24] tabular-nums">
                      접속{" "}
                      <span className="font-extrabold">{activeSession.online_count}</span>
                      {" / "}
                      {activeSession.student_count || 20}명
                    </div>

                    <div className="h-2.5 w-full rounded-full bg-[#EFE6EC] overflow-hidden">
                      <div
                        className="h-full rounded-full bg-[#10B981] transition-all duration-300"
                        style={{ width: `${Math.max(activeSession.online_count > 0 ? 8 : 0, progressPct)}%` }}
                      />
                    </div>
                  </div>
                </div>
              </div>

              <button
                type="button"
                disabled={busy}
                onClick={handlePrimaryCta}
                className="w-full inline-flex items-center justify-center gap-2 rounded-2xl bg-[#C22659] hover:bg-[#A91E4B] text-white py-3.5 text-[15px] font-bold shadow-sm transition duration-100 disabled:opacity-50"
              >
                {activeSession.status === "active" ? (
                  <>
                    <span>학급 보기</span>
                    <ArrowRight className="w-4 h-4" />
                  </>
                ) : (
                  <>
                    <Play className="w-4 h-4 fill-current" />
                    <span>수업 시작</span>
                  </>
                )}
              </button>
            </div>
          </div>
        </>
      )}

      {/* QR Zoom Scale Modal (Robo Spec #24: 98% -> 100% in 150ms) */}
      {qrZoomOpen && activeSession && (
        <div
          className="fixed inset-0 z-50 bg-[#201A24]/45 flex items-center justify-center p-4"
          onClick={() => setQrZoomOpen(false)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="robo-scale bg-white rounded-3xl border border-[#F1DCE5] shadow-2xl p-7 max-w-sm w-full text-center space-y-4"
          >
            <div className="flex items-center justify-between">
              <span className="text-base font-extrabold text-[#201A24]">학생 참여 QR</span>
              <button
                type="button"
                onClick={() => setQrZoomOpen(false)}
                className="p-1.5 rounded-xl text-[#6E6070] hover:bg-[#FFF0F5]"
                aria-label="닫기"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <img
              src={api.qrUrl(activeSession.id)}
              alt="확대된 수업 참여 QR 코드"
              className="w-64 h-64 mx-auto rounded-2xl border border-[#F1DCE5] p-3"
            />
            <div className="text-3xl font-mono font-extrabold tracking-widest text-[#C22659]">
              {activeSession.join_code}
            </div>
            <p className="text-xs text-[#6E6070]">
              학생 앱에서 QR을 비추거나 위 6자리 참여 코드를 입력해 주세요.
            </p>
          </div>
        </div>
      )}

      {/* New Session Modal (keeps main 수업 준비 screen ultra clean!) */}
      {createOpen && (
        <div
          className="fixed inset-0 z-50 bg-[#201A24]/45 flex items-center justify-center p-4 overflow-y-auto"
          onClick={() => setCreateOpen(false)}
        >
          <form
            onSubmit={handleCreate}
            onClick={(e) => e.stopPropagation()}
            className="robo-scale bg-white rounded-3xl border border-[#F1DCE5] shadow-2xl p-6 max-w-lg w-full space-y-4"
          >
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-extrabold text-[#201A24]">새 수업 만들기</h2>
              <button
                type="button"
                onClick={() => setCreateOpen(false)}
                className="p-1.5 rounded-xl text-[#6E6070] hover:bg-[#FFF0F5]"
                aria-label="닫기"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="space-y-3">
              <div>
                <label className="block text-xs font-bold text-[#4C3F4E] mb-1">수업 이름</label>
                <input
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  required
                  className="w-full rounded-xl border border-[#E8CFD9] px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-[#C22659]"
                />
              </div>

              <div>
                <label className="block text-xs font-bold text-[#4C3F4E] mb-1">교과</label>
                <select
                  value={subject}
                  onChange={(e) => setSubject(e.target.value)}
                  className="w-full rounded-xl border border-[#E8CFD9] px-3.5 py-2.5 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-[#C22659]"
                >
                  <option value="korean">국어</option>
                  <option value="math">수학</option>
                  <option value="english">영어</option>
                  <option value="general">공통 · 기타</option>
                </select>
              </div>

              <div>
                <label className="block text-xs font-bold text-[#4C3F4E] mb-1">학습 목표</label>
                <input
                  value={learningGoal}
                  onChange={(e) => setLearningGoal(e.target.value)}
                  className="w-full rounded-xl border border-[#E8CFD9] px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-[#C22659]"
                />
              </div>

              <div>
                <label className="block text-xs font-bold text-[#4C3F4E] mb-1">관찰표</label>
                <textarea
                  rows={2}
                  value={observationSheet}
                  onChange={(e) => setObservationSheet(e.target.value)}
                  className="w-full rounded-xl border border-[#E8CFD9] px-3.5 py-2 text-xs focus:outline-none focus:ring-2 focus:ring-[#C22659]"
                />
              </div>

              <div>
                <label className="block text-xs font-bold text-[#4C3F4E] mb-1">학생회 질문</label>
                <input
                  value={readerQuestion}
                  onChange={(e) => setReaderQuestion(e.target.value)}
                  className="w-full rounded-xl border border-[#E8CFD9] px-3.5 py-2 text-xs focus:outline-none focus:ring-2 focus:ring-[#C22659]"
                />
              </div>

              <div>
                <label className="block text-xs font-bold text-[#4C3F4E] mb-1">활동 안내</label>
                <textarea
                  rows={2}
                  value={assignmentPrompt}
                  onChange={(e) => setAssignmentPrompt(e.target.value)}
                  className="w-full rounded-xl border border-[#E8CFD9] px-3.5 py-2 text-xs focus:outline-none focus:ring-2 focus:ring-[#C22659]"
                />
              </div>
            </div>

            <div className="flex items-center justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setCreateOpen(false)}
                className="px-4 py-2.5 rounded-xl border border-[#E8CFD9] text-xs font-bold text-[#6E6070] hover:bg-[#FFF7FA]"
              >
                취소
              </button>
              <button
                type="submit"
                disabled={busy}
                className="px-5 py-2.5 rounded-xl bg-[#C22659] hover:bg-[#A91E4B] text-white text-xs font-bold transition disabled:opacity-50"
              >
                수업 개설하기
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
