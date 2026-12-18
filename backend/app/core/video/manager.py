from __future__ import annotations

import asyncio
import base64
import json
import logging
import subprocess
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)


@dataclass
class VideoMetadata:
    duration_seconds: float
    width: int
    height: int
    source_fps: float
    has_audio: bool


class TempVideoManager:
    """Manages ephemeral student video segments with strict auto-deletion."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.temp_dir = self.settings.ensure_temp_dir()

    def build_segment_path(self, session_id: str, student_id: str, segment_seq: int, ext: str = ".mp4") -> Path:
        safe_ext = ext if ext.startswith(".") else f".{ext}"
        if safe_ext.lower() not in {".mp4", ".webm", ".mov", ".mkv"}:
            safe_ext = ".mp4"
        filename = f"{session_id}_{student_id}_seq{segment_seq}_{uuid.uuid4().hex[:8]}{safe_ext}"
        return self.temp_dir / filename

    async def save_bytes(
        self, session_id: str, student_id: str, segment_seq: int, content: bytes, ext: str = ".mp4"
    ) -> Path:
        max_bytes = self.settings.max_segment_size_mb * 1024 * 1024
        if len(content) > max_bytes:
            raise ValueError(f"Video segment exceeds max limit of {self.settings.max_segment_size_mb} MB")
        path = self.build_segment_path(session_id, student_id, segment_seq, ext=ext)
        await asyncio.to_thread(path.write_bytes, content)
        return path

    def delete_file(self, path: Path | str | None) -> bool:
        if path is None:
            return True
        if self.settings.retain_raw_video:
            return False
        p = Path(path)
        try:
            if p.exists():
                p.unlink()
            return True
        except OSError as exc:
            logger.warning("Failed to delete temporary video file: %s", type(exc).__name__)
            return False

    def cleanup_expired_files(self) -> int:
        """Delete orphaned temporary video files older than TEMP_FILE_MAX_AGE_SEC."""
        if self.settings.retain_raw_video:
            return 0
        now = time.time()
        removed = 0
        for p in self.temp_dir.glob("*"):
            if not p.is_file():
                continue
            try:
                if now - p.stat().st_mtime > self.settings.temp_file_max_age_sec:
                    p.unlink()
                    removed += 1
            except OSError:
                continue
        return removed

    def cleanup_session_files(self, session_id: str) -> int:
        removed = 0
        for p in self.temp_dir.glob(f"{session_id}_*"):
            if p.is_file():
                try:
                    p.unlink()
                    removed += 1
                except OSError:
                    continue
        return removed

    async def probe_video(self, path: Path) -> VideoMetadata:
        ffprobe = self.settings.resolve_ffprobe()
        if not ffprobe or not path.exists():
            return VideoMetadata(
                duration_seconds=float(self.settings.default_segment_duration_sec),
                width=1280,
                height=720,
                source_fps=15.0,
                has_audio=False,
            )

        def _run_probe() -> VideoMetadata:
            cmd = [
                ffprobe,
                "-v",
                "quiet",
                "-print_format",
                "json",
                "-show_format",
                "-show_streams",
                str(path),
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
            if proc.returncode != 0:
                raise RuntimeError("ffprobe failed")
            info = json.loads(proc.stdout or "{}")
            streams = info.get("streams", [])
            v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
            has_audio = any(s.get("codec_type") == "audio" for s in streams)
            duration = float(info.get("format", {}).get("duration") or 0.0)
            if duration <= 0 and v_stream:
                duration = float(v_stream.get("duration") or self.settings.default_segment_duration_sec)
            width = int((v_stream or {}).get("width") or 1280)
            height = int((v_stream or {}).get("height") or 720)
            fps_raw = (v_stream or {}).get("avg_frame_rate") or "15/1"
            try:
                num, den = fps_raw.split("/")
                fps = float(num) / float(den) if float(den) != 0 else 15.0
            except Exception:
                fps = 15.0
            return VideoMetadata(
                duration_seconds=round(duration, 3),
                width=width,
                height=height,
                source_fps=round(fps, 3),
                has_audio=has_audio,
            )

        try:
            return await asyncio.to_thread(_run_probe)
        except Exception:
            return VideoMetadata(
                duration_seconds=float(self.settings.default_segment_duration_sec),
                width=1280,
                height=720,
                source_fps=15.0,
                has_audio=False,
            )

    async def extract_frames_for_client_read(
        self,
        path: Path,
        start_seconds: float,
        end_seconds: float,
        fps: float,
        width: int | None = None,
        height: int | None = None,
        crop: dict[str, Any] | None = None,
        max_frames: int = 32,
    ) -> list[dict[str, Any]]:
        """Extract inline base64 JPEG frames honoring official video_read client spec."""
        ffmpeg = self.settings.resolve_ffmpeg()
        if not ffmpeg or not path.exists():
            raise RuntimeError("ffmpeg unavailable for client-side video_read")

        meta = await self.probe_video(path)
        clamped_start = max(0.0, float(start_seconds))
        clamped_end = min(meta.duration_seconds, float(end_seconds))
        if clamped_end <= clamped_start:
            return []

        effective_fps = max(0.2, min(float(fps or 1.0), 8.0))
        step = 1.0 / effective_fps
        timestamps: list[float] = []
        t = clamped_start
        while t < clamped_end - 1e-4 and len(timestamps) < max_frames:
            timestamps.append(round(t, 4))
            t += step

        vf_filters: list[str] = []
        if crop:
            # Official spec: apply crop in source pixels from top-left before resizing
            cx = int(crop.get("x", 0))
            cy = int(crop.get("y", 0))
            cw = int(crop.get("width", meta.width))
            ch = int(crop.get("height", meta.height))
            vf_filters.append(f"crop={cw}:{ch}:{cx}:{cy}")
        if width and height:
            vf_filters.append(f"scale={int(width)}:{int(height)}")

        def _extract_single(ts: float) -> dict[str, Any] | None:
            cmd = [
                ffmpeg,
                "-v",
                "error",
                "-ss",
                f"{ts:.4f}",
                "-i",
                str(path),
                "-frames:v",
                "1",
            ]
            if vf_filters:
                cmd.extend(["-vf", ",".join(vf_filters)])
            cmd.extend(["-f", "image2pipe", "-vcodec", "mjpeg", "-q:v", "4", "pipe:1"])
            proc = subprocess.run(cmd, capture_output=True, timeout=15)
            if proc.returncode != 0 or not proc.stdout:
                return None
            b64 = base64.b64encode(proc.stdout).decode("ascii")
            return {
                "timestamp_seconds": ts,
                "image_url": f"data:image/jpeg;base64,{b64}",
            }

        frames: list[dict[str, Any]] = []
        for ts in timestamps:
            frame = await asyncio.to_thread(_extract_single, ts)
            if frame is not None:
                frames.append(frame)
        return frames
