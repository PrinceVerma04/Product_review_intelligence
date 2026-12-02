"""FastAPI application factory.

Run locally:  ``uvicorn app.main:app --reload`` (from ``backend/``)
"""

from __future__ import annotations

import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import __version__
from app.api.routes import router
from app.core.config import Settings, get_settings
from app.core.errors import AppError, RateLimitedError
from app.core.logging import configure_logging, get_logger
from app.core.ratelimit import RateLimiter
from app.db.session import configure_engine, create_all, run_migrations, session_factory

log = get_logger("app")
MAX_BODY_BYTES = 3 * 1024 * 1024


def create_app(settings: Settings | None = None, *, start_worker: bool | None = None, migrate: bool | None = None,
               worker=None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_json, settings.secret_values())

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configure_engine(settings.database_url)
        do_migrate = settings.auto_migrate if migrate is None else migrate
        if do_migrate:
            run_migrations(settings.database_url)
        else:
            create_all()
        app.state.rate_limiter = RateLimiter(settings)
        run_worker = (settings.worker_mode == "embedded") if start_worker is None else start_worker
        app.state.worker = None
        if run_worker:
            from app.workers.queue import Worker

            app.state.worker = worker or Worker(settings, session_factory())
            app.state.worker.start_background()
        log.info("api started", extra={"fields": {"mode": settings.app_mode, "worker": bool(run_worker),
                                                  "llm": settings.llm_provider,
                                                  "embedding": settings.embedding_provider}})
        yield
        if app.state.worker is not None:
            app.state.worker.stop()

    app = FastAPI(
        title="YouTube Product Review Intelligence API",
        version=__version__,
        description=("Evidence-grounded, multilingual summaries of YouTube product reviews: transcript + "
                     "description + comments -> aspects, sentiment, conflicts, cited summary and RAG chat."),
        lifespan=lifespan,
    )
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list(), allow_credentials=False,
                       allow_methods=["GET", "POST"], allow_headers=["Content-Type", "X-Admin-Token"])

    @app.middleware("http")
    async def guard(request: Request, call_next):
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > MAX_BODY_BYTES:
            return JSONResponse({"error": {"code": "payload_too_large", "message": "Request body is too large."}},
                                status_code=413)
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("X-Frame-Options", "DENY")
        if not request.url.path.startswith(("/api", "/docs", "/redoc", "/openapi.json")):
            response.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'self'; img-src 'self' data: https://i.ytimg.com; style-src 'self' 'unsafe-inline'; "
                "script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'")
        return response

    @app.exception_handler(AppError)
    async def app_error(_request: Request, exc: AppError):
        headers = None
        if isinstance(exc, RateLimitedError):
            headers = {"Retry-After": str(max(1, 60 - int(time.time()) % 60))}  # fixed one-minute windows
        return JSONResponse({"error": exc.to_dict()}, status_code=exc.status_code, headers=headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, exc: RequestValidationError):
        fields = [".".join(str(p) for p in e.get("loc", [])[1:]) or "body" for e in exc.errors()]
        return JSONResponse({"error": {"code": "validation_error",
                                       "message": "Invalid request: check " + ", ".join(sorted(set(fields))) + "."}},
                            status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_request: Request, exc: StarletteHTTPException):
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return JSONResponse({"error": {"code": code, "message": str(exc.detail)}}, status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def unhandled(_request: Request, exc: Exception):
        log.error("unhandled error", exc_info=exc)
        return JSONResponse({"error": {"code": "internal_error", "message": "Something went wrong."}},
                            status_code=500)

    app.include_router(router)

    dist = Path(settings.frontend_dist)
    if settings.serve_frontend and (dist / "index.html").exists():
        index = dist / "index.html"

        @app.get("/{path:path}", include_in_schema=False)
        async def spa(path: str):
            candidate = (dist / path).resolve()
            if path and candidate.is_file() and dist.resolve() in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(index)

    return app


app = create_app()
