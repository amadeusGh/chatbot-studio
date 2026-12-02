"""FastAPI application entry point."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import BASE_DIR, CORS_ORIGINS
from .database import init_db, utcnow
from .routers import (
    auth,
    bots,
    campaigns,
    context,
    conversations,
    logs,
    settings,
    stats,
    webhooks,
)
from .serializers import iso
from .services.logs import setup_logging

setup_logging("api", "api.log")
logger = logging.getLogger("api")

FRONTEND_DIST = BASE_DIR.parent / "frontend" / "dist"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    logger.info("Database initialised at startup")
    yield
    logger.info("API shutting down")


app = FastAPI(
    title="ChatBot Studio API",
    version="1.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for router in (
    auth.router,
    bots.router,
    campaigns.router,
    context.router,
    conversations.router,
    logs.router,
    stats.router,
    settings.router,
    webhooks.router,
):
    app.include_router(router)


@app.get("/api/health", tags=["system"])
def health():
    return {"status": "ok", "time": iso(utcnow()), "version": "1.0.0"}


if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = (FRONTEND_DIST / full_path).resolve()
        try:
            candidate.relative_to(FRONTEND_DIST.resolve())
        except ValueError:
            raise HTTPException(status_code=404, detail="Not found")
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(FRONTEND_DIST / "index.html")
else:
    @app.get("/", include_in_schema=False)
    def dev_root():
        return {
            "message": "API is running. Build the Vue frontend with 'npm run build' in /frontend, "
            "or use the Vite dev server on port 5173."
        }
