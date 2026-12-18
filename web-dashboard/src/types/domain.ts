export interface AISettings {
  analysis_mode: "auto" | "astra_server" | "astra_client" | "mock";
  segment_duration_sec: number;
  max_concurrent_requests: number;
  reasoning_effort: "low" | "medium" | "high" | "xhigh" | "max";
  store_responses: boolean;
  auto_delete_uploaded_file: boolean;
}

export interface SessionSummary {
  id: string;
  title: string;
  subject: string;
  join_code: string;
  status: "created" | "active" | "paused" | "ended";
  learning_goal: string;
  assignment_prompt: string;
  reference_materials: string[];
  ai_settings: AISettings;
  student_count: number;
  online_count: number;
  effective_ai_mode: string;
  has_openai_api_key: boolean;
  qr_payload: string;
  created_at: string;
  started_at?: string | null;
  ended_at?: string | null;
}

export interface PluginAlert {
  plugin_id: string;
  badge?: string;
  preview?: string;
  severity?: string;
  event_id?: string;
}

export interface StudentCard {
  id: string;
  session_id: string;
  student_code: string;
  display_label: string;
  connection_status: "online" | "offline" | "reconnecting";
  capture_status: "idle" | "recording" | "paused" | "stopped";
  ai_status: "idle" | "queued" | "analyzing" | "error";
  last_seen_at?: string | null;
  last_analyzed_at?: string | null;
  last_segment_seq: number;
  current_document_version: number;
  current_content_preview: string;
  recent_change_summary: string;
  data_source: "real_ai" | "mock" | "none";
  export_approved: boolean;
  plugin_alerts: PluginAlert[];
}

export interface LearningEvent {
  id: string;
  session_id: string;
  student_id: string;
  student_code: string;
  occurred_at: string;
  segment_seq: number;
  event_type: string;
  previous_content: string;
  changed_content: string;
  current_content: string;
  paper_region: string;
  content_kind: string;
  analysis_rationale: string;
  uncertainty: number;
  uncertainty_note: string;
  document_version: number;
  full_document_snapshot: string;
  data_source: "real_ai" | "mock";
}

