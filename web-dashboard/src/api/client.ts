import { demoApi, subscribeDemoUpdates } from "../demo/demoClient";
import type {
  AISettings,
  EdtechOverview,
  FeedbackMessage,
  GrowthMatrixResponse,
  PeerPair,
  PeerPairsResponse,
  PluginInfo,
  PluginOutputRecord,
  SemanticMapResponse,
  SemanticSearchResponse,
  SessionSummary,
  SnapshotAtVersion,
  StudentCard,
  StudentDetail,
  StudentVectorProfileResponse,
  TelemetrySummary,
  TriageGroup,
} from "../types/domain";

const API_BASE = ((import.meta.env.VITE_API_BASE_URL as string | undefined) || "").trim();
const WS_BASE =
  ((import.meta.env.VITE_WS_BASE_URL as string | undefined) || "").trim() ||
  `${window.location.protocol === "https:" ? "wss:" : "ws:"}//${window.location.host}`;

function detectDemoMode(): boolean {
  const envFlag = ((import.meta.env.VITE_DEMO_MODE as string | undefined) || "")
    .trim()
    .toLowerCase();
  if (envFlag === "true" || envFlag === "1") return true;
  if (envFlag === "false" || envFlag === "0") return false;

  if (typeof window !== "undefined") {
    const queryDemo = new URLSearchParams(window.location.search).get("demo");
    if (queryDemo === "1" || queryDemo === "true") return true;
    if (queryDemo === "0" || queryDemo === "false") return false;

    const host = window.location.hostname;
    const isLocal = host === "localhost" || host === "127.0.0.1" || host === "::1";
    if (!API_BASE && !isLocal) return true;
  }
  return false;
}

export const IS_DEMO_MODE = detectDemoMode();
export { subscribeDemoUpdates };

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
    ...init,
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`API ${res.status}: ${text}`);
  }
  return (await res.json()) as T;
}

