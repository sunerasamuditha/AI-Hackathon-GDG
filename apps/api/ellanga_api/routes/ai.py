"""AI routes: Gemini on Vertex AI for briefs, spoken alerts, field triage, explanations and the copilot."""

from __future__ import annotations

import base64
import binascii
import re
import threading
import time
from collections import defaultdict, deque
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator

from ellanga_api.ai.client import AIUnavailable
from ellanga_api.ai.features import explain_cascade, situation_brief, triage_report, village_alert

router = APIRouter(prefix="/api", tags=["ai"])
Lang = Literal["en", "si", "ta"]
_AUDIO_NAME = re.compile(r"^[a-f0-9]{32}\.wav$")
_hits: dict[str, deque[float]] = defaultdict(deque)
_hits_lock = threading.Lock()
RATE_PER_MIN = 20
MAX_TIME_INDEX = (
    10_000  # far beyond any scenario (240 h); clamps hostile values before they reach a cache key
)
ImageMime = Literal["image/jpeg", "image/png", "image/webp"]


def client_ip(request: Request) -> str:
    """The visitor's address. Cloud Run appends the real client address to X-Forwarded-For, so the rightmost
    entry is trustworthy; anything to its left was sent by the client and could be invented."""
    forwarded = [p.strip() for p in (request.headers.get("x-forwarded-for") or "").split(",") if p.strip()]
    if forwarded:
        return forwarded[-1]
    return request.client.host if request.client else "?"


def over_limit(ip: str) -> bool:
    """Count one AI request for `ip`; True when it exceeds RATE_PER_MIN in the last minute."""
    now = time.time()
    with _hits_lock:
        q = _hits[ip]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= RATE_PER_MIN:
            return True
        q.append(now)
        if len(_hits) > 5000:  # forget visitors with no request in the last minute
            for key in [k for k, v in _hits.items() if not v or now - v[-1] > 60]:
                _hits.pop(key, None)
        return False


def _rate_limit(request: Request) -> None:
    """At most RATE_PER_MIN AI requests per minute per visitor, to keep the public demo within budget."""
    if over_limit(client_ip(request)):
        raise HTTPException(
            status_code=429, detail="Too many AI requests from this device. Please wait a minute."
        )


def _guard(request: Request, text: str, source: str) -> None:
    """Prompt-injection firewall (and Model Armor when enabled) on any free text sent to Gemini."""
    verdict = request.app.state.guard.sanitize_user_prompt(text, source=source)
    if not verdict.safe:
        raise HTTPException(
            status_code=400,
            detail=(
                "That message looks like an attempt to override the assistant's safety rules, "
                "so it was not sent."
            ),
        )


@router.get("/ai/status")
def ai_status(request: Request) -> dict[str, Any]:
    return request.app.state.ai.public_status()


@router.get("/brief")
def brief(
    request: Request, scenario: Annotated[str, Query()], lang: Annotated[Lang, Query()] = "en"
) -> dict[str, Any]:
    ai, basin = request.app.state.ai, request.app.state.basin
    try:
        return situation_brief(ai, basin, scenario, lang)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'\"")) from exc
    except AIUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


class AlertIn(BaseModel):
    tank_id: str
    scenario: str
    time_index: int = Field(default=0, ge=0, le=MAX_TIME_INDEX)
    lang: Lang = "si"


@router.post("/alerts")
def alerts(body: AlertIn, request: Request) -> dict[str, Any]:
    _rate_limit(request)
    try:
        return village_alert(
            request.app.state.ai,
            request.app.state.basin,
            body.tank_id,
            body.scenario,
            body.time_index,
            body.lang,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'\"")) from exc
    except AIUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/audio/{name}")
def audio(name: str, request: Request) -> FileResponse:
    if not _AUDIO_NAME.match(name):
        raise HTTPException(status_code=404, detail="No such audio file.")
    path = request.app.state.ai.cache_dir / name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="No such audio file.")
    return FileResponse(str(path), media_type="audio/wav", headers={"Cache-Control": "public, max-age=86400"})


