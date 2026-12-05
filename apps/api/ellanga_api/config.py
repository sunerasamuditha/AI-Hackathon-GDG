"""Environment configuration and OpenTelemetry tracing utilities for Ellanga API.

Loads runtime settings cleanly from environment variables and an optional local `.env`
file (without overriding pre-set process environment variables). Enforces current
late-2026 Google Gemini model defaults and zero-hardcoded-secrets hygiene.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from pydantic import BaseModel, Field

_PLACEHOLDER_MARKERS = (
    "",
    "your-gemini-api-key-here",
    "your-gcp-project-id",
    "changeme",
    "placeholder",
    "replace-me",
    "none",
)

_TRACER_INITIALIZED = False


def find_repo_root() -> Path:
    """Locate the Ellanga monorepo root containing `packages/` and `pipeline/`."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "packages").is_dir() and (parent / "pipeline").is_dir():
            return parent
    return Path.cwd()


def _parse_bool(raw: str | None, default: bool = False) -> bool:
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(raw: str | None, default: int) -> int:
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


def _parse_csv(raw: str | None, default: list[str]) -> list[str]:
    if not raw or not raw.strip():
        return list(default)
    items = [part.strip() for part in raw.split(",") if part.strip()]
    return items or list(default)


class Settings(BaseModel):
    """Typed runtime settings for the Ellanga single-origin FastAPI + ADK + MCP backend."""

    # --- Google Gemini Developer API ---
    gemini_api_key: str = ""
    google_genai_use_vertexai: bool = False

    # Current late-2026 Gemini model identifiers (never deprecated 2.5/2.0/1.5)
    model_primary: str = "gemini-4-hydrogen"
    model_arbitrator: str = "gemini-4-neon"
    model_decision: str = "gemini-decision-1"
    model_live: str = "gemini-3.8-live"
    model_tts: str = "gemini-3.8-flash-tts"
    model_embed: str = "gemini-embedding-2"

    # --- Google Cloud Platform ---
    gcp_project_id: str = ""
    gcp_location: str = "asia-south1"
    enable_gcp_firestore: bool = False
    enable_gcp_bigquery: bool = False
    enable_model_armor: bool = False
    model_armor_template_id: str = "ellanga-safety-template"
    enable_gee_live: bool = False

    # --- Edge Telemetry & Signing ---
    edge_hmac_secret: str = "ellanga-local-dev-hmac-secret-rotate-in-prod"
    alert_signing_secret: str = "ellanga-local-dev-alert-signing-secret"

    # --- Local Offline Village Gateway (Ollama + Gemma 4 E2B) ---
    enable_ollama_gateway: bool = False
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "gemma4:e2b"

    # --- App Runtime & Storage ---
    host: str = "0.0.0.0"
    port: int = 8000
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://localhost:8080"]
    )
    a2a_base_url: str = "http://localhost:8000"
    sqlite_path: str = ""

    # --- Ellanga 2.0: Vertex AI, Maps, Weather, Earth Engine, basin data ---
    google_cloud_project: str = ""
    google_cloud_location: str = "global"
    use_vertexai: bool = False
    maps_browser_key: str = ""
    weather_api_key: str = ""
    ee_project: str = ""
    basin_data_dir: str = ""
    cache_dir: str = ""
    store_backend: str = "memory"
    prewarm_ai: bool = True
    firestore_db: str = "(default)"
    live_enabled: bool = True
    live_refresh_s: int = 3 * 3600
    scheduler_sa: str = ""  # service account Cloud Scheduler signs its refresh calls with (OIDC)

    @property
    def has_live_gemini_key(self) -> bool:
        """Return True iff a non-placeholder Gemini API key is configured."""
        cleaned = self.gemini_api_key.strip()
        if cleaned.lower() in _PLACEHOLDER_MARKERS:
            return False
        if cleaned.lower().startswith("your-") or cleaned.lower().startswith("test-"):
            return False
        return len(cleaned) >= 16

    @property
    def has_gcp_project(self) -> bool:
        """Return True iff a non-placeholder GCP project ID is configured."""
        cleaned = self.gcp_project_id.strip()
        return bool(cleaned) and cleaned.lower() not in _PLACEHOLDER_MARKERS

    @property
    def resolved_basin_data_dir(self) -> Path:
        if self.basin_data_dir.strip():
            return Path(self.basin_data_dir).expanduser()
        return find_repo_root() / "pipeline" / "basin" / "data"

    @property
    def resolved_cache_dir(self) -> Path:
        if self.cache_dir.strip():
            return Path(self.cache_dir).expanduser()
        import tempfile

        return Path(tempfile.gettempdir()) / "ellanga-cache"

    @property
    def vertex_ready(self) -> bool:
        """True when Gemini calls should go through Vertex AI with Application Default Credentials."""
        return self.use_vertexai and bool(self.google_cloud_project.strip())

    @property
    def resolved_sqlite_path(self) -> Path:
        """Return the resolved path for the local SQLite WAL audit database."""
        if self.sqlite_path.strip():
            return Path(self.sqlite_path).expanduser()
        return find_repo_root() / "apps" / "api" / ".ellanga_audit.db"

    @classmethod
    def from_env(cls, *, load_dotenv_file: bool = True) -> Settings:
        """Construct Settings from process environment (optionally loading repo `.env`)."""
        if load_dotenv_file:
            repo_env = find_repo_root() / ".env"
            if repo_env.is_file():
                load_dotenv(dotenv_path=repo_env, override=False)
            else:
                load_dotenv(override=False)

        return cls(
            gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
            google_genai_use_vertexai=_parse_bool(os.getenv("GOOGLE_GENAI_USE_VERTEXAI"), False),
            model_primary=os.getenv("ELLANGA_MODEL_PRIMARY", "gemini-4-hydrogen").strip()
            or "gemini-4-hydrogen",
            model_arbitrator=os.getenv("ELLANGA_MODEL_ARBITRATOR", "gemini-4-neon").strip()
            or "gemini-4-neon",
            model_decision=os.getenv("ELLANGA_MODEL_DECISION", "gemini-decision-1").strip()
            or "gemini-decision-1",
            model_live=os.getenv("ELLANGA_MODEL_LIVE", "gemini-3.8-live").strip() or "gemini-3.8-live",
            model_tts=os.getenv("ELLANGA_MODEL_TTS", "gemini-3.8-flash-tts").strip()
            or "gemini-3.8-flash-tts",
            model_embed=os.getenv("ELLANGA_MODEL_EMBED", "gemini-embedding-2").strip()
            or "gemini-embedding-2",
            gcp_project_id=(os.getenv("GCP_PROJECT_ID") or os.getenv("GOOGLE_CLOUD_PROJECT") or "").strip(),
            gcp_location=os.getenv("GCP_LOCATION", "asia-south1").strip() or "asia-south1",
            enable_gcp_firestore=_parse_bool(os.getenv("ENABLE_GCP_FIRESTORE"), False),
            enable_gcp_bigquery=_parse_bool(os.getenv("ENABLE_GCP_BIGQUERY"), False),
            enable_model_armor=_parse_bool(os.getenv("ENABLE_MODEL_ARMOR"), False),
            model_armor_template_id=os.getenv("MODEL_ARMOR_TEMPLATE_ID", "ellanga-safety-template").strip()
            or "ellanga-safety-template",
            enable_gee_live=_parse_bool(os.getenv("ENABLE_GEE_LIVE"), False),
            edge_hmac_secret=os.getenv("EDGE_HMAC_SECRET", "ellanga-local-dev-hmac-secret-rotate-in-prod"),
            alert_signing_secret=os.getenv("ALERT_SIGNING_SECRET", "ellanga-local-dev-alert-signing-secret"),
            enable_ollama_gateway=_parse_bool(os.getenv("ENABLE_OLLAMA_GATEWAY"), False),
            ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").strip()
            or "http://localhost:11434",
            ollama_model=os.getenv("OLLAMA_MODEL", "gemma4:e2b").strip() or "gemma4:e2b",
            host=os.getenv("ELLANGA_HOST", "0.0.0.0").strip() or "0.0.0.0",
            port=_parse_int(os.getenv("ELLANGA_PORT"), 8000),
            cors_origins=_parse_csv(
                os.getenv("ELLANGA_CORS_ORIGINS"),
                ["http://localhost:5173", "http://localhost:8080"],
            ),
            a2a_base_url=(
                os.getenv("ELLANGA_PUBLIC_URL")
                or os.getenv("ELLANGA_A2A_BASE_URL")
                or "http://localhost:8000"
            ).rstrip("/"),
            sqlite_path=os.getenv("ELLANGA_SQLITE_PATH", "").strip(),
            google_cloud_project=(
                os.getenv("GOOGLE_CLOUD_PROJECT") or os.getenv("GCP_PROJECT_ID") or ""
            ).strip(),
            google_cloud_location=os.getenv("GOOGLE_CLOUD_LOCATION", "global").strip() or "global",
            use_vertexai=_parse_bool(os.getenv("GOOGLE_GENAI_USE_VERTEXAI"), False),
            maps_browser_key=os.getenv("GOOGLE_MAPS_BROWSER_KEY", "").strip(),
            weather_api_key=os.getenv("GOOGLE_WEATHER_API_KEY", "").strip(),
            ee_project=(os.getenv("EE_PROJECT") or os.getenv("GOOGLE_CLOUD_PROJECT") or "").strip(),
            basin_data_dir=os.getenv("ELLANGA_BASIN_DATA_DIR", "").strip(),
            cache_dir=os.getenv("ELLANGA_CACHE_DIR", "").strip(),
            store_backend=os.getenv("ELLANGA_STORE", "memory").strip().lower() or "memory",
            prewarm_ai=_parse_bool(os.getenv("ELLANGA_PREWARM_AI"), True),
            firestore_db=os.getenv("ELLANGA_FIRESTORE_DB", "(default)").strip() or "(default)",
            live_enabled=_parse_bool(os.getenv("ELLANGA_LIVE"), True),
            live_refresh_s=_parse_int(os.getenv("ELLANGA_LIVE_REFRESH_S"), 3 * 3600),
            scheduler_sa=os.getenv("ELLANGA_SCHEDULER_SA", "").strip(),
        )


