import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  BrainCircuit,
  Sparkles,
  Rotate3d,
  ZoomIn,
  ZoomOut,
  RotateCcw,
  ArrowUpRight,
  GitCommitHorizontal,
  Layers,
} from "lucide-react";
import { api } from "../api/client";
import type {
  SemanticMapPoint,
  StudentStyleFingerprint5D,
  StudentVectorNode3D,
  StudentVectorProfileResponse,
} from "../types/domain";

interface Props {
  sessionId: string;
  studentPoints: SemanticMapPoint[];
  selectedStudentId: string | null;
  onChangeStudentId: (studentId: string) => void;
  onOpenStudentModal: (studentId: string) => void;
}

const FLOOR_Y = -0.95;
const GRID_TICKS = [-0.95, -0.475, 0, 0.475, 0.95];

interface Projected3D {
  sx: number;
  sy: number;
  depth: number;
  scale: number;
}

const PERSONA_PILL_STYLE: Record<string, string> = {
  surface_looper: "bg-[#FDE8EF] text-[#9F1239] border-[#F6BFD1]",
  claim_jumper: "bg-[#F3E8FF] text-[#6B21A8] border-[#DFC2FF]",
  intuitive_overclaimer: "bg-[#FFF4DF] text-[#B45309] border-[#F6D79A]",
  empirical_verifier: "bg-[#E6F9F2] text-[#0A7B56] border-[#B4EBD6]",
  scene_narrator: "bg-[#EBF4FF] text-[#1D4ED8] border-[#C5DEFF]",
  knowledge_transformer: "bg-[#E6F9F2] text-[#0A7B56] border-[#B4EBD6]",
};

const RELATION_STYLE: Record<
  "redundant_loop" | "cohesion_gap" | "productive_flow",
  { stroke: string; badge: string; dash?: string }
> = {
  redundant_loop: {
    stroke: "#F59E0B",
    badge: "bg-[#FFF4DF] text-[#B45309] border-[#F6D79A]",
    dash: "6 4",
  },
  cohesion_gap: {
    stroke: "#FB7185",
    badge: "bg-[#FDE8EF] text-[#9F1239] border-[#F6BFD1]",
    dash: "5 4",
  },
  productive_flow: {
    stroke: "#34D399",
    badge: "bg-[#E6F9F2] text-[#0A7B56] border-[#B4EBD6]",
  },
};

