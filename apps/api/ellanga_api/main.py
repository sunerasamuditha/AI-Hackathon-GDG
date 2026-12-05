"""Ellanga 2.0 API: one origin serving the basin digital twin, Google AI features and the web app.

Routers:
  basin  registry of every mapped tank, map geometry, scenario plans, tank detail
  geo    live rainfall forecast (Google Maps Platform Weather API), Earth Engine map layers
  ai     Gemini on Vertex AI: situation briefs, plan explanations, field triage, alerts, copilot
  lab    transparency: evaluations, data provenance, edge telemetry and safety demos

Nothing slow or networked runs at import; scenario plans are warmed in a background thread at startup.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from ellanga_api.ai import tools as ai_tools
from ellanga_api.ai.client import GeminiService
from ellanga_api.basin.service import BasinService
from ellanga_api.config import Settings, find_repo_root, get_settings
from ellanga_api.routes import ai as ai_routes
from ellanga_api.routes import basin as basin_routes
from ellanga_api.routes import edge as edge_routes
from ellanga_api.routes import geo as geo_routes
from ellanga_api.routes import lab as lab_routes
from ellanga_api.routes import live as live_routes
from ellanga_api.security import ModelArmorGuard
from ellanga_api.store import RecordStore

log = logging.getLogger("ellanga")
# httpx logs every request URL at INFO; keep third-party request logs (and URLs) out of the app log.
for _noisy in ("httpx", "httpcore", "google_genai", "google.adk"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)

A2A_MAX_BODY = 64_000  # bytes: an A2A message is a few lines of text

LANGUAGES = [
    {"code": "en", "label": "English"},
    {"code": "si", "label": "සිංහල"},
    {"code": "ta", "label": "தமிழ்"},
]


def _build_agents(settings: Settings, ai: GeminiService, guard: ModelArmorGuard) -> tuple[Any, Any, Any]:
    """The ADK copilot, its A2A server and the MCP server. Each is optional; failures are only logged."""
    copilot = a2a_app = mcp_app = None
    try:
        from ellanga_api import mcp_basin

        mcp_app = mcp_basin.asgi_app()
    except Exception:  # pragma: no cover - depends on installed mcp
        log.exception("MCP server unavailable")
    if settings.vertex_ready:
        try:
            from ellanga_api.ai.copilot import Copilot, build_a2a_app

            copilot = Copilot(settings, ai, guard)
            a2a_app = build_a2a_app(copilot.agent, settings.a2a_base_url)
        except Exception:  # pragma: no cover - depends on installed ADK / A2A
            log.exception("ADK copilot or A2A server unavailable")
    return copilot, a2a_app, mcp_app


def create_app(settings: Settings | None = None, *, warm: bool = True) -> FastAPI:
    settings = settings or get_settings()
    basin = BasinService(settings.resolved_basin_data_dir, settings.resolved_cache_dir)
    ai = GeminiService(settings, settings.resolved_cache_dir)

    def forecast_fn() -> dict[str, Any]:
        return geo_routes.get_forecast(settings, basin)

    ai_tools.bind(basin, forecast_fn if settings.weather_api_key else None)
    guard = ModelArmorGuard(settings)
    copilot, a2a_app, mcp_app = _build_agents(settings, ai, guard)

    def brief_live() -> None:
        """After each live refresh, write the live brief once per language so visitors never wait."""
        if not (ai.available and settings.prewarm_ai):
            return
        from ellanga_api.ai.features import situation_brief

        for lang in ("en", "si", "ta"):
            try:
                situation_brief(ai, basin, "live", lang)
            except Exception as exc:  # generated again on first request
                log.warning("Live brief %s failed: %s", lang, exc)

    live = None
    if settings.live_enabled:
        from ellanga_api.basin.live import LiveService

        live = LiveService(
            basin,
            forecast_fn if settings.weather_api_key else None,
            refresh_s=settings.live_refresh_s,
            after_refresh=brief_live,
            ee_project=settings.ee_project,
        )
    sub_apps = [a for a in (a2a_app, mcp_app) if a is not None]

    def warm_all() -> None:
        basin.warm()
        if settings.weather_api_key:
            try:
                forecast_fn()
            except Exception as exc:  # the forecast is fetched again on first request
                log.warning("Forecast warm-up failed: %s", exc)
        if ai.available and settings.prewarm_ai:
            # Situation briefs use the slower reasoning model; write them once so visitors never wait.
            from concurrent.futures import ThreadPoolExecutor

            from ellanga_api.ai.features import situation_brief

            jobs = [(k, lang) for k in ("ditwah_2025", "yala_2026") for lang in ("en", "si", "ta")]
            with ThreadPoolExecutor(max_workers=3) as pool:
                for (k, lang), fut in zip(
                    jobs, [pool.submit(situation_brief, ai, basin, k, lang) for k, lang in jobs], strict=True
                ):
                    try:
                        fut.result()
                    except Exception as exc:  # a brief is generated again on first request
                        log.warning("Brief warm-up %s/%s failed: %s", k, lang, exc)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if warm:
            threading.Thread(target=warm_all, name="basin-warm", daemon=True).start()
            if live is not None:
                # Cloud Run gives full CPU while a container starts but throttles it between requests, so the
                # first Live mode build happens here (at most 90 s); later ones come from the scheduler.
                first = threading.Thread(target=live.refresh_all, name="live-first", daemon=True)
                first.start()
                first.join(timeout=90)
                live.start(first_wait=live.refresh_s if live.status.get("state") == "ready" else 0.0)
        async with AsyncExitStack() as stack:
            for sub in sub_apps:  # mounted sub-apps do not get lifespan events on their own
                await stack.enter_async_context(sub.router.lifespan_context(sub))
            yield
        if live is not None:
            live.stop()

    app = FastAPI(
        title="Ellanga — Anuradhapura tank cascades digital twin",
        version="2.0.0",
        description=(
            "Real tanks, real weather, satellite evidence and Google AI "
            "for Sri Lanka's village tank cascades."
        ),
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.basin = basin
    app.state.ai = ai
    app.state.guard = guard
    app.state.copilot = copilot
    app.state.live = live
    app.state.store = RecordStore(settings)
    app.state.reports = app.state.store.recent("field_reports", 200)
    app.state.approvals = app.state.store.recent("approvals", 200)
    app.state.edge = edge_routes.make_processor(basin, settings.edge_hmac_secret)
    app.state.edge_readings = edge_routes.readings_buffer()
    # Sensor readings survive restarts: reload them, and the replay guard's last sequence number per device
    for r in app.state.store.recent("edge_readings", 300):
        app.state.edge_readings.append(r)
        dev, seq = r.get("device_id"), r.get("seq_no")
        if isinstance(dev, str) and isinstance(seq, int):
            app.state.edge.last_seq_by_device[dev] = max(seq, app.state.edge.last_seq_by_device.get(dev, -1))

    @app.middleware("http")
    async def limit_agent_calls(request: Request, call_next: Any) -> Any:
        """The A2A endpoint calls Gemini too: same per-visitor AI rate limit, plus a body size cap."""
        if request.method == "POST" and request.url.path.startswith("/a2a"):
            try:
                size = int(request.headers.get("content-length") or 0)
            except ValueError:
                size = 0
            if size > A2A_MAX_BODY:
                return JSONResponse(status_code=413, content={"detail": "Message too large."})
        if (
            request.method == "POST"
            and request.url.path.startswith("/a2a")
            and ai_routes.over_limit(ai_routes.client_ip(request))
        ):
            return JSONResponse(
                status_code=429, content={"detail": "Too many requests. Please wait a minute."}
            )
        return await call_next(request)

    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    @app.get("/api/health", tags=["meta"])
    def health() -> dict[str, Any]:
        reg = basin.registry.raw
        return {
            "status": "ok",
            "service": "ellanga-api",
            "version": app.version,
            "tanks": reg["counts"]["tanks"],
            "cascades": reg["counts"]["cascades"],
            "data_fingerprint": basin.fingerprint,
            "earth_engine_data": reg["earth_engine"],
            "satellite_data": basin.registry.satellite is not None,
            "integrations": {
                "vertex_ai": settings.vertex_ready,
                "maps": bool(settings.maps_browser_key),
                "weather": bool(settings.weather_api_key),
                "earth_engine": bool(reg["earth_engine"]),
                "decisions_api_key": bool(settings.gemini_api_key),
                "model_armor": settings.enable_model_armor and settings.has_gcp_project,
                "records": app.state.store.kind,
            },
            "agents": {
                "copilot": "Google ADK" if copilot is not None else None,
                "a2a_card": "/a2a/.well-known/agent-card.json" if a2a_app is not None else None,
                "mcp": "/mcp/" if mcp_app is not None else None,
            },
            "models": {  # only models the app actually calls
                "primary": settings.model_primary,
                "reasoning": settings.model_arbitrator,
                "decisions": settings.model_decision,
                "tts": settings.model_tts,
            },
            "live": app.state.live.status if app.state.live is not None else {"state": "off"},
        }

    @app.get("/api/config", tags=["meta"])
    def config() -> dict[str, Any]:
        """Public runtime configuration for the web app (the Maps key is referrer-restricted)."""
        reg = basin.registry.raw
        return {
            "maps_api_key": settings.maps_browser_key or None,
            "study_area": reg["study_area"],
            "languages": LANGUAGES,
            "features": {
                "forecast": bool(settings.weather_api_key),
                "ai": settings.vertex_ready,
                "copilot": copilot is not None,
                "earth_engine": bool(reg["earth_engine"]),
            },
        }

    app.include_router(basin_routes.router)
    app.include_router(geo_routes.router)
    app.include_router(ai_routes.router)
    app.include_router(lab_routes.router)
    app.include_router(live_routes.router)
    app.include_router(edge_routes.router)

    if a2a_app is not None:
        app.mount("/a2a", a2a_app, name="a2a")

        @app.get("/.well-known/agent-card.json", include_in_schema=False)
        def agent_card_root() -> RedirectResponse:
            return RedirectResponse("/a2a/.well-known/agent-card.json", status_code=307)

    if mcp_app is not None:
        app.mount("/mcp", mcp_app, name="mcp")

    web_dist = find_repo_root() / "apps" / "web" / "dist"
    if web_dist.is_dir():
        assets_dir = web_dist / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="web-assets")

        @app.get("/{full_path:path}", include_in_schema=False, response_model=None)
        def serve_spa(full_path: str) -> FileResponse | RedirectResponse:
            if full_path in ("a2a", "mcp"):
                return RedirectResponse(f"/{full_path}/", status_code=307)
            if full_path.startswith(("api/", "a2a/", "mcp/", ".well-known/")):
                raise HTTPException(status_code=404, detail="No such endpoint.")
            try:
                candidate = (web_dist / full_path).resolve()
                found = bool(full_path) and candidate.is_file() and web_dist.resolve() in candidate.parents
            except (OSError, ValueError):  # e.g. a NUL byte in the path
                found = False
            if found:
                return FileResponse(str(candidate))
            return FileResponse(str(web_dist / "index.html"))

    return app


app = create_app()