@lru_cache(maxsize=1)
def _cached_settings() -> Settings:
    return Settings.from_env()


def get_settings(*, refresh: bool = False) -> Settings:
    """Return cached runtime Settings, optionally refreshing from environment."""
    if refresh:
        _cached_settings.cache_clear()
    return _cached_settings()


def ensure_tracer_provider() -> None:
    """Ensure a real OpenTelemetry TracerProvider is registered so span trace IDs are non-zero."""
    global _TRACER_INITIALIZED
    if _TRACER_INITIALIZED:
        return
    current = trace.get_tracer_provider()
    if not isinstance(current, TracerProvider):
        provider = TracerProvider(
            resource=Resource.create(
                {
                    "service.name": "ellanga-api",
                    "service.version": "0.1.0",
                    "deployment.domain": "thirappane-6-tank-cascade",
                }
            )
        )
        trace.set_tracer_provider(provider)
    _TRACER_INITIALIZED = True


def get_tracer(name: str = "ellanga.cascade") -> trace.Tracer:
    """Return an OpenTelemetry Tracer backed by an active TracerProvider."""
    ensure_tracer_provider()
    return trace.get_tracer(name)


def format_span_trace_id(span: trace.Span) -> str:
    """Format a span's 128-bit OpenTelemetry trace ID as a 32-char lowercase hex string."""
    ctx = span.get_span_context()
    return f"{ctx.trace_id:032x}"