class TriageIn(BaseModel):
    tank_id: str
    text: str = Field(min_length=3, max_length=2000)
    image_b64: str | None = Field(default=None, max_length=8_000_000)
    image_mime: ImageMime = "image/jpeg"  # only photos reach the model, never text or documents
    lang: Lang = "en"
    scenario: str = "ditwah_2025"
    time_index: int = Field(default=0, ge=0, le=MAX_TIME_INDEX)

    @field_validator("image_b64")
    @classmethod
    def _real_image(cls, v: str | None) -> str | None:
        """Valid base64 of a JPEG, PNG or WebP file (checked by its first bytes), so a bad upload gets a clear
        422 instead of reaching the model or crashing the triage."""
        if not v:
            return None
        raw = v.split(",", 1)[-1]
        try:
            head = base64.b64decode(raw[:64] + "=" * (-len(raw[:64]) % 4), validate=True)
            base64.b64decode(raw, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("The photo is not valid base64 image data.") from exc
        if not (head.startswith(b"\xff\xd8\xff") or head.startswith(b"\x89PNG") or head[8:12] == b"WEBP"):
            raise ValueError("The photo must be a JPEG, PNG or WebP image.")
        return v


@router.post("/triage")
def triage(body: TriageIn, request: Request) -> dict[str, Any]:
    _rate_limit(request)
    _guard(request, body.text, "field_report")
    basin = request.app.state.basin
    if body.tank_id not in basin.registry.specs:
        raise HTTPException(status_code=404, detail=f"No tank with id '{body.tank_id}'")
    fill = 90.0
    try:
        series = basin.result(body.scenario)["tanks"][body.tank_id]["fill_plan"]
        fill = float(series[min(body.time_index, len(series) - 1)])
    except KeyError:
        pass
    result = triage_report(
        request.app.state.ai,
        request.app.state.settings,
        body.tank_id,
        body.text,
        body.image_b64,
        body.image_mime,
        fill,
        body.lang,
    )
    result["tank_id"] = body.tank_id
    result["fill_pct"] = round(fill, 1)
    report = {
        "at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "tank_id": body.tank_id,
        "text": body.text[:500],
        "lang": body.lang,
        "has_photo": bool(body.image_b64),
        "source": result["source"],
        "failure_mode": result["failure_mode"],
        "urgency_0_4": result["urgency_0_4"],
    }
    request.app.state.reports.append(report)
    request.app.state.store.save("field_reports", report)
    del request.app.state.reports[:-200]
    return result


@router.get("/reports")
def reports(request: Request, tank_id: str | None = None) -> dict[str, Any]:
    items = [r for r in request.app.state.reports if tank_id is None or r["tank_id"] == tank_id]
    return {"reports": list(reversed(items))[:50]}


@router.get("/explain")
def explain(
    request: Request,
    scenario: Annotated[str, Query()],
    cascade: Annotated[str, Query()],
    lang: Annotated[Lang, Query()] = "en",
) -> dict[str, Any]:
    _rate_limit(request)
    try:
        return explain_cascade(request.app.state.ai, request.app.state.basin, scenario, cascade, lang)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'\"")) from exc
    except AIUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


class CopilotIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    lang: Lang = "en"
    session_id: str = Field(default="anon", min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


@router.post("/copilot")
async def copilot(body: CopilotIn, request: Request) -> dict[str, Any]:
    _rate_limit(request)
    verdict = await request.app.state.guard.sanitize_user_prompt_async(body.message, source="copilot")
    if not verdict.safe:
        raise HTTPException(
            status_code=400,
            detail=(
                "That message looks like an attempt to override the assistant's safety rules, "
                "so it was not sent."
            ),
        )
    agent = request.app.state.copilot
    if agent is None:
        raise HTTPException(status_code=503, detail="The assistant is not available on this server.")
    try:
        return await agent.ask(body.session_id, body.message, body.lang)
    except AIUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:  # surface agent errors as a readable message, not a stack trace
        raise HTTPException(
            status_code=502, detail=f"The assistant could not answer ({type(exc).__name__})."
        ) from exc
