"""FastAPI entry point for Paceasso."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import time
import uuid
from collections.abc import AsyncIterator, MutableMapping
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .api.gallery import router as gallery_router
from .api.niche import router as niche_router
from .api.pages import router as pages_router
from .api.routes import router
from .llm.factory import visitor_scope
from .logging_config import (
    bind_request_id,
    configure_logging,
    reset_request_id,
)
from .tools import ready_finds

configure_logging()
log = logging.getLogger(__name__)

_CONTENT_SECURITY_POLICY = "; ".join(
    (
        "default-src 'self'",
        "base-uri 'self'",
        "connect-src 'self' https://tiles.openfreemap.org",
        "font-src 'self' data:",
        "form-action 'self'",
        "frame-ancestors 'none'",
        "img-src 'self' data: blob: https://tile.openstreetmap.org https://tiles.openfreemap.org https://res.cloudinary.com",
        "media-src 'self' data: blob:",
        "object-src 'none'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline'",
        "worker-src 'self' blob:",
    )
)

_SECURITY_HEADERS = {
    "Content-Security-Policy": _CONTENT_SECURITY_POLICY,
    "Permissions-Policy": "camera=(), geolocation=(self), microphone=(), payment=(), usb=()",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
}

_HASHED_ASSET = re.compile(r"^assets/.+-[A-Za-z0-9_-]{8,}\.[^/]+$")
_HASHED_PUBLIC_ASSET = re.compile(r"^[^/]+-[0-9a-f]{12}\.[^/]+$")


class WalkthroughDiagnostic(BaseModel):
    code: Literal[
        "worker_failed", "rate_limited", "resource_missing", "service_unavailable",
        "request_blocked", "map_data_failed", "render_failed", "map_error",
        "webgl_unsupported", "timeout",
    ]
    phase: Literal["initializing", "loading", "rendering"]
    resource: Literal["worker", "style", "sprite", "glyph", "tile", "unknown"]
    http_status: int | None = Field(default=None, ge=100, le=599)
    detail: str = Field(max_length=240)


class CachedSPAStaticFiles(StaticFiles):
    """Cache fingerprinted bundles long-term without pinning the SPA entry point."""

    async def get_response(self, path: str, scope: MutableMapping[str, Any]):
        response = await super().get_response(path, scope)
        if response.status_code != 200:
            return response
        normalized_path = scope["path"].lstrip("/")
        if _HASHED_ASSET.fullmatch(normalized_path) or _HASHED_PUBLIC_ASSET.fullmatch(normalized_path):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        elif normalized_path.endswith(".html") or normalized_path in {"", "."}:
            response.headers["Cache-Control"] = "no-cache"
        else:
            response.headers["Cache-Control"] = "public, max-age=86400"
        return response


@asynccontextmanager
async def _lifespan(_: FastAPI) -> AsyncIterator[None]:
    # Behind the start, which a small server needs most of a minute for.
    reading = asyncio.create_task(asyncio.to_thread(ready_finds.cities))
    yield
    await reading


def create_app() -> FastAPI:
    app = FastAPI(
        title="Paceasso",
        description="GPS Art Wizzard: generate and evaluate GPS-art route candidates from natural-language prompts. "
        "Road matching requires a configured routing provider, and every result must be reviewed "
        "for local access, safety, and current conditions before use.",
        version="0.1.0",
        lifespan=_lifespan,
    )
    origins = os.getenv("WEB_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in origins.split(",") if o.strip()],
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID", "Retry-After"],
    )

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):
        response = await call_next(request)
        for name, value in _SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        return response

    @app.middleware("http")
    async def request_logging(request: Request, call_next):
        visitor_id = request.cookies.get("paceasso_visitor", "")
        new_visitor = re.fullmatch(r"[0-9a-f]{32}", visitor_id) is None
        if new_visitor:
            visitor_id = uuid.uuid4().hex
        supplied_id = request.headers.get("x-request-id", "").strip()
        request_id = (
            supplied_id
            if supplied_id
            and len(supplied_id) <= 80
            and all(char.isalnum() or char in "._:-" for char in supplied_id)
            else uuid.uuid4().hex
        )
        token = bind_request_id(request_id)
        started = time.perf_counter()
        request_log = log.debug if request.url.path == "/health" else log.info
        request_log(
            "HTTP request started",
            extra={
                "event": "http.request.started",
                "method": request.method,
                "path": request.url.path,
            },
        )
        try:
            with visitor_scope(visitor_id):
                response = await call_next(request)
            if request.url.path == "/" or (new_visitor and request.method == "POST"):
                response.set_cookie(
                    "paceasso_visitor", visitor_id, max_age=365 * 24 * 60 * 60,
                    httponly=True,
                    secure=request.url.scheme == "https" or os.getenv("APP_ENV", "local") == "production",
                    samesite="lax",
                )
                response.headers["Cache-Control"] = "no-store"
            duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
            response.headers["X-Request-ID"] = request_id
            request_log(
                "HTTP request completed",
                extra={
                    "event": "http.request.completed",
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "duration_ms": duration_ms,
                },
            )
            return response
        except Exception:
            log.exception(
                "HTTP request failed",
                extra={
                    "event": "http.request.failed",
                    "method": request.method,
                    "path": request.url.path,
                    "duration_ms": round(
                        (time.perf_counter() - started) * 1000.0,
                        2,
                    ),
                },
            )
            raise
        finally:
            reset_request_id(token)

    @app.post("/walkthrough-diagnostics", status_code=204)
    async def walkthrough_diagnostics(diagnostic: WalkthroughDiagnostic) -> None:
        log.warning(
            "Virtual walkthrough client error",
            extra={
                "event": "walkthrough.client.error",
                "map_error_code": diagnostic.code,
                "map_phase": diagnostic.phase,
                "map_resource": diagnostic.resource,
                "map_http_status": diagnostic.http_status,
                "map_detail": diagnostic.detail,
            },
        )

    app.include_router(router)
    app.include_router(gallery_router)
    app.include_router(niche_router)
    app.include_router(pages_router)

    # Serve the built SPA (frontend/dist) at / when present. Routes registered
    # above (/health, /generate, /docs) take precedence over this catch-all.
    spa_dir = Path(__file__).resolve().parent.parent / "frontend" / "dist"
    if spa_dir.is_dir():
        app.mount("/", CachedSPAStaticFiles(directory=str(spa_dir), html=True), name="spa")
    return app


app = create_app()


def run() -> None:
    """Console-script entrypoint: ``paceasso``."""
    import uvicorn

    from .config import get_settings
    from .llm.opencode_cli_runtime import managed_opencode_server

    host = os.getenv("API_HOST", "127.0.0.1")
    port_value = os.getenv("PORT") or os.getenv("API_PORT") or "8000"
    port = int(port_value)
    with managed_opencode_server(get_settings().llm):
        uvicorn.run(
            "gps_art_wizzard.main:app",
            host=host,
            port=port,
            reload=False,
            log_config=None,
            access_log=False,
        )


if __name__ == "__main__":
    run()
