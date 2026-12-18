from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.core.ai.voyage_embeddings import VoyageVectorService, analyze_korean_passage
from app.main import create_app


@pytest.mark.asyncio
async def test_attitude_contrast_and_voyage_semantic_map(tmp_path):
    s07 = analyze_korean_passage("급식실 앞에 그늘막을 세우면 열두 명이 전부 그늘에 들어간다.")
    s17 = analyze_korean_passage("그늘막 하나에 열두 명이 다 들어갈지는 확인해야 한다.")
    s03 = analyze_korean_passage("급식실 앞은 한 자리를 여러 사람이 순서대로 돌려 쓴다.")

    assert s07.attitude == "assertive"
    assert s17.attitude == "tentative_verifiable"
    assert s03.attitude == "concrete_operational"

    cfg = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'vec.db'}",
        temp_video_dir=str(tmp_path / "tmp_videos"),
        openai_api_key="",
        voyage_api_key="",
    )
    svc = VoyageVectorService(cfg)
    await svc.ensure_session_exemplars("sess1")
    await svc.upsert_student_writing(
        session_id="sess1",
        student_id="st02",
        student_code="02번",
        display_label="02번",
        initial_text="10분은 긴 시간이다.",
        current_text="쉬는 내내 볕을 받으며 앉아 있던 네 명에게 벤치의 10분은 피할 곳 없는 시간이었다.",
    )
    vec_map = svc.build_semantic_map("sess1")
    assert vec_map["total_student_vectors"] == 1
    assert len(vec_map["trajectories"]) == 1
    assert "80점" in vec_map["similarity_notice"]

    search_res = await svc.search_similar_passages("sess1", "열두 명이 전부 그늘에 들어간다")
    assert len(search_res["matches"]) >= 1
    assert search_res["query_analysis"]["attitude"] == "assertive"

    purged = svc.purge_session("sess1")
    assert purged > 0
    assert svc.build_semantic_map("sess1")["total_student_vectors"] == 0


