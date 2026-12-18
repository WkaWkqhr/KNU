from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

from app.config import Settings
from app.core.ai.astra_client import GPT63AstraVideoAnalyzer
from app.core.ai.pricing import estimate_astra_cost_usd
from app.core.video.manager import TempVideoManager
from scripts.verify_astra_api import generate_synthetic_handwriting_video


def test_astra_pricing_short_and_long_context() -> None:
    # Short context: $8/1M uncached, $0.4/1M cached, $10/1M 30m write, $40/1M output
    short_cost = estimate_astra_cost_usd(input_tokens=100_000, output_tokens=1_000, cached_input_tokens=20_000)
    # (80k * 8 + 20k * 0.4 + 1k * 40) / 1M = (640 + 8 + 40)/1000 = 0.688
    assert short_cost == pytest.approx(0.688, abs=1e-6)

    # With 30m + 12h cache writes (10k uncached, 40k cached, 30k write_30m, 20k write_12h)
    write_cost = estimate_astra_cost_usd(
        input_tokens=100_000,
        output_tokens=1_000,
        cached_input_tokens=40_000,
        cache_write_30m_tokens=30_000,
        cache_write_12h_tokens=20_000,
    )
    # (10k*8 + 40k*0.4 + 30k*10 + 20k*20 + 1k*40)/1M = (80 + 16 + 300 + 400 + 40)/1000 = 0.836
    assert write_cost == pytest.approx(0.836, abs=1e-6)

    # Long context (>272k): $16/1M uncached, $0.8/1M cached, $60/1M output
    long_cost = estimate_astra_cost_usd(input_tokens=300_000, output_tokens=1_000, cached_input_tokens=100_000)
    # (200k * 16 + 100k * 0.8 + 1k * 60) / 1M = 3.34
    assert long_cost == pytest.approx(3.34, abs=1e-6)


@pytest.mark.asyncio
async def test_astra_server_execution_protocol_and_file_deletion(tmp_path: Path) -> None:
    calls: list[tuple[str, str, dict | None]] = []
    deleted_files: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path.endswith("/files"):
            calls.append(("POST", request.url.path, None))
            return httpx.Response(200, json={"id": "file-test-001"})
        if request.method == "POST" and request.url.path.endswith("/responses"):
            body = json.loads(request.content.decode("utf-8"))
            calls.append(("POST", request.url.path, body))
            assert body["model"] == "gpt-6.3-astra"
            assert body["store"] is False
            assert "instructions" not in body
            assert body["prompt_cache_options"] == {"mode": "explicit", "ttl": "30m"}
            assert body["tools"] == [{"type": "video_read", "execution": "server"}]
            dev_msg = body["input"][0]
            assert dev_msg["role"] == "developer"
            assert dev_msg["content"][0]["prompt_cache_breakpoint"] == {"mode": "explicit", "ttl": "30m"}
            content = body["input"][1]["content"]
            assert content[0] == {
                "type": "input_video_reference",
                "execution": "server",
                "file_id": "file-test-001",
            }
            output_payload = {
                "full_document_text": "벤치에 그늘을 먼저 설치해야 한다.",
                "recent_change_summary": "문장 수정 관찰",
                "events": [
                    {
                        "event_type": "CONTENT_MODIFIED",
                        "previous_content": "벤치에 그늘이 필요하다.",
                        "changed_content": "벤치에 그늘을 먼저 설치해야 한다.",
                        "current_content": "벤치에 그늘을 먼저 설치해야 한다.",
                        "paper_region": "main_middle",
                        "content_kind": "korean_text",
                        "analysis_rationale": "기존 문장에 가로선을 긋고 아래에 수정 문장을 작성함",
                        "uncertainty": 0.08,
                        "uncertainty_note": "",
                    }
                ],
            }
            return httpx.Response(
                200,
                json={
                    "id": "resp_test_1",
                    "output_text": json.dumps(output_payload, ensure_ascii=False),
                    "usage": {
                        "input_tokens": 2500,
                        "input_tokens_details": {"cached_tokens": 500},
                        "output_tokens": 180,
                    },
                },
            )
        if request.method == "DELETE" and "/files/file-test-001" in request.url.path:
            deleted_files.append("file-test-001")
            return httpx.Response(200, json={"id": "file-test-001", "deleted": True})
        raise AssertionError(f"Unexpected request: {request.method} {request.url}")

    transport = httpx.MockTransport(handler)
    settings = Settings(
        openai_api_key="sk-test-key",
        temp_video_dir=str(tmp_path),
        astra_store_responses=False,
        astra_auto_delete_uploaded_file=True,
    )
    video_file = tmp_path / "sample.mp4"
    video_file.write_bytes(b"\x00\x00\x00\x18ftypmp42")

    analyzer = GPT63AstraVideoAnalyzer(settings, TempVideoManager(settings))

    orig_async_client = httpx.AsyncClient

    def patched_client(*args, **kwargs):
        kwargs["transport"] = transport
        return orig_async_client(*args, **kwargs)

    with patch("app.core.ai.astra_client.httpx.AsyncClient", side_effect=patched_client):
        res = await analyzer.analyze_server_execution(
            video_path=video_file,
            previous_full_content="벤치에 그늘이 필요하다.",
            segment_seq=2,
            duration_sec=8.0,
        )

    assert res.data_source == "real_ai"
    assert res.analysis_mode == "astra_server"
    assert res.openai_file_id == "file-test-001"
    assert res.openai_file_deleted is True
    assert deleted_files == ["file-test-001"]
    assert res.input_tokens == 2500
    assert res.cached_input_tokens == 500
    assert res.output_tokens == 180
    assert res.estimated_cost_usd > 0
    assert len(res.events) == 1
    assert res.events[0].event_type == "CONTENT_MODIFIED"


