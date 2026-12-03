import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.api.routes import router as api_router
from app.api.benchmark import router as benchmark_router
from app.api.auth import router as auth_router
from app.api.evaluation import router as evaluation_router
from app.api.api_keys import router as api_keys_router
from app.api.conversations import router as conversations_router
from app.core.config import settings
from app.database.database import create_tables


create_tables()


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
)


_DEFAULT_ORIGINS = [
    "http://localhost",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]
_EXTRA_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "").split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=[*_DEFAULT_ORIGINS, *_EXTRA_ORIGINS],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(health_router)
app.include_router(api_router, prefix="/api/v1")
app.include_router(benchmark_router, prefix="/api/v1")
app.include_router(auth_router, prefix="/api/v1")
app.include_router(evaluation_router, prefix="/api/v1")
app.include_router(api_keys_router, prefix="/api/v1")
app.include_router(conversations_router, prefix="/api/v1")