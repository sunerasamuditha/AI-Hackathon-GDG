"""Optional local Ollama `gemma4:e2b` village gateway adapter with hard deterministic safety override.

During rural GSM/cloud outages, a village gateway running Ollama (`gemma4:e2b`) can
synthesize local Sinhala/Tamil advisories. Regardless of whether Ollama is enabled,
reachable, slow, or returns a permissive classification, a **hard deterministic safety
override** ALWAYS triggers local emergency sirens whenever:
  - `fill_pct >= 95.0`, OR
  - `bund_fragility_rho >= 0.70`.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any, Literal

import httpx
from ellanga_contracts.models import RiskLevel, TankId
from ellanga_hydrology.thirappane import THIRAPPANE_TANKS
from pydantic import BaseModel, Field

from ellanga_api.voice.lexical_guard import AlertLang, audit_and_sanitize_alert

DEFAULT_OLLAMA_BASE_URL = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_MODEL = "gemma4:e2b"

HARD_OVERRIDE_FILL_PCT = 95.0
HARD_OVERRIDE_RHO = 0.70

_RISK_ORDER: dict[RiskLevel, int] = {
    "nominal": 0,
    "watch": 1,
    "warning": 2,
    "critical": 3,
}


class OfflineGatewayResult(BaseModel):
    """Result of local village gateway risk evaluation with safety override telemetry."""

    tank_id: TankId
    risk_level: RiskLevel
    trigger_siren: bool
    hard_safety_override: bool
    override_reasons: list[str] = Field(default_factory=list)
    ollama_used: bool = False
    ollama_model: str | None = None
    ollama_status: Literal["connected", "disabled", "unreachable", "model_missing", "error"]
    lang: AlertLang = "si"
    alert_text: str
    lexical_audit_passed: bool
    delivery_status: Literal["dispatched", "escalated_local_siren", "queued_offline"]
    latency_ms: float = Field(ge=0.0, default=0.0)


def _deterministic_risk_baseline(
    fill_pct: float,
    bund_fragility_rho: float,
    rainfall_mm_hr: float,
) -> tuple[RiskLevel, bool, bool, list[str]]:
    override_reasons: list[str] = []
    if fill_pct >= HARD_OVERRIDE_FILL_PCT:
        override_reasons.append(f"fill_pct={fill_pct:.1f}% >= {HARD_OVERRIDE_FILL_PCT:.1f}%")
    if bund_fragility_rho >= HARD_OVERRIDE_RHO:
        override_reasons.append(
            f"bund_fragility_rho={bund_fragility_rho:.2f} >= {HARD_OVERRIDE_RHO:.2f}"
        )

    hard_override = len(override_reasons) > 0
    if hard_override:
        return "critical", True, True, override_reasons
    if fill_pct >= 88.0 or bund_fragility_rho >= 0.45 or rainfall_mm_hr >= 35.0:
        return "warning", False, False, []
    if fill_pct >= 80.0 or bund_fragility_rho >= 0.28 or rainfall_mm_hr >= 15.0:
        return "watch", False, False, []
    return "nominal", False, False, []


def _deterministic_local_alert_text(
    tank_id: TankId,
    risk_level: RiskLevel,
    fill_pct: float,
    bund_fragility_rho: float,
    lang: AlertLang,
) -> str:
    spec = THIRAPPANE_TANKS[tank_id]
    fill = int(round(fill_pct))
    is_seepage = bund_fragility_rho >= 0.55

    if lang == "ta":
        if risk_level == "critical" and is_seepage:
            return (
                f"{spec.name_ta} குளக்கட்டு ({fill}%): நீர்க்கசிவு உடைப்பு அபாயம் அதிகம். "
                "மணல் மூட்டை வைத்து பாதுகாப்பான இடத்திற்கு வெளியேறுங்கள், கிராம உத்தியோகத்தருக்கு உடனடியாக தெரிவிக்கவும்."
            )
        if risk_level == "critical":
            return (
                f"{spec.name_ta} ({fill}%): வான் வழிகிறது வெள்ள அபாயம் அதிகம். "
                "தாழ்வான குடும்பங்கள் பாதுகாப்பான இடத்திற்கு வெளியேறுங்கள், கமக்காரர் அமைப்புக்கு உடனடியாக தெரிவிக்கவும்."
            )
        if risk_level in ("warning", "watch"):
            return (
                f"{spec.name_ta} ({fill}%): நீர்மட்டம் உயர்ந்து வெள்ள எச்சரிக்கை உள்ளது. "
                "மதகு பரிசோதிக்கவும், கமக்காரர் அமைப்புக்கு தெரிவிக்கவும் 2 மணி நேரத்திற்குள்."
            )
        return (
            f"{spec.name_ta} ({fill}%): நீர்மட்டம் சாதாரண நிலையில் குளக்கட்டு பாதுகாப்பானது. "
            "மதகு பராமரித்து கமக்காரர் அமைப்பு பரிசோதிக்கவும் இன்று முன்."
        )

    if lang == "si":
        if risk_level == "critical" and is_seepage:
            return (
                f"{spec.name_si} වැව් කණ්ඩිය ({fill}%): දිය කාන්දුව අවදානම ඉහළයි. "
                "වැලි කොට්ට යොදා පවුල් ආරක්ෂිත ස්ථාන වෙත ඉවත් කර ග්‍රාම නිලධාරී දැනුවත් කරන්න වහාම."
            )
        if risk_level == "critical":
            return (
                f"{spec.name_si} ({fill}%): වාන පිටාර ගංවතුර අවදානම ඉහළයි. "
                "පහත් බිම් පවුල් ආරක්ෂිත ස්ථාන වෙත ඉවත් කර ගොවි සමිතිය දැනුවත් කරන්න වහාම."
            )
        if risk_level in ("warning", "watch"):
            return (
                f"{spec.name_si} ({fill}%): ජල මට්ටම වැඩි වී අනතුරු අවදානම පවතී. "
                "සොරොව්ව පරීක්ෂා කර ගොවි සමිතිය දැනුවත් කරන්න පැය 2 තුළ."
            )
        return (
            f"{spec.name_si} ({fill}%): ජල මට්ටම සාමාන්‍ය අතර වැව් කණ්ඩිය සුරක්ෂිතයි. "
            "සොරොව්ව තබා ගොවි සමිතිය පරීක්ෂා කරන්න අද පෙර."
        )

    # English
    if risk_level == "critical" and is_seepage:
        return (
            f"{spec.name_en} bund ({fill}%): Critical seepage piping risk active. "
            "Deploy sandbags, evacuate low-lying homes, and alert Grama Niladhari immediately."
        )
    if risk_level == "critical":
        return (
            f"{spec.name_en} ({fill}%): Critical wana spillway flood risk active. "
            "Evacuate low-lying homes and notify Grama Niladhari immediately."
        )
    if risk_level in ("warning", "watch"):
        return (
            f"{spec.name_en} ({fill}%): Rising water warning active. "
            "Inspect sorowwa and alert Govi Samithiya within 2 hours."
        )
    return (
        f"{spec.name_en} ({fill}%): Water level nominal and bund stable. "
        "Maintain routine sorowwa schedule and inspect today."
    )


def _ollama_json_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "risk_level": {"type": "string", "enum": ["nominal", "watch", "warning", "critical"]},
            "trigger_siren": {"type": "boolean"},
            "alert_text_local": {"type": "string"},
        },
        "required": ["risk_level", "trigger_siren", "alert_text_local"],
    }


async def evaluate_offline_village_risk(
    tank_id: TankId,
    fill_pct: float,
    bund_fragility_rho: float,
    rainfall_mm_hr: float = 0.0,
    lang: AlertLang = "si",
    ollama_base_url: str | None = None,
    enable_ollama: bool | None = None,
    *,
    model: str = DEFAULT_OLLAMA_MODEL,
    http_client: httpx.AsyncClient | None = None,
    probe_timeout_s: float = 1.5,
    generate_timeout_s: float = 8.0,
) -> OfflineGatewayResult:
    """Evaluate local village tank risk via optional Ollama `gemma4:e2b` + hard safety override.

    Safety invariant: `fill_pct >= 95.0 or bund_fragility_rho >= 0.70` ALWAYS forces
    `trigger_siren=True`, `risk_level="critical"`, and `delivery_status="escalated_local_siren"`,
    even when Ollama is disabled, unreachable, or returns a lower risk level.
    """
    t0 = time.perf_counter()
    enabled = (
        enable_ollama
        if enable_ollama is not None
        else os.getenv("ENABLE_OLLAMA_GATEWAY", "false").strip().lower() == "true"
    )
    base_url = (ollama_base_url or os.getenv("OLLAMA_BASE_URL") or DEFAULT_OLLAMA_BASE_URL).rstrip("/")

    det_risk, det_siren, hard_override, override_reasons = _deterministic_risk_baseline(
        fill_pct=fill_pct,
        bund_fragility_rho=bund_fragility_rho,
        rainfall_mm_hr=rainfall_mm_hr,
    )

    ollama_used = False
    ollama_model_used: str | None = None
    ollama_status: Literal["connected", "disabled", "unreachable", "model_missing", "error"] = (
        "disabled" if not enabled else "unreachable"
    )
    llm_risk: RiskLevel | None = None
    llm_siren: bool | None = None
    llm_alert_text: str | None = None

    if enabled:
        spec = THIRAPPANE_TANKS[tank_id]

        async def _query_ollama(client: httpx.AsyncClient) -> None:
            nonlocal ollama_used, ollama_model_used, ollama_status, llm_risk, llm_siren, llm_alert_text
            try:
                tags_resp = await client.get(f"{base_url}/api/tags", timeout=probe_timeout_s)
            except Exception:
                ollama_status = "unreachable"
                return

            if tags_resp.status_code != 200:
                ollama_status = "unreachable"
                return

            tags_json = tags_resp.json()
            installed_models = [
                str(m.get("name", "")) for m in tags_json.get("models", []) if isinstance(m, dict)
            ]
            matched_model = next(
                (m for m in installed_models if m == model or m.startswith(model.split(":")[0])),
                None,
            )
            if matched_model is None:
                ollama_status = "model_missing"
                return

            prompt = (
                f"You are an offline Sri Lankan village tank safety gateway for {spec.name_en} "
                f"({spec.name_si} / {spec.name_ta}). Telemetry: fill={fill_pct:.1f}%, "
                f"bund_fragility_rho={bund_fragility_rho:.2f}, rainfall={rainfall_mm_hr:.1f} mm/hr. "
                f"Return JSON with risk_level, trigger_siren, and a <=20s alert_text_local in '{lang}' "
                "ordered [LOCATION]->[RISK]->[ACTION]->[DEADLINE] using authentic Sri Lankan terminology."
            )
            try:
                gen_resp = await client.post(
                    f"{base_url}/api/generate",
                    json={
                        "model": matched_model,
                        "prompt": prompt,
                        "stream": False,
                        "format": _ollama_json_schema(),
                    },
                    timeout=generate_timeout_s,
                )
                if gen_resp.status_code != 200:
                    ollama_status = "error"
                    return
                body = gen_resp.json()
                raw_response = body.get("response", "")
                parsed: dict[str, Any] = (
                    json.loads(raw_response) if isinstance(raw_response, str) else raw_response
                )
                cand_risk = parsed.get("risk_level")
                if cand_risk in _RISK_ORDER:
                    llm_risk = cand_risk
                if isinstance(parsed.get("trigger_siren"), bool):
                    llm_siren = parsed["trigger_siren"]
                if isinstance(parsed.get("alert_text_local"), str) and parsed["alert_text_local"].strip():
                    llm_alert_text = parsed["alert_text_local"].strip()
                ollama_used = True
                ollama_model_used = matched_model
                ollama_status = "connected"
            except Exception:
                ollama_status = "error"

        if http_client is not None:
            await _query_ollama(http_client)
        else:
            async with httpx.AsyncClient() as client:
                await _query_ollama(client)

    # Merge Ollama output with deterministic baseline, ALWAYS applying the hard safety override.
    final_risk: RiskLevel = det_risk
    if llm_risk is not None and _RISK_ORDER[llm_risk] > _RISK_ORDER[final_risk]:
        final_risk = llm_risk

    final_siren = bool(det_siren or (llm_siren is True))
    if hard_override:
        final_risk = "critical"
        final_siren = True

    # Audit local alert text; if Ollama text fails lexical/slot/budget audit, replace with deterministic text.
    fallback_text = _deterministic_local_alert_text(
        tank_id=tank_id,
        risk_level=final_risk,
        fill_pct=fill_pct,
        bund_fragility_rho=bund_fragility_rho,
        lang=lang,
    )
    if llm_alert_text:
        llm_audit = audit_and_sanitize_alert(llm_alert_text, lang=lang, require_four_slots=True)
        if llm_audit.passed:
            chosen_audit = llm_audit
        else:
            chosen_audit = audit_and_sanitize_alert(fallback_text, lang=lang, require_four_slots=True)
    else:
        chosen_audit = audit_and_sanitize_alert(fallback_text, lang=lang, require_four_slots=True)

    delivery_status: Literal["dispatched", "escalated_local_siren", "queued_offline"] = (
        "escalated_local_siren" if final_siren else "queued_offline"
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    return OfflineGatewayResult(
        tank_id=tank_id,
        risk_level=final_risk,
        trigger_siren=final_siren,
        hard_safety_override=hard_override,
        override_reasons=override_reasons,
        ollama_used=ollama_used,
        ollama_model=ollama_model_used,
        ollama_status=ollama_status,
        lang=lang,
        alert_text=chosen_audit.sanitized_text,
        lexical_audit_passed=chosen_audit.passed,
        delivery_status=delivery_status,
        latency_ms=round(elapsed_ms, 2),
    )
