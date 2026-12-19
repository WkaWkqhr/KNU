import rawSeed from "./demoSeed.json";
import type {
  AISettings,
  DiffLine,
  EdtechOverview,
  FeedbackMessage,
  GrowthMatrixResponse,
  LearningEvent,
  PeerPair,
  PeerPairsResponse,
  PluginInfo,
  PluginOutputRecord,
  SemanticMapResponse,
  SemanticSearchMatch,
  SemanticSearchResponse,
  SessionSummary,
  SnapshotAtVersion,
  StudentCard,
  StudentDetail,
  StudentVectorProfileResponse,
  TelemetrySummary,
  TriageGroup,
} from "../types/domain";

interface DemoSeedBundle {
  session: SessionSummary;
  qrDataUrl: string;
  students: StudentCard[];
  studentDetails: Record<string, StudentDetail>;
  studentSnapshots: Record<string, Record<string, SnapshotAtVersion>>;
  edtechOverview: EdtechOverview;
  semanticMap: SemanticMapResponse;
  vectorProfiles: Record<string, StudentVectorProfileResponse>;
  peerPairs: PeerPairsResponse;
  growthMatrix: GrowthMatrixResponse;
  plugins: PluginInfo[];
  pluginOutputs: PluginOutputRecord[];
  telemetry: TelemetrySummary;
}

interface SessionBucket {
  session: SessionSummary;
  students: StudentCard[];
  studentDetails: Record<string, StudentDetail>;
  studentSnapshots: Record<string, Record<string, SnapshotAtVersion>>;
  edtechOverview: EdtechOverview;
  semanticMap: SemanticMapResponse;
  vectorProfiles: Record<string, StudentVectorProfileResponse>;
  peerPairs: PeerPairsResponse;
  growthMatrix: GrowthMatrixResponse;
  plugins: PluginInfo[];
  pluginOutputs: PluginOutputRecord[];
  telemetry: TelemetrySummary;
}

const SEED = rawSeed as unknown as DemoSeedBundle;

function deepClone<T>(val: T): T {
  return JSON.parse(JSON.stringify(val)) as T;
}

function nowIso(): string {
  return new Date().toISOString();
}

function makeId(prefix: string): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `${prefix}-${crypto.randomUUID().slice(0, 8)}`;
  }
  return `${prefix}-${Math.random().toString(36).slice(2, 10)}`;
}

function randomJoinCode(): string {
  const chars = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";
  let out = "";
  for (let i = 0; i < 6; i += 1) {
    out += chars[Math.floor(Math.random() * chars.length)];
  }
  return out;
}

// Tiny event bus so Demo Mode refreshes App state just like WebSocket events
type DemoListener = (sessionId: string) => void;
const listeners = new Set<DemoListener>();

export function subscribeDemoUpdates(fn: DemoListener): () => void {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
}

function emitUpdate(sessionId: string): void {
  listeners.forEach((fn) => {
    try {
      fn(sessionId);
    } catch {
      // ignore listener errors
    }
  });
}

