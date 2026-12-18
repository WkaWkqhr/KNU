from __future__ import annotations

import json
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.core.plugin_manager.interface import (
    BasePlugin,
    PluginContext,
    PluginMetadata,
    PluginPermission,
    PluginPermissionError,
)
from app.main import create_app


class CrashingPlugin(BasePlugin):
    @property
    def metadata(self) -> PluginMetadata:
        return PluginMetadata(
            plugin_id="broken_test_plugin",
            name="Broken Test Plugin",
            version="0.0.1",
            description="Intentionally throws to verify error isolation",
            permissions={PluginPermission.READ_CURRENT_CONTENT},
        )

    async def on_learning_event(self, ctx: PluginContext, event: dict):
        raise RuntimeError("Simulated plugin crash!")


class UnauthorizedPlugin(BasePlugin):
    @property
    def metadata(self) -> PluginMetadata:
        return PluginMetadata(
            plugin_id="unauth_test_plugin",
            name="Unauthorized Test Plugin",
            version="0.0.1",
            description="Attempts undeclared permission access",
            permissions={PluginPermission.READ_SESSION_GOAL},
        )

    async def on_learning_event(self, ctx: PluginContext, event: dict):
        # Declared only READ_SESSION_GOAL; accessing event history MUST raise PluginPermissionError
        await ctx.get_event_history()
        return None


@pytest.fixture
async def test_app(tmp_path: Path):
    db_file = tmp_path / "test_eduai.db"
    tmp_videos = tmp_path / "tmp_videos"
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}",
        temp_video_dir=str(tmp_videos),
        openai_api_key="",
        ai_analysis_mode="mock",
        retain_raw_video=False,
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        yield app