const liveApi = {
  qrUrl: (sessionId: string) => `${API_BASE}/api/sessions/${sessionId}/qr`,

  wsTeacherUrl: (sessionId: string) => `${WS_BASE}/ws/teacher/${sessionId}`,

  listSessions: () => request<SessionSummary[]>("/api/sessions"),

  createSession: (payload: {
    title: string;
    subject: string;
    learning_goal: string;
    assignment_prompt: string;
    reference_materials: string[];
    ai_settings: AISettings;
    enabled_plugins: string[];
  }) =>
    request<SessionSummary>("/api/sessions", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  startSession: (sessionId: string) =>
    request<SessionSummary>(`/api/sessions/${sessionId}/start`, { method: "POST" }),

  pauseSession: (sessionId: string) =>
    request<SessionSummary>(`/api/sessions/${sessionId}/pause`, { method: "POST" }),

  endSession: (sessionId: string) =>
    request<SessionSummary>(`/api/sessions/${sessionId}/end`, { method: "POST" }),

  updateAISettings: (sessionId: string, ai_settings: AISettings) =>
    request<SessionSummary>(`/api/sessions/${sessionId}/ai-settings`, {
      method: "PATCH",
      body: JSON.stringify({ ai_settings }),
    }),

  deleteSession: (sessionId: string) =>
    request<{ deleted: boolean }>(`/api/sessions/${sessionId}`, { method: "DELETE" }),

  exportSession: (sessionId: string, includeUnapproved = false) =>
    request<Record<string, unknown>>(
      `/api/sessions/${sessionId}/export?include_unapproved=${includeUnapproved}`
    ),

  listStudents: (sessionId: string) =>
    request<StudentCard[]>(`/api/sessions/${sessionId}/students`),

  getStudentDetail: (sessionId: string, studentId: string) =>
    request<StudentDetail>(`/api/sessions/${sessionId}/students/${studentId}`),

  getSnapshotAtVersion: (sessionId: string, studentId: string, version: number) =>
    request<SnapshotAtVersion>(
      `/api/sessions/${sessionId}/students/${studentId}/snapshot/${version}`
    ),

  setExportApproval: (sessionId: string, studentId: string, approved: boolean) =>
    request<{ student_id: string; export_approved: boolean }>(
      `/api/sessions/${sessionId}/students/${studentId}/export-approval?approved=${approved}`,
      { method: "PATCH" }
    ),

  joinDemoStudent: (join_code: string, student_code: string, display_label: string) =>
    request<{ student_id: string; access_token: string }>("/api/students/join", {
      method: "POST",
      body: JSON.stringify({ join_code, student_code, display_label }),
    }),

  triggerDemoSegment: (sessionId: string, studentId: string) =>
    request<{ segment_id: string }>(`/api/sessions/${sessionId}/students/${studentId}/segments/demo-trigger`, {
      method: "POST",
    }),

  sendTeacherFeedback: (
    sessionId: string,
    payload: {
      student_id: string;
      title?: string;
      message: string;
      target_event_id?: string | null;
      target_excerpt?: string;
    }
  ) =>
    request<FeedbackMessage>(`/api/sessions/${sessionId}/feedback`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateFeedback: (
    sessionId: string,
    feedbackId: string,
    payload: { message?: string; status?: "active" | "updated" | "cancelled" }
  ) =>
    request<FeedbackMessage>(`/api/sessions/${sessionId}/feedback/${feedbackId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  listPlugins: (sessionId: string) =>
    request<PluginInfo[]>(`/api/sessions/${sessionId}/plugins`),

  togglePlugin: (sessionId: string, pluginId: string, enabled: boolean) =>
    request<PluginInfo>(`/api/sessions/${sessionId}/plugins/${pluginId}`, {
      method: "PUT",
      body: JSON.stringify({ enabled }),
    }),

  listPluginOutputs: (sessionId: string) =>
    request<PluginOutputRecord[]>(`/api/sessions/${sessionId}/plugins/outputs`),

  triggerPluginTestFeedback: (
    sessionId: string,
    pluginId: string,
    studentId: string,
    message?: string
  ) =>
    request<FeedbackMessage>(`/api/sessions/${sessionId}/plugins/${pluginId}/test-feedback`, {
      method: "POST",
      body: JSON.stringify({ student_id: studentId, message: message || undefined }),
    }),

  getTelemetry: (sessionId: string) =>
    request<TelemetrySummary>(`/api/sessions/${sessionId}/telemetry`),

  ackDisplay: (sessionId: string, segmentIds: string[]) =>
    request<{ acked: number }>(`/api/sessions/${sessionId}/telemetry/display-ack`, {
      method: "POST",
      body: JSON.stringify({ segment_ids: segmentIds }),
    }),

  getEdtechOverview: (sessionId: string) =>
    request<EdtechOverview>(`/api/sessions/${sessionId}/edtech/overview`),

  getSemanticMap: (sessionId: string) =>
    request<SemanticMapResponse>(`/api/sessions/${sessionId}/edtech/semantic-map`),

  getStudentVectorProfile: (sessionId: string, studentId: string) =>
    request<StudentVectorProfileResponse>(
      `/api/sessions/${sessionId}/edtech/students/${studentId}/vector-profile`
    ),

  runStudentVectorAiInterpret: (sessionId: string, studentId: string) =>
    request<StudentVectorProfileResponse>(
      `/api/sessions/${sessionId}/edtech/students/${studentId}/vector-ai-interpret`,
      { method: "POST" }
    ),

  searchSemanticPassages: (sessionId: string, query: string, top_k = 8) =>
    request<SemanticSearchResponse>(`/api/sessions/${sessionId}/edtech/semantic-search`, {
      method: "POST",
      body: JSON.stringify({ query, top_k }),
    }),

  getPeerPairs: (sessionId: string) =>
    request<PeerPairsResponse>(`/api/sessions/${sessionId}/edtech/peer-pairs`),

  savePeerPairs: (sessionId: string, pairs: PeerPair[]) =>
    request<{ saved: boolean; pairs: PeerPair[] }>(`/api/sessions/${sessionId}/edtech/peer-pairs`, {
      method: "PUT",
      body: JSON.stringify({ pairs }),
    }),

  dispatchPeerPrompt: (
    sessionId: string,
    payload: { pair_id: string; student_a_id: string; student_b_id: string; prompt_message: string }
  ) =>
    request<{ sent_count: number }>(`/api/sessions/${sessionId}/edtech/peer-pairs/dispatch`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateStudentPedagogy: (
    sessionId: string,
    studentId: string,
    payload: {
      focus_dimension?: string;
      interview_completed?: boolean;
      sharing_consented?: boolean;
      peer_feedback_note?: string;
      student_reflection?: string;
      triage_override?: TriageGroup;
    }
  ) =>
    request<{ updated: boolean }>(`/api/sessions/${sessionId}/edtech/students/${studentId}/pedagogy`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  getGrowthMatrix: (sessionId: string) =>
    request<GrowthMatrixResponse>(`/api/sessions/${sessionId}/edtech/growth-matrix`),

  seedProposalClass: (sessionId: string) =>
    request<{ seeded_students: number }>(`/api/sessions/${sessionId}/edtech/seed-proposal-class`, {
      method: "POST",
    }),
};

export const api: typeof liveApi = IS_DEMO_MODE ? demoApi : liveApi;
