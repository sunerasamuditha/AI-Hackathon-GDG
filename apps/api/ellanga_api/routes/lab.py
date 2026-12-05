"""Lab routes: plan approvals (human sign-off), language-safety checks, cascade summaries and evaluations."""

from __future__ import annotations

import datetime as dt
import json
import threading
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ellanga_api.config import find_repo_root
from ellanga_api.voice.lexical_guard import audit_and_sanitize_alert

router = APIRouter(prefix="/api", tags=["lab"])
_lock = threading.Lock()


class ApprovalIn(BaseModel):
    scenario: str = Field(min_length=1, max_length=40)
    cascade_id: str = Field(min_length=1, max_length=12, pattern=r"^c\d{3}$")
    name: str = Field(min_length=2, max_length=80)
    role: str = Field(default="", max_length=80)
    note: str = Field(default="", max_length=300)


@router.post("/approvals")
def approve(body: ApprovalIn, request: Request) -> dict[str, Any]:
    """Record that a named person approved a cascade plan. Ellanga never operates a gate itself."""
    basin = request.app.state.basin
    try:
        basin.result(body.scenario)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'\"")) from exc
    if body.cascade_id not in {c["id"] for c in basin.registry.cascades}:
        raise HTTPException(status_code=404, detail=f"No cascade '{body.cascade_id}'")
    record = {
        **body.model_dump(),
        "at_utc": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "data_fingerprint": basin.fingerprint,
    }
    with _lock:
        request.app.state.approvals.append(record)
        del request.app.state.approvals[:-500]
    request.app.state.store.save("approvals", record)
    return record


@router.get("/approvals")
def approvals(request: Request, scenario: str | None = None) -> dict[str, Any]:
    items = [a for a in request.app.state.approvals if scenario is None or a["scenario"] == scenario]
    return {"approvals": list(reversed(items))[:100], "storage": request.app.state.store.kind}


class LintIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    lang: Literal["si", "ta"] = "ta"


@router.post("/lint")
def lint(body: LintIn) -> dict[str, Any]:
    """Sri Lankan language safety check (deterministic, no AI): Tamil vocabulary rewrites, Sinhala script."""
    audit = audit_and_sanitize_alert(
        body.text, body.lang, require_four_slots=False, enforce_spoken_budget=False
    )
    return audit.model_dump()


@router.get("/scenarios/{key}/cascades/{cascade_id}")
def cascade_summary(key: str, cascade_id: str, request: Request) -> dict[str, Any]:
    """Cascade-level facts for one plan (the numbers the explanation is written from)."""
    from ellanga_api.ai.features import cascade_facts

    try:
        return cascade_facts(request.app.state.basin, key, cascade_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'\"")) from exc


@router.get("/evals")
def evals() -> dict[str, Any]:
    """The latest evaluation report from `evals/run_evals.py` (run offline, committed with the data)."""
    path = find_repo_root() / "evals" / "report.json"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="No evaluation report yet. Run `make evals`.")
    return json.loads(path.read_text(encoding="utf-8"))
