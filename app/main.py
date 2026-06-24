"""Layer 4 (Application Services): FastAPI entrypoint wiring all layers."""
from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

from app.api import (
    routes_admin,
    routes_auth,
    routes_chat,
    routes_conversations,
    routes_ingest,
)
from app.config import get_settings
from app.logging_conf import configure_logging

WEB_DIR = Path(__file__).resolve().parent.parent / "web"

# Layer 10 — observability. Scraped by monitoring/prometheus.yml at /metrics.
# Counter auto-appends _total -> exposed as shh_requests_total.
REQUESTS = Counter(
    "shh_requests", "Total HTTP requests", ["method", "path", "status"]
)
LATENCY = Histogram(
    "shh_request_duration_seconds", "HTTP request latency (seconds)", ["method", "path"]
)


def _metric_path(request: Request) -> str:
    """Low-cardinality label: prefer the matched route template; collapse static."""
    route = request.scope.get("route")
    if route is not None and getattr(route, "path", None):
        return route.path
    p = request.url.path
    return "/ui" if p.startswith("/ui") else p


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    from app.data.seed import init_db_and_seed

    init_db_and_seed()
    logging.getLogger("app").info("startup complete", extra={"route": "lifespan"})
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

    @app.middleware("http")
    async def _observe(request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        elapsed = time.perf_counter() - start
        path = _metric_path(request)
        REQUESTS.labels(request.method, path, response.status_code).inc()
        LATENCY.labels(request.method, path).observe(elapsed)
        return response

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    app.include_router(routes_admin.router)
    app.include_router(routes_auth.router)
    app.include_router(routes_chat.router)
    app.include_router(routes_ingest.router)
    app.include_router(routes_conversations.router)
    app.include_router(routes_conversations.search_router)

    if WEB_DIR.exists():
        app.mount("/ui", StaticFiles(directory=str(WEB_DIR), html=True), name="ui")

        @app.get("/", include_in_schema=False)
        def index() -> RedirectResponse:
            # Entry point is the standalone sign-in page.
            return RedirectResponse(url="/ui/signin.html")

    return app


app = create_app()
