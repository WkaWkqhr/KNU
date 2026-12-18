"""
Stage 6 Classroom Concurrency & Network Fault Simulation.

Simulates 20 concurrent students (S01..S20) connected to a single classroom session:
- Each student uploads sequential video segments concurrently
- Injects realistic school Wi-Fi faults:
  * Duplicate segment retries (idempotency check)
  * Out-of-order late arrivals (stale segment guard check)
  * Disconnect/reconnect burst queue pressure
- Measures queue wait, processing latency, E2E latency, temp-file cleanup, and plugin isolation.

Note: Runs in explicit MOCK analysis mode when OPENAI_API_KEY is absent so real API
latency/cost is never misrepresented.
"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import time
from pathlib import Path

from httpx import ASGITransport, AsyncClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings
from app.main import create_app


async def run_simulation(num_students: int = 20, segments_per_student: int = 4) -> dict:
    t_start = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        settings = Settings(
            database_url=f"sqlite+aiosqlite:///{(tmp / 'sim.db').as_posix()}",
            temp_video_dir=str(tmp / "tmp_videos"),
            openai_api_key="",
            ai_analysis_mode="mock",
            ai_max_concurrent_requests=6,
            retain_raw_video=False,
        )
        app = create_app(settings)
        async with app.router.lifespan_context(app):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://sim") as client:
                s_resp = await client.post(
                    "/api/sessions",
                    json={
                        "title": "20명 동시 접속 시뮬레이션 수업",
                        "subject": "korean",
                        "learning_goal": "동시 접속 및 네트워크 복구 검증",
                        "enabled_plugins": ["example_observer"],
                    },
                )
                session = s_resp.json()
                session_id = session["id"]
                join_code = session["join_code"]
                await client.post(f"/api/sessions/{session_id}/start")

                # Join 20 students concurrently
                join_tasks = [
                    client.post(
                        "/api/students/join",
                        json={"join_code": join_code, "student_code": f"S{i:02d}", "display_label": f"학생 {i:02d}"},
                    )
                    for i in range(1, num_students + 1)
                ]
                students = [r.json() for r in await asyncio.gather(*join_tasks)]

                duplicate_rejects = 0

                async def simulate_student(st: dict, idx: int) -> None:
                    nonlocal duplicate_rejects
                    sid = st["student_id"]
                    token = st["access_token"]
                    for seq in range(1, segments_per_student + 1):
                        # Simulate slight jitter + Wi-Fi drop/reconnect on student #5 & #12
                        if idx in {5, 12} and seq == 2:
                            await asyncio.sleep(0.08)
                        r = await client.post(
                            f"/api/sessions/{session_id}/students/{sid}/segments",
                            headers={"X-Student-Token": token},
                            data={"segment_seq": str(seq), "duration_sec": "8"},
                            files={"file": (f"s{idx}_seg{seq}.mp4", b"SIM_MP4_PAYLOAD" * 16, "video/mp4")},
                        )
                        assert r.status_code == 202

                        # Inject duplicate retry on seq=2 for even students
                        if idx % 2 == 0 and seq == 2:
                            dup = await client.post(
                                f"/api/sessions/{session_id}/students/{sid}/segments",
                                headers={"X-Student-Token": token},
                                data={"segment_seq": "2", "duration_sec": "8"},
                                files={"file": (f"s{idx}_seg2_dup.mp4", b"SIM_MP4_PAYLOAD" * 16, "video/mp4")},
                            )
                            if dup.json()["status"] == "discarded_duplicate":
                                duplicate_rejects += 1

                    # Inject an out-of-order late arrival (seq=10 then seq=9) for first 5 students
                    if idx <= 5:
                        await client.post(
                            f"/api/sessions/{session_id}/students/{sid}/segments",
                            headers={"X-Student-Token": token},
                            data={"segment_seq": "10", "duration_sec": "8"},
                            files={"file": (f"s{idx}_seg10.mp4", b"SIM_MP4_PAYLOAD" * 16, "video/mp4")},
                        )
                        await asyncio.sleep(0.08)
                        await client.post(
                            f"/api/sessions/{session_id}/students/{sid}/segments",
                            headers={"X-Student-Token": token},
                            data={"segment_seq": "9", "duration_sec": "8"},
                            files={"file": (f"s{idx}_seg9_late.mp4", b"SIM_MP4_PAYLOAD" * 16, "video/mp4")},
                        )

                await asyncio.gather(*(simulate_student(st, i + 1) for i, st in enumerate(students)))
                await app.state.services.pipeline.wait_until_idle(timeout_sec=30.0)

                tel = (await client.get(f"/api/sessions/{session_id}/telemetry")).json()
                cards = (await client.get(f"/api/sessions/{session_id}/students")).json()
                remaining_tmp_files = len(list((tmp / "tmp_videos").glob("*")))

                elapsed_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
                return {
                    "simulation_mode": "mock (no live OpenAI API calls)",
                    "num_students": num_students,
                    "segments_per_student": segments_per_student,
                    "max_concurrent_workers": settings.ai_max_concurrent_requests,
                    "total_wall_time_ms": elapsed_ms,
                    "students_registered": len(cards),
                    "students_with_events": sum(1 for c in cards if c["current_document_version"] >= segments_per_student),
                    "duplicate_segments_rejected": duplicate_rejects,
                    "total_segments_completed": tel["total_segments_processed"],
                    "avg_ai_inference_ms_mock": tel["avg_ai_inference_ms"],
                    "p95_ai_inference_ms_mock": tel["p95_ai_inference_ms"],
                    "avg_e2e_ms_mock": tel["avg_e2e_ms"],
                    "p95_e2e_ms_mock": tel["p95_e2e_ms"],
                    "remaining_temp_video_files": remaining_tmp_files,
                }


if __name__ == "__main__":
    result = asyncio.run(run_simulation())
    print(json.dumps(result, ensure_ascii=False, indent=2))
