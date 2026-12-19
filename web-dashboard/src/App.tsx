import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  CalendarCheck,
  Users,
  Share2,
  Puzzle,
  FileText,
  Bell,
  User,
  Menu,
  X,
  Check,
  Copy,
  CheckCircle2,
  AlertCircle,
  RefreshCw,
} from "lucide-react";
import { api, IS_DEMO_MODE, subscribeDemoUpdates } from "./api/client";
import type { EdtechOverview, SessionSummary, StudentCard } from "./types/domain";
import { SessionSetupPanel } from "./components/SessionSetupPanel";
import { ClassroomGrid } from "./components/ClassroomGrid";
import { SemanticVectorStudio } from "./components/SemanticVectorStudio";
import { StudentDetailView } from "./components/StudentDetailView";
import { PluginManagerPanel } from "./components/PluginManagerPanel";
import { PostSessionArchive } from "./components/PostSessionArchive";

type TabKey = "setup" | "classroom" | "semantic" | "plugins" | "archive";

const SUBJECT_LABEL: Record<string, string> = {
  korean: "국어",
  math: "수학",
  english: "영어",
  general: "공통",
};

export interface ToastNotice {
  message: string;
  tone?: "success" | "info" | "error";
  actionLabel?: string;
  onAction?: () => void;
  persistent?: boolean;
}