function createEmptyBucket(session: SessionSummary): SessionBucket {
  return {
    session,
    students: [],
    studentDetails: {},
    studentSnapshots: {},
    edtechOverview: {
      session_id: session.id,
      total_students: 0,
      triage_counts: { interview: 0, recheck: 0, writing: 0, sync_wait: 0 },
      observation_sheet: SEED.edtechOverview.observation_sheet,
      reader_question: SEED.edtechOverview.reader_question,
      ai_briefing: {
        headline: "참여 학생이 들어오면 실시간 글쓰기 관찰 요약이 표시됩니다.",
        pillars: [],
      },
      students: [],
    },
    semanticMap: {
      provider: "voyage-3-large (demo)",
      total_student_vectors: 0,
      points: deepClone(SEED.semanticMap.points.filter((p) => p.kind === "exemplar" || p.kind === "counter_example")),
      trajectories: [],
      nearest_links: [],
      peer_links: [],
      ai_cluster_insights: [],
      persona_distribution: [],
      pedagogical_framework: deepClone(SEED.semanticMap.pedagogical_framework || []),
      similarity_notice: SEED.semanticMap.similarity_notice,
    },
    vectorProfiles: {},
    peerPairs: {
      session_id: session.id,
      total_students: 0,
      consented_students: 0,
      privacy_notice: SEED.peerPairs.privacy_notice,
      pairs: [],
    },
    growthMatrix: {
      session_id: session.id,
      total_students: 0,
      stages: deepClone(SEED.growthMatrix.stages),
      rows: [],
      column_totals: {},
      interpretation_notice: SEED.growthMatrix.interpretation_notice,
      next_lesson_starter: deepClone(SEED.growthMatrix.next_lesson_starter),
    },
    plugins: deepClone(SEED.plugins),
    pluginOutputs: [],
    telemetry: {
      effective_ai_mode: "demo_snapshot",
      has_openai_api_key: false,
      active_workers: 0,
      max_concurrent_requests: session.ai_settings.max_concurrent_requests,
      queued_segments_total: 0,
      total_segments_processed: 0,
      real_ai_segments: 0,
      mock_segments: 0,
      avg_ai_inference_ms: 0,
      p95_ai_inference_ms: 0,
      avg_e2e_ms: 0,
      p95_e2e_ms: 0,
      total_estimated_cost_usd: 0,
      recent_segments: [],
    },
  };
}

function hydrateSeedIntoBucket(targetSession: SessionSummary): SessionBucket {
  const sid = targetSession.id;
  const cloned = deepClone(SEED);

  const students = cloned.students.map((s) => ({ ...s, session_id: sid }));
  const studentDetails: Record<string, StudentDetail> = {};
  for (const [stId, det] of Object.entries(cloned.studentDetails)) {
    studentDetails[stId] = {
      ...det,
      student: { ...det.student, session_id: sid },
      events: det.events.map((e) => ({ ...e, session_id: sid })),
      feedbacks: det.feedbacks.map((f) => ({ ...f, session_id: sid })),
    };
  }

  const vectorProfiles: Record<string, StudentVectorProfileResponse> = {};
  for (const [stId, vp] of Object.entries(cloned.vectorProfiles)) {
    vectorProfiles[stId] = { ...vp, session_id: sid };
  }

  const edtechOverview: EdtechOverview = { ...cloned.edtechOverview, session_id: sid };
  const peerPairs: PeerPairsResponse = { ...cloned.peerPairs, session_id: sid };
  const growthMatrix: GrowthMatrixResponse = { ...cloned.growthMatrix, session_id: sid };

  const session: SessionSummary = {
    ...targetSession,
    student_count: students.length,
    online_count: students.filter((s) => s.connection_status === "online").length,
  };

  return {
    session,
    students,
    studentDetails,
    studentSnapshots: cloned.studentSnapshots,
    edtechOverview,
    semanticMap: cloned.semanticMap,
    vectorProfiles,
    peerPairs,
    growthMatrix,
    plugins: cloned.plugins,
    pluginOutputs: cloned.pluginOutputs,
    telemetry: cloned.telemetry,
  };
}

// Initialize in-memory demo store with the pre-seeded 20-student Robo class
const buckets = new Map<string, SessionBucket>();
const initialBucket = hydrateSeedIntoBucket(deepClone(SEED.session));
buckets.set(initialBucket.session.id, initialBucket);

function getBucket(sessionId: string): SessionBucket {
  const b = buckets.get(sessionId);
  if (!b) {
    const first = buckets.values().next().value as SessionBucket | undefined;
    if (first) return first;
    throw new Error(`Demo session not found: ${sessionId}`);
  }
  return b;
}

function recomputeTriageCounts(bucket: SessionBucket): void {
  const counts: Record<TriageGroup, number> = {
    interview: 0,
    recheck: 0,
    writing: 0,
    sync_wait: 0,
  };
  for (const st of bucket.edtechOverview.students) {
    counts[st.triage_group] = (counts[st.triage_group] || 0) + 1;
  }
  bucket.edtechOverview.triage_counts = counts;
  bucket.edtechOverview.total_students = bucket.edtechOverview.students.length;
  bucket.peerPairs.consented_students = bucket.edtechOverview.students.filter(
    (s) => s.sharing_consented
  ).length;
}