@pytest.mark.asyncio
async def test_proposal_scenario_triage_peer_pairs_matrix_and_gatekeeper(tmp_path):
    cfg = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'edtech.db'}",
        temp_video_dir=str(tmp_path / "tmp_videos"),
        openai_api_key="",
        voyage_api_key="",
        teacher_auth_token="",
    )
    app = create_app(cfg)

    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # Create Korean writing session with korean_writing plugin enabled
            res = await client.post(
                "/api/sessions",
                json={
                    "title": "학생회 그늘막 제안문 쓰기",
                    "subject": "korean",
                    "learning_goal": "관찰 근거를 바탕으로 제안문 고쳐쓰기",
                    "assignment_prompt": "급식실 앞과 운동장 벤치 중 먼저 설치할 곳 제안하기",
                    "enabled_plugins": ["korean_writing", "example_observer"],
                },
            )
            assert res.status_code == 201
            session_id = res.json()["id"]

            await client.post(f"/api/sessions/{session_id}/start")

            # Seed 20-student proposal classroom scenario
            seed_res = await client.post(f"/api/sessions/{session_id}/edtech/seed-proposal-class")
            assert seed_res.status_code == 200
            assert seed_res.json()["seeded_students"] == 20

            # Verify 4-group triage counts + AI decision briefing & per-student AI assist
            ov = await client.get(f"/api/sessions/{session_id}/edtech/overview")
            assert ov.status_code == 200
            ov_data = ov.json()
            counts = ov_data["triage_counts"]
            assert counts == {"interview": 2, "recheck": 3, "writing": 14, "sync_wait": 1}
            assert len(ov_data["ai_briefing"]["pillars"]) == 4
            assert all("ai_assist" in st and st["ai_assist"]["signal_badge"] for st in ov_data["students"])

            # Verify 3D semantic map, zero node overlap, AI cluster insights & 3D trajectories
            smap = await client.get(f"/api/sessions/{session_id}/edtech/semantic-map")
            assert smap.status_code == 200
            smap_data = smap.json()
            assert smap_data["total_student_vectors"] == 20
            assert len(smap_data["trajectories"]) >= 10
            assert len(smap_data["ai_cluster_insights"]) == 4
            assert len(smap_data["peer_links"]) >= 2

            visible_pts = [p for p in smap_data["points"] if p["kind"] != "student_initial"]
            for i in range(len(visible_pts)):
                assert "discourse_z" in visible_pts[i] and "pca_z" in visible_pts[i]
                for j in range(i + 1, len(visible_pts)):
                    dx = visible_pts[i]["discourse_x"] - visible_pts[j]["discourse_x"]
                    dy = visible_pts[i]["discourse_y"] - visible_pts[j]["discourse_y"]
                    dz = visible_pts[i]["discourse_z"] - visible_pts[j]["discourse_z"]
                    dist3d = (dx * dx + dy * dy + dz * dz) ** 0.5
                    assert dist3d >= 0.16, f"3D nodes overlapped: {visible_pts[i]['label']} vs {visible_pts[j]['label']} ({dist3d})"

            # Verify rich per-student histories, personas, pedagogical framework & Vector Analyst AI
            assert len(smap_data["pedagogical_framework"]) == 4
            assert len(smap_data["persona_distribution"]) >= 4
            by_code = {s["student_code"]: s for s in ov_data["students"]}
            assert all(s["sentence_count"] >= 2 and s["version_count"] >= 2 for s in ov_data["students"])

            # 02번: 4-step surface looper with 5 sentences (lesson plan 5~7 sentence target) & redundant sentences
            st02_id = by_code["02번"]["student_id"]
            assert by_code["02번"]["intended_first_action"]
            assert by_code["02번"]["peer_first_read_action"]
            vp02_res = await client.get(f"/api/sessions/{session_id}/edtech/students/{st02_id}/vector-profile")
            assert vp02_res.status_code == 200
            vp02 = vp02_res.json()
            assert vp02["persona"]["key"] == "surface_looper"
            assert len(vp02["version_nodes"]) == 4
            assert len(vp02["sentence_nodes"]) >= 5
            assert vp02["trajectory_metrics"]["progression_efficiency"] < 0.72
            assert vp02["trajectory_metrics"]["redundancy_count"] >= 1
            assert vp02["ai_interpretation"]["what_text_alone_misses"]
            assert vp02["ai_interpretation"]["what_vector_reveals"]

            # 08번: order contradiction ('먼저 결정하고') + person/place mix -> surface_looper with gap
            st08_id = by_code["08번"]["student_id"]
            vp08 = (await client.get(f"/api/sessions/{session_id}/edtech/students/{st08_id}/vector-profile")).json()
            assert vp08["persona"]["key"] == "surface_looper"
            assert vp08["trajectory_metrics"]["gap_count"] >= 1

            # 11번: deleted comparison bridge -> claim_jumper with cohesion_gap
            st11_id = by_code["11번"]["student_id"]
            vp11_res = await client.post(f"/api/sessions/{session_id}/edtech/students/{st11_id}/vector-ai-interpret")
            assert vp11_res.status_code == 200
            vp11 = vp11_res.json()
            assert vp11["persona"]["key"] == "claim_jumper"
            assert vp11["trajectory_metrics"]["gap_count"] >= 1
            assert any(t["relation_type"] == "cohesion_gap" for t in vp11["sentence_transitions"])

            # 14번: multi-step comparative integrator with high progression efficiency
            st14_id = by_code["14번"]["student_id"]
            vp14 = (await client.get(f"/api/sessions/{session_id}/edtech/students/{st14_id}/vector-profile")).json()
            assert vp14["persona"]["key"] == "knowledge_transformer"
            assert vp14["trajectory_metrics"]["net_shift"] > 0.1

            # Verify peer pair recommendations include 03번 <-> 14번 contrasting fairness pair
            pairs_res = await client.get(f"/api/sessions/{session_id}/edtech/peer-pairs")
            assert pairs_res.status_code == 200
            pairs = pairs_res.json()["pairs"]
            assert len(pairs) >= 2
            pair_codes = [{p["student_a"]["student_code"], p["student_b"]["student_code"]} for p in pairs]
            assert {"03번", "14번"} in pair_codes

            # Verify 4x5 post-session growth matrix (column totals: 7, 3, 4, 3, 3 = 20)
            mat_res = await client.get(f"/api/sessions/{session_id}/edtech/growth-matrix")
            assert mat_res.status_code == 200
            mat = mat_res.json()
            assert mat["total_students"] == 20
            assert mat["column_totals"] == {
                "before_help": 7,
                "after_ai": 3,
                "after_peer": 4,
                "after_teacher": 3,
                "recheck": 3,
            }

            # Ending session purges temporary Voyage vectors while keeping growth matrix available
            end_res = await client.post(f"/api/sessions/{session_id}/end")
            assert end_res.status_code == 200
            smap_after = await client.get(f"/api/sessions/{session_id}/edtech/semantic-map")
            assert smap_after.json()["total_student_vectors"] == 0

            mat_after = await client.get(f"/api/sessions/{session_id}/edtech/growth-matrix")
            assert mat_after.json()["total_students"] == 20