export default function App() {
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [activeSession, setActiveSession] = useState<SessionSummary | null>(null);
  const [students, setStudents] = useState<StudentCard[]>([]);
  const [edtechOverview, setEdtechOverview] = useState<EdtechOverview | null>(null);
  const [tab, setTab] = useState<TabKey>(IS_DEMO_MODE ? "classroom" : "setup");
  const [selectedStudentId, setSelectedStudentId] = useState<string | null>(null);
  const [returnTab, setReturnTab] = useState<TabKey>("classroom");
  const [classroomFilter, setClassroomFilter] = useState<"all" | "interview" | "recheck" | "writing" | "sync_wait">("all");
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [copiedCode, setCopiedCode] = useState(false);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [toast, setToast] = useState<ToastNotice | null>(null);
  const toastTimerRef = useRef<number | null>(null);
  const wsRef = useRef<WebSocket | null>(null);

  const showToast = useCallback((notice: ToastNotice) => {
    if (toastTimerRef.current) {
      window.clearTimeout(toastTimerRef.current);
      toastTimerRef.current = null;
    }
    setToast(notice);
    if (!notice.persistent) {
      toastTimerRef.current = window.setTimeout(() => {
        setToast(null);
      }, 2400);
    }
  }, []);

  const loadSessions = useCallback(async () => {
    try {
      const list = await api.listSessions();
      setSessions(list);
      setActiveSession((prev) => {
        if (!prev) return list[0] || null;
        return list.find((s) => s.id === prev.id) || list[0] || null;
      });
      setErrorBanner(null);
    } catch {
      setErrorBanner("연결이 끊겼어요. 서버 상태를 확인하고 다시 연결해 주세요.");
    }
  }, []);

  const loadStudents = useCallback(async (sessionId: string) => {
    try {
      const [list, ov] = await Promise.all([
        api.listStudents(sessionId),
        api.getEdtechOverview(sessionId).catch(() => null),
      ]);
      setStudents(list);
      setEdtechOverview(ov);
    } catch {
      // handled by main banner
    }
  }, []);

  useEffect(() => {
    loadSessions();
  }, [loadSessions]);

  useEffect(() => {
    if (!activeSession) {
      setStudents([]);
      setEdtechOverview(null);
      return;
    }
    loadStudents(activeSession.id);

    if (IS_DEMO_MODE) {
      const unsubscribe = subscribeDemoUpdates((updatedSessionId) => {
        if (updatedSessionId === activeSession.id) {
          loadStudents(activeSession.id);
        }
        loadSessions();
      });
      return unsubscribe;
    }

    const ws = new WebSocket(api.wsTeacherUrl(activeSession.id));
    wsRef.current = ws;

    ws.onmessage = (evt) => {
      try {
        const msg = JSON.parse(evt.data);
        if (msg.type === "student_updated" && msg.payload?.segment_id) {
          api.ackDisplay(activeSession.id, [msg.payload.segment_id]).catch(() => {});
        }
        if (
          [
            "student_joined",
            "student_status",
            "student_updated",
            "plugin_output",
            "session_status",
          ].includes(msg.type)
        ) {
          loadStudents(activeSession.id);
          loadSessions();
        }
      } catch {
        // ignore malformed frames
      }
    };

    const heartbeat = window.setInterval(() => {
      if (ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: "ping" }));
      }
    }, 20000);

    return () => {
      window.clearInterval(heartbeat);
      ws.close();
      wsRef.current = null;
    };
  }, [activeSession?.id, loadStudents, loadSessions]);

  const handleCopyCode = async () => {
    if (!activeSession) return;
    try {
      await navigator.clipboard.writeText(activeSession.join_code);
    } catch {
      // fallback silently
    }
    setCopiedCode(true);
    showToast({ message: "복사했어요", tone: "success" });
    window.setTimeout(() => setCopiedCode(false), 1800);
  };

  const openStudent = (studentId: string, fromTab?: TabKey) => {
    setReturnTab(fromTab || tab);
    setSelectedStudentId(studentId);
  };

  const navItems = useMemo(
    () =>
      [
        { key: "setup" as TabKey, label: "수업 준비", icon: CalendarCheck },
        { key: "classroom" as TabKey, label: "학급 현황", icon: Users, badge: students.length > 0 ? students.length : undefined },
        { key: "semantic" as TabKey, label: "의미 지도", icon: Share2 },
        { key: "plugins" as TabKey, label: "플러그인", icon: Puzzle },
        { key: "archive" as TabKey, label: "수업 기록", icon: FileText },
      ],
    [students.length]
  );

  const interviewNotifications = useMemo(() => {
    return (edtechOverview?.students || [])
      .filter((s) => s.triage_group === "interview" || s.triage_group === "recheck")
      .slice(0, 6);
  }, [edtechOverview]);

  const shortBreadcrumbTitle = useMemo(() => {
    if (!activeSession) return "새 수업";
    if (activeSession.title.includes("그늘막")) return "그늘막 제안문";
    return activeSession.title.length > 18
      ? `${activeSession.title.slice(0, 18)}…`
      : activeSession.title;
  }, [activeSession]);

  return (
    <div className="min-h-screen flex bg-[#FFF7FA] text-[#201A24]">
      {/* Mobile Sidebar Backdrop */}
      {mobileNavOpen && (
        <div
          className="fixed inset-0 z-40 bg-[#201A24]/30 lg:hidden"
          onClick={() => setMobileNavOpen(false)}
        />
      )}

      {/* Left Sidebar (Robo Brand + 5 Menus + Teacher Profile) */}
      <aside
        className={`fixed lg:sticky top-0 left-0 z-50 lg:z-30 h-screen w-[224px] shrink-0 bg-white border-r border-[#F1DCE5] flex flex-col justify-between transition-transform duration-200 ${
          mobileNavOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0"
        }`}
      >
        <div className="p-4 space-y-6">
          {/* Brand Lockup: Pink Wolf + 로보 (~1.6x height ratio, ~12-14px gap, uncropped) */}
          <div className="flex items-center justify-between px-1.5 pt-1">
            <button
              type="button"
              onClick={() => {
                setSelectedStudentId(null);
                setTab("setup");
                setMobileNavOpen(false);
              }}
              className="flex items-center gap-3.5 text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-[#C22659] rounded-xl"
            >
              <img
                src="/robo-wolf.png"
                alt="로보 마스코트"
                className="h-[46px] w-[46px] object-contain shrink-0"
              />
              <span className="text-[28px] font-extrabold tracking-tight text-[#201A24] leading-none">
                로보
              </span>
            </button>
            <button
              type="button"
              onClick={() => setMobileNavOpen(false)}
              className="lg:hidden p-1.5 rounded-lg text-[#6E6070] hover:bg-[#FFF0F5]"
              aria-label="메뉴 닫기"
            >
              <X className="w-5 h-5" />
            </button>
          </div>

          {/* 5 Primary Menus */}
          <nav className="space-y-1" aria-label="주 메뉴">
            {navItems.map(({ key, label, icon: Icon, badge }) => {
              const isActive = selectedStudentId ? returnTab === key : tab === key;
              const disabled = key !== "setup" && !activeSession;
              return (
                <button
                  key={key}
                  type="button"
                  disabled={disabled}
                  onClick={() => {
                    setSelectedStudentId(null);
                    setTab(key);
                    setMobileNavOpen(false);
                  }}
                  className={`w-full flex items-center justify-between px-3.5 py-2.5 rounded-xl text-[14px] transition duration-100 disabled:opacity-40 focus:outline-none focus-visible:ring-2 focus-visible:ring-[#C22659] ${
                    isActive
                      ? "bg-[#FFE1EC] text-[#C22659] font-bold"
                      : "text-[#201A24]/85 hover:bg-[#FFF4F8] font-medium"
                  }`}
                >
                  <span className="flex items-center gap-3">
                    <Icon className={`w-[18px] h-[18px] ${isActive ? "text-[#C22659]" : "text-[#4D4252]"}`} />
                    <span>{label}</span>
                  </span>
                  {badge !== undefined && (
                    <span
                      className={`text-[11px] font-bold px-2 py-0.5 rounded-full tabular-nums ${
                        isActive ? "bg-white/90 text-[#C22659]" : "bg-[#FFF0F5] text-[#6E6070]"
                      }`}
                    >
                      {badge}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>
        </div>

        {/* Bottom Teacher Profile */}
        <div className="p-4 border-t border-[#F4E6EC]">
          <div className="flex items-center gap-2.5 px-2.5 py-2 rounded-xl text-[13.5px] font-medium text-[#201A24]">
            <div className="w-7 h-7 rounded-full bg-[#FFF0F5] border border-[#F1DCE5] flex items-center justify-center text-[#6E6070]">
              <User className="w-4 h-4" />
            </div>
            <span>김선생님</span>
          </div>
        </div>
      </aside>

      {/* Right Workspace Column */}
      <div className="flex-1 min-w-0 flex flex-col">
        {/* Sticky Top Header */}
        <header className="sticky top-0 z-20 h-14 bg-[#FFF7FA]/95 backdrop-blur border-b border-[#F1DCE5] px-4 sm:px-7 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 min-w-0">
            <button
              type="button"
              onClick={() => setMobileNavOpen(true)}
              className="lg:hidden p-1.5 rounded-lg text-[#201A24] hover:bg-[#FFE1EC]/60"
              aria-label="메뉴 열기"
            >
              <Menu className="w-5 h-5" />
            </button>
            <div className="flex items-center gap-2 text-[13.5px] truncate">
              <span className="font-semibold text-[#6E6070]">
                {activeSession ? SUBJECT_LABEL[activeSession.subject] || activeSession.subject : "국어"}
              </span>
              <span className="text-[#C7B3BE]">/</span>
              <span className="font-semibold text-[#201A24] truncate">
                {shortBreadcrumbTitle}
              </span>
              {IS_DEMO_MODE && (
                <span className="ml-1 inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-bold bg-[#FFF0F5] border border-[#F1DCE5] text-[#C22659] shrink-0">
                  웹 데모
                </span>
              )}
            </div>
          </div>

          <div className="flex items-center gap-3 shrink-0">
            {activeSession && (
              <div className="flex items-center gap-2">
                <span className="hidden sm:inline text-[12.5px] font-medium text-[#6E6070]">
                  참여 코드
                </span>
                <button
                  type="button"
                  onClick={handleCopyCode}
                  title="클릭하여 참여 코드 복사"
                  className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-[#FFE1EC] hover:bg-[#FFD3E3] text-[#C22659] font-mono text-[13px] font-extrabold tracking-wider transition duration-100"
                >
                  <span>{activeSession.join_code}</span>
                  {copiedCode ? (
                    <Check className="w-3.5 h-3.5 text-[#0A7B56]" />
                  ) : (
                    <Copy className="w-3 h-3 opacity-75" />
                  )}
                </button>
              </div>
            )}

            {/* Notification Bell */}
            <div className="relative">
              <button
                type="button"
                onClick={() => setNotifOpen((v) => !v)}
                className="relative p-2 rounded-xl hover:bg-[#FFE1EC]/60 text-[#201A24] transition duration-100"
                aria-label="관찰 알림 보기"
              >
                <Bell className="w-[18px] h-[18px]" />
                {interviewNotifications.length > 0 && (
                  <span className="absolute top-1.5 right-1.5 w-2 h-2 rounded-full bg-[#C22659]" />
                )}
              </button>

              {notifOpen && (
                <div className="robo-scale absolute right-0 mt-2 w-80 bg-white rounded-2xl border border-[#F1DCE5] shadow-xl p-4 z-40 space-y-2.5">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold text-[#201A24]">확인 요청 학생</span>
                    <button
                      type="button"
                      onClick={() => setNotifOpen(false)}
                      className="text-[#6E6070] hover:text-[#201A24]"
                    >
                      <X className="w-4 h-4" />
                    </button>
                  </div>
                  {interviewNotifications.length === 0 ? (
                    <p className="text-xs text-[#6E6070] py-3 text-center">
                      지금 확인이 필요한 알림이 없어요.
                    </p>
                  ) : (
                    <div className="space-y-1.5 max-h-64 overflow-y-auto">
                      {interviewNotifications.map((st) => (
                        <button
                          key={st.student_id}
                          type="button"
                          onClick={() => {
                            setNotifOpen(false);
                            openStudent(st.student_id, tab);
                          }}
                          className="w-full text-left rounded-xl p-2.5 bg-[#FFF7FA] hover:bg-[#FFE1EC]/70 border border-[#F4E3EB] transition"
                        >
                          <div className="flex items-center justify-between text-xs font-bold">
                            <span>{st.display_label}</span>
                            <span
                              className={`text-[10.5px] px-2 py-0.5 rounded-full ${
                                st.triage_group === "interview"
                                  ? "bg-[#FFF3DC] text-[#B45309]"
                                  : "bg-[#EAF3FF] text-[#1D4ED8]"
                              }`}
                            >
                              {st.triage_group === "interview" ? "지금 면담" : "구절 재확인"}
                            </span>
                          </div>
                          <p className="text-[11px] text-[#6E6070] mt-1 line-clamp-2">
                            {st.reader_perception}
                          </p>
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        </header>

        {/* Main Content Canvas */}
        <main className="flex-1 w-full max-w-[1280px] mx-auto px-4 sm:px-7 py-6 space-y-5">
          {errorBanner && (
            <div className="rounded-2xl bg-white border border-[#F4B8CC] px-4 py-3 text-xs text-[#9F1239] flex items-center justify-between gap-3 shadow-sm">
              <span className="flex items-center gap-2 font-medium">
                <AlertCircle className="w-4 h-4 text-[#C22659] shrink-0" />
                {errorBanner}
              </span>
              <button
                type="button"
                onClick={loadSessions}
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-[#FFE1EC] hover:bg-[#FFD0E1] text-[#C22659] font-bold transition"
              >
                <RefreshCw className="w-3.5 h-3.5" /> 다시 연결
              </button>
            </div>
          )}

          {selectedStudentId && activeSession ? (
            <div className="robo-fade">
              <StudentDetailView
                sessionId={activeSession.id}
                studentId={selectedStudentId}
                students={students}
                returnLabel={
                  returnTab === "semantic"
                    ? "의미 지도"
                    : returnTab === "archive"
                    ? "수업 기록"
                    : "학급 현황"
                }
                onBack={() => {
                  setSelectedStudentId(null);
                  setTab(returnTab);
                }}
                onNavigateStudent={(nextId) => setSelectedStudentId(nextId)}
                onUpdated={async () => {
                  await loadStudents(activeSession.id);
                }}
                onNotify={showToast}
              />
            </div>
          ) : (
            <div key={tab} className="robo-fade">
              {tab === "setup" && (
                <SessionSetupPanel
                  sessions={sessions}
                  activeSession={activeSession}
                  onSelectSession={(s) => setActiveSession(s)}
                  onOpenClassroom={() => setTab("classroom")}
                  onSessionMutated={async () => {
                    await loadSessions();
                    if (activeSession) await loadStudents(activeSession.id);
                  }}
                  onNotify={showToast}
                />
              )}

              {tab === "classroom" && activeSession && (
                <ClassroomGrid
                  session={activeSession}
                  students={students}
                  edtechOverview={edtechOverview}
                  filterGroup={classroomFilter}
                  onChangeFilter={setClassroomFilter}
                  onSelectStudent={(id) => openStudent(id, "classroom")}
                  onSessionMutated={async () => {
                    await loadSessions();
                    await loadStudents(activeSession.id);
                  }}
                  onNotify={showToast}
                />
              )}

              {tab === "semantic" && activeSession && (
                <SemanticVectorStudio
                  session={activeSession}
                  onSelectStudent={(id) => openStudent(id, "semantic")}
                  onNotify={showToast}
                />
              )}

              {tab === "plugins" && activeSession && (
                <PluginManagerPanel
                  session={activeSession}
                  students={students}
                  onNotify={showToast}
                />
              )}

              {tab === "archive" && activeSession && (
                <PostSessionArchive
                  session={activeSession}
                  students={students}
                  edtechOverview={edtechOverview}
                  onSelectStudent={(id) => openStudent(id, "archive")}
                  onRefresh={async () => {
                    await loadStudents(activeSession.id);
                    await loadSessions();
                  }}
                  onSessionDeleted={async () => {
                    setActiveSession(null);
                    setEdtechOverview(null);
                    setTab("setup");
                    await loadSessions();
                    showToast({ message: "수업 기록을 삭제했어요", tone: "info" });
                  }}
                  onNotify={showToast}
                />
              )}
            </div>
          )}
        </main>
      </div>

      {/* Bottom Floating Toast / Snackbar (Robo UI Spec #14, #15) */}
      {toast && (
        <div
          role="status"
          className="robo-toast fixed bottom-6 left-1/2 z-50 flex items-center gap-3 px-4 py-2.5 rounded-full bg-[#201A24] text-white text-xs sm:text-[13px] font-semibold shadow-2xl border border-white/10"
        >
          {toast.tone === "error" ? (
            <AlertCircle className="w-4 h-4 text-[#FFB7C5] shrink-0" />
          ) : (
            <CheckCircle2 className="w-4 h-4 text-[#34D399] shrink-0" />
          )}
          <span>{toast.message}</span>
          {toast.actionLabel && toast.onAction && (
            <button
              type="button"
              onClick={() => {
                toast.onAction?.();
                setToast(null);
              }}
              className="px-2.5 py-1 rounded-full bg-[#C22659] hover:bg-[#A91E4B] text-white text-xs font-bold transition"
            >
              {toast.actionLabel}
            </button>
          )}
          <button
            type="button"
            onClick={() => setToast(null)}
            className="text-white/60 hover:text-white ml-1"
            aria-label="알림 닫기"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}
    </div>
  );
}