function tokenizeKorean(text: string): string[] {
  const cleaned = text.toLowerCase().replace(/[^가-힣a-z0-9\s]/g, " ");
  const words = cleaned.split(/\s+/).filter((w) => w.length >= 1);
  const bigrams: string[] = [];
  for (const w of words) {
    bigrams.push(w);
    if (w.length >= 2) {
      for (let i = 0; i < w.length - 1; i += 1) {
        bigrams.push(w.slice(i, i + 2));
      }
    }
  }
  return Array.from(new Set(bigrams));
}

function scoreSimilarity(query: string, candidateText: string, extraMeta: string): number {
  const qTokens = tokenizeKorean(query);
  if (qTokens.length === 0) return 0.55;
  const hay = `${candidateText} ${extraMeta}`.toLowerCase();
  const cTokens = new Set(tokenizeKorean(hay));
  let hits = 0;
  for (const t of qTokens) {
    if (cTokens.has(t) || hay.includes(t)) hits += 1;
  }
  const ratio = hits / qTokens.length;
  const exactBoost = hay.includes(query.trim().toLowerCase()) ? 0.14 : 0;
  return Math.min(0.96, Number((0.46 + ratio * 0.38 + exactBoost).toFixed(4)));
}

function buildDiffLines(prev: string, curr: string): DiffLine[] {
  const pLines = prev.split(/\n+/).filter(Boolean);
  const cLines = curr.split(/\n+/).filter(Boolean);
  const maxLen = Math.max(pLines.length, cLines.length);
  const lines: DiffLine[] = [];
  for (let i = 0; i < maxLen; i += 1) {
    const p = pLines[i] || "";
    const c = cLines[i] || "";
    if (p === c) {
      lines.push({ op: "equal", previous: p, current: c });
    } else if (!p && c) {
      lines.push({ op: "added", previous: "", current: c });
    } else if (p && !c) {
      lines.push({ op: "deleted", previous: p, current: "" });
    } else {
      lines.push({ op: "modified", previous: p, current: c });
    }
  }
  return lines;
}

const DEMO_SIMULATION_SENTENCES = [
  "따라서 투표 수만 비교할 것이 아니라, 폭염에 직접 노출되는 어르신과 어린이의 대기 시간을 먼저 고려해 노인정 앞 횡단보도에 그늘막을 설치해야 합니다.",
  "물론 학교 앞 학생 수도 많다는 의견이 있지만, 하교 시간대 외에는 그늘이 있는 반면 노인정 앞은 낮 시간 내내 햇볕을 피할 곳이 전혀 없습니다.",
  "독자 여러분도 오늘 학교 앞과 노인정 앞 횡단보도에서 3분만 서 보며 어느 곳에 그늘막이 더 시급한지 직접 확인해 보길 제안합니다.",
];