export const PersonalVectorSpacePanel: React.FC<Props> = ({
  sessionId,
  studentPoints,
  selectedStudentId,
  onChangeStudentId,
  onOpenStudentModal,
}) => {
  const [profile, setProfile] = useState<StudentVectorProfileResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [aiRunning, setAiRunning] = useState(false);
  const [coordMode, setCoordMode] = useState<"discourse" | "pca">("discourse");
  const [showVersionPath, setShowVersionPath] = useState(true);
  const [showSentenceChain, setShowSentenceChain] = useState(true);
  const [showAnchors, setShowAnchors] = useState(true);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);

  // 3D Orbit State
  const [yaw, setYaw] = useState<number>(-28);
  const [pitch, setPitch] = useState<number>(22);
  const [zoom, setZoom] = useState<number>(1.12);
  const [pan, setPan] = useState<{ x: number; y: number }>({ x: 0, y: 0 });
  const [isDragging, setIsDragging] = useState(false);
  const viewportRef = useRef<HTMLDivElement | null>(null);
  const dragRef = useRef({
    active: false,
    pointerId: -1,
    lastX: 0,
    lastY: 0,
    moved: 0,
    mode: "orbit" as "orbit" | "pan",
  });
  const suppressClickRef = useRef(false);

  const activeStudentId = useMemo(() => {
    if (selectedStudentId && studentPoints.some((p) => p.student_id === selectedStudentId)) {
      return selectedStudentId;
    }
    const preferred =
      studentPoints.find((p) => p.student_code === "02번") ||
      studentPoints.find((p) => p.student_code === "11번") ||
      studentPoints[0];
    return preferred?.student_id || null;
  }, [selectedStudentId, studentPoints]);

  const loadProfile = useCallback(
    async (sid: string) => {
      setLoading(true);
      try {
        const res = await api.getStudentVectorProfile(sessionId, sid);
        setProfile(res);
        const lastVer = res.version_nodes[res.version_nodes.length - 1];
        setSelectedNodeId(lastVer ? lastVer.node_id : res.sentence_nodes[0]?.node_id || null);
      } finally {
        setLoading(false);
      }
    },
    [sessionId]
  );

  useEffect(() => {
    if (activeStudentId) {
      loadProfile(activeStudentId);
    }
  }, [activeStudentId, loadProfile]);

  const handleRunLiveAi = async () => {
    if (!activeStudentId) return;
    setAiRunning(true);
    try {
      const res = await api.runStudentVectorAiInterpret(sessionId, activeStudentId);
      setProfile(res);
    } finally {
      setAiRunning(false);
    }
  };

  useEffect(() => {
    const el = viewportRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const delta = e.deltaY < 0 ? 0.09 : -0.09;
      setZoom((z) => Math.max(0.65, Math.min(2.3, Number((z + delta).toFixed(2)))));
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, []);

  const handlePointerDown = (e: React.PointerEvent<SVGSVGElement>) => {
    const mode = e.shiftKey || e.button === 2 ? "pan" : "orbit";
    dragRef.current = {
      active: true,
      pointerId: e.pointerId,
      lastX: e.clientX,
      lastY: e.clientY,
      moved: 0,
      mode,
    };
    suppressClickRef.current = false;
    setIsDragging(true);
    e.currentTarget.setPointerCapture(e.pointerId);
  };

  const handlePointerMove = (e: React.PointerEvent<SVGSVGElement>) => {
    if (!dragRef.current.active || dragRef.current.pointerId !== e.pointerId) return;
    const dx = e.clientX - dragRef.current.lastX;
    const dy = e.clientY - dragRef.current.lastY;
    dragRef.current.lastX = e.clientX;
    dragRef.current.lastY = e.clientY;
    dragRef.current.moved += Math.abs(dx) + Math.abs(dy);
    if (dragRef.current.moved > 5) suppressClickRef.current = true;
    if (dragRef.current.mode === "pan") {
      setPan((prev) => ({
        x: Math.max(-220, Math.min(220, prev.x + dx)),
        y: Math.max(-160, Math.min(160, prev.y + dy)),
      }));
    } else {
      setYaw((prev) => prev + dx * 0.45);
      setPitch((prev) => Math.max(-68, Math.min(68, prev - dy * 0.36)));
    }
  };

  const handlePointerUp = (e: React.PointerEvent<SVGSVGElement>) => {
    if (dragRef.current.pointerId === e.pointerId) {
      dragRef.current.active = false;
      setIsDragging(false);
      try {
        e.currentTarget.releasePointerCapture(e.pointerId);
      } catch {
        // ignore
      }
    }
  };

  const resetCamera = (preset?: { yaw: number; pitch: number; zoom?: number }) => {
    setYaw(preset ? preset.yaw : -28);
    setPitch(preset ? preset.pitch : 22);
    setZoom(preset?.zoom ?? 1.12);
    setPan({ x: 0, y: 0 });
  };

  const project3D = useCallback(
    (x: number, y: number, z: number): Projected3D => {
      const radY = (yaw * Math.PI) / 180;
      const radP = (pitch * Math.PI) / 180;
      const cosY = Math.cos(radY);
      const sinY = Math.sin(radY);
      const cosP = Math.cos(radP);
      const sinP = Math.sin(radP);

      const x1 = x * cosY + z * sinY;
      const z1 = -x * sinY + z * cosY;
      const y2 = y * cosP - z1 * sinP;
      const z2 = y * sinP + z1 * cosP;

      const camDist = 3.55;
      const persp = (camDist / Math.max(1.2, camDist - z2 * 0.82)) * zoom;
      const baseScale = 192;
      return {
        sx: 370 + pan.x + x1 * baseScale * persp,
        sy: 235 + pan.y - y2 * baseScale * persp,
        depth: z2,
        scale: persp,
      };
    },
    [yaw, pitch, zoom, pan]
  );

  const getCoords = useCallback(
    (nd: StudentVectorNode3D): [number, number, number] =>
      coordMode === "discourse"
        ? [nd.discourse_x, nd.discourse_y, nd.discourse_z]
        : [nd.pca_x, nd.pca_y, nd.pca_z],
    [coordMode]
  );

  const allNodes = useMemo(() => {
    if (!profile) return [];
    const list: StudentVectorNode3D[] = [];
    if (showAnchors) list.push(...profile.anchor_nodes);
    if (showVersionPath) list.push(...profile.version_nodes);
    if (showSentenceChain) list.push(...profile.sentence_nodes);
    return list;
  }, [profile, showAnchors, showVersionPath, showSentenceChain]);

  const nodeMap = useMemo(() => {
    const m: Record<string, StudentVectorNode3D> = {};
    if (!profile) return m;
    for (const n of [
      ...profile.anchor_nodes,
      ...profile.version_nodes,
      ...profile.sentence_nodes,
    ]) {
      m[n.node_id] = n;
    }
    return m;
  }, [profile]);

  const sortedNodes = useMemo(() => {
    return allNodes
      .map((nd) => {
        const [x, y, z] = getCoords(nd);
        return { nd, x, y, z, proj: project3D(x, y, z) };
      })
      .sort((a, b) => a.proj.depth - b.proj.depth);
  }, [allNodes, getCoords, project3D]);

  const selectedNode = selectedNodeId ? nodeMap[selectedNodeId] || null : null;
  const featuredCodes = ["02번", "08번", "11번", "07번", "17번", "14번"];

  return (
    <div className="space-y-4">
      {/* Student Selector Card */}
      <div className="robo-card rounded-3xl p-4 sm:p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-extrabold text-[#201A24] flex items-center gap-1.5">
              <GitCommitHorizontal className="w-4 h-4 text-[#C22659]" />
              학생 개인별 사고 궤적(v1→vN) · 문장 응집 체인(S1→SM)
            </h3>
            <p className="text-xs text-[#6E6070] mt-0.5">
              학생 번호를 누르면 한 사람의 고쳐쓰기 경로와 문장 연결 구조를 3D로 돌려보며 전담 AI 해석을 확인할 수 있어요.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            <span className="text-[#8C7C8C] font-bold">대표 대조 사례</span>
            {featuredCodes.map((code) => {
              const st = studentPoints.find((p) => p.student_code === code);
              if (!st || !st.student_id) return null;
              const active = st.student_id === activeStudentId;
              return (
                <button
                  key={code}
                  type="button"
                  onClick={() => onChangeStudentId(st.student_id!)}
                  className={`px-2.5 py-1 rounded-full font-bold border transition ${
                    active
                      ? "bg-[#C22659] text-white border-[#C22659]"
                      : "bg-[#FFF0F5] text-[#C22659] border-[#F6D3E1] hover:bg-[#FFE1EC]"
                  }`}
                >
                  {code} · {st.persona_short_label || "분석"}
                </button>
              );
            })}
          </div>
        </div>

        <div className="flex flex-wrap gap-1.5">
          {studentPoints.map((pt) => {
            if (!pt.student_id) return null;
            const active = pt.student_id === activeStudentId;
            const pStyle =
              PERSONA_PILL_STYLE[pt.persona_key || ""] ||
              "bg-[#FFF7FA] text-[#4C3F4E] border-[#EFE0E7]";
            return (
              <button
                key={pt.student_id}
                type="button"
                onClick={() => onChangeStudentId(pt.student_id!)}
                className={`px-2.5 py-1 rounded-xl text-[11px] font-bold border transition flex items-center gap-1 ${
                  active
                    ? "bg-[#281926] text-white border-[#281926] shadow-sm"
                    : `${pStyle} hover:opacity-90`
                }`}
              >
                <span>{pt.student_code}</span>
                <span className="opacity-75 text-[10px]">
                  {pt.version_count || 1}v·{pt.sentence_count || 1}문장
                </span>
              </button>
            );
          })}
        </div>
      </div>

      {loading || !profile ? (
        <div className="robo-card rounded-3xl p-12 text-center text-sm text-[#6E6070]">
          학생 개인별 시계열·문장 의미 벡터 공간을 불러오고 있어요...
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          {/* LEFT: Personal 3D Deep Plum Viewport */}
          <div className="lg:col-span-7 robo-card rounded-3xl p-4 sm:p-5 flex flex-col justify-between space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="px-3 py-1 rounded-xl bg-[#281926] text-white text-xs font-extrabold">
                  {profile.display_label} 개인 3D 공간
                </span>
                <span
                  className={`px-2.5 py-0.5 rounded-full text-xs font-bold border ${
                    PERSONA_PILL_STYLE[profile.persona.key] ||
                    "bg-[#FFF0F5] text-[#C22659] border-[#F6D3E1]"
                  }`}
                >
                  {profile.persona.label}
                </span>
              </div>

              <div className="inline-flex rounded-xl border border-[#F1DCE5] p-0.5 bg-[#FFF7FA] text-xs">
                <button
                  type="button"
                  onClick={() => setCoordMode("discourse")}
                  className={`px-2.5 py-1 rounded-lg font-bold transition ${
                    coordMode === "discourse"
                      ? "bg-white text-[#C22659] shadow-sm"
                      : "text-[#6E6070]"
                  }`}
                >
                  3D 교육 담화축
                </button>
                <button
                  type="button"
                  onClick={() => setCoordMode("pca")}
                  className={`px-2.5 py-1 rounded-lg font-bold transition ${
                    coordMode === "pca"
                      ? "bg-white text-[#C22659] shadow-sm"
                      : "text-[#6E6070]"
                  }`}
                >
                  Voyage 3D PCA
                </button>
              </div>
            </div>

            {/* Layer Toggles & Camera Controls */}
            <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] bg-[#FFF7FA] rounded-2xl px-3.5 py-2 border border-[#F2DDE6]">
              <div className="flex flex-wrap items-center gap-3">
                <label className="inline-flex items-center gap-1.5 text-[#4C3F4E] cursor-pointer font-semibold">
                  <input
                    type="checkbox"
                    checked={showVersionPath}
                    onChange={(e) => setShowVersionPath(e.target.checked)}
                    className="accent-[#C22659]"
                  />
                  퇴고 궤적 (v1→v{profile.version_nodes.length})
                </label>
                <label className="inline-flex items-center gap-1.5 text-[#4C3F4E] cursor-pointer font-semibold">
                  <input
                    type="checkbox"
                    checked={showSentenceChain}
                    onChange={(e) => setShowSentenceChain(e.target.checked)}
                    className="accent-[#A855F7]"
                  />
                  문장 응집 (1→{profile.sentence_nodes.length})
                </label>
                <label className="inline-flex items-center gap-1.5 text-[#4C3F4E] cursor-pointer font-semibold">
                  <input
                    type="checkbox"
                    checked={showAnchors}
                    onChange={(e) => setShowAnchors(e.target.checked)}
                    className="accent-[#10B981]"
                  />
                  교사 기준점 (6)
                </label>
              </div>

              <div className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => setZoom((z) => Math.min(2.3, Number((z + 0.15).toFixed(2))))}
                  className="p-1.5 rounded-lg border border-[#EED3DF] bg-white hover:bg-[#FFF0F5] text-[#4C3F4E]"
                  title="확대"
                >
                  <ZoomIn className="w-3.5 h-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => setZoom((z) => Math.max(0.65, Number((z - 0.15).toFixed(2))))}
                  className="p-1.5 rounded-lg border border-[#EED3DF] bg-white hover:bg-[#FFF0F5] text-[#4C3F4E]"
                  title="축소"
                >
                  <ZoomOut className="w-3.5 h-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => resetCamera()}
                  className="inline-flex items-center gap-1 px-2 py-1 rounded-lg border border-[#EED3DF] bg-white hover:bg-[#FFF0F5] text-[#4C3F4E] font-bold"
                >
                  <RotateCcw className="w-3 h-3" /> 초기화
                </button>
              </div>
            </div>

            {/* Deep Plum #281926 3D SVG Viewport */}
            <div
              ref={viewportRef}
              onContextMenu={(e) => e.preventDefault()}
              className="relative rounded-2xl border border-[#452B42] overflow-hidden select-none shadow-inner"
              style={{
                background:
                  "radial-gradient(circle at 50% 42%, #3A2338 0%, #281926 58%, #1C101B 100%)",
              }}
            >
              <div className="absolute top-3 left-3 z-10 pointer-events-none flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#1C101B]/80 border border-[#5B3B56] text-[10.5px] text-[#F5DCE7]">
                <Rotate3d className="w-3.5 h-3.5 text-[#FFB7C5]" />
                <span>드래그: 360° 회전 · 휠: 줌 · 노드 클릭: 단계/문장 원문 확인</span>
              </div>

              <svg
                viewBox="0 0 740 470"
                onPointerDown={handlePointerDown}
                onPointerMove={handlePointerMove}
                onPointerUp={handlePointerUp}
                onPointerCancel={handlePointerUp}
                className={`w-full h-[400px] touch-none ${
                  isDragging ? "cursor-grabbing" : "cursor-grab"
                }`}
              >
                <defs>
                  <marker
                    id="robo-ver-arrow"
                    viewBox="0 0 10 10"
                    refX="8"
                    refY="5"
                    markerWidth="5.5"
                    markerHeight="5.5"
                    orient="auto-start-reverse"
                  >
                    <path d="M 0 1 L 10 5 L 0 9 z" fill="#FFB7C5" />
                  </marker>
                </defs>

                {/* Floor grid */}
                {GRID_TICKS.map((t, idx) => {
                  const a1 = project3D(t, FLOOR_Y, -0.95);
                  const a2 = project3D(t, FLOOR_Y, 0.95);
                  const b1 = project3D(-0.95, FLOOR_Y, t);
                  const b2 = project3D(0.95, FLOOR_Y, t);
                  return (
                    <g key={`pgrid-${idx}`}>
                      <line
                        x1={a1.sx}
                        y1={a1.sy}
                        x2={a2.sx}
                        y2={a2.sy}
                        stroke={t === 0 ? "#7B5074" : "#4A2E46"}
                        strokeWidth={t === 0 ? 1.2 : 0.8}
                      />
                      <line
                        x1={b1.sx}
                        y1={b1.sy}
                        x2={b2.sx}
                        y2={b2.sy}
                        stroke={t === 0 ? "#7B5074" : "#4A2E46"}
                        strokeWidth={t === 0 ? 1.2 : 0.8}
                      />
                    </g>
                  );
                })}

                {/* 3 Axes */}
                {(() => {
                  const xNeg = project3D(-1.02, 0, 0);
                  const xPos = project3D(1.02, 0, 0);
                  const yNeg = project3D(0, -1.0, 0);
                  const yPos = project3D(0, 1.0, 0);
                  const zNeg = project3D(0, 0, -1.02);
                  const zPos = project3D(0, 0, 1.02);
                  return (
                    <g>
                      <line
                        x1={xNeg.sx}
                        y1={xNeg.sy}
                        x2={xPos.sx}
                        y2={xPos.sy}
                        stroke="#FFB7C5"
                        strokeOpacity={0.45}
                        strokeDasharray="4 4"
                      />
                      <line
                        x1={yNeg.sx}
                        y1={yNeg.sy}
                        x2={yPos.sx}
                        y2={yPos.sy}
                        stroke="#C084FC"
                        strokeOpacity={0.45}
                        strokeDasharray="4 4"
                      />
                      <line
                        x1={zNeg.sx}
                        y1={zNeg.sy}
                        x2={zPos.sx}
                        y2={zPos.sy}
                        stroke="#34D399"
                        strokeOpacity={0.45}
                        strokeDasharray="4 4"
                      />
                      <text
                        x={xPos.sx}
                        y={xPos.sy - 6}
                        textAnchor="middle"
                        className="fill-[#FFB7C5] text-[9.5px] font-bold pointer-events-none"
                      >
                        {coordMode === "discourse" ? "+X 관찰·공개 제안" : "+PC1"}
                      </text>
                      <text
                        x={yPos.sx}
                        y={yPos.sy - 8}
                        textAnchor="middle"
                        className="fill-[#E9D5FF] text-[9.5px] font-bold pointer-events-none"
                      >
                        {coordMode === "discourse" ? "+Y 첫 행동·절차 명료" : "+PC2"}
                      </text>
                      <text
                        x={zPos.sx}
                        y={zPos.sy - 6}
                        textAnchor="middle"
                        className="fill-[#6EE7B7] text-[9.5px] font-bold pointer-events-none"
                      >
                        {coordMode === "discourse" ? "+Z 다른 의견·규칙 조정" : "+PC3"}
                      </text>
                    </g>
                  );
                })()}

                {/* Surface Looping Halo */}
                {showVersionPath &&
                  profile.version_nodes.length >= 2 &&
                  profile.trajectory_metrics.progression_efficiency < 0.48 &&
                  (() => {
                    const last = profile.version_nodes[profile.version_nodes.length - 1];
                    const [lx, ly, lz] = getCoords(last);
                    const lp = project3D(lx, ly, lz);
                    return (
                      <g>
                        <circle
                          cx={lp.sx}
                          cy={lp.sy}
                          r={34 * lp.scale}
                          fill="#FB7185"
                          fillOpacity={0.14}
                          stroke="#FB7185"
                          strokeWidth={1.5}
                          strokeDasharray="4 3"
                        />
                        <text
                          x={lp.sx}
                          y={lp.sy - 38 * lp.scale}
                          textAnchor="middle"
                          className="fill-[#FDA4AF] text-[10px] font-bold pointer-events-none"
                        >
                          표면 맴돌기 구간 (전진효율{" "}
                          {Math.round(profile.trajectory_metrics.progression_efficiency * 100)}%)
                        </text>
                      </g>
                    );
                  })()}

                {/* Version Trajectory Edges */}
                {showVersionPath &&
                  profile.version_nodes.slice(1).map((cur, idx) => {
                    const prev = profile.version_nodes[idx];
                    const [x1, y1, z1] = getCoords(prev);
                    const [x2, y2, z2] = getCoords(cur);
                    const p1 = project3D(x1, y1, z1);
                    const p2 = project3D(x2, y2, z2);
                    return (
                      <line
                        key={`vedge-${prev.node_id}-${cur.node_id}`}
                        x1={p1.sx}
                        y1={p1.sy}
                        x2={p2.sx}
                        y2={p2.sy}
                        stroke="#FFB7C5"
                        strokeWidth={2.6}
                        strokeOpacity={0.92}
                        markerEnd="url(#robo-ver-arrow)"
                      />
                    );
                  })}

                {/* Sentence Cohesion Bridges */}
                {showSentenceChain &&
                  profile.sentence_transitions.map((tr) => {
                    const n1 = nodeMap[tr.from_node_id];
                    const n2 = nodeMap[tr.to_node_id];
                    if (!n1 || !n2) return null;
                    const [x1, y1, z1] = getCoords(n1);
                    const [x2, y2, z2] = getCoords(n2);
                    const p1 = project3D(x1, y1, z1);
                    const p2 = project3D(x2, y2, z2);
                    const mid = project3D(
                      (x1 + x2) * 0.5,
                      (y1 + y2) * 0.5 + 0.14,
                      (z1 + z2) * 0.5
                    );
                    const st = RELATION_STYLE[tr.relation_type];
                    return (
                      <g key={`sent-tr-${tr.from_node_id}-${tr.to_node_id}`}>
                        <path
                          d={`M ${p1.sx} ${p1.sy} Q ${mid.sx} ${mid.sy} ${p2.sx} ${p2.sy}`}
                          fill="none"
                          stroke={st.stroke}
                          strokeWidth={2.3}
                          strokeDasharray={st.dash}
                        />
                        <rect
                          x={mid.sx - 38}
                          y={mid.sy - 9}
                          width={76}
                          height={16}
                          rx={8}
                          fill="#1C101B"
                          fillOpacity={0.9}
                          stroke={st.stroke}
                          strokeWidth={0.9}
                        />
                        <text
                          x={mid.sx}
                          y={mid.sy + 2.5}
                          textAnchor="middle"
                          className="fill-[#FFF7FA] text-[8.5px] font-mono font-bold pointer-events-none"
                        >
                          {tr.relation_type === "redundant_loop"
                            ? `중복 ${tr.cosine_similarity.toFixed(2)}`
                            : tr.relation_type === "cohesion_gap"
                            ? `단절 ${tr.cosine_similarity.toFixed(2)}`
                            : `응집 ${tr.cosine_similarity.toFixed(2)}`}
                        </text>
                      </g>
                    );
                  })}

                {/* Depth-sorted 3D Nodes */}
                {sortedNodes.map(({ nd, x, z, proj }) => {
                  const floorPt = project3D(x, FLOOR_Y, z);
                  const isSelected = selectedNodeId === nd.node_id;
                  let fill = "#FFB7C5";
                  let r = 8.5 * Math.max(0.8, Math.min(1.3, proj.scale));
                  if (nd.kind === "version_step") {
                    const isLast =
                      nd.version ===
                      profile.version_nodes[profile.version_nodes.length - 1]?.version;
                    fill = isLast ? "#F43F5E" : "#FFB7C5";
                    r = (isLast ? 10.5 : 7.8) * Math.max(0.8, Math.min(1.3, proj.scale));
                  } else if (nd.kind === "sentence_unit") {
                    fill = "#C084FC";
                    r = 8.8 * Math.max(0.8, Math.min(1.3, proj.scale));
                  } else if (nd.kind === "exemplar") {
                    fill = "#10B981";
                    r = 8.2 * Math.max(0.8, Math.min(1.3, proj.scale));
                  } else {
                    fill = "#F59E0B";
                    r = 8.2 * Math.max(0.8, Math.min(1.3, proj.scale));
                  }

                  const shortTag =
                    nd.kind === "version_step"
                      ? `v${nd.version}`
                      : nd.kind === "sentence_unit"
                      ? `문장${nd.sentence_index}`
                      : nd.kind === "exemplar"
                      ? `★${nd.label.replace("모범 예시 · ", "")}`
                      : `◆${nd.label.replace("반례 · ", "")}`;

                  return (
                    <g
                      key={nd.node_id}
                      onClick={() => {
                        if (suppressClickRef.current) return;
                        setSelectedNodeId(nd.node_id);
                      }}
                      className="cursor-pointer"
                    >
                      <line
                        x1={floorPt.sx}
                        y1={floorPt.sy}
                        x2={proj.sx}
                        y2={proj.sy}
                        stroke={fill}
                        strokeOpacity={0.25}
                        strokeWidth={1}
                      />
                      {isSelected && (
                        <circle
                          cx={proj.sx}
                          cy={proj.sy}
                          r={r + 6}
                          fill="none"
                          stroke="#FFFFFF"
                          strokeWidth={2}
                        />
                      )}
                      <circle
                        cx={proj.sx}
                        cy={proj.sy}
                        r={r}
                        fill={fill}
                        stroke="#1C101B"
                        strokeWidth={1.6}
                      />
                      <text
                        x={proj.sx}
                        y={proj.sy - r - 5}
                        textAnchor="middle"
                        style={{ paintOrder: "stroke", stroke: "#1C101B", strokeWidth: 3 }}
                        className="fill-[#FFF7FA] text-[10px] font-bold pointer-events-none"
                      >
                        {shortTag}
                      </text>
                    </g>
                  );
                })}
              </svg>
            </div>

            {/* Selected Node 원문 */}
            {selectedNode && (
              <div className="rounded-2xl bg-[#FFF7FA] border border-[#F1DCE5] p-3.5 text-xs space-y-1">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-extrabold text-[#201A24]">
                    선택 노드: {selectedNode.label}
                    {selectedNode.role_label ? ` (${selectedNode.role_label})` : ""}
                  </span>
                  <span className="font-mono text-[11px] text-[#C22659] font-bold">
                    {selectedNode.kind === "version_step" &&
                    selectedNode.step_shift_from_prev !== undefined
                      ? `직전 단계 대비 Δ ${selectedNode.step_shift_from_prev.toFixed(3)}`
                      : selectedNode.kind === "sentence_unit"
                      ? "문장 단위 임베딩 노드"
                      : "교사 기준 앵커"}
                  </span>
                </div>
                <p className="text-[#201A24] leading-relaxed font-semibold">
                  “{selectedNode.text}”
                </p>
                {(selectedNode.rationale || selectedNode.note) && (
                  <p className="text-[11px] text-[#6E6070]">
                    {selectedNode.rationale || selectedNode.note}
                  </p>
                )}
              </div>
            )}
          </div>

          {/* RIGHT: Dedicated Vector Analyst AI + 5D Fingerprint */}
          <div className="lg:col-span-5 space-y-4">
            <div className="rounded-3xl bg-[#281926] text-[#F9EEF4] border border-[#452B42] p-5 shadow-md space-y-3.5">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <div className="inline-flex items-center gap-1.5 text-xs font-extrabold text-[#FFB7C5]">
                    <BrainCircuit className="w-4 h-4" />
                    전담 벡터 해석 AI
                  </div>
                  <p className="text-[11px] text-[#CBB5C7] mt-0.5">
                    엔진: {profile.ai_interpretation.engine}
                  </p>
                </div>

                <button
                  type="button"
                  onClick={handleRunLiveAi}
                  disabled={aiRunning}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-[#C22659] hover:bg-[#A91E4B] disabled:opacity-50 text-xs font-bold text-white transition"
                >
                  <Sparkles className="w-3.5 h-3.5" />
                  {aiRunning ? "해석 중..." : "AI 심층 분석"}
                </button>
              </div>

              <div className="grid grid-cols-4 gap-2 text-center">
                <div className="rounded-xl bg-white/5 p-2 border border-white/10">
                  <div className="text-[10px] text-[#CBB5C7]">누적 이동</div>
                  <div className="text-sm font-mono font-bold text-[#FFB7C5]">
                    {profile.trajectory_metrics.cumulative_path.toFixed(2)}
                  </div>
                </div>
                <div className="rounded-xl bg-white/5 p-2 border border-white/10">
                  <div className="text-[10px] text-[#CBB5C7]">순 도약(Δ)</div>
                  <div className="text-sm font-mono font-bold text-[#6EE7B7]">
                    {profile.trajectory_metrics.net_shift.toFixed(2)}
                  </div>
                </div>
                <div className="rounded-xl bg-white/5 p-2 border border-white/10">
                  <div className="text-[10px] text-[#CBB5C7]">전진 효율</div>
                  <div
                    className={`text-sm font-mono font-extrabold ${
                      profile.trajectory_metrics.progression_efficiency < 0.48
                        ? "text-[#FDA4AF]"
                        : "text-[#6EE7B7]"
                    }`}
                  >
                    {Math.round(profile.trajectory_metrics.progression_efficiency * 100)}%
                  </div>
                </div>
                <div className="rounded-xl bg-white/5 p-2 border border-white/10">
                  <div className="text-[10px] text-[#CBB5C7]">중복·단절</div>
                  <div className="text-sm font-mono font-bold text-[#FCD34D]">
                    {profile.trajectory_metrics.redundancy_count}·
                    {profile.trajectory_metrics.gap_count}
                  </div>
                </div>
              </div>

              <div className="rounded-2xl bg-[#C22659]/25 border border-[#FFB7C5]/35 p-3">
                <p className="text-xs font-bold text-white leading-relaxed">
                  {profile.ai_interpretation.headline}
                </p>
              </div>

              <div className="space-y-2 text-xs">
                <div className="rounded-2xl bg-white/5 border border-white/10 p-3 space-y-1">
                  <div className="text-[11px] font-bold text-[#FCD34D]">
                    ① 글자수·수정횟수만 보면 놓치는 착시
                  </div>
                  <p className="text-[#EAE0E7] leading-relaxed text-[11.5px]">
                    {profile.ai_interpretation.what_text_alone_misses}
                  </p>
                </div>

                <div className="rounded-2xl bg-white/5 border border-white/10 p-3 space-y-1">
                  <div className="text-[11px] font-bold text-[#FFB7C5]">
                    ② 개인 벡터 기하학이 밝혀낸 사고 과정
                  </div>
                  <p className="text-[#EAE0E7] leading-relaxed text-[11.5px]">
                    {profile.ai_interpretation.what_vector_reveals}
                  </p>
                </div>

                <div className="rounded-2xl bg-white/5 border border-[#34D399]/30 p-3 space-y-1">
                  <div className="text-[11px] font-bold text-[#6EE7B7]">
                    ③ 맞춤 지도 처방 & 근거 이론
                  </div>
                  <p className="text-white leading-relaxed text-[11.5px]">
                    {profile.ai_interpretation.pedagogical_prescription}
                  </p>
                  <p className="text-[10.5px] text-[#CBB5C7] pt-0.5">
                    근거: {profile.ai_interpretation.educational_theory}
                  </p>
                </div>
              </div>

              <div className="flex items-center justify-between pt-1">
                <span className="text-[11px] text-[#FFB7C5]">
                  상보 짝: {profile.ai_interpretation.complementary_peer_style}
                </span>
                <button
                  type="button"
                  onClick={() => onOpenStudentModal(profile.student_id)}
                  className="inline-flex items-center gap-1 px-3.5 py-1.5 rounded-xl bg-white text-[#201A24] text-xs font-extrabold hover:bg-[#FFE1EC] transition"
                >
                  학생 면담 열기 <ArrowUpRight className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>

            {/* 5D Style Fingerprint */}
            <div className="robo-card rounded-3xl p-5 space-y-3">
              <div className="flex items-center justify-between">
                <h4 className="text-xs font-extrabold text-[#201A24] flex items-center gap-1.5">
                  <Layers className="w-4 h-4 text-[#C22659]" />
                  {profile.display_label} 개인 5차원 글쓰기 스타일 지문
                </h4>
                <span className="text-[10.5px] text-[#8C7C8C]">{profile.persona.theory}</span>
              </div>

              <div className="space-y-2">
                {(
                  Object.keys(profile.fingerprint_labels) as Array<keyof StudentStyleFingerprint5D>
                ).map((k) => {
                  const val = profile.fingerprint_5d[k] ?? 0;
                  const pct = Math.round(val * 100);
                  return (
                    <div key={k} className="space-y-0.5">
                      <div className="flex items-center justify-between text-[11px]">
                        <span className="font-bold text-[#4C3F4E]">
                          {profile.fingerprint_labels[k]}
                        </span>
                        <span className="font-mono font-bold text-[#C22659]">{pct}%</span>
                      </div>
                      <div className="h-2 w-full rounded-full bg-[#F5E6ED] overflow-hidden">
                        <div
                          className="h-full rounded-full bg-gradient-to-r from-[#C22659] to-[#FFB7C5]"
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
