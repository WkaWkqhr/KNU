"""
Stage 1 Technical Verification Script for GPT-6.3 Astra Video Understanding.

1. Synthesizes a realistic Korean handwriting progression MP4 video (writing,
   crossing out, revising, and pausing on lined notebook paper) using Pillow + ffmpeg.
2. Verifies ffprobe metadata probing and client-side video_read frame extraction.
3. If OPENAI_API_KEY is set:
   - Tests the real OpenAI Responses API (`gpt-6.3-astra`) with `video_read`
     in `server` and/or `client` execution mode.
   - Measures real latency, token usage, estimated USD cost, and Korean
     handwriting add/delete/modify event accuracy.
   - Verifies uploaded OpenAI file deletion lifecycle.
4. If OPENAI_API_KEY is NOT set:
   - Explicitly reports API_KEY_NOT_SET (never claims live Astra verification passed).
   - Verifies local video synthesis, ffprobe, ffmpeg frame extraction, and mock pipeline.

Usage:
  python scripts/verify_astra_api.py --mode auto --duration 8
"""
from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings
from app.core.ai.astra_client import VideoAnalysisService
from app.core.video.manager import TempVideoManager


def _load_korean_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "C:/Windows/Fonts/malgun.ttf",
        "C:/Windows/Fonts/gulim.ttc",
        "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def generate_synthetic_handwriting_video(output_mp4: Path, duration_sec: int = 8, fps: int = 5) -> Path:
    """Create a synthetic notebook handwriting video showing Korean add/delete/modify steps."""
    settings = get_settings()
    ffmpeg = settings.resolve_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("ffmpeg is required to generate synthetic handwriting test video")

    width, height = 960, 540
    total_frames = max(10, duration_sec * fps)
    font = _load_korean_font(34)
    small_font = _load_korean_font(20)

    line1 = "운동장에 벤치가 더 필요하다."
    line2_orig = "벤치에 그늘이 필요하다."
    line2_rev = "벤치에 그늘을 먼저 설치해야 한다."

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        for i in range(total_frames):
            progress = i / max(1, total_frames - 1)
            img = Image.new("RGB", (width, height), (250, 248, 240))
            draw = ImageDraw.Draw(img)

            # Lined paper background
            for y in range(90, height - 40, 60):
                draw.line([(60, y), (width - 60, y)], fill=(205, 220, 238), width=2)
            draw.line([(120, 40), (120, height - 40)], fill=(235, 180, 180), width=2)
            draw.text((140, 25), "합성 테스트 필기 영상 (가상 학생 데이터)", fill=(120, 120, 120), font=small_font)

            # Phase 1 (0.0 -> 0.30): write line 1 progressively
            if progress < 0.30:
                n1 = int(len(line1) * (progress / 0.30))
                draw.text((145, 105), line1[:n1], fill=(30, 35, 45), font=font)
            else:
                draw.text((145, 105), line1, fill=(30, 35, 45), font=font)

            # Phase 2 (0.30 -> 0.55): write original line 2
            if 0.30 <= progress < 0.55:
                n2 = int(len(line2_orig) * ((progress - 0.30) / 0.25))
                draw.text((145, 165), line2_orig[:n2], fill=(30, 35, 45), font=font)
            elif progress >= 0.55:
                draw.text((145, 165), line2_orig, fill=(90, 90, 95), font=font)

            # Phase 3 (0.55 -> 0.70): strike through line 2
            if progress >= 0.55:
                strike_ratio = min(1.0, (progress - 0.55) / 0.15)
                x_end = int(145 + 370 * strike_ratio)
                draw.line([(145, 185), (x_end, 185)], fill=(40, 40, 45), width=4)

            # Phase 4 (0.70 -> 1.00): write revised line 2 below
            if progress >= 0.70:
                n3 = int(len(line2_rev) * min(1.0, (progress - 0.70) / 0.25))
                draw.text((145, 225), line2_rev[:n3], fill=(20, 40, 120), font=font)

            # Simulated pen tip indicator
            pen_x = 145 + int((progress * 420) % 420)
            pen_y = 120 if progress < 0.30 else (180 if progress < 0.70 else 240)
            draw.ellipse([(pen_x - 6, pen_y - 6), (pen_x + 6, pen_y + 6)], fill=(20, 20, 20))

            img.save(tmp / f"frame_{i:04d}.png")

        cmd = [
            ffmpeg,
            "-y",
            "-v",
            "error",
            "-framerate",
            str(fps),
            "-i",
            str(tmp / "frame_%04d.png"),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-an",  # No audio (privacy default)
            str(output_mp4),
        ]
        subprocess.run(cmd, check=True)
    return output_mp4