export const demoApi = {
  qrUrl: (_sessionId: string) => SEED.qrDataUrl,

  wsTeacherUrl: (sessionId: string) => `ws://demo.local/ws/teacher/${sessionId}`,

  listSessions: async (): Promise<SessionSummary[]> => {
    return Array.from(buckets.values())
      .map((b) => deepClone(b.session))
      .sort((a, b) => b.created_at.localeCompare(a.created_at));
  },

  createSession: async (payload: {
    title: string;
    subject: string;
    learning_goal: string;
    assignment_prompt: string;
    reference_materials: string[];
    ai_settings: AISettings;
    enabled_plugins: string[];
  }): Promise<SessionSummary> => {
    const id = makeId("demo-session");
    const joinCode = randomJoinCode();
    const created: SessionSummary = {
      id,
      title: payload.title,
      subject: payload.subject,
      join_code: joinCode,
      status: "created",
      learning_goal: payload.learning_goal,
      assignment_prompt: payload.assignment_prompt,
      reference_materials: payload.reference_materials || [],
      ai_settings: deepClone(payload.ai_settings),
      student_count: 0,
      online_count: 0,
      effective_ai_mode: "demo_snapshot",
      has_openai_api_key: false,
      qr_payload: JSON.stringify({
        server_url: typeof window !== "undefined" ? window.location.origin : "https://robo-demo.vercel.app",
        join_code: joinCode,
      }),
      created_at: nowIso(),
      started_at: null,
      ended_at: null,
    };
    const bucket = createEmptyBucket(created);
    bucket.plugins = bucket.plugins.map((p) => ({
      ...p,
      enabled: payload.enabled_plugins.includes(p.plugin_id),
    }));
    buckets.set(id, bucket);
    emitUpdate(id);
    return deepClone(created);
  },

  startSession: async (sessionId: string): Promise<SessionSummary> => {
    const b = getBucket(sessionId);
    b.session.status = "active";
    if (!b.session.started_at) b.session.started_at = nowIso();
    emitUpdate(sessionId);
    return deepClone(b.session);
  },

  pauseSession: async (sessionId: string): Promise<SessionSummary> => {
    const b = getBucket(sessionId);
    b.session.status = "paused";
    emitUpdate(sessionId);
    return deepClone(b.session);
  },

  endSession: async (sessionId: string): Promise<SessionSummary> => {
    const b = getBucket(sessionId);
    b.session.status = "ended";
    b.session.ended_at = nowIso();
    emitUpdate(sessionId);
    return deepClone(b.session);
  },

  updateAISettings: async (sessionId: string, ai_settings: AISettings): Promise<SessionSummary> => {
    const b = getBucket(sessionId);
    b.session.ai_settings = deepClone(ai_settings);
    emitUpdate(sessionId);
    return deepClone(b.session);
  },

  deleteSession: async (sessionId: string): Promise<{ deleted: boolean }> => {
    buckets.delete(sessionId);
    emitUpdate(sessionId);
    return { deleted: true };
  },

  exportSession: async (
    sessionId: string,
    includeUnapproved = false
  ): Promise<Record<string, unknown>> => {
    const b = getBucket(sessionId);
    const filtered = b.students.filter((s) => includeUnapproved || s.export_approved);
    return {
      exported_at: nowIso(),
      demo_mode: true,
      session: deepClone(b.session),
      include_unapproved: includeUnapproved,
      student_count: filtered.length,
      students: filtered.map((s) => {
        const det = b.studentDetails[s.id];
        return {
          student_code: s.student_code,
          display_label: s.display_label,
          export_approved: s.export_approved,
          document_version: s.current_document_version,
          final_content: det?.full_content || s.current_content_preview,
          events: det?.events || [],
          feedbacks: det?.feedbacks || [],
        };
      }),
      plugin_outputs: deepClone(b.pluginOutputs),
    };
  },

  listStudents: async (sessionId: string): Promise<StudentCard[]> => {
    return deepClone(getBucket(sessionId).students);
  },

  getStudentDetail: async (sessionId: string, studentId: string): Promise<StudentDetail> => {
    const b = getBucket(sessionId);
    const det = b.studentDetails[studentId];
    if (!det) {
      throw new Error(`Student not found in demo session: ${studentId}`);
    }
    return deepClone(det);
  },

  getSnapshotAtVersion: async (
    sessionId: string,
    studentId: string,
    version: number
  ): Promise<SnapshotAtVersion> => {
    const b = getBucket(sessionId);
    const map = b.studentSnapshots[studentId] || {};
    const exact = map[String(version)];
    if (exact) return deepClone(exact);

    const det = b.studentDetails[studentId];
    const ev = det?.events.find((e) => e.document_version === version) || det?.events[det.events.length - 1];
    const content = ev?.full_document_snapshot || det?.full_content || "";
    const prevEv = det?.events.find((e) => e.document_version === version - 1);
    return {
      student_id: studentId,
      document_version: version,
      occurred_at: ev?.occurred_at || nowIso(),
      content,
      diff_from_previous: buildDiffLines(prevEv?.full_document_snapshot || "", content),
    };
  },

  setExportApproval: async (
    sessionId: string,
    studentId: string,
    approved: boolean
  ): Promise<{ student_id: string; export_approved: boolean }> => {
    const b = getBucket(sessionId);
    const card = b.students.find((s) => s.id === studentId);
    if (card) card.export_approved = approved;
    const det = b.studentDetails[studentId];
    if (det) det.student.export_approved = approved;
    emitUpdate(sessionId);
    return { student_id: studentId, export_approved: approved };
  },

  joinDemoStudent: async (
    join_code: string,
    student_code: string,
    display_label: string
  ): Promise<{ student_id: string; access_token: string }> => {
    const target =
      Array.from(buckets.values()).find((b) => b.session.join_code === join_code) ||
      Array.from(buckets.values())[0];
    if (!target) throw new Error("No demo session available");

    const studentId = makeId("demo-student");
    const ts = nowIso();
    const starterText =
      "폭염에 대비하는 그늘막은 사람들이 가장 오래 햇볕에 서 있어야 하는 곳에 우선 설치해야 한다고 생각합니다.";
    const card: StudentCard = {
      id: studentId,
      session_id: target.session.id,
      student_code,
      display_label,
      connection_status: "online",
      capture_status: "recording",
      ai_status: "idle",
      last_seen_at: ts,
      last_analyzed_at: ts,
      last_segment_seq: 1,
      current_document_version: 1,
      current_content_preview: starterText,
      recent_change_summary: "초고 첫 문장 작성 시작",
      data_source: "mock",
      export_approved: true,
      plugin_alerts: [
        {
          plugin_id: "korean_writing",
          badge: "초고 작성 시작",
          preview: "핵심 기준 문장이 관찰되었습니다.",
          severity: "info",
        },
      ],
    };

    const firstEvent: LearningEvent = {
      id: makeId("evt"),
      session_id: target.session.id,
      student_id: studentId,
      student_code,
      occurred_at: ts,
      segment_seq: 1,
      event_type: "WRITING_STARTED",
      previous_content: "",
      changed_content: starterText,
      current_content: starterText,
      paper_region: "top_center",
      content_kind: "korean_handwriting",
      analysis_rationale: "학생이 활동지 첫 문단에 그늘막 설치 기준을 서술하기 시작함(데모 시뮬레이션).",
      uncertainty: 0.08,
      uncertainty_note: "",
      document_version: 1,
      full_document_snapshot: starterText,
      data_source: "mock",
    };

    target.students.push(card);
    target.studentDetails[studentId] = {
      student: deepClone(card),
      full_content: starterText,
      events: [firstEvent],
      feedbacks: [],
      plugin_outputs: [],
      latest_diff: [{ op: "added", previous: "", current: starterText }],
    };
    target.studentSnapshots[studentId] = {
      "1": {
        student_id: studentId,
        document_version: 1,
        occurred_at: ts,
        content: starterText,
        diff_from_previous: [{ op: "added", previous: "", current: starterText }],
      },
    };
    target.session.student_count = target.students.length;
    target.session.online_count = target.students.filter((s) => s.connection_status === "online").length;
    emitUpdate(target.session.id);

    return { student_id: studentId, access_token: `demo-token-${studentId}` };
  },

  triggerDemoSegment: async (
    sessionId: string,
    studentId: string
  ): Promise<{ segment_id: string }> => {
    const b = getBucket(sessionId);
    const card = b.students.find((s) => s.id === studentId);
    const det = b.studentDetails[studentId];
    if (!card || !det) {
      throw new Error(`Student not found: ${studentId}`);
    }

    const nextVer = card.current_document_version + 1;
    const nextSeq = card.last_segment_seq + 1;
    const addedSentence =
      DEMO_SIMULATION_SENTENCES[(nextVer - 2) % DEMO_SIMULATION_SENTENCES.length];
    const prevFull = det.full_content;
    const newFull = prevFull ? `${prevFull}\n${addedSentence}` : addedSentence;
    const ts = nowIso();
    const diff = buildDiffLines(prevFull, newFull);

    const newEvent: LearningEvent = {
      id: makeId("evt"),
      session_id: sessionId,
      student_id: studentId,
      student_code: card.student_code,
      occurred_at: ts,
      segment_seq: nextSeq,
      event_type: "CONTENT_ADDED",
      previous_content: prevFull,
      changed_content: addedSentence,
      current_content: newFull,
      paper_region: "middle_center",
      content_kind: "korean_handwriting",
      analysis_rationale:
        "새 문장을 추가하며 근거와 독자 관점을 구체화하는 고쳐쓰기 구간이 관찰됨(웹 데모 시뮬레이션).",
      uncertainty: 0.06,
      uncertainty_note: "",
      document_version: nextVer,
      full_document_snapshot: newFull,
      data_source: "mock",
    };

    card.current_document_version = nextVer;
    card.last_segment_seq = nextSeq;
    card.last_analyzed_at = ts;
    card.last_seen_at = ts;
    card.current_content_preview = newFull.slice(-140);
    card.recent_change_summary = `v${nextVer} · 근거 문장 추가 (웹 데모 시뮬레이션)`;

    det.student = deepClone(card);
    det.full_content = newFull;
    det.events.push(newEvent);
    det.latest_diff = diff;

    if (!b.studentSnapshots[studentId]) b.studentSnapshots[studentId] = {};
    b.studentSnapshots[studentId][String(nextVer)] = {
      student_id: studentId,
      document_version: nextVer,
      occurred_at: ts,
      content: newFull,
      diff_from_previous: diff,
    };

    const segId = makeId("seg");
    b.telemetry.total_segments_processed += 1;
    b.telemetry.mock_segments += 1;
    b.telemetry.recent_segments.unshift({
      segment_id: segId,
      student_id: studentId,
      segment_seq: nextSeq,
      status: "completed",
      analysis_mode: "demo_snapshot",
      data_source: "mock",
      duration_sec: 15,
      upload_to_receive_ms: 140,
      queue_wait_ms: 35,
      ai_inference_ms: 1850,
      e2e_capture_to_complete_ms: 2025,
      e2e_capture_to_display_ms: 2110,
      input_tokens: 1420,
      cached_input_tokens: 680,
      output_tokens: 245,
      estimated_cost_usd: 0,
      local_file_deleted: true,
      openai_file_deleted: true,
    });

    emitUpdate(sessionId);
    return { segment_id: segId };
  },

  sendTeacherFeedback: async (
    sessionId: string,
    payload: {
      student_id: string;
      title?: string;
      message: string;
      target_event_id?: string | null;
      target_excerpt?: string;
    }
  ): Promise<FeedbackMessage> => {
    const b = getBucket(sessionId);
    const det = b.studentDetails[payload.student_id];
    const ts = nowIso();
    const fb: FeedbackMessage = {
      id: makeId("fb"),
      session_id: sessionId,
      student_id: payload.student_id,
      source: "teacher",
      plugin_id: null,
      feedback_type: "teacher_note",
      title: payload.title || "선생님 의견",
      message: payload.message,
      target_event_id: payload.target_event_id || null,
      target_excerpt: payload.target_excerpt || "",
      status: "active",
      metadata: { demo: true },
      created_at: ts,
      updated_at: ts,
    };
    if (det) {
      det.feedbacks.unshift(fb);
    }
    emitUpdate(sessionId);
    return deepClone(fb);
  },

  updateFeedback: async (
    sessionId: string,
    feedbackId: string,
    payload: { message?: string; status?: "active" | "updated" | "cancelled" }
  ): Promise<FeedbackMessage> => {
    const b = getBucket(sessionId);
    for (const det of Object.values(b.studentDetails)) {
      const target = det.feedbacks.find((f) => f.id === feedbackId);
      if (target) {
        if (payload.message !== undefined) target.message = payload.message;
        if (payload.status !== undefined) target.status = payload.status;
        target.updated_at = nowIso();
        emitUpdate(sessionId);
        return deepClone(target);
      }
    }
    throw new Error(`Feedback not found: ${feedbackId}`);
  },

  listPlugins: async (sessionId: string): Promise<PluginInfo[]> => {
    return deepClone(getBucket(sessionId).plugins);
  },

  togglePlugin: async (
    sessionId: string,
    pluginId: string,
    enabled: boolean
  ): Promise<PluginInfo> => {
    const b = getBucket(sessionId);
    const plugin = b.plugins.find((p) => p.plugin_id === pluginId);
    if (!plugin) throw new Error(`Plugin not found: ${pluginId}`);
    plugin.enabled = enabled;
    emitUpdate(sessionId);
    return deepClone(plugin);
  },

  listPluginOutputs: async (sessionId: string): Promise<PluginOutputRecord[]> => {
    return deepClone(getBucket(sessionId).pluginOutputs);
  },

  triggerPluginTestFeedback: async (
    sessionId: string,
    pluginId: string,
    studentId: string,
    message?: string
  ): Promise<FeedbackMessage> => {
    const b = getBucket(sessionId);
    const det = b.studentDetails[studentId];
    const ts = nowIso();
    const text =
      message?.trim() ||
      "방금 수정한 문장에서 독자가 가장 먼저 떠올릴 행동이 무엇인지 한 문장으로 덧붙여 볼까요?";
    const fb: FeedbackMessage = {
      id: makeId("fb-ai"),
      session_id: sessionId,
      student_id: studentId,
      source: "ai_plugin",
      plugin_id: pluginId,
      feedback_type: "plugin_prompt",
      title: pluginId === "korean_writing" ? "국어 글쓰기 AI 질문" : "관찰 플러그인 테스트 피드백",
      message: text,
      target_event_id: det?.events[det.events.length - 1]?.id || null,
      target_excerpt: det?.full_content.slice(0, 60) || "",
      status: "active",
      metadata: { demo: true, plugin_id: pluginId },
      created_at: ts,
      updated_at: ts,
    };
    if (det) {
      det.feedbacks.unshift(fb);
    }
    b.pluginOutputs.unshift({
      id: makeId("po"),
      plugin_id: pluginId,
      student_id: studentId,
      output_kind: "student_feedback",
      payload: {
        student_code: det?.student.student_code || "",
        title: fb.title,
        message: fb.message,
      },
      created_at: ts,
    });
    emitUpdate(sessionId);
    return deepClone(fb);
  },

  getTelemetry: async (sessionId: string): Promise<TelemetrySummary> => {
    return deepClone(getBucket(sessionId).telemetry);
  },

  ackDisplay: async (_sessionId: string, segmentIds: string[]): Promise<{ acked: number }> => {
    return { acked: segmentIds.length };
  },

  getEdtechOverview: async (sessionId: string): Promise<EdtechOverview> => {
    const b = getBucket(sessionId);
    recomputeTriageCounts(b);
    return deepClone(b.edtechOverview);
  },

  getSemanticMap: async (sessionId: string): Promise<SemanticMapResponse> => {
    return deepClone(getBucket(sessionId).semanticMap);
  },

  getStudentVectorProfile: async (
    sessionId: string,
    studentId: string
  ): Promise<StudentVectorProfileResponse> => {
    const b = getBucket(sessionId);
    const vp = b.vectorProfiles[studentId];
    if (vp) return deepClone(vp);
    const fallback = Object.values(b.vectorProfiles)[0];
    if (fallback) {
      const card = b.students.find((s) => s.id === studentId);
      return {
        ...deepClone(fallback),
        student_id: studentId,
        student_code: card?.student_code || fallback.student_code,
        display_label: card?.display_label || fallback.display_label,
      };
    }
    throw new Error(`Vector profile unavailable for student: ${studentId}`);
  },

  runStudentVectorAiInterpret: async (
    sessionId: string,
    studentId: string
  ): Promise<StudentVectorProfileResponse> => {
    await new Promise((resolve) => window.setTimeout(resolve, 180));
    return demoApi.getStudentVectorProfile(sessionId, studentId);
  },

  searchSemanticPassages: async (
    sessionId: string,
    query: string,
    top_k = 8
  ): Promise<SemanticSearchResponse> => {
    const b = getBucket(sessionId);
    const q = query.trim();
    const scored: SemanticSearchMatch[] = b.semanticMap.points.map((pt) => {
      const meta = [
        pt.label,
        pt.note,
        pt.analysis?.attitude_label,
        pt.analysis?.criterion,
        pt.analysis?.target_place,
        pt.analysis?.focus_dimension,
      ]
        .filter(Boolean)
        .join(" ");
      const sim = scoreSimilarity(q, pt.full_text || pt.excerpt, meta);
      return {
        entry_id: pt.entry_id,
        kind: pt.kind,
        student_id: pt.student_id ?? null,
        student_code: pt.student_code,
        label: pt.label,
        excerpt: pt.excerpt,
        cosine_similarity: sim,
        analysis: deepClone(pt.analysis),
        note: pt.note,
      };
    });

    scored.sort((a, c) => c.cosine_similarity - a.cosine_similarity);

    const isCounter = /(다수결|반례|반론|무조건|단정|표가 많)/.test(q);
    return {
      query: q,
      provider: "voyage-3-large (demo interactive search)",
      input_type_used: { query: "query", candidates: "document" },
      query_analysis: {
        attitude_label: isCounter ? "다수결·반론 탐색 질의" : "근거·약자 보호 탐색 질의",
        target_place: q.includes("학교") ? "학교 앞 횡단보도" : q.includes("노인정") ? "노인정 앞" : "학급 전체 구절",
        criterion: q.includes("다수결") ? "다수결 vs 약자 배려" : "현장 근거·독자 행동",
        specificity_score: 0.78,
        comparison_score: 0.74,
        openness_score: 0.81,
      },
      similarity_notice: b.semanticMap.similarity_notice,
      matches: scored.slice(0, top_k),
    };
  },

  getPeerPairs: async (sessionId: string): Promise<PeerPairsResponse> => {
    return deepClone(getBucket(sessionId).peerPairs);
  },

  savePeerPairs: async (
    sessionId: string,
    pairs: PeerPair[]
  ): Promise<{ saved: boolean; pairs: PeerPair[] }> => {
    const b = getBucket(sessionId);
    b.peerPairs.pairs = deepClone(pairs);
    emitUpdate(sessionId);
    return { saved: true, pairs: deepClone(pairs) };
  },

  dispatchPeerPrompt: async (
    sessionId: string,
    payload: { pair_id: string; student_a_id: string; student_b_id: string; prompt_message: string }
  ): Promise<{ sent_count: number }> => {
    await demoApi.sendTeacherFeedback(sessionId, {
      student_id: payload.student_a_id,
      title: "짝 읽기 질문",
      message: payload.prompt_message,
    });
    await demoApi.sendTeacherFeedback(sessionId, {
      student_id: payload.student_b_id,
      title: "짝 읽기 질문",
      message: payload.prompt_message,
    });
    return { sent_count: 2 };
  },

  updateStudentPedagogy: async (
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
  ): Promise<{ updated: boolean }> => {
    const b = getBucket(sessionId);
    const ped = b.edtechOverview.students.find((s) => s.student_id === studentId);
    if (ped) {
      if (payload.focus_dimension !== undefined) ped.focus_dimension = payload.focus_dimension;
      if (payload.interview_completed !== undefined)
        ped.interview_completed = payload.interview_completed;
      if (payload.sharing_consented !== undefined) ped.sharing_consented = payload.sharing_consented;
      if (payload.peer_feedback_note !== undefined)
        ped.peer_feedback_note = payload.peer_feedback_note;
      if (payload.student_reflection !== undefined)
        ped.student_reflection = payload.student_reflection;
      if (payload.triage_override !== undefined) ped.triage_group = payload.triage_override;
    }
    // Keep semantic map sharing flag in sync
    for (const pt of b.semanticMap.points) {
      if (pt.student_id === studentId && payload.sharing_consented !== undefined) {
        pt.sharing_consented = payload.sharing_consented;
      }
      if (pt.student_id === studentId && payload.triage_override !== undefined) {
        pt.triage_group = payload.triage_override;
      }
    }
    recomputeTriageCounts(b);
    emitUpdate(sessionId);
    return { updated: true };
  },

  getGrowthMatrix: async (sessionId: string): Promise<GrowthMatrixResponse> => {
    return deepClone(getBucket(sessionId).growthMatrix);
  },

  seedProposalClass: async (sessionId: string): Promise<{ seeded_students: number }> => {
    const existing = getBucket(sessionId);
    const hydrated = hydrateSeedIntoBucket(existing.session);
    hydrated.session.status = existing.session.status === "created" ? "active" : existing.session.status;
    if (!hydrated.session.started_at) hydrated.session.started_at = nowIso();
    buckets.set(sessionId, hydrated);
    emitUpdate(sessionId);
    return { seeded_students: hydrated.students.length };
  },
};