@pytest.mark.asyncio
async def test_end_to_end_platform_flow(test_app) -> None:
    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Health check
        h = await client.get("/health")
        assert h.status_code == 200
        assert h.json()["effective_ai_mode"] == "mock"
        assert h.json()["retain_raw_video"] is False

        # 2. Create session & QR code
        s_resp = await client.post(
            "/api/sessions",
            json={
                "title": "6학년 2반 글쓰기 수업",
                "subject": "korean",
                "learning_goal": "주장과 근거를 갖추어 글쓰기",
                "assignment_prompt": "우리 학교 운동장 개선 제안서 작성",
                "enabled_plugins": ["example_observer"],
            },
        )
        assert s_resp.status_code == 201
        session = s_resp.json()
        session_id = session["id"]
        join_code = session["join_code"]

        qr_resp = await client.get(f"/api/sessions/{session_id}/qr")
        assert qr_resp.status_code == 200
        assert qr_resp.headers["content-type"] == "image/png"
        assert qr_resp.content[:8] == b"\x89PNG\r\n\x1a\n"

        # Start session
        st_resp = await client.post(f"/api/sessions/{session_id}/start")
        assert st_resp.status_code == 200
        assert st_resp.json()["status"] == "active"

        # 3. Join two students and verify student isolation
        j1 = await client.post("/api/students/join", json={"join_code": join_code, "student_code": "S01"})
        j2 = await client.post("/api/students/join", json={"join_code": join_code, "student_code": "S02"})
        assert j1.status_code == 200 and j2.status_code == 200
        s1 = j1.json()
        s2 = j2.json()

        # Student S02 MUST NOT upload to Student S01
        forbid = await client.post(
            f"/api/sessions/{session_id}/students/{s1['student_id']}/segments",
            headers={"X-Student-Token": s2["access_token"]},
            data={"segment_seq": "1", "duration_sec": "8"},
            files={"file": ("seg1.mp4", b"fake-mp4-bytes", "video/mp4")},
        )
        assert forbid.status_code == 403

        # 4. Upload 3 sequential segments for S01 (WRITING_STARTED -> CONTENT_ADDED -> CONTENT_MODIFIED)
        for seq in (1, 2, 3):
            up = await client.post(
                f"/api/sessions/{session_id}/students/{s1['student_id']}/segments",
                headers={"X-Student-Token": s1["access_token"]},
                data={"segment_seq": str(seq), "duration_sec": "8"},
                files={"file": (f"seg{seq}.mp4", b"fake-mp4-bytes", "video/mp4")},
            )
            assert up.status_code == 202
            assert up.json()["status"] == "queued"

        await test_app.state.services.pipeline.wait_until_idle()

        # Duplicate upload of seq=2 MUST be rejected as discarded_duplicate
        dup = await client.post(
            f"/api/sessions/{session_id}/students/{s1['student_id']}/segments",
            headers={"X-Student-Token": s1["access_token"]},
            data={"segment_seq": "2", "duration_sec": "8"},
            files={"file": ("seg2.mp4", b"fake-mp4-bytes", "video/mp4")},
        )
        assert dup.status_code == 202
        assert dup.json()["status"] == "discarded_duplicate"

        # 5. Upload seq=5, then out-of-order seq=4 -> seq=4 MUST be discarded_stale
        hint5 = {
            "event_type": "CONTENT_ADDED",
            "changed_content": "다섯 번째 구간 내용",
            "current_content": "다섯 번째 구간 내용",
            "full_document_text": "학교 운동장에 벤치가 부족하다.\n벤치에 그늘을 먼저 설치해야 한다.\n다섯 번째 구간 내용",
        }
        await client.post(
            f"/api/sessions/{session_id}/students/{s1['student_id']}/segments",
            headers={"X-Student-Token": s1["access_token"]},
            data={"segment_seq": "5", "duration_sec": "8", "mock_hint_json": json.dumps(hint5)},
            files={"file": ("seg5.mp4", b"fake-mp4-bytes", "video/mp4")},
        )
        await test_app.state.services.pipeline.wait_until_idle()

        # Now late seq=4 arrives with conflicting older content -> must NOT overwrite seq=5
        hint4 = {
            "event_type": "CONTENT_ADDED",
            "changed_content": "오래된 구간 4 내용",
            "current_content": "오래된 구간 4 내용",
            "full_document_text": "오래된 구간 4 내용",
        }
        await client.post(
            f"/api/sessions/{session_id}/students/{s1['student_id']}/segments",
            headers={"X-Student-Token": s1["access_token"]},
            data={"segment_seq": "4", "duration_sec": "8", "mock_hint_json": json.dumps(hint4)},
            files={"file": ("seg4.mp4", b"fake-mp4-bytes", "video/mp4")},
        )
        await test_app.state.services.pipeline.wait_until_idle()

        # 6. Verify student detail, history, point-in-time snapshot, and accidental deletion protection
        detail = (await client.get(f"/api/sessions/{session_id}/students/{s1['student_id']}")).json()
        assert detail["student"]["last_segment_seq"] == 5
        assert "다섯 번째 구간 내용" in detail["full_content"]
        assert "오래된 구간 4 내용" not in detail["full_content"]
        assert len(detail["events"]) == 4

        # Point-in-time snapshot at document_version=2 should match version 2 (before modification)
        snap2 = (await client.get(f"/api/sessions/{session_id}/students/{s1['student_id']}/snapshot/2")).json()
        assert snap2["document_version"] == 2
        assert "벤치에 그늘이 필요하다." in snap2["content"]

        # Verify accidental deletion guard: empty full_document_text with WRITING_PAUSED preserves full_content
        hint6 = {
            "event_type": "WRITING_PAUSED",
            "changed_content": "",
            "current_content": "",
            "full_document_text": "",
        }
        await client.post(
            f"/api/sessions/{session_id}/students/{s1['student_id']}/segments",
            headers={"X-Student-Token": s1["access_token"]},
            data={"segment_seq": "6", "duration_sec": "8", "mock_hint_json": json.dumps(hint6)},
            files={"file": ("seg6.mp4", b"fake-mp4-bytes", "video/mp4")},
        )
        await test_app.state.services.pipeline.wait_until_idle()
        detail_after_pause = (await client.get(f"/api/sessions/{session_id}/students/{s1['student_id']}")).json()
        assert "다섯 번째 구간 내용" in detail_after_pause["full_content"]

        # 7. Verify all local temporary video files were automatically deleted!
        tmp_dir = test_app.state.services.video_manager.temp_dir
        assert list(tmp_dir.glob("*")) == []

        # 8. Teacher feedback + Example Plugin test feedback (distinct sources!)
        target_ev_id = detail["events"][-1]["id"]
        tfb = await client.post(
            f"/api/sessions/{session_id}/feedback",
            json={
                "student_id": s1["student_id"],
                "message": "구체적인 설치 이유를 한 문장 더 보태어 볼까요?",
                "target_event_id": target_ev_id,
                "target_excerpt": "벤치에 그늘을 먼저 설치해야 한다.",
            },
        )
        assert tfb.status_code == 201
        assert tfb.json()["source"] == "teacher"

        pfb = await client.post(
            f"/api/sessions/{session_id}/plugins/example_observer/test-feedback",
            json={"student_id": s1["student_id"]},
        )
        assert pfb.status_code == 200
        assert pfb.json()["source"] == "ai_plugin"
        assert pfb.json()["plugin_id"] == "example_observer"

        # Student reads ONLY their own feedbacks and sees both clearly separated sources
        my_fbs = (
            await client.get("/api/students/me/feedbacks", headers={"X-Student-Token": s1["access_token"]})
        ).json()
        assert {f["source"] for f in my_fbs} == {"teacher", "ai_plugin"}

        # 9. Verify Example Plugin outputs exist on teacher dashboard
        p_outs = (await client.get(f"/api/sessions/{session_id}/plugins/outputs")).json()
        assert any(o["plugin_id"] == "example_observer" and o["output_kind"] == "teacher_card" for o in p_outs)

        # 10. Telemetry + display ACK
        tel = (await client.get(f"/api/sessions/{session_id}/telemetry")).json()
        assert tel["mock_segments"] >= 5
        assert tel["real_ai_segments"] == 0
        seg_ids = [s["segment_id"] for s in tel["recent_segments"][:2]]
        ack = await client.post(f"/api/sessions/{session_id}/telemetry/display-ack", json={"segment_ids": seg_ids})
        assert ack.status_code == 200
        assert ack.json()["acked"] == len(seg_ids)

        # 11. End session, approve S01 export, export approved only, then privacy delete
        await client.post(f"/api/sessions/{session_id}/end")
        await client.patch(f"/api/sessions/{session_id}/students/{s1['student_id']}/export-approval?approved=true")
        exp = (await client.get(f"/api/sessions/{session_id}/export")).json()
        assert exp["student_count"] == 1
        assert exp["students"][0]["student_code"] == "S01"

        del_resp = await client.delete(f"/api/sessions/{session_id}")
        assert del_resp.status_code == 200
        assert del_resp.json()["deleted"] is True
        gone = await client.get(f"/api/sessions/{session_id}")
        assert gone.status_code == 404


