from __future__ import annotations

import shutil
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Server
    app_env: str = "development"
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://localhost:3000,http://localhost:8080"
    teacher_auth_token: str = ""
    public_server_url: str = "http://localhost:8000"

    # Database
    database_url: str = "sqlite+aiosqlite:///./eduai_dev.db"

    # OpenAI GPT-6.3 Astra
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-6.3-astra"
    openai_embedding_model: str = "text-embedding-3-small"
    ai_analysis_mode: Literal["auto", "astra_server", "astra_client", "mock"] = "auto"
    astra_reasoning_effort: Literal["low", "medium", "high", "xhigh", "max"] = "high"
    astra_store_responses: bool = False
    astra_request_timeout_sec: float = 300.0
    astra_auto_delete_uploaded_file: bool = True

    # Voyage AI Text Embeddings (exemplar search, semantic map & peer matching)
    voyage_api_key: str = ""
    voyage_base_url: str = "https://api.voyageai.com/v1"
    voyage_model: str = "voyage-3-large"

    # Video & Queue
    default_segment_duration_sec: int = Field(default=12, ge=2, le=60)
    ai_max_concurrent_requests: int = Field(default=6, ge=1, le=50)
    student_queue_max_size: int = Field(default=10, ge=1, le=100)
    ai_max_retries: int = Field(default=3, ge=0, le=10)
    temp_video_dir: str = "./tmp_videos"
    retain_raw_video: bool = False
    max_segment_size_mb: int = Field(default=60, ge=1, le=200)
    ffmpeg_path: str = "ffmpeg"
    ffprobe_path: str = "ffprobe"

    # Privacy & Cleanup
    redact_student_logs: bool = True
    temp_cleanup_interval_sec: int = 300
    temp_file_max_age_sec: int = 600

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
        return origins or ["*"]

    @property
    def effective_ai_mode(self) -> Literal["astra_server", "astra_client", "mock"]:
        if self.ai_analysis_mode == "mock":
            return "mock"
        if not self.openai_api_key.strip():
            return "mock"
        if self.ai_analysis_mode == "astra_client":
            return "astra_client"
        return "astra_server"

    @property
    def has_openai_api_key(self) -> bool:
        return bool(self.openai_api_key.strip())

    @property
    def has_voyage_api_key(self) -> bool:
        return bool(self.voyage_api_key.strip())

    def resolve_ffmpeg(self) -> str | None:
        return shutil.which(self.ffmpeg_path) or shutil.which("ffmpeg")

    def resolve_ffprobe(self) -> str | None:
        return shutil.which(self.ffprobe_path) or shutil.which("ffprobe")

    def ensure_temp_dir(self) -> Path:
        path = Path(self.temp_video_dir).resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
