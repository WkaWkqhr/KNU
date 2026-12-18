import React, { useEffect, useState } from "react";
import {
  Pencil,
  BookOpen,
  ShieldCheck,
  AlertTriangle,
  Send,
  ChevronDown,
  ChevronUp,
  Users,
  X,
} from "lucide-react";
import { api } from "../api/client";
import type { PluginInfo, PluginOutputRecord, SessionSummary, StudentCard } from "../types/domain";
import type { ToastNotice } from "../App";

interface Props {
  session: SessionSummary;
  students: StudentCard[];
  onNotify: (n: ToastNotice) => void;
}

const PERMISSION_LABEL: Record<string, string> = {
  read_session_goal: "수업 목표 열람",
  read_current_content: "현재 작성 내용 열람",
  read_event_history: "작성 이력 열람",
  read_feedback_history: "피드백 내역 열람",
  write_teacher_dashboard: "교사 화면 알림 표시",
  write_student_feedback: "학생 피드백 전달",
  plugin_storage: "독립 저장소 사용",
};

const PLUGIN_DISPLAY: Record<string, { title: string; subtitle: string; icon: "pencil" | "book" }> = {
  example_observer: {
    title: "필기 과정 알림",
    subtitle: "수정한 구절을 알려요.",
    icon: "pencil",
  },
  korean_writing: {
    title: "제안문 고쳐쓰기",
    subtitle: "면담 질문을 추천해요.",
    icon: "book",
  },
};

