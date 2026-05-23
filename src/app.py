"""
FastAPI application factory.

Run locally::

    uv run uvicorn src.app:app --reload --port 8000

Production-ish (no reload)::

    uv run uvicorn src.app:app --host 0.0.0.0 --port 8000

When ``frontend/dist`` exists (after ``npm run build``), it is mounted at
``/`` so the React SPA is served from the same origin as the API.
"""
from __future__ import annotations

import logging
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from src.auth.db import dispose_engine
from src.auth.admin_router import router as admin_router
from src.auth.audit_router import router as audit_router
from src.auth.router import router as auth_router
from src.core.configs import config
from src.routers.admin_schema import router as admin_schema_router
from src.routers import router as api_router
from src.routers.connections import router as connections_router
from src.routers.dashboard import router as dashboard_router
from src.routers.knowledge import router as knowledge_router
from src.routers.model_providers import router as model_providers_router
from src.routers.threads import router as threads_router
from src.routers.workspaces import router as workspaces_router

load_dotenv(override=True)

logging.basicConfig(
    level=getattr(logging, config.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s — %(message)s",
)
logger = logging.getLogger("sql-agents")


def create_app() -> FastAPI:
    app = FastAPI(
        title="SQL Agents API",
        version="0.1.0",
        description="Multi-agent NL-to-SQL system over PostgreSQL",
    )

    app.add_middleware(
        SessionMiddleware,
        secret_key=config.APP_SECRET_KEY,
        session_cookie="sa_oauth_state",
        same_site="lax",
        https_only=config.SESSION_COOKIE_SECURE,
    )

    frontend_origins = [config.FRONTEND_BASE_URL]
    if config.FRONTEND_BASE_URL == "http://localhost:5173":
        frontend_origins.append("http://127.0.0.1:5173")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=frontend_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router)
    app.include_router(threads_router)
    app.include_router(auth_router)
    app.include_router(admin_router)
    app.include_router(audit_router)
    app.include_router(admin_schema_router)
    app.include_router(connections_router)
    app.include_router(knowledge_router)
    app.include_router(model_providers_router)
    app.include_router(dashboard_router)
    app.include_router(workspaces_router)

    @app.on_event("shutdown")
    async def _shutdown_db() -> None:
        await dispose_engine()

    @app.get("/api")
    def api_root() -> JSONResponse:
        return JSONResponse({
            "service": "sql-agents",
            "version": "0.1.0",
            "endpoints": [
                "/api/health",
                "/api/schema",
                "/api/tables/preview",
                "/api/agents",
                "/api/route",
                "/api/query",
                "/api/agents/{name}",
                "/api/threads",
                "/api/threads/{thread_id}/turns",
                "/api/auth/me",
                "/api/auth/logout",
                "/api/workspaces",
                "/api/workspaces/{id}/switch",
                "/api/admin/users",
                "/api/admin/audit",
                "/api/admin/schema",
                "/api/admin/schema/tables/preview",
                "/api/knowledge/instructions",
                "/api/knowledge/sql-pairs",
                "/api/model-providers",
                "/api/dashboard",
                "/api/dashboard/tiles",
            ],
        })

    _mount_frontend(app)
    return app


def _mount_frontend(app: FastAPI) -> None:
    """Mount the built Vite SPA when present."""
    project_root = Path(__file__).resolve().parent.parent
    dist_dir = project_root / "frontend" / "dist"
    if not dist_dir.exists():
        logger.info("frontend/dist not found — SPA disabled. Run `npm run build` in frontend/.")
        return

    assets_dir = dist_dir / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    fonts_dir = dist_dir / "fonts"
    if fonts_dir.exists():
        app.mount("/fonts", StaticFiles(directory=str(fonts_dir)), name="fonts")

    index_html = dist_dir / "index.html"

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str) -> FileResponse:
        candidate = dist_dir / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(index_html)

    logger.info("Mounted frontend SPA from %s", dist_dir)


app = create_app()
