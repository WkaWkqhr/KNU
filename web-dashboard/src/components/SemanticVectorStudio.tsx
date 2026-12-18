import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Compass,
  Search,
  Users,
  ArrowUpRight,
  Send,
  RefreshCw,
  Info,
  Sparkles,
  ArrowLeftRight,
  ZoomIn,
  ZoomOut,
  RotateCcw,
  Play,
  Pause,
  BrainCircuit,
  Eye,
  BookOpen,
  UserCheck,
  ChevronDown,
  ChevronUp,
  ChevronRight,
} from "lucide-react";
import { api } from "../api/client";
import { PersonalVectorSpacePanel } from "./PersonalVectorSpacePanel";
import type {
  AiClusterInsight,
  PeerPair,
  PeerPairsResponse,
  SemanticMapPoint,
  SemanticMapResponse,
  SemanticSearchResponse,
  SessionSummary,
} from "../types/domain";
import type { ToastNotice } from "../App";

interface Props {
  session: SessionSummary;
  onSelectStudent: (studentId: string) => void;
  onNotify: (n: ToastNotice) => void;
}

const PRESET_QUERIES = [
  { label: "08번 · 순서 모순", query: "학생회가 투표로 먼저 결정하고 뒤에 의견을 듣자." },
  { label: "02번 · 막연한 다짐", query: "학생회는 다른 의견을 정말 충분히 듣자." },
  { label: "17번 · 실측·유보", query: "열두 명이 다 들어갈지는 직접 재어 확인해야 한다." },
  { label: "03번↔14번 · 공평함 기준", query: "기회를 나누어 쓰는 것이 공평하므로 먼저 의견을 모으자." },
  {
    label: "울산·경남 공개 제안",
    query: "울산교육청과 경남교육청 기준처럼 이용 빈도와 햇볕 정도를 먼저 조사하자.",
  },
];

const ATTITUDE_BADGE: Record<string, string> = {
  assertive: "bg-[#FDE8EF] text-[#9F1239] border-[#F6BFD1]",
  tentative_verifiable: "bg-[#E6F9F2] text-[#0A7B56] border-[#B4EBD6]",
  concrete_operational: "bg-[#E6F9F2] text-[#0A7B56] border-[#B4EBD6]",
  comparative_grounded: "bg-[#FFE1EC] text-[#C22659] border-[#F5C0D4]",
  preference_only: "bg-[#FFF4DF] text-[#B45309] border-[#F6D79A]",
  intensifier_without_scene: "bg-[#FFF4DF] text-[#B45309] border-[#F6D79A]",
  ambiguous_reference: "bg-[#F3E8FF] text-[#6B21A8] border-[#DFC2FF]",
  referent_mixed: "bg-[#FDE8EF] text-[#9F1239] border-[#F6BFD1]",
};

const REVISION_BADGE_STYLE: Record<string, string> = {
  surface_edit: "bg-[#FDE8EF] text-[#9F1239] border-[#F6BFD1]",
  overclaim_risk: "bg-[#FFF4DF] text-[#B45309] border-[#F6D79A]",
  incomplete_logic: "bg-[#F3E8FF] text-[#6B21A8] border-[#DFC2FF]",
  conceptual_leap: "bg-[#E6F9F2] text-[#0A7B56] border-[#B4EBD6]",
  steady_draft: "bg-[#F4EEF2] text-[#5F5563] border-[#E4D5DF]",
};

const FLOOR_Y = -0.95;
const GRID_TICKS = [-0.95, -0.475, 0, 0.475, 0.95];

interface Projected3D {
  sx: number;
  sy: number;
  depth: number;
  scale: number;
}