export const PluginManagerPanel: React.FC<Props> = ({ session, students, onNotify }) => {
  const [plugins, setPlugins] = useState<PluginInfo[]>([]);
  const [outputs, setOutputs] = useState<PluginOutputRecord[]>([]);
  const [expandedInfo, setExpandedInfo] = useState<Record<string, boolean>>({});
  const [pendingTurnOff, setPendingTurnOff] = useState<PluginInfo | null>(null);
  const [togglingId, setTogglingId] = useState<string | null>(null);

  const load = async () => {
    const [p, o] = await Promise.all([
      api.listPlugins(session.id),
      api.listPluginOutputs(session.id),
    ]);
    setPlugins(p);
    setOutputs(o);
  };

  useEffect(() => {
    load();
  }, [session.id]);

  const applyToggle = async (plugin: PluginInfo, nextEnabled: boolean) => {
    setTogglingId(plugin.plugin_id);
    try {
      await api.togglePlugin(session.id, plugin.plugin_id, nextEnabled);
      await load();
      const label = PLUGIN_DISPLAY[plugin.plugin_id]?.title || plugin.name;
      onNotify({
        message: nextEnabled ? `${label}을 켰어요` : `${label} 알림을 껐어요`,
        tone: "success",
      });
    } catch {
      onNotify({
        message: "플러그인 상태를 바꾸지 못했어요. 원래 상태를 유지해요.",
        tone: "error",
      });
      await load();
    } finally {
      setTogglingId(null);
      setPendingTurnOff(null);
    }
  };

  const handleSwitchClick = (plugin: PluginInfo) => {
    if (togglingId) return;
    if (plugin.enabled) {
      // Robo Spec (07_플러그인.png): confirm before turning off
      setPendingTurnOff(plugin);
    } else {
      applyToggle(plugin, true);
    }
  };

  const handleSendPluginFeedback = async (pluginId: string, studentId: string) => {
    const fb = await api.triggerPluginTestFeedback(session.id, pluginId, studentId);
    onNotify({ message: `격려 피드백을 보냈어요: "${fb.message.slice(0, 28)}..."`, tone: "success" });
    await load();
  };

  return (
    <div className="space-y-6">
      {/* Header Row matching 07_플러그인.png */}
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl sm:text-[26px] font-extrabold text-[#201A24] tracking-tight">
          플러그인
        </h1>
        <span
          className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-bold ${
            session.status === "active"
              ? "bg-[#E6F9F2] text-[#0A7B56]"
              : "bg-[#F1EEF2] text-[#5F5563]"
          }`}
        >
          <span
            className={`w-2 h-2 rounded-full ${
              session.status === "active" ? "bg-[#10B981]" : "bg-[#94A3B8]"
            }`}
          />
          {session.status === "active" ? "수업 중" : "준비 중"}
        </span>
      </div>

      {/* 2-Column Plugin Switch Cards (Matches 07_플러그인.png) */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {plugins.map((p) => {
          const disp = PLUGIN_DISPLAY[p.plugin_id] || {
            title: p.name,
            subtitle: p.description,
            icon: "book" as const,
          };
          const isOpen = !!expandedInfo[p.plugin_id];
          return (
            <div key={p.plugin_id} className="robo-card rounded-3xl p-5 space-y-3">
              <div className="flex items-center justify-between gap-4">
                <div className="flex items-center gap-3.5 min-w-0">
                  <div className="w-12 h-12 rounded-2xl bg-[#FFE9F1] border border-[#F8D0E0] flex items-center justify-center shrink-0">
                    {disp.icon === "pencil" ? (
                      <Pencil className="w-5 h-5 text-[#C22659]" />
                    ) : (
                      <BookOpen className="w-5 h-5 text-[#C22659]" />
                    )}
                  </div>
                  <div className="min-w-0">
                    <div className="text-[16px] font-extrabold text-[#201A24] truncate">
                      {disp.title}
                    </div>
                    <p className="text-xs sm:text-[13px] text-[#6E6070] mt-0.5">{disp.subtitle}</p>
                  </div>
                </div>

                {/* Deep Rose Pill Toggle */}
                <button
                  type="button"
                  role="switch"
                  aria-checked={p.enabled}
                  disabled={togglingId === p.plugin_id}
                  onClick={() => handleSwitchClick(p)}
                  className={`relative w-12 h-7 rounded-full transition-colors duration-150 shrink-0 focus:outline-none focus-visible:ring-2 focus-visible:ring-[#C22659] ${
                    p.enabled ? "bg-[#C22659]" : "bg-[#E2D4DC]"
                  }`}
                >
                  <span
                    className={`absolute top-1 left-1 w-5 h-5 rounded-full bg-white shadow transition-transform duration-150 ${
                      p.enabled ? "translate-x-5" : "translate-x-0"
                    }`}
                  />
                </button>
              </div>

              {/* Expandable Usage & Permission Details (Robo Spec: 사용 정보와 실행 범위는 펼쳐서 확인) */}
              <div className="pt-1 border-t border-[#F6E8EE]">
                <button
                  type="button"
                  onClick={() =>
                    setExpandedInfo((prev) => ({ ...prev, [p.plugin_id]: !prev[p.plugin_id] }))
                  }
                  className="inline-flex items-center gap-1 text-xs font-bold text-[#6E6070] hover:text-[#C22659]"
                >
                  <span>사용 정보 · 실행 범위</span>
                  {isOpen ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                </button>

                {isOpen && (
                  <div className="robo-fade mt-2.5 space-y-2 text-xs">
                    <p className="text-[#4C3F4E] leading-relaxed">{p.description}</p>
                    <div className="flex flex-wrap gap-1.5">
                      {p.permissions.map((perm) => (
                        <span
                          key={perm}
                          className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-[#FFF0F5] text-[#9D2E54] text-[11px] font-semibold"
                        >
                          <ShieldCheck className="w-3 h-3 text-[#C22659]" />
                          {PERMISSION_LABEL[perm] || perm}
                        </span>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              {p.error_count > 0 && (
                <div className="rounded-xl bg-[#FDE8EF] border border-[#F5B8CC] px-3 py-2 text-xs text-[#9F1239] flex items-center gap-1.5 font-semibold">
                  <AlertTriangle className="w-4 h-4 shrink-0" />
                  <span>일시적 오류 감지됨 ({p.error_count}회) — 기본 필기 기록은 계속 유지돼요</span>
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* Recent Plugin Observation Cards */}
      <div className="robo-card rounded-3xl p-6 space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-base font-extrabold text-[#201A24]">최근 학습 관찰 카드</h2>
          <span className="text-xs text-[#6E6070]">알림을 꺼도 이전 기록은 그대로 남아요</span>
        </div>

        {outputs.length === 0 ? (
          <p className="text-xs text-[#8C7C8C] py-6 text-center">
            학생이 필기를 시작하면 주요 변화 알림이 이곳에 모아져요.
          </p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            {outputs
              .filter((o) => o.output_kind === "teacher_card" || o.output_kind === "post_session_report")
              .slice(0, 12)
              .map((o) => {
                const sid = o.student_id || String(o.payload.student_id || "");
                const st = students.find((s) => s.id === sid);
                return (
                  <div
                    key={o.id}
                    className="rounded-2xl border border-[#F1DCE5] bg-[#FFF7FA] p-4 text-xs space-y-2"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-bold text-[#C22659]">
                        {String(o.payload.title || "학습 요약")}
                      </span>
                      <span className="font-bold text-[#6E6070]">
                        {st ? st.display_label : String(o.payload.student_code || "학급 전체")}
                      </span>
                    </div>
                    <p className="text-[#201A24] whitespace-pre-wrap leading-relaxed line-clamp-3">
                      {String(o.payload.excerpt || o.payload.note || "")}
                    </p>
                    {sid && o.output_kind === "teacher_card" && (
                      <button
                        type="button"
                        onClick={() => handleSendPluginFeedback(o.plugin_id, sid)}
                        className="inline-flex items-center gap-1 text-[#C22659] hover:text-[#A91E4B] font-bold pt-1"
                      >
                        <Send className="w-3 h-3" /> 격려 피드백 보내기
                      </button>
                    )}
                  </div>
                );
              })}
          </div>
        )}
      </div>

      {/* Turn-Off Confirmation Modal (Exact Match to 07_플러그인.png!) */}
      {pendingTurnOff && (
        <div
          className="fixed inset-0 z-50 bg-[#201A24]/40 flex items-center justify-center p-4"
          onClick={() => setPendingTurnOff(null)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="robo-scale bg-white rounded-3xl border border-[#F1DCE5] shadow-2xl p-6 max-w-md w-full space-y-4"
          >
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-3">
                <div className="w-10 h-6 rounded-full bg-[#C22659] relative shrink-0">
                  <span className="absolute top-1 right-1 w-4 h-4 rounded-full bg-white" />
                </div>
                <h2 className="text-lg font-extrabold text-[#201A24]">
                  {pendingTurnOff.plugin_id === "example_observer"
                    ? "필기 알림을 끌까요?"
                    : `${PLUGIN_DISPLAY[pendingTurnOff.plugin_id]?.title || pendingTurnOff.name}을 끌까요?`}
                </h2>
              </div>
              <button
                type="button"
                onClick={() => setPendingTurnOff(null)}
                className="p-1 rounded-lg text-[#6E6070] hover:bg-[#FFF0F5]"
                aria-label="닫기"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="text-sm text-[#4C3F4E] leading-relaxed space-y-0.5">
              <p>새 알림만 멈춰요.</p>
              <p>이전 기록은 그대로 남아요.</p>
            </div>

            <div className="rounded-2xl bg-[#FFF0F5] border border-[#F8D3E1] px-4 py-3 flex items-center justify-between text-xs sm:text-[13px]">
              <span className="inline-flex items-center gap-2 font-bold text-[#201A24]">
                <Users className="w-4 h-4 text-[#6E6070]" />
                적용 대상
              </span>
              <span className="font-bold text-[#201A24]">
                현재 수업 · {students.length}명
              </span>
            </div>

            <div className="flex items-center justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={() => setPendingTurnOff(null)}
                className="px-5 py-2.5 rounded-xl border border-[#E8CFD9] bg-white hover:bg-[#FFF7FA] text-xs sm:text-[13px] font-bold text-[#201A24]"
              >
                취소
              </button>
              <button
                type="button"
                disabled={togglingId !== null}
                onClick={() => applyToggle(pendingTurnOff, false)}
                className="px-5 py-2.5 rounded-xl bg-[#C22659] hover:bg-[#A91E4B] text-white text-xs sm:text-[13px] font-bold transition disabled:opacity-50"
              >
                알림 끄기
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