@pytest.mark.asyncio
async def test_plugin_error_isolation_and_permission_enforcement(test_app) -> None:
    pm = test_app.state.services.plugin_manager
    pm.register(CrashingPlugin())
    pm.register(UnauthorizedPlugin())

    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        s_resp = await client.post(
            "/api/sessions",
            json={
                "title": "플러그인 격리 검증 수업",
                "enabled_plugins": ["example_observer", "broken_test_plugin", "unauth_test_plugin"],
            },
        )
        session_id = s_resp.json()["id"]
        join_code = s_resp.json()["join_code"]
        await client.post(f"/api/sessions/{session_id}/start")

        j = (await client.post("/api/students/join", json={"join_code": join_code, "student_code": "S01"})).json()
        up = await client.post(
            f"/api/sessions/{session_id}/students/{j['student_id']}/segments",
            headers={"X-Student-Token": j["access_token"]},
            data={"segment_seq": "1", "duration_sec": "8"},
            files={"file": ("seg1.mp4", b"fake-mp4-bytes", "video/mp4")},
        )
        assert up.status_code == 202
        await test_app.state.services.pipeline.wait_until_idle()

        # Core event MUST still be persisted despite two failing plugins!
        detail = (await client.get(f"/api/sessions/{session_id}/students/{j['student_id']}")).json()
        assert len(detail["events"]) == 1

        # Diagnostics MUST capture errors from both broken_test_plugin and unauth_test_plugin
        plugins = (await client.get(f"/api/sessions/{session_id}/plugins")).json()
        by_id = {p["plugin_id"]: p for p in plugins}
        assert by_id["example_observer"]["error_count"] == 0
        assert by_id["broken_test_plugin"]["error_count"] >= 1
        assert "RuntimeError" in (by_id["broken_test_plugin"]["last_error"] or "")
        assert by_id["unauth_test_plugin"]["error_count"] >= 1
        assert PluginPermissionError.__name__ in (by_id["unauth_test_plugin"]["last_error"] or "")
