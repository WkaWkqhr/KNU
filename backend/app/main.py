from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import edtech, feedback, plugins, sessions, students, telemetry, video, ws
from app.api.deps import build_services
from app.config import Settings, get_settings
from app.db.database import create_tables, dispose_engine, init_engine
from app.plugins.example.plugin import ExampleObserverPlugin
from app.plugins.korean_writing.plugin import KoreanWritingSupportPlugin

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        init_engine(cfg.database_url)
        await create_tables()
        services = build_services(cfg)
        services.plugin_manager.register(ExampleObserverPlugin())
        services.plugin_manager.register(KoreanWritingSupportPlugin(services.voyage_service))
        app.state.services = services

        async def _orphan_temp_sweeper() -> None:
            while True:
                try:
                    await asyncio.sleep(cfg.temp_cleanup_interval_sec)
                    removed = services.video_manager.cleanup_expired_files()
                    if removed:
                        logger.info("Cleaned up %d expired temporary video files", removed)
                except asyncio.CancelledError:
                    break
                except Exception:
                    continue

        sweeper_task = asyncio.create_task(_orphan_temp_sweeper(), name="temp-video-sweeper")
        try:
            yield
        finally:
            sweeper_task.cancel()
            await services.pipeline.shutdown()
            await dispose_engine()

    app = FastAPI(
        title="Robo (로보) — Real-Time Handwriting Observation Platform API",
        version="1.0.0",
        description=(
            "Teacher-in-the-loop educational AI platform observing paper handwriting processes "
            "via OpenAI GPT-6.3 Astra video_read, Voyage semantic vectors, and subject plugins."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health", tags=["health"])
    async def health() -> dict:
        services = app.state.services
        return {
            "status": "ok",
            "model": cfg.openai_model,
            "effective_ai_mode": cfg.effective_ai_mode,
            "has_openai_api_key": cfg.has_openai_api_key,
            "has_voyage_api_key": cfg.has_voyage_api_key,
            "voyage_model": cfg.voyage_model,
            "retain_raw_video": cfg.retain_raw_video,
            "registered_plugins": [p.metadata.plugin_id for p in services.plugin_manager.list_registered()],
        }

    app.include_router(sessions.router)
    app.include_router(students.router)
    app.include_router(video.router)
    app.include_router(feedback.router)
    app.include_router(plugins.router)
    app.include_router(telemetry.router)
    app.include_router(edtech.router)
    app.include_router(ws.router)

    return app


app = create_app()
