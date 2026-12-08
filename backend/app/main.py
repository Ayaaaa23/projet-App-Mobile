from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

from backend.app.core.config import settings
from backend.app.core.database import create_tables, engine
from backend.app.routers.ai import router as ai_router
from backend.app.routers.ads import router as ads_router
from backend.app.routers.auth import router as auth_router
from backend.app.routers.brands import router as brands_router
from backend.app.routers.health import router as health_router
from backend.app.routers.tts import router as tts_router
from backend.app.routers.audio import router as audio_router


def create_app(database_engine: Engine = engine) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        create_tables(database_engine)
        yield

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
    )
    app.state.session_factory = sessionmaker(
        bind=database_engine,
        autoflush=False,
        expire_on_commit=False,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(auth_router)
    app.include_router(ai_router)
    app.include_router(brands_router)
    app.include_router(ads_router)
    app.include_router(health_router)
    app.include_router(tts_router)
    app.include_router(audio_router)
    return app


app = create_app()
