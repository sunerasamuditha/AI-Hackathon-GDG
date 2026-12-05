"""Optional Live mode refresh for Cloud Scheduler (so Live mode stays fresh even when nobody visits).

Off unless ELLANGA_SCHEDULER_SA is set: the request must carry a Google-signed OIDC token for this service,
issued to that service account. Cloud Run gives a container CPU only while it serves requests, so the refresh
runs inside this request. At most one refresh every five minutes. Without a scheduler, the first visitor who
opens Live mode after the refresh interval triggers the rebuild instead.
"""

from __future__ import annotations

import threading
import time
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Request

router = APIRouter(prefix="/api/live", tags=["live"])
MIN_INTERVAL_S = 300
_last = {"at": 0.0}
_lock = threading.Lock()


def scheduler_allowed(authorization: str | None, audience: str, service_account: str) -> bool:
    """True when the bearer token is a valid Google OIDC token for `audience` issued to `service_account`."""
    if not authorization or not authorization.startswith("Bearer ") or not service_account or not audience:
        return False
    try:
        from google.auth.transport import requests as google_requests
        from google.oauth2 import id_token

        claims = id_token.verify_oauth2_token(authorization[7:], google_requests.Request(), audience=audience)
    except Exception:
        return False
    return claims.get("email") == service_account and bool(claims.get("email_verified"))


@router.post("/refresh")
def refresh(request: Request, authorization: str | None = Header(default=None)) -> dict[str, Any]:
    live = request.app.state.live
    if live is None:
        raise HTTPException(status_code=404, detail="Live mode is off on this server.")
    settings = request.app.state.settings
    if not scheduler_allowed(authorization, settings.a2a_base_url, settings.scheduler_sa):
        raise HTTPException(status_code=401, detail="Only the Ellanga scheduler can refresh Live mode.")
    with _lock:
        if time.time() - _last["at"] < MIN_INTERVAL_S:
            reason = "refreshed less than five minutes ago"
            return {"refreshed": False, "reason": reason, "status": live.status}
        _last["at"] = time.time()
    try:
        status = live.refresh_all()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Live mode could not refresh: {exc}"[:300]) from exc
    return {"refreshed": True, "status": status}