@pytest.mark.asyncio
async def test_astra_client_execution_loop_with_real_ffmpeg(tmp_path: Path) -> None:
    video_file = generate_synthetic_handwriting_video(tmp_path / "client_test.mp4", duration_sec=4, fps=4)
    round_num = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal round_num
        round_num += 1
        body = json.loads(request.content.decode("utf-8"))
        assert body["store"] is False
        assert "reasoning.encrypted_content" in body["include"]
        assert body["tools"] == [{"type": "video_read", "execution": "client"}]

        if round_num == 1:
            return httpx.Response(
                200,
                json={
                    "id": "resp_c1",
                    "output": [
                        {
                            "type": "video_metadata_call",
                            "call_id": "call_meta_1",
                            "execution": "client",
                        }
                    ],
                    "usage": {"input_tokens": 200, "output_tokens": 30},
                },
            )
        if round_num == 2:
            # Verify metadata output has audio disabled
            meta_out = next(x for x in body["input"] if x.get("type") == "video_metadata_call_output")
            assert meta_out["output"]["has_audio"] is False
            assert meta_out["output"]["width"] == 960
            return httpx.Response(
                200,
                json={
                    "id": "resp_c2",
                    "output": [
                        {
                            "type": "video_read_call",
                            "call_id": "call_read_1",
                            "execution": "client",
                            "start_seconds": 0,
                            "end_seconds": 2,
                            "modalities": ["frames"],
                            "frames": {"fps": 1, "size": {"width": 480, "height": 270}},
                        }
                    ],
                    "usage": {"input_tokens": 300, "output_tokens": 40},
                },
            )
        # Round 3: verify inline JPEG frames were attached and return final structured result
        read_out = next(x for x in body["input"] if x.get("type") == "video_read_call_output")
        frames = read_out["output"]["frames"]
        assert len(frames) == 2
        assert frames[0]["image_url"].startswith("data:image/jpeg;base64,")
        final_payload = {
            "full_document_text": "운동장에 벤치가 더 필요하다.",
            "recent_change_summary": "첫 문장 작성",
            "events": [
                {
                    "event_type": "WRITING_STARTED",
                    "previous_content": "",
                    "changed_content": "운동장에 벤치가 더 필요하다.",
                    "current_content": "운동장에 벤치가 더 필요하다.",
                    "paper_region": "main_top",
                    "content_kind": "korean_text",
                    "analysis_rationale": "상단 첫 줄에 한글 필기 시작",
                    "uncertainty": 0.05,
                    "uncertainty_note": "",
                }
            ],
        }
        return httpx.Response(
            200,
            json={
                "id": "resp_c3",
                "output_text": json.dumps(final_payload, ensure_ascii=False),
                "usage": {"input_tokens": 1200, "output_tokens": 120},
            },
        )

    transport = httpx.MockTransport(handler)
    settings = Settings(openai_api_key="sk-test-key", temp_video_dir=str(tmp_path))
    analyzer = GPT63AstraVideoAnalyzer(settings, TempVideoManager(settings))

    orig_async_client = httpx.AsyncClient

    def patched_client(*args, **kwargs):
        kwargs["transport"] = transport
        return orig_async_client(*args, **kwargs)

    with patch("app.core.ai.astra_client.httpx.AsyncClient", side_effect=patched_client):
        res = await analyzer.analyze_client_execution(
            video_path=video_file,
            previous_full_content="",
            segment_seq=1,
            duration_sec=4.0,
        )

    assert round_num == 3
    assert res.analysis_mode == "astra_client"
    assert res.data_source == "real_ai"
    assert res.input_tokens == 1700
    assert res.output_tokens == 190
    assert res.events[0].event_type == "WRITING_STARTED"