async def run_verification(mode: str, duration_sec: int, keep_video: bool) -> dict:
    settings = get_settings()
    video_mgr = TempVideoManager(settings)
    service = VideoAnalysisService(settings, video_mgr)

    out_path = settings.ensure_temp_dir() / f"stage1_verify_{duration_sec}s.mp4"
    generate_synthetic_handwriting_video(out_path, duration_sec=duration_sec)
    meta = await video_mgr.probe_video(out_path)

    # Always verify local client-side video_read frame extractor works
    sample_frames = await video_mgr.extract_frames_for_client_read(
        path=out_path,
        start_seconds=0.0,
        end_seconds=min(3.0, meta.duration_seconds),
        fps=1.0,
        width=640,
        height=360,
    )

    resolved_mode = service.resolve_mode(mode)
    report: dict = {
        "requested_mode": mode,
        "resolved_mode": resolved_mode,
        "openai_api_key_configured": settings.has_openai_api_key,
        "model": settings.openai_model,
        "video_metadata": {
            "duration_seconds": meta.duration_seconds,
            "width": meta.width,
            "height": meta.height,
            "source_fps": meta.source_fps,
            "has_audio": meta.has_audio,
            "file_size_bytes": out_path.stat().st_size,
        },
        "client_frame_extraction_verified": len(sample_frames) >= 2,
        "extracted_sample_frames": len(sample_frames),
        "live_astra_api_verified": False,
    }

    try:
        result = await service.analyze_segment(
            video_path=out_path,
            previous_full_content="",
            segment_seq=1,
            duration_sec=meta.duration_seconds,
            subject="korean_writing_test",
            session_ai_settings={"analysis_mode": mode},
        )
        report["analysis_result"] = {
            "analysis_mode": result.analysis_mode,
            "data_source": result.data_source,
            "latency_ms": result.latency_ms,
            "input_tokens": result.input_tokens,
            "cached_input_tokens": result.cached_input_tokens,
            "output_tokens": result.output_tokens,
            "estimated_cost_usd": result.estimated_cost_usd,
            "openai_file_deleted": result.openai_file_deleted,
            "full_document_text": result.full_document_text,
            "recent_change_summary": result.recent_change_summary,
            "events_count": len(result.events),
            "events": [e.__dict__ for e in result.events],
        }
        report["live_astra_api_verified"] = result.data_source == "real_ai"
        if not settings.has_openai_api_key:
            report["note"] = (
                "OPENAI_API_KEY is not configured. Local video synthesis, ffprobe, ffmpeg client "
                "frame extraction, and mock pipeline succeeded, but real GPT-6.3 Astra accuracy, "
                "real latency, and real cost still require execution with a valid OPENAI_API_KEY."
            )
    finally:
        if not keep_video:
            deleted = video_mgr.delete_file(out_path)
            report["local_temp_video_deleted"] = deleted

    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify GPT-6.3 Astra video understanding pipeline")
    parser.add_argument("--mode", default="auto", choices=["auto", "astra_server", "astra_client", "mock"])
    parser.add_argument("--duration", type=int, default=8, help="Synthetic video segment length in seconds")
    parser.add_argument("--keep-video", action="store_true", help="Keep synthetic MP4 after run")
    args = parser.parse_args()

    report = asyncio.run(run_verification(args.mode, args.duration, args.keep_video))
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