export interface FeedbackMessage {
  id: string;
  session_id: string;
  student_id: string;
  source: "teacher" | "ai_plugin";
  plugin_id?: string | null;
  feedback_type: string;
  title: string;
  message: string;
  target_event_id?: string | null;
  target_excerpt: string;
  status: "active" | "updated" | "cancelled";
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface DiffLine {
  op: "equal" | "added" | "deleted" | "modified";
  previous: string;
  current: string;
}

export interface PluginOutputRecord {
  id: string;
  plugin_id: string;
  student_id?: string | null;
  output_kind: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface StudentDetail {
  student: StudentCard;
  full_content: string;
  events: LearningEvent[];
  feedbacks: FeedbackMessage[];
  plugin_outputs: PluginOutputRecord[];
  latest_diff: DiffLine[];
}

export interface SnapshotAtVersion {
  student_id: string;
  document_version: number;
  occurred_at?: string | null;
  content: string;
  diff_from_previous: DiffLine[];
}

export interface PluginInfo {
  plugin_id: string;
  name: string;
  version: string;
  description: string;
  permissions: string[];
  enabled: boolean;
  config: Record<string, unknown>;
  error_count: number;
  last_error?: string | null;
}

export interface SegmentTelemetryItem {
  segment_id: string;
  student_id: string;
  segment_seq: number;
  status: string;
  analysis_mode: string;
  data_source: string;
  duration_sec: number;
  upload_to_receive_ms?: number | null;
  queue_wait_ms?: number | null;
  ai_inference_ms?: number | null;
  e2e_capture_to_complete_ms?: number | null;
  e2e_capture_to_display_ms?: number | null;
  input_tokens: number;
  cached_input_tokens: number;
  output_tokens: number;
  estimated_cost_usd: number;
  local_file_deleted: boolean;
  openai_file_deleted: boolean;
}

export interface TelemetrySummary {
  effective_ai_mode: string;
  has_openai_api_key: boolean;
  active_workers: number;
  max_concurrent_requests: number;
  queued_segments_total: number;
  total_segments_processed: number;
  real_ai_segments: number;
  mock_segments: number;
  avg_ai_inference_ms: number;
  p95_ai_inference_ms: number;
  avg_e2e_ms: number;
  p95_e2e_ms: number;
  total_estimated_cost_usd: number;
  recent_segments: SegmentTelemetryItem[];
}

export type TriageGroup = "interview" | "recheck" | "writing" | "sync_wait";

export interface SemanticScores {
  specificity_score: number;
  comparison_score: number;
  openness_score: number;
}

export interface StudentAiAssist {
  signal_badge: string;
  vector_shift: number;
  nearest_anchor_label: string;
  nearest_anchor_kind: string;
  nearest_anchor_similarity: number;
  why_classified: string;
  gatekeeper_decision: string;
  teacher_action_guide: string;
}

export interface AiBriefingPillar {
  label: string;
  value: string;
  detail: string;
}

export interface AiBriefing {
  headline: string;
  pillars: AiBriefingPillar[];
}

export interface StudentPedagogy {
  student_id: string;
  student_code: string;
  display_label: string;
  connection_status: string;
  capture_status: string;
  triage_group: TriageGroup;
  focus_dimension: string;
  attitude: string;
  attitude_label: string;
  ending_marker: string;
  target_place: string;
  criterion: string;
  reader_perception: string;
  interview_prompt: string;
  initial_excerpt: string;
  before_excerpt: string;
  after_excerpt: string;
  post_session_final_text: string;
  peer_feedback_note: string;
  teacher_question_note: string;
  student_reflection: string;
  underlined_phrases: string[];
  intended_first_action?: string;
  peer_pointed_phrase?: string;
  peer_first_read_action?: string;
  peer_reread_action?: string;
  gatekeeper_status: string;
  gatekeeper_note: string;
  gatekeeper_logs: Array<{ at: string; status: string; note: string }>;
  interview_completed: boolean;
  sharing_consented: boolean;
  growth_stage: string;
  semantic_scores: SemanticScores;
  ai_assist?: StudentAiAssist;
  version_count?: number;
  sentence_count?: number;
  char_count?: number;
  persona_key?: string;
  persona_label?: string;
  persona_short_label?: string;
  persona_theory?: string;
  fingerprint_5d?: StudentStyleFingerprint5D;
  trajectory_summary?: StudentTrajectorySummary;
}

export interface StudentStyleFingerprint5D {
  scene_specificity: number;
  empirical_grounding: number;
  comparative_balance: number;
  epistemic_openness: number;
  revision_productivity: number;
}

export interface StudentTrajectorySummary {
  cumulative_path: number;
  net_shift: number;
  progression_efficiency: number;
  looping_index: number;
  redundancy_count: number;
  gap_count: number;
}

export interface PedagogicalFrameworkPillar {
  id: string;
  theory: string;
  title: string;
  problem_without_vector: string;
  how_vector_solves: string;
  classroom_use: string;
}

export interface PersonaDistributionItem {
  persona_key: string;
  label: string;
  short_label: string;
  theory: string;
  description: string;
  count: number;
  student_codes: string[];
}

export interface StudentVectorNode3D {
  node_id: string;
  kind: "version_step" | "sentence_unit" | "exemplar" | "counter_example";
  version?: number;
  sentence_index?: number;
  label: string;
  event_type?: string;
  paper_region?: string;
  rationale?: string;
  role?: string;
  role_label?: string;
  text: string;
  note?: string;
  step_shift_from_prev?: number;
  cosine_with_initial?: number;
  discourse_x: number;
  discourse_y: number;
  discourse_z: number;
  pca_x: number;
  pca_y: number;
  pca_z: number;
}

export interface SentenceCohesionTransition {
  from_node_id: string;
  to_node_id: string;
  from_index: number;
  to_index: number;
  from_role_label: string;
  to_role_label: string;
  cosine_similarity: number;
  semantic_distance: number;
  relation_type: "redundant_loop" | "cohesion_gap" | "productive_flow";
  relation_badge: string;
  pedagogical_note: string;
}

export interface VectorAnalystAiInterpretation {
  engine: string;
  headline: string;
  what_text_alone_misses: string;
  what_vector_reveals: string;
  educational_theory: string;
  pedagogical_prescription: string;
  complementary_peer_style: string;
}

export interface StudentVectorProfileResponse {
  session_id: string;
  student_id: string;
  student_code: string;
  display_label: string;
  triage_group: TriageGroup;
  provider: string;
  persona: {
    key: string;
    label: string;
    short_label: string;
    theory: string;
    description: string;
    pedagogical_need: string;
    color: string;
  };
  fingerprint_5d: StudentStyleFingerprint5D;
  fingerprint_labels: Record<keyof StudentStyleFingerprint5D, string>;
  trajectory_metrics: {
    version_count: number;
    sentence_count: number;
    char_count: number;
    cumulative_path: number;
    net_shift: number;
    progression_efficiency: number;
    looping_index: number;
    redundancy_count: number;
    gap_count: number;
    nearest_anchor: {
      node_id: string;
      label: string;
      kind: string;
      cosine_similarity: number;
    } | null;
  };
  version_nodes: StudentVectorNode3D[];
  sentence_nodes: StudentVectorNode3D[];
  sentence_transitions: SentenceCohesionTransition[];
  anchor_nodes: StudentVectorNode3D[];
  ai_interpretation: VectorAnalystAiInterpretation;
  pedagogical_framework: PedagogicalFrameworkPillar[];
}

export interface EdtechOverview {
  session_id: string;
  total_students: number;
  triage_counts: Record<TriageGroup, number>;
  observation_sheet: string;
  reader_question: string;
  ai_briefing?: AiBriefing;
  students: StudentPedagogy[];
}

export interface SemanticPointAnalysis {
  attitude?: string;
  attitude_label?: string;
  ending_marker?: string;
  target_place?: string;
  criterion?: string;
  focus_dimension?: string;
  reader_perception?: string;
  teacher_question?: string;
  specificity_score?: number;
  comparison_score?: number;
  openness_score?: number;
}

export interface SemanticAnchorRef {
  entry_id: string;
  label: string;
  kind: string;
  cosine_similarity: number;
}

export interface SemanticMapPoint {
  entry_id: string;
  kind: "exemplar" | "counter_example" | "student_current" | "student_initial";
  student_id?: string | null;
  student_code?: string;
  label: string;
  excerpt: string;
  full_text: string;
  pca_x: number;
  pca_y: number;
  pca_z?: number;
  discourse_x: number;
  discourse_y: number;
  discourse_z?: number;
  analysis: SemanticPointAnalysis;
  note: string;
  sharing_consented: boolean;
  semantic_shift?: number;
  revision_type?: string;
  revision_badge?: string;
  ai_vector_insight?: string;
  nearest_anchor?: SemanticAnchorRef | null;
  triage_group?: TriageGroup;
  focus_dimension?: string;
  growth_stage?: string;
  persona_key?: string;
  persona_label?: string;
  persona_short_label?: string;
  version_count?: number;
  sentence_count?: number;
  char_count?: number;
  fingerprint_5d?: StudentStyleFingerprint5D;
  trajectory_summary?: StudentTrajectorySummary;
}

export interface SemanticTrajectory {
  student_id: string;
  student_code: string;
  label: string;
  from_pca: number[];
  to_pca: number[];
  from_discourse: number[];
  to_discourse: number[];
  initial_excerpt: string;
  current_excerpt: string;
  semantic_shift: number;
  revision_type?: string;
  revision_badge?: string;
}

export interface SemanticNearestLink {
  from_id: string;
  to_id: string;
  student_id?: string | null;
  exemplar_label: string;
  exemplar_kind: string;
  cosine_similarity: number;
}

export interface SemanticPeerLink {
  pair_id: string;
  from_id: string;
  to_id: string;
  label_a: string;
  label_b: string;
  pair_type: string;
  reason: string;
  cosine_similarity: number;
}

export interface AiClusterInsight {
  id: string;
  title: string;
  count: number;
  summary: string;
  focus_entry_ids: string[];
  camera_preset: { yaw: number; pitch: number; zoom: number };
}

export interface SemanticMapResponse {
  provider: string;
  total_student_vectors: number;
  points: SemanticMapPoint[];
  trajectories: SemanticTrajectory[];
  nearest_links: SemanticNearestLink[];
  peer_links?: SemanticPeerLink[];
  ai_cluster_insights?: AiClusterInsight[];
  persona_distribution?: PersonaDistributionItem[];
  pedagogical_framework?: PedagogicalFrameworkPillar[];
  similarity_notice: string;
}

export interface SemanticSearchMatch {
  entry_id: string;
  kind: string;
  student_id?: string | null;
  student_code?: string;
  label: string;
  excerpt: string;
  cosine_similarity: number;
  analysis: SemanticPointAnalysis;
  note: string;
}

export interface SemanticSearchResponse {
  query: string;
  provider: string;
  input_type_used: { query: string; candidates: string };
  query_analysis: SemanticPointAnalysis;
  similarity_notice: string;
  matches: SemanticSearchMatch[];
}

export interface PeerPairMember {
  student_id: string;
  student_code: string;
  label: string;
  shared_excerpt: string;
  target_place: string;
  criterion: string;
  attitude_label: string;
}

export interface PeerPair {
  pair_id: string;
  pair_type: string;
  cosine_similarity: number;
  reason: string;
  discussion_prompt: string;
  student_a: PeerPairMember;
  student_b: PeerPairMember;
}

export interface PeerPairsResponse {
  session_id: string;
  total_students: number;
  consented_students: number;
  privacy_notice: string;
  pairs: PeerPair[];
}

export interface GrowthStudentCard {
  student_id: string;
  student_code: string;
  display_label: string;
  focus_dimension: string;
  stage: string;
  initial_excerpt: string;
  final_excerpt: string;
  semantic_shift?: number;
  ai_growth_note?: string;
  peer_feedback_note: string;
  teacher_question_note: string;
  student_reflection: string;
  underlined_phrases: string[];
  intended_first_action?: string;
  peer_pointed_phrase?: string;
  peer_first_read_action?: string;
  peer_reread_action?: string;
  reader_perception: string;
}

export interface GrowthMatrixRow {
  dimension: string;
  counts: Record<string, number>;
  row_total: number;
  students_by_stage: Record<string, GrowthStudentCard[]>;
}

export interface GrowthMatrixResponse {
  session_id: string;
  total_students: number;
  stages: Array<{ key: string; label: string }>;
  rows: GrowthMatrixRow[];
  column_totals: Record<string, number>;
  interpretation_notice: string;
  next_lesson_starter: {
    title: string;
    prompt: string;
  };
}