export const SemanticVectorStudio: React.FC<Props> = ({
  session,
  onSelectStudent,
  onNotify,
}) => {
  const [subTab, setSubTab] = useState<"map" | "attitude" | "peers">("map");
  const [viewScope, setViewScope] = useState<"classroom" | "personal">("classroom");
  const [personalStudentId, setPersonalStudentId] = useState<string | null>(null);
  const [showPedagogyGuide, setShowPedagogyGuide] = useState(false);

  const [mapData, setMapData] = useState<SemanticMapResponse | null>(null);
  const [coordMode, setCoordMode] = useState<"discourse" | "pca">("discourse");
  const [showTrajectories, setShowTrajectories] = useState(true);
  const [showExemplarLinks, setShowExemplarLinks] = useState(false);
  const [showPeerArcs, setShowPeerArcs] = useState(true);
  const [showFloorStems, setShowFloorStems] = useState(true);
  const [selectedPointId, setSelectedPointId] = useState<string | null>(null);
  const [activeClusterId, setActiveClusterId] = useState<string | null>(null);
  const [highlightedIds, setHighlightedIds] = useState<string[]>([]);

  // 3D Camera State (autoRotate OFF by default per Robo Spec)
  const [yaw, setYaw] = useState<number>(-32);
  const [pitch, setPitch] = useState<number>(22);
  const [zoom, setZoom] = useState<number>(1.08);
  const [pan, setPan] = useState<{ x: number; y: number }>({ x: 0, y: 0 });
  const [cameraPreset, setCameraPreset] = useState<"iso" | "front" | "top" | "side">("iso");
  const [autoRotate, setAutoRotate] = useState<boolean>(false);
  const [isDragging, setIsDragging] = useState<boolean>(false);

  const viewportRef = useRef<HTMLDivElement | null>(null);
  const dragStateRef = useRef({
    active: false,
    pointerId: -1,
    lastX: 0,
    lastY: 0,
    moved: 0,
    mode: "orbit" as "orbit" | "pan",
  });
  const suppressClickRef = useRef(false);

  const [queryText, setQueryText] = useState("열두 명이 전부 그늘에 들어간다.");
  const [searchResult, setSearchResult] = useState<SemanticSearchResponse | null>(null);
  const [searching, setSearching] = useState(false);

  const [peerData, setPeerData] = useState<PeerPairsResponse | null>(null);
  const [swappingPairId, setSwappingPairId] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [m, p] = await Promise.all([
        api.getSemanticMap(session.id),
        api.getPeerPairs(session.id),
      ]);
      setMapData(m);
      setPeerData(p);
      if (m.points.length > 0) {
        setSelectedPointId((prev) => {
          if (prev && m.points.some((pt) => pt.entry_id === prev)) return prev;
          const firstSt =
            m.points.find((pt) => pt.student_code === "02번" && pt.kind === "student_current") ||
            m.points.find((pt) => pt.student_code === "11번" && pt.kind === "student_current") ||
            m.points.find((pt) => pt.kind === "student_current") ||
            m.points[0];
          return firstSt.entry_id;
        });
        const s = await api.searchSemanticPassages(session.id, "열두 명이 전부 그늘에 들어간다.", 6);
        setSearchResult(s);
      } else {
        setSearchResult(null);
      }
    } finally {
      setLoading(false);
    }
  }, [session.id]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (!autoRotate || isDragging) return;
    let rafId = 0;
    const step = () => {
      setYaw((prev) => {
        const next = prev + 0.25;
        return next > 180 ? next - 360 : next;
      });
      rafId = window.requestAnimationFrame(step);
    };
    rafId = window.requestAnimationFrame(step);
    return () => window.cancelAnimationFrame(rafId);
  }, [autoRotate, isDragging]);

  useEffect(() => {
    const el = viewportRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const factor = e.deltaY < 0 ? 1.09 : 0.92;
      setZoom((prev) => Math.max(0.72, Math.min(2.4, Number((prev * factor).toFixed(3)))));
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [mapData, subTab, viewScope]);

  const handlePointerDown = (e: React.PointerEvent<SVGSVGElement>) => {
    const mode: "orbit" | "pan" = e.shiftKey || e.button === 2 ? "pan" : "orbit";
    dragStateRef.current = {
      active: true,
      pointerId: e.pointerId,
      lastX: e.clientX,
      lastY: e.clientY,
      moved: 0,
      mode,
    };
    suppressClickRef.current = false;
    setIsDragging(true);
    setAutoRotate(false);
    try {
      e.currentTarget.setPointerCapture(e.pointerId);
    } catch {
      // ignore
    }
  };

  const handlePointerMove = (e: React.PointerEvent<SVGSVGElement>) => {
    const st = dragStateRef.current;
    if (!st.active || st.pointerId !== e.pointerId) return;
    const dx = e.clientX - st.lastX;
    const dy = e.clientY - st.lastY;
    st.lastX = e.clientX;
    st.lastY = e.clientY;
    st.moved += Math.hypot(dx, dy);
    if (st.moved > 4) suppressClickRef.current = true;

    if (st.mode === "pan") {
      setPan((prev) => ({
        x: Math.max(-180, Math.min(180, prev.x + dx)),
        y: Math.max(-140, Math.min(140, prev.y + dy)),
      }));
    } else {
      setYaw((prev) => {
        let next = prev + dx * 0.48;
        if (next > 180) next -= 360;
        if (next < -180) next += 360;
        return next;
      });
      setPitch((prev) => Math.max(-76, Math.min(76, prev + dy * 0.42)));
    }
  };

  const handlePointerUp = (e: React.PointerEvent<SVGSVGElement>) => {
    if (dragStateRef.current.pointerId === e.pointerId) {
      dragStateRef.current.active = false;
      setIsDragging(false);
      try {
        e.currentTarget.releasePointerCapture(e.pointerId);
      } catch {
        // ignore
      }
    }
  };

  const resetCamera = (
    preset?: { yaw: number; pitch: number; zoom?: number },
    tag: "iso" | "front" | "top" | "side" = "iso"
  ) => {
    setAutoRotate(false);
    setCameraPreset(tag);
    setYaw(preset ? preset.yaw : -32);
    setPitch(preset ? preset.pitch : 22);
    setZoom(preset?.zoom ?? 1.08);
    setPan({ x: 0, y: 0 });
  };

  const project3D = useCallback(
    (wx: number, wy: number, wz: number): Projected3D => {
      const yawRad = (yaw * Math.PI) / 180;
      const pitchRad = (pitch * Math.PI) / 180;

      const rx = wx * Math.cos(yawRad) + wz * Math.sin(yawRad);
      const rz1 = -wx * Math.sin(yawRad) + wz * Math.cos(yawRad);

      const ry = wy * Math.cos(pitchRad) - rz1 * Math.sin(pitchRad);
      const rz = wy * Math.sin(pitchRad) + rz1 * Math.cos(pitchRad);

      const fov = 3.6;
      const persp = (fov / Math.max(1.3, fov - rz * 0.82)) * zoom;

      const sx = 380 + pan.x + rx * 232 * persp;
      const sy = 238 + pan.y - ry * 192 * persp;
      return { sx, sy, depth: rz, scale: persp };
    },
    [yaw, pitch, zoom, pan]
  );

  const getWorld3D = useCallback(
    (pt: SemanticMapPoint): [number, number, number] => {
      if (coordMode === "pca") return [pt.pca_x, pt.pca_y, pt.pca_z ?? 0];
      return [pt.discourse_x, pt.discourse_y, pt.discourse_z ?? 0];
    },
    [coordMode]
  );

  const visiblePoints = useMemo(
    () => (mapData?.points || []).filter((pt) => pt.kind !== "student_initial"),
    [mapData]
  );

  const studentCurrentPoints = useMemo(
    () =>
      (mapData?.points || [])
        .filter((pt) => pt.kind === "student_current")
        .sort((a, b) => (a.student_code || "").localeCompare(b.student_code || "")),
    [mapData]
  );

  const projectedScene = useMemo(() => {
    const items = visiblePoints.map((pt) => {
      const [wx, wy, wz] = getWorld3D(pt);
      const proj = project3D(wx, wy, wz);
      const floorProj = project3D(wx, FLOOR_Y, wz);
      let shortText = pt.student_code || pt.label;
      if (pt.kind === "exemplar" || pt.kind === "counter_example") {
        if (pt.label.includes("관찰 사실") || pt.label.includes("공개 제안")) shortText = "예시·관찰+공개";
        else if (pt.label.includes("투표 전") || pt.label.includes("첫 행동")) shortText = "예시·절차명료";
        else if (pt.label.includes("실측") || pt.label.includes("관찰 범위")) shortText = "예시·실측유보";
        else if (pt.label.includes("순서 모순") || pt.label.includes("혼동")) shortText = "반례·순서모순";
        else if (pt.label.includes("수용량 단정") || pt.label.includes("득표수")) shortText = "반례·표수단정";
        else if (pt.label.includes("막연한 다짐") || pt.label.includes("정도 부사")) shortText = "반례·막연다짐";
        else {
          const prefix = pt.kind === "exemplar" ? "예시·" : "반례·";
          shortText = prefix + pt.label.replace(/^예시 · |^반례 · /, "").slice(0, 6);
        }
      }
      return {
        pt,
        wx,
        wy,
        wz,
        proj,
        floorProj,
        shortText,
        lx: proj.sx,
        ly: proj.sy - (pt.kind === "student_current" ? 16 : 18),
      };
    });

    for (let iter = 0; iter < 18; iter++) {
      for (let i = 0; i < items.length; i++) {
        for (let j = i + 1; j < items.length; j++) {
          const a = items[i];
          const b = items[j];
          const dx = b.lx - a.lx;
          const dy = b.ly - a.ly;
          const minW = (a.shortText.length + b.shortText.length) * 3.8 + 26;
          const minH = 22;
          if (Math.abs(dx) < minW && Math.abs(dy) < minH) {
            const signX = dx === 0 ? (i % 2 === 0 ? 1 : -1) : dx > 0 ? 1 : -1;
            const signY = dy === 0 ? (j % 2 === 0 ? 1 : -1) : dy > 0 ? 1 : -1;
            const pushX = (minW - Math.abs(dx)) * 0.3 * signX;
            const pushY = (minH - Math.abs(dy)) * 0.38 * signY;
            a.lx -= pushX;
            b.lx += pushX;
            a.ly -= pushY;
            b.ly += pushY;
          }
        }
        const a = items[i];
        const halfPill = Math.max(20, a.shortText.length * 3.6 + 14);
        for (let k = 0; k < items.length; k++) {
          if (k === i) continue;
          const s = items[k].proj;
          const dx = a.lx - s.sx;
          const dy = a.ly - s.sy;
          if (Math.abs(dx) < halfPill && Math.abs(dy) < 18) {
            a.lx += (dx >= 0 ? 1 : -1) * (halfPill - Math.abs(dx)) * 0.25;
            a.ly += (dy >= 0 ? 1 : -1) * (18 - Math.abs(dy)) * 0.35;
          }
        }
      }
      for (const item of items) {
        const targetX = item.proj.sx;
        const targetY = item.proj.sy - 17;
        item.lx = Math.max(44, Math.min(716, item.lx * 0.88 + targetX * 0.12));
        item.ly = Math.max(24, Math.min(466, item.ly * 0.88 + targetY * 0.12));
      }
    }

    return [...items].sort((a, b) => a.proj.depth - b.proj.depth);
  }, [visiblePoints, getWorld3D, project3D]);

  const projectedByEntryId = useMemo(() => {
    const map = new Map<string, (typeof projectedScene)[number]>();
    for (const item of projectedScene) map.set(item.pt.entry_id, item);
    return map;
  }, [projectedScene]);

  const handleSelectClusterInsight = (insight: AiClusterInsight) => {
    if (activeClusterId === insight.id) {
      setActiveClusterId(null);
      setHighlightedIds([]);
      return;
    }
    setActiveClusterId(insight.id);
    setHighlightedIds(insight.focus_entry_ids);
    resetCamera(insight.camera_preset);
    if (insight.id === "peer_synergy") setShowPeerArcs(true);
    else if (insight.id === "overclaim_cluster") setShowExemplarLinks(true);
    else setShowTrajectories(true);
    const firstTarget = insight.focus_entry_ids[0];
    if (firstTarget && mapData?.points.some((p) => p.entry_id === firstTarget)) {
      setSelectedPointId(firstTarget);
    }
  };

  const handleFocusPairIn3D = (pair: PeerPair) => {
    const idA = `student_cur:${pair.student_a.student_id}`;
    const idB = `student_cur:${pair.student_b.student_id}`;
    setSubTab("map");
    setViewScope("classroom");
    setActiveClusterId(`pair:${pair.pair_id}`);
    setHighlightedIds([idA, idB]);
    setShowPeerArcs(true);
    setSelectedPointId(idA);
    resetCamera({ yaw: -24, pitch: 25, zoom: 1.16 });
    window.setTimeout(() => {
      viewportRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
    }, 60);
  };

  const handleRunSearch = async (qOverride?: string) => {
    const q = (qOverride ?? queryText).trim();
    if (!q) return;
    setQueryText(q);
    setSearching(true);
    try {
      const res = await api.searchSemanticPassages(session.id, q, 6);
      setSearchResult(res);
    } finally {
      setSearching(false);
    }
  };

  const selectedPoint: SemanticMapPoint | null = useMemo(() => {
    if (!mapData || !selectedPointId) return null;
    return mapData.points.find((p) => p.entry_id === selectedPointId) || null;
  }, [mapData, selectedPointId]);

  const selectedTrajectory = useMemo(() => {
    if (!mapData || !selectedPoint?.student_id) return null;
    return mapData.trajectories.find((t) => t.student_id === selectedPoint.student_id) || null;
  }, [mapData, selectedPoint]);

  const handleSwapPartner = async (pair: PeerPair, newStudentId: string) => {
    if (!peerData || !mapData) return;
    const targetPt = studentCurrentPoints.find((p) => p.student_id === newStudentId);
    if (!targetPt || !targetPt.student_id) return;

    const updatedPairs = peerData.pairs.map((p) => {
      if (p.pair_id !== pair.pair_id) return p;
      return {
        ...p,
        reason: "교사가 원문을 확인하고 직접 조정한 짝 읽기 조합이에요.",
        student_b: {
          student_id: targetPt.student_id!,
          student_code: targetPt.student_code || targetPt.label,
          label: targetPt.label,
          shared_excerpt: targetPt.excerpt,
          target_place: targetPt.analysis.target_place || "unspecified",
          criterion: targetPt.analysis.criterion || "general",
          attitude_label: targetPt.analysis.attitude_label || "일반 서술",
        },
      };
    });
    await api.savePeerPairs(session.id, updatedPairs);
    setPeerData({ ...peerData, pairs: updatedPairs });
    setSwappingPairId(null);
    onNotify({ message: "짝 조합을 변경했어요", tone: "success" });
  };

  const handleDispatchPair = async (pair: PeerPair) => {
    await api.dispatchPeerPrompt(session.id, {
      pair_id: pair.pair_id,
      student_a_id: pair.student_a.student_id,
      student_b_id: pair.student_b.student_id,
      prompt_message: pair.discussion_prompt,
    });
    onNotify({
      message: `${pair.student_a.label} · ${pair.student_b.label}에게 함께 읽기 질문을 보냈어요`,
      tone: "success",
    });
  };

  if (session.status === "ended") {
    return (
      <div className="robo-card rounded-3xl p-10 text-center space-y-2">
        <div className="text-base font-extrabold text-[#201A24]">
          수업이 끝나 임시 의미 벡터를 지웠어요
        </div>
        <p className="text-xs text-[#6E6070] max-w-xl mx-auto leading-relaxed">
          학생 글 보호 원칙에 따라 수업 종료와 함께 임시 임베딩 벡터를 삭제해요. 초고와 최종 글 비교 및 변화 표는 ‘수업 기록’에서 계속 확인할 수 있어요.
        </p>
      </div>
    );
  }

  const axisLabels =
    coordMode === "discourse"
      ? {
          xPos: "X+ 관찰 사실 · 공개 제안",
          xNeg: "X- 단순 인상",
          yPos: "Y+ 첫 행동 · 절차 명료성",
          yNeg: "Y- 단정 · 순서 모순",
          zPos: "Z+ 다른 의견 · 규칙 조정",
          zNeg: "Z- 단일 입장",
        }
      : {
          xPos: "PC1 (+)",
          xNeg: "PC1 (-)",
          yPos: "PC2 (+)",
          yNeg: "PC2 (-)",
          zPos: "PC3 (+)",
          zNeg: "PC3 (-)",
        };

  return (
    <div className="space-y-5">
      {/* Top Header Row + Sub-Tabs (Matches 03_의미 지도.png) */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-5">
          <h1 className="text-2xl sm:text-[26px] font-extrabold text-[#201A24] tracking-tight">
            의미 지도
          </h1>

          <div className="flex items-center gap-5 border-b border-transparent">
            {(
              [
                { key: "map", label: "3D 지도" },
                { key: "attitude", label: "태도 검색" },
                { key: "peers", label: `짝 추천 (${peerData?.pairs.length ?? 0})` },
              ] as const
            ).map((t) => (
              <button
                key={t.key}
                type="button"
                onClick={() => setSubTab(t.key)}
                className={`pb-1.5 text-sm font-bold border-b-2 transition ${
                  subTab === t.key
                    ? "border-[#C22659] text-[#C22659]"
                    : "border-transparent text-[#6E6070] hover:text-[#201A24]"
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setShowPedagogyGuide((v) => !v)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-white hover:bg-[#FFF0F5] border border-[#EED3DF] text-xs font-bold text-[#4C3F4E] transition"
          >
            <BookOpen className="w-3.5 h-3.5 text-[#C22659]" />
            <span>활용 원리</span>
            {showPedagogyGuide ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
          </button>
          <button
            type="button"
            onClick={loadAll}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-white hover:bg-[#FFF0F5] border border-[#EED3DF] text-xs font-bold text-[#4C3F4E] transition"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin text-[#C22659]" : ""}`} />
            <span>새로고침</span>
          </button>
        </div>
      </div>

      {/* Collapsible 4-Pillar Pedagogical Guide */}
      {showPedagogyGuide && mapData?.pedagogical_framework && (
        <div className="robo-fade robo-card rounded-3xl p-5 space-y-3 bg-gradient-to-r from-[#FFF5F9] via-white to-[#FFF7FA]">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="font-extrabold text-[#201A24] flex items-center gap-1.5">
              <Info className="w-4 h-4 text-[#C22659]" />
              {mapData.similarity_notice ||
                "코사인 유사도는 관련 글을 찾는 값이며 점수가 아닙니다."}
            </span>
            <span className="text-[11px] text-[#6E6070]">
              예시·학생 글 = document · 검색어 = query
            </span>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3">
            {mapData.pedagogical_framework.map((pf) => (
              <div
                key={pf.id}
                className="rounded-2xl bg-white border border-[#F1DCE5] p-3.5 space-y-1.5 text-xs"
              >
                <div className="text-[10.5px] font-bold text-[#C22659]">{pf.theory}</div>
                <div className="font-extrabold text-[#201A24]">{pf.title}</div>
                <p className="text-[11px] text-[#9F1239] bg-[#FFF0F5] rounded-lg px-2 py-1 leading-snug">
                  <b>기존 한계:</b> {pf.problem_without_vector}
                </p>
                <p className="text-[11px] text-[#4C3F4E] leading-snug">
                  <b className="text-[#201A24]">벡터 해법:</b> {pf.how_vector_solves}
                </p>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* SUB-TAB 1: 3D 지도 (Classroom 3D + Personal 3D Switcher) */}
      {subTab === "map" && (
        <div className="robo-fade space-y-5">
          {/* Scope Switcher: 학급 전체 3D vs 개인 3D 궤적 · 전담 AI */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="inline-flex rounded-2xl bg-white border border-[#EFE0E7] p-1 gap-1 shadow-sm">
              <button
                type="button"
                onClick={() => setViewScope("classroom")}
                className={`inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-extrabold transition ${
                  viewScope === "classroom"
                    ? "bg-[#C22659] text-white shadow-sm"
                    : "text-[#6E6070] hover:text-[#201A24]"
                }`}
              >
                <Compass className="w-4 h-4" />
                학급 전체 3D ({studentCurrentPoints.length}명)
              </button>
              <button
                type="button"
                onClick={() => setViewScope("personal")}
                className={`inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-extrabold transition ${
                  viewScope === "personal"
                    ? "bg-[#281926] text-white shadow-sm"
                    : "text-[#6E6070] hover:text-[#201A24]"
                }`}
              >
                <UserCheck className="w-4 h-4 text-[#FFB7C5]" />
                개인 3D 궤적 · 전담 벡터 AI
              </button>
            </div>

            {highlightedIds.length > 0 && viewScope === "classroom" && (
              <button
                type="button"
                onClick={() => {
                  setActiveClusterId(null);
                  setHighlightedIds([]);
                }}
                className="px-3 py-1.5 rounded-xl bg-[#FFE1EC] hover:bg-[#FFD0E1] text-[#C22659] text-xs font-bold"
              >
                강조 해제
              </button>
            )}
          </div>

          {viewScope === "personal" && studentCurrentPoints.length > 0 ? (
            <PersonalVectorSpacePanel
              sessionId={session.id}
              studentPoints={studentCurrentPoints}
              selectedStudentId={personalStudentId || selectedPoint?.student_id || null}
              onChangeStudentId={(sid) => {
                setPersonalStudentId(sid);
                const match = mapData?.points.find(
                  (p) => p.student_id === sid && p.kind === "student_current"
                );
                if (match) setSelectedPointId(match.entry_id);
              }}
              onOpenStudentModal={onSelectStudent}
            />
          ) : (
            <>
              {/* 3D Classroom Deep Plum Map + Right Inspector (7:5 Bento Grid matching 03_의미 지도.png) */}
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-stretch">
                {/* LEFT 8 cols: Deep Plum #281926 3D Map */}
                <div className="lg:col-span-8 robo-card rounded-3xl p-4 sm:p-5 space-y-3">
                  {/* Compact Toolbar: Axis Mode + Presets */}
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="inline-flex rounded-xl bg-[#FFF7FA] border border-[#F1DCE5] p-0.5 text-xs font-bold">
                      <button
                        type="button"
                        onClick={() => setCoordMode("discourse")}
                        className={`px-3 py-1.5 rounded-lg transition ${
                          coordMode === "discourse"
                            ? "bg-white text-[#C22659] shadow-sm"
                            : "text-[#6E6070]"
                        }`}
                      >
                        논증 3축
                      </button>
                      <button
                        type="button"
                        onClick={() => setCoordMode("pca")}
                        className={`px-3 py-1.5 rounded-lg transition ${
                          coordMode === "pca"
                            ? "bg-white text-[#C22659] shadow-sm"
                            : "text-[#6E6070]"
                        }`}
                      >
                        Voyage 3D PCA
                      </button>
                    </div>

                    <div className="flex flex-wrap items-center gap-2 text-xs text-[#4C3F4E]">
                      <label className="inline-flex items-center gap-1 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={showTrajectories}
                          onChange={(e) => setShowTrajectories(e.target.checked)}
                          className="accent-[#C22659]"
                        />
                        <span>수정 궤적</span>
                      </label>
                      <label className="inline-flex items-center gap-1 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={showPeerArcs}
                          onChange={(e) => setShowPeerArcs(e.target.checked)}
                          className="accent-[#10B981]"
                        />
                        <span>추천 짝 아크</span>
                      </label>
                      <label className="inline-flex items-center gap-1 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={showExemplarLinks}
                          onChange={(e) => setShowExemplarLinks(e.target.checked)}
                          className="accent-[#F59E0B]"
                        />
                        <span>예시·반례선</span>
                      </label>
                      <label className="inline-flex items-center gap-1 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={showFloorStems}
                          onChange={(e) => setShowFloorStems(e.target.checked)}
                          className="accent-[#6E6070]"
                        />
                        <span>바닥 기둥</span>
                      </label>
                    </div>
                  </div>

                  {!mapData || mapData.points.length === 0 ? (
                    <div className="h-[445px] rounded-2xl bg-[#FFF7FA] border border-dashed border-[#E8CFD9] flex items-center justify-center text-xs text-[#6E6070]">
                      수업 준비에서 학생 20명을 불러오거나 학생이 필기를 시작하면 3D 의미 지도가 열려요.
                    </div>
                  ) : (
                    <div
                      ref={viewportRef}
                      className="relative rounded-2xl border border-[#452B42] overflow-hidden shadow-inner"
                      style={{
                        background:
                          "radial-gradient(circle at 50% 44%, #3D253B 0%, #281926 60%, #1C101B 100%)",
                      }}
                    >
                      {/* Top-Left Camera Preset Floating Pill (입체 | 정면 | 상단 | 측면 — matches 03_의미 지도.png!) */}
                      <div className="absolute top-3 left-3 z-10 flex flex-wrap items-center gap-1 p-1 rounded-xl bg-[#1C101B]/85 border border-[#5B3B56] backdrop-blur-sm text-[11px] font-bold">
                        {(
                          [
                            { id: "iso", label: "입체", preset: { yaw: -32, pitch: 22, zoom: 1.08 } },
                            { id: "front", label: "정면", preset: { yaw: 0, pitch: 8, zoom: 1.1 } },
                            { id: "top", label: "상단", preset: { yaw: -12, pitch: 66, zoom: 1.12 } },
                            { id: "side", label: "측면", preset: { yaw: -82, pitch: 16, zoom: 1.1 } },
                          ] as const
                        ).map((btn) => (
                          <button
                            key={btn.id}
                            type="button"
                            onClick={() => resetCamera(btn.preset, btn.id)}
                            className={`px-2.5 py-1 rounded-lg transition ${
                              cameraPreset === btn.id
                                ? "bg-[#C22659] text-white"
                                : "text-[#E6CEDC] hover:text-white"
                            }`}
                          >
                            {btn.label}
                          </button>
                        ))}
                      </div>

                      {/* Top-Right Zoom & Reset Controls */}
                      <div className="absolute top-3 right-3 z-10 flex items-center gap-1 p-1 rounded-xl bg-[#1C101B]/85 border border-[#5B3B56] backdrop-blur-sm text-[#F5DCE7]">
                        <button
                          type="button"
                          onClick={() => setAutoRotate((v) => !v)}
                          title="자동 회전 켜기/끄기"
                          className={`p-1.5 rounded-lg transition ${
                            autoRotate ? "bg-[#C22659] text-white" : "hover:bg-white/10"
                          }`}
                        >
                          {autoRotate ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
                        </button>
                        <button
                          type="button"
                          title="확대"
                          onClick={() => setZoom((z) => Math.min(2.4, Number((z * 1.15).toFixed(2))))}
                          className="p-1.5 rounded-lg hover:bg-white/10"
                        >
                          <ZoomIn className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          title="축소"
                          onClick={() => setZoom((z) => Math.max(0.72, Number((z / 1.15).toFixed(2))))}
                          className="p-1.5 rounded-lg hover:bg-white/10"
                        >
                          <ZoomOut className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          title="시점 초기화"
                          onClick={() => resetCamera()}
                          className="p-1.5 rounded-lg hover:bg-white/10"
                        >
                          <RotateCcw className="w-3.5 h-3.5" />
                        </button>
                      </div>

                      <svg
                        viewBox="0 0 760 490"
                        onContextMenu={(e) => e.preventDefault()}
                        onPointerDown={handlePointerDown}
                        onPointerMove={handlePointerMove}
                        onPointerUp={handlePointerUp}
                        onPointerCancel={handlePointerUp}
                        className={`w-full h-[450px] select-none touch-none ${
                          isDragging ? "cursor-grabbing" : "cursor-grab"
                        }`}
                      >
                        <defs>
                          <marker
                            id="robo-traj-leap"
                            viewBox="0 0 10 10"
                            refX="8"
                            refY="5"
                            markerWidth="6"
                            markerHeight="6"
                            orient="auto-start-reverse"
                          >
                            <path d="M 0 1 L 10 5 L 0 9 z" fill="#34D399" />
                          </marker>
                          <marker
                            id="robo-traj-surface"
                            viewBox="0 0 10 10"
                            refX="8"
                            refY="5"
                            markerWidth="6"
                            markerHeight="6"
                            orient="auto-start-reverse"
                          >
                            <path d="M 0 1 L 10 5 L 0 9 z" fill="#FB7185" />
                          </marker>
                          <radialGradient id="robo-sphere-glow" cx="35%" cy="30%" r="65%">
                            <stop offset="0%" stopColor="#FFFFFF" stopOpacity="0.65" />
                            <stop offset="100%" stopColor="#FFFFFF" stopOpacity="0" />
                          </radialGradient>
                        </defs>

                        {/* 3D Floor Grid */}
                        <g opacity={0.45}>
                          {GRID_TICKS.map((t, i) => {
                            const a1 = project3D(t, FLOOR_Y, -0.95);
                            const a2 = project3D(t, FLOOR_Y, 0.95);
                            const b1 = project3D(-0.95, FLOOR_Y, t);
                            const b2 = project3D(0.95, FLOOR_Y, t);
                            const isCenter = Math.abs(t) < 0.01;
                            return (
                              <g key={i}>
                                <line
                                  x1={a1.sx}
                                  y1={a1.sy}
                                  x2={a2.sx}
                                  y2={a2.sy}
                                  stroke={isCenter ? "#C22659" : "#563552"}
                                  strokeWidth={isCenter ? 1.3 : 0.9}
                                />
                                <line
                                  x1={b1.sx}
                                  y1={b1.sy}
                                  x2={b2.sx}
                                  y2={b2.sy}
                                  stroke={isCenter ? "#FFB7C5" : "#563552"}
                                  strokeWidth={isCenter ? 1.3 : 0.9}
                                />
                              </g>
                            );
                          })}
                        </g>

                        {/* Bounding Cube Pillars */}
                        <g opacity={0.22}>
                          {[
                            [-0.95, -0.95],
                            [0.95, -0.95],
                            [-0.95, 0.95],
                            [0.95, 0.95],
                          ].map(([cx, cz], idx) => {
                            const bot = project3D(cx, FLOOR_Y, cz);
                            const top = project3D(cx, 0.95, cz);
                            return (
                              <line
                                key={idx}
                                x1={bot.sx}
                                y1={bot.sy}
                                x2={top.sx}
                                y2={top.sy}
                                stroke="#B78AAE"
                                strokeDasharray="3 4"
                              />
                            );
                          })}
                        </g>

                        {/* 3 Semantic Axes */}
                        {(() => {
                          const xNeg = project3D(-1.02, 0, 0);
                          const xPos = project3D(1.02, 0, 0);
                          const yNeg = project3D(0, FLOOR_Y, 0);
                          const yPos = project3D(0, 1.02, 0);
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
                                strokeWidth={1.6}
                                strokeDasharray="5 3"
                                opacity={0.75}
                              />
                              <text
                                x={xPos.sx}
                                y={xPos.sy - 6}
                                textAnchor="middle"
                                className="fill-[#FFB7C5] text-[10px] font-bold pointer-events-none"
                              >
                                {axisLabels.xPos}
                              </text>
                              <text
                                x={xNeg.sx}
                                y={xNeg.sy - 6}
                                textAnchor="middle"
                                className="fill-[#C4A8BE] text-[9.5px] pointer-events-none"
                              >
                                {axisLabels.xNeg}
                              </text>

                              <line
                                x1={yNeg.sx}
                                y1={yNeg.sy}
                                x2={yPos.sx}
                                y2={yPos.sy}
                                stroke="#6EE7B7"
                                strokeWidth={1.6}
                                strokeDasharray="5 3"
                                opacity={0.75}
                              />
                              <text
                                x={yPos.sx}
                                y={yPos.sy - 8}
                                textAnchor="middle"
                                className="fill-[#6EE7B7] text-[10px] font-bold pointer-events-none"
                              >
                                {axisLabels.yPos}
                              </text>

                              <line
                                x1={zNeg.sx}
                                y1={zNeg.sy}
                                x2={zPos.sx}
                                y2={zPos.sy}
                                stroke="#93C5FD"
                                strokeWidth={1.6}
                                strokeDasharray="5 3"
                                opacity={0.75}
                              />
                              <text
                                x={zPos.sx}
                                y={zPos.sy + 13}
                                textAnchor="middle"
                                className="fill-[#93C5FD] text-[10px] font-bold pointer-events-none"
                              >
                                {axisLabels.zPos}
                              </text>
                            </g>
                          );
                        })()}

                        {/* Nearest Exemplar Links */}
                        {showExemplarLinks &&
                          mapData.nearest_links.map((lnk, idx) => {
                            const pFrom = projectedByEntryId.get(lnk.from_id);
                            const pTo = projectedByEntryId.get(lnk.to_id);
                            if (!pFrom || !pTo) return null;
                            const isFocused =
                              selectedPointId === lnk.from_id ||
                              selectedPointId === lnk.to_id ||
                              (highlightedIds.includes(lnk.from_id) &&
                                highlightedIds.includes(lnk.to_id));
                            const stroke =
                              lnk.exemplar_kind === "counter_example"
                                ? isFocused
                                  ? "#FBBF24"
                                  : "#B45309"
                                : isFocused
                                ? "#34D399"
                                : "#065F46";
                            return (
                              <line
                                key={idx}
                                x1={pFrom.proj.sx}
                                y1={pFrom.proj.sy}
                                x2={pTo.proj.sx}
                                y2={pTo.proj.sy}
                                stroke={stroke}
                                strokeWidth={isFocused ? 2 : 1.1}
                                strokeDasharray="4 3"
                                opacity={isFocused ? 0.95 : 0.45}
                              />
                            );
                          })}

                        {/* Peer Pair 3D Curved Arcs */}
                        {showPeerArcs &&
                          (mapData.peer_links || []).map((pl) => {
                            const pA = projectedByEntryId.get(pl.from_id);
                            const pB = projectedByEntryId.get(pl.to_id);
                            if (!pA || !pB) return null;
                            const midW = project3D(
                              (pA.wx + pB.wx) / 2,
                              Math.min(0.96, Math.max(pA.wy, pB.wy) + 0.28),
                              (pA.wz + pB.wz) / 2
                            );
                            const isFocused =
                              selectedPointId === pl.from_id ||
                              selectedPointId === pl.to_id ||
                              (highlightedIds.includes(pl.from_id) &&
                                highlightedIds.includes(pl.to_id));
                            return (
                              <path
                                key={pl.pair_id}
                                d={`M ${pA.proj.sx} ${pA.proj.sy} Q ${midW.sx} ${midW.sy} ${pB.proj.sx} ${pB.proj.sy}`}
                                fill="none"
                                stroke={isFocused ? "#FFB7C5" : "#F472B6"}
                                strokeWidth={isFocused ? 2.4 : 1.3}
                                strokeDasharray={isFocused ? undefined : "5 4"}
                                opacity={
                                  highlightedIds.length > 0 && !isFocused
                                    ? 0.14
                                    : isFocused
                                    ? 0.95
                                    : 0.55
                                }
                              />
                            );
                          })}

                        {/* 3D Revision Trajectories */}
                        {showTrajectories &&
                          mapData.trajectories.map((tr) => {
                            const fromArr = coordMode === "pca" ? tr.from_pca : tr.from_discourse;
                            const toArr = coordMode === "pca" ? tr.to_pca : tr.to_discourse;
                            const p1 = project3D(fromArr[0] ?? 0, fromArr[1] ?? 0, fromArr[2] ?? 0);
                            const p2 = project3D(toArr[0] ?? 0, toArr[1] ?? 0, toArr[2] ?? 0);
                            if (Math.hypot(p2.sx - p1.sx, p2.sy - p1.sy) < 3) return null;

                            const entryId = `student_cur:${tr.student_id}`;
                            const isFocused =
                              selectedPoint?.student_id === tr.student_id ||
                              highlightedIds.includes(entryId);
                            const isSurface = tr.revision_type === "surface_edit";
                            const dimmed = highlightedIds.length > 0 && !isFocused;

                            return (
                              <g key={tr.student_id} opacity={dimmed ? 0.15 : isFocused ? 1 : 0.65}>
                                <circle
                                  cx={p1.sx}
                                  cy={p1.sy}
                                  r={3.5 * Math.max(0.8, p1.scale * 0.85)}
                                  fill="#1C101B"
                                  stroke={isSurface ? "#FB7185" : "#34D399"}
                                  strokeWidth={1.6}
                                />
                                <line
                                  x1={p1.sx}
                                  y1={p1.sy}
                                  x2={p2.sx}
                                  y2={p2.sy}
                                  stroke={isSurface ? "#FB7185" : "#34D399"}
                                  strokeWidth={isFocused ? 2.5 : 1.6}
                                  strokeDasharray={isSurface ? "3 2" : undefined}
                                  markerEnd={
                                    isSurface ? "url(#robo-traj-surface)" : "url(#robo-traj-leap)"
                                  }
                                />
                              </g>
                            );
                          })}

                        {/* Layer 1: Depth-Sorted 3D Nodes */}
                        {projectedScene.map((item) => {
                          const { pt, proj, floorProj } = item;
                          const isSelected = pt.entry_id === selectedPointId;
                          const isHighlighted = highlightedIds.includes(pt.entry_id);
                          const isDimmed =
                            highlightedIds.length > 0 && !isHighlighted && !isSelected;

                          const baseColor =
                            pt.kind === "exemplar"
                              ? "#10B981"
                              : pt.kind === "counter_example"
                              ? "#F59E0B"
                              : pt.triage_group === "interview"
                              ? "#F59E0B"
                              : pt.triage_group === "recheck"
                              ? "#60A5FA"
                              : pt.triage_group === "sync_wait"
                              ? "#94A3B8"
                              : "#FFB7C5";

                          const radius =
                            (isSelected ? 9.5 : isHighlighted ? 8.5 : 7) *
                            Math.max(0.78, Math.min(1.32, proj.scale * 0.92));

                          return (
                            <g
                              key={pt.entry_id}
                              opacity={isDimmed ? 0.2 : 1}
                              onClick={(e) => {
                                e.stopPropagation();
                                if (suppressClickRef.current) return;
                                setSelectedPointId(pt.entry_id);
                              }}
                              className="cursor-pointer"
                            >
                              {showFloorStems && (
                                <>
                                  <ellipse
                                    cx={floorProj.sx}
                                    cy={floorProj.sy}
                                    rx={3.8}
                                    ry={1.9}
                                    fill={baseColor}
                                    opacity={0.35}
                                  />
                                  <line
                                    x1={floorProj.sx}
                                    y1={floorProj.sy}
                                    x2={proj.sx}
                                    y2={proj.sy}
                                    stroke={baseColor}
                                    strokeWidth={isSelected || isHighlighted ? 1.3 : 0.8}
                                    strokeDasharray="2 3"
                                    opacity={isSelected || isHighlighted ? 0.65 : 0.32}
                                  />
                                </>
                              )}

                              {(isSelected || isHighlighted) && (
                                <circle
                                  cx={proj.sx}
                                  cy={proj.sy}
                                  r={radius + 6}
                                  fill="none"
                                  stroke={isSelected ? "#FFFFFF" : baseColor}
                                  strokeWidth={isSelected ? 2 : 1.6}
                                  opacity={0.9}
                                />
                              )}

                              {pt.kind === "exemplar" || pt.kind === "counter_example" ? (
                                <rect
                                  x={proj.sx - radius}
                                  y={proj.sy - radius}
                                  width={radius * 2}
                                  height={radius * 2}
                                  rx={3}
                                  transform={`rotate(45 ${proj.sx} ${proj.sy})`}
                                  fill={baseColor}
                                  stroke="#FFFFFF"
                                  strokeWidth={isSelected ? 2.4 : 1.5}
                                />
                              ) : (
                                <>
                                  <circle
                                    cx={proj.sx}
                                    cy={proj.sy}
                                    r={radius}
                                    fill={baseColor}
                                    stroke="#FFFFFF"
                                    strokeWidth={isSelected ? 2.4 : 1.4}
                                  />
                                  <circle
                                    cx={proj.sx}
                                    cy={proj.sy}
                                    r={radius}
                                    fill="url(#robo-sphere-glow)"
                                  />
                                </>
                              )}
                            </g>
                          );
                        })}

                        {/* Layer 2: Non-Overlapping Pill Labels */}
                        {projectedScene.map((item) => {
                          const { pt, proj, shortText, lx, ly } = item;
                          const isSelected = pt.entry_id === selectedPointId;
                          const isHighlighted = highlightedIds.includes(pt.entry_id);
                          const isDimmed =
                            highlightedIds.length > 0 && !isHighlighted && !isSelected;

                          const baseColor =
                            pt.kind === "exemplar"
                              ? "#10B981"
                              : pt.kind === "counter_example"
                              ? "#F59E0B"
                              : pt.triage_group === "interview"
                              ? "#F59E0B"
                              : pt.triage_group === "recheck"
                              ? "#60A5FA"
                              : "#C22659";

                          const radius =
                            (isSelected ? 9.5 : isHighlighted ? 8.5 : 7) *
                            Math.max(0.78, Math.min(1.32, proj.scale * 0.92));
                          const labelDist = Math.hypot(lx - proj.sx, ly - proj.sy);
                          const pillW = Math.max(34, shortText.length * 6.8 + 14);

                          return (
                            <g
                              key={`lbl:${pt.entry_id}`}
                              opacity={isDimmed ? 0.22 : 1}
                              onClick={(e) => {
                                e.stopPropagation();
                                if (suppressClickRef.current) return;
                                setSelectedPointId(pt.entry_id);
                              }}
                              className="cursor-pointer"
                            >
                              {labelDist > 19 && (
                                <line
                                  x1={proj.sx}
                                  y1={proj.sy - radius}
                                  x2={lx}
                                  y2={ly + 7}
                                  stroke="#C4A8BE"
                                  strokeWidth={0.95}
                                  opacity={0.7}
                                />
                              )}
                              <g transform={`translate(${lx}, ${ly})`}>
                                <rect
                                  x={-pillW / 2}
                                  y={-8.5}
                                  width={pillW}
                                  height={16.5}
                                  rx={8}
                                  fill={isSelected ? "#FFFFFF" : "#1C101B"}
                                  fillOpacity={isSelected ? 0.99 : 0.88}
                                  stroke={isSelected ? baseColor : "#6B4666"}
                                  strokeWidth={isSelected ? 1.8 : 0.9}
                                />
                                <text
                                  x={0}
                                  y={3.2}
                                  textAnchor="middle"
                                  className={`text-[9.5px] pointer-events-none ${
                                    isSelected
                                      ? "fill-[#201A24] font-extrabold"
                                      : pt.kind === "exemplar"
                                      ? "fill-[#6EE7B7] font-semibold"
                                      : pt.kind === "counter_example"
                                      ? "fill-[#FCD34D] font-semibold"
                                      : "fill-[#FFF7FA] font-semibold"
                                  }`}
                                >
                                  {shortText}
                                </text>
                              </g>
                            </g>
                          );
                        })}
                      </svg>

                      {/* Legend Strip */}
                      <div className="px-4 py-2.5 bg-[#1C101B]/95 border-t border-[#452B42] flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#E6CEDC]">
                        <div className="flex flex-wrap items-center gap-3">
                          <span className="inline-flex items-center gap-1.5">
                            <span className="w-2.5 h-2.5 rounded-full bg-[#F59E0B]" /> 지금 면담
                          </span>
                          <span className="inline-flex items-center gap-1.5">
                            <span className="w-2.5 h-2.5 rounded-full bg-[#60A5FA]" /> 구절 재확인
                          </span>
                          <span className="inline-flex items-center gap-1.5">
                            <span className="w-2.5 h-2.5 rounded-full bg-[#FFB7C5]" /> 쓰기 계속
                          </span>
                          <span className="inline-flex items-center gap-1.5">
                            <span className="w-2.5 h-2.5 rotate-45 bg-[#10B981] inline-block" /> 예시
                          </span>
                          <span className="inline-flex items-center gap-1.5">
                            <span className="w-2.5 h-2.5 rotate-45 bg-[#F59E0B] inline-block" /> 반례
                          </span>
                        </div>
                        <span className="text-[10.5px] text-[#B99BB3]">
                          드래그 회전 · Shift+드래그 이동 · 휠 확대/축소
                        </span>
                      </div>
                    </div>
                  )}
                </div>

                {/* RIGHT 4 cols: Selected Node Inspector Card (Matches 03_의미 지도.png) */}
                <div className="lg:col-span-4 robo-card rounded-3xl p-5 flex flex-col justify-between gap-4">
                  {selectedPoint ? (
                    <div className="space-y-3.5">
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <span className="text-[11px] font-bold text-[#C22659]">
                            {selectedPoint.kind === "exemplar"
                              ? "교사 예시 기준점"
                              : selectedPoint.kind === "counter_example"
                              ? "교사 반례 기준점"
                              : selectedPoint.focus_dimension || "학생 글 3D 진단"}
                          </span>
                          <h2 className="text-lg font-extrabold text-[#201A24] mt-0.5">
                            {selectedPoint.label}
                          </h2>
                        </div>
                        <div className="flex flex-col items-end gap-1">
                          {selectedPoint.analysis.attitude_label && (
                            <span
                              className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold border ${
                                ATTITUDE_BADGE[selectedPoint.analysis.attitude || ""] ||
                                "bg-[#FFF0F5] text-[#C22659] border-[#F6D3E1]"
                              }`}
                            >
                              {selectedPoint.analysis.attitude_label}
                            </span>
                          )}
                          {selectedPoint.revision_badge && (
                            <span
                              className={`px-2 py-0.5 rounded-lg text-[10.5px] font-bold border ${
                                REVISION_BADGE_STYLE[selectedPoint.revision_type || ""] ||
                                "bg-[#F4EEF2] text-[#5F5563] border-[#E4D5DF]"
                              }`}
                            >
                              {selectedPoint.revision_badge}
                            </span>
                          )}
                        </div>
                      </div>

                      {selectedPoint.ai_vector_insight && (
                        <div className="rounded-2xl bg-[#FFF3F7] border border-[#F6D3E1] p-3.5 space-y-2 text-xs">
                          <div className="flex items-center gap-1.5 text-[11px] font-extrabold text-[#C22659]">
                            <BrainCircuit className="w-3.5 h-3.5 shrink-0" />
                            AI 벡터 해석
                          </div>
                          <p className="text-[#201A24] leading-relaxed font-medium">
                            {selectedPoint.ai_vector_insight}
                          </p>
                          {selectedPoint.nearest_anchor && (
                            <div className="pt-1.5 border-t border-[#F4D9E5] flex items-center justify-between gap-2 text-[11px]">
                              <span className="text-[#6E6070] truncate">
                                가까운 기준: {selectedPoint.nearest_anchor.label}
                              </span>
                              <span className="shrink-0 px-2 py-0.5 rounded-md bg-white border border-[#F1DCE5] font-mono font-bold text-[#C22659]">
                                {selectedPoint.nearest_anchor.cosine_similarity.toFixed(2)}
                              </span>
                            </div>
                          )}
                        </div>
                      )}

                      {selectedTrajectory ? (
                        <div className="rounded-2xl bg-[#FFF7FA] border border-[#F1DCE5] p-3.5 space-y-1.5 text-xs">
                          <div className="flex items-center justify-between text-[11px] font-bold text-[#6E6070]">
                            <span>초고 → 고친 글 이동</span>
                            <span className="font-mono text-[#C22659]">
                              Δ {selectedTrajectory.semantic_shift.toFixed(2)}
                            </span>
                          </div>
                          <div className="text-[#8C7C8C] line-through">
                            {selectedTrajectory.initial_excerpt}
                          </div>
                          <div className="text-[#201A24] font-semibold leading-relaxed">
                            {selectedTrajectory.current_excerpt}
                          </div>
                        </div>
                      ) : (
                        <div className="rounded-2xl bg-[#FFF7FA] border border-[#F1DCE5] p-3.5 text-xs text-[#201A24] leading-relaxed">
                          {selectedPoint.excerpt}
                        </div>
                      )}

                      {/* 3D Axis Bars */}
                      <div className="space-y-2 pt-0.5">
                        {[
                          {
                            label: "X축 · 관찰 사실 · 공개 제안",
                            val: selectedPoint.analysis.specificity_score ?? 0.4,
                            bar: "bg-[#C22659]",
                          },
                          {
                            label: "Y축 · 첫 행동 · 절차 명료성",
                            val: selectedPoint.analysis.openness_score ?? 0.5,
                            bar: "bg-[#10B981]",
                          },
                          {
                            label: "Z축 · 다른 의견 · 규칙 조정",
                            val: selectedPoint.analysis.comparison_score ?? 0.4,
                            bar: "bg-[#3B82F6]",
                          },
                        ].map((ax) => (
                          <div key={ax.label} className="space-y-1">
                            <div className="flex justify-between text-[11px]">
                              <span className="font-semibold text-[#6E6070]">{ax.label}</span>
                              <span className="font-mono font-bold text-[#201A24]">
                                {Math.round(ax.val * 100)}%
                              </span>
                            </div>
                            <div className="h-1.5 rounded-full bg-[#F5E6ED] overflow-hidden">
                              <div
                                className={`h-full rounded-full ${ax.bar}`}
                                style={{ width: `${Math.round(ax.val * 100)}%` }}
                              />
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  ) : (
                    <div className="text-xs text-[#8C7C8C] py-12 text-center">
                      3D 공간의 학생 노드를 누르면 상세 분석이 나타나요.
                    </div>
                  )}

                  {selectedPoint?.student_id && (
                    <div className="space-y-2 pt-2 border-t border-[#F4E6EC]">
                      <button
                        type="button"
                        onClick={() => onSelectStudent(selectedPoint.student_id!)}
                        className="w-full inline-flex items-center justify-center gap-1.5 rounded-2xl bg-[#C22659] hover:bg-[#A91E4B] text-white py-3 text-xs sm:text-[13.5px] font-bold shadow-sm transition"
                      >
                        <span>학생 면담 · 상세 열기</span>
                        <ArrowUpRight className="w-4 h-4" />
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setPersonalStudentId(selectedPoint.student_id!);
                          setViewScope("personal");
                        }}
                        className="w-full inline-flex items-center justify-center gap-1.5 rounded-2xl bg-[#FFF0F5] hover:bg-[#FFE1EC] text-[#C22659] py-2.5 text-xs font-bold transition"
                      >
                        <UserCheck className="w-3.5 h-3.5" />
                        <span>{selectedPoint.student_code} 개인 3D 궤적 · 전담 AI 보기</span>
                      </button>
                    </div>
                  )}
                </div>
              </div>

              {/* 4 Clickable AI Cluster Insight Cards */}
              {mapData?.ai_cluster_insights && mapData.ai_cluster_insights.length > 0 && (
                <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3">
                  {mapData.ai_cluster_insights.map((ins) => {
                    const isActive = activeClusterId === ins.id;
                    return (
                      <button
                        key={ins.id}
                        type="button"
                        onClick={() => handleSelectClusterInsight(ins)}
                        className={`text-left rounded-2xl p-4 border transition flex flex-col justify-between gap-2 ${
                          isActive
                            ? "bg-[#C22659] text-white border-[#C22659] shadow-md"
                            : "bg-white hover:bg-[#FFF5F9] text-[#201A24] border-[#F1DCE5]"
                        }`}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <span className="text-xs font-extrabold leading-snug">{ins.title}</span>
                          <span
                            className={`shrink-0 px-2 py-0.5 rounded-full text-[10.5px] font-bold ${
                              isActive
                                ? "bg-white/20 text-white"
                                : "bg-[#FFE1EC] text-[#C22659]"
                            }`}
                          >
                            {ins.id === "peer_synergy" ? `${ins.count}쌍` : `${ins.count}명`}
                          </span>
                        </div>
                        <p
                          className={`text-[11.5px] leading-relaxed ${
                            isActive ? "text-[#FFE7EF]" : "text-[#6E6070]"
                          }`}
                        >
                          {ins.summary}
                        </p>
                      </button>
                    );
                  })}
                </div>
              )}

              {/* Bottom Recommended Peer Strip (Matches 03_의미 지도.png!) */}
              {peerData && peerData.pairs.length > 0 && (
                <div className="robo-card rounded-3xl px-5 py-4 flex flex-wrap items-center justify-between gap-3">
                  <div className="flex flex-wrap items-center gap-3">
                    <span className="text-sm font-extrabold text-[#201A24]">추천 짝</span>
                    {peerData.pairs.slice(0, 3).map((pair) => (
                      <button
                        key={pair.pair_id}
                        type="button"
                        onClick={() => handleFocusPairIn3D(pair)}
                        className="inline-flex items-center gap-2 px-3.5 py-2 rounded-2xl bg-[#FFF5F9] hover:bg-[#FFE1EC] border border-[#F4D6E3] text-xs font-bold text-[#201A24] transition"
                      >
                        <span className="text-[#C22659]">
                          {pair.student_a.label} ↔ {pair.student_b.label}
                        </span>
                        <span className="text-[#6E6070] font-medium hidden sm:inline">
                          {pair.reason.slice(0, 26)}...
                        </span>
                      </button>
                    ))}
                  </div>
                  <button
                    type="button"
                    onClick={() => setSubTab("peers")}
                    className="inline-flex items-center gap-1 text-xs font-extrabold text-[#C22659] hover:underline"
                  >
                    <span>짝 추천 전체 보기</span>
                    <ChevronRight className="w-4 h-4" />
                  </button>
                </div>
              )}
            </>
          )}
        </div>
      )}

      {/* SUB-TAB 2: 태도 검색 */}
      {subTab === "attitude" && (
        <div className="robo-fade robo-card rounded-3xl p-6 space-y-4">
          <div>
            <h2 className="text-base font-extrabold text-[#201A24] flex items-center gap-2">
              <Search className="w-4 h-4 text-[#C22659]" />
              비슷한 문장에서도 글쓴이의 태도 읽기
            </h2>
            <p className="text-xs text-[#6E6070] mt-1">
              같은 대상을 말하는 문장들을 벡터 유사도로 모아, 문장 끝 어미(‘들어간다’ vs ‘들어갈지는 확인해야 한다’)에 따른 독자 인상을 비교해요.
            </p>
          </div>

          <div className="flex flex-wrap gap-1.5">
            {PRESET_QUERIES.map((pq) => (
              <button
                key={pq.label}
                type="button"
                onClick={() => handleRunSearch(pq.query)}
                className={`px-3 py-1.5 rounded-full text-xs font-bold border transition ${
                  queryText === pq.query
                    ? "bg-[#C22659] text-white border-[#C22659]"
                    : "bg-[#FFF7FA] text-[#4C3F4E] border-[#EFE0E7] hover:bg-[#FFE1EC] hover:text-[#C22659]"
                }`}
              >
                {pq.label}
              </button>
            ))}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              handleRunSearch();
            }}
            className="flex gap-2"
          >
            <input
              value={queryText}
              onChange={(e) => setQueryText(e.target.value)}
              placeholder="비교할 구절이나 표현을 입력하세요..."
              className="flex-1 rounded-2xl border border-[#E8CFD9] px-4 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-[#C22659]"
            />
            <button
              type="submit"
              disabled={searching}
              className="rounded-2xl bg-[#C22659] hover:bg-[#A91E4B] text-white px-5 py-2.5 text-xs sm:text-sm font-bold transition disabled:opacity-50"
            >
              구절 찾기
            </button>
          </form>

          {searchResult && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {searchResult.matches.map((m) => (
                <div
                  key={m.entry_id}
                  onClick={() => {
                    if (mapData?.points.some((p) => p.entry_id === m.entry_id)) {
                      setSelectedPointId(m.entry_id);
                    }
                    if (m.student_id) onSelectStudent(m.student_id);
                  }}
                  className={`rounded-2xl border border-[#EFE0E7] p-4 text-xs space-y-2 transition ${
                    m.student_id
                      ? "cursor-pointer hover:border-[#C22659] bg-white"
                      : "bg-[#FFF7FA]"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-extrabold text-[#201A24] text-sm">{m.label}</span>
                      {m.analysis.attitude_label && (
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10.5px] font-bold border ${
                            ATTITUDE_BADGE[m.analysis.attitude || ""] ||
                            "bg-[#FFF0F5] text-[#C22659] border-[#F6D3E1]"
                          }`}
                        >
                          {m.analysis.attitude_label}
                        </span>
                      )}
                    </div>
                    <span className="text-[11px] font-mono text-[#6E6070]">
                      관련도 {m.cosine_similarity.toFixed(2)}
                    </span>
                  </div>
                  <p className="text-[13.5px] text-[#201A24] leading-relaxed font-semibold">
                    {m.excerpt}
                  </p>
                  <p className="text-[11.5px] text-[#4C3F4E] bg-[#FFF3F7] px-3 py-2 rounded-xl">
                    {m.note || m.analysis.reader_perception}
                  </p>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* SUB-TAB 3: 짝 추천 */}
      {subTab === "peers" && (
        <div className="robo-fade robo-card rounded-3xl p-6 space-y-4">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h2 className="text-base font-extrabold text-[#201A24] flex items-center gap-2">
                <Users className="w-4 h-4 text-[#C22659]" />
                AI 짝 추천 — 같은 쟁점, 다른 기준
              </h2>
              <p className="text-xs text-[#6E6070] mt-1">
                공개 동의한 학생 글 중 쟁점은 가깝고 선택 기준이나 어미가 갈리는 두 글을 추천해요. 교사가 원문을 보고 짝을 바꿀 수 있어요.
              </p>
            </div>
            {peerData && (
              <span className="px-3 py-1 rounded-full bg-[#E6F9F2] text-[#0A7B56] text-xs font-bold">
                공개 동의 {peerData.consented_students} / {peerData.total_students}명
              </span>
            )}
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {(!peerData || peerData.pairs.length === 0) && (
              <div className="col-span-full text-xs text-[#8C7C8C] py-10 text-center">
                공개 동의한 학생 글이 2편 이상 모이면 상호 읽기 짝을 추천해요.
              </div>
            )}
            {peerData?.pairs.map((pair) => (
              <div
                key={pair.pair_id}
                className="rounded-3xl border border-[#F1DCE5] p-5 space-y-3 bg-[#FFFBFD]"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 text-sm font-extrabold text-[#201A24]">
                    <Sparkles className="w-4 h-4 text-[#C22659]" />
                    {pair.student_a.label} ↔ {pair.student_b.label}
                  </span>
                  <div className="flex items-center gap-3">
                    <button
                      type="button"
                      onClick={() => handleFocusPairIn3D(pair)}
                      className="inline-flex items-center gap-1 text-xs font-bold text-[#C22659] hover:underline"
                    >
                      <Eye className="w-3.5 h-3.5" /> 3D 위치 보기
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        setSwappingPairId(swappingPairId === pair.pair_id ? null : pair.pair_id)
                      }
                      className="inline-flex items-center gap-1 text-xs font-bold text-[#6E6070] hover:text-[#201A24]"
                    >
                      <ArrowLeftRight className="w-3.5 h-3.5" /> 짝 바꾸기
                    </button>
                  </div>
                </div>

                <div className="text-xs font-semibold text-[#0A7B56] bg-[#E6F9F2] border border-[#BFEAD8] rounded-xl px-3 py-2">
                  {pair.reason} (관련도 {pair.cosine_similarity.toFixed(2)})
                </div>

                {swappingPairId === pair.pair_id && (
                  <div className="flex items-center gap-2 text-xs bg-white p-2.5 rounded-xl border border-[#E8CFD9]">
                    <span className="text-[#6E6070] shrink-0 font-bold">
                      {pair.student_a.label}의 새 짝:
                    </span>
                    <select
                      defaultValue={pair.student_b.student_id}
                      onChange={(e) => handleSwapPartner(pair, e.target.value)}
                      className="flex-1 rounded-lg border border-[#E8CFD9] px-2 py-1 text-xs bg-white"
                    >
                      {studentCurrentPoints
                        .filter((sp) => sp.student_id !== pair.student_a.student_id)
                        .map((sp) => (
                          <option key={sp.student_id!} value={sp.student_id!}>
                            {sp.label} — {sp.excerpt.slice(0, 26)}...
                          </option>
                        ))}
                    </select>
                  </div>
                )}

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-xs">
                  <button
                    type="button"
                    onClick={() => onSelectStudent(pair.student_a.student_id)}
                    className="text-left bg-white rounded-2xl border border-[#EFE0E7] hover:border-[#C22659] p-3 transition"
                  >
                    <div className="font-extrabold text-[#201A24] mb-1">{pair.student_a.label}</div>
                    <p className="text-[#4C3F4E] leading-relaxed line-clamp-3">
                      {pair.student_a.shared_excerpt}
                    </p>
                  </button>
                  <button
                    type="button"
                    onClick={() => onSelectStudent(pair.student_b.student_id)}
                    className="text-left bg-white rounded-2xl border border-[#EFE0E7] hover:border-[#C22659] p-3 transition"
                  >
                    <div className="font-extrabold text-[#201A24] mb-1">{pair.student_b.label}</div>
                    <p className="text-[#4C3F4E] leading-relaxed line-clamp-3">
                      {pair.student_b.shared_excerpt}
                    </p>
                  </button>
                </div>

                <div className="flex items-center justify-between gap-3 pt-1">
                  <p className="text-xs text-[#6E6070] flex-1">{pair.discussion_prompt}</p>
                  <button
                    type="button"
                    onClick={() => handleDispatchPair(pair)}
                    className="shrink-0 inline-flex items-center gap-1.5 rounded-xl bg-[#C22659] hover:bg-[#A91E4B] text-white px-3.5 py-2 text-xs font-bold shadow-sm transition"
                  >
                    <Send className="w-3.5 h-3.5" /> 함께 읽기 전송
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
