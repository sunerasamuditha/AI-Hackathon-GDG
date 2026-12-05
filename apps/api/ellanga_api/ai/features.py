"""Gemini features: situation briefs, village alerts with speech, field-report triage and plan explanations.

All prompts give Gemini only facts computed by the model, and ask it to use nothing else. Tamil output is
passed through Ellanga's Sri Lankan Tamil lexical linter. When Gemini is unavailable the API says so and the
app shows the model's own numbers instead.
"""

from __future__ import annotations

import base64
import binascii
import datetime as dt
import json
import logging
import time
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

from ellanga_api.ai.client import AIUnavailable, GeminiService
from ellanga_api.basin.service import BasinService
from ellanga_api.config import Settings
from ellanga_api.voice.decisions_triage import (
    DECISIONS_API_URL,
    _deterministic_offline_rubric,
    _parse_live_decisions_response,
    build_decisions_payload,
)
from ellanga_api.voice.lexical_guard import audit_and_sanitize_alert

Lang = Literal["en", "si", "ta"]
LANG_NAMES = {"en": "English", "si": "Sinhala", "ta": "Sri Lankan Tamil"}
STYLE = {
    "en": "Calm, clear Sri Lankan English radio announcer reading a short safety notice.",
    "si": "Calm, respectful Sinhala community broadcaster in Anuradhapura reading a short safety notice.",
    "ta": "Calm, respectful Sri Lankan Tamil community broadcaster reading a short safety notice.",
}
VOCAB = (
    "In Sinhala use වැව for tank and වාන for spillway. "
    "In Sri Lankan Tamil use குளம் for tank, வான் for spillway, "
    "மதகு for sluice, குளக்கட்டு for bund, கிராம உத்தியோகத்தர் for Grama Niladhari; never use ஏரி, கலிங்கல் or VAO."
)

log = logging.getLogger("ellanga.ai")


def _tamil_safe(text: str, lang: str, spoken: bool = False) -> tuple[str, bool, list[str]]:
    """Sri Lankan language safety: Tamil vocabulary rewrites and Sinhala script checks (English passes)."""
    if lang not in ("ta", "si"):
        return text, True, []
    audit = audit_and_sanitize_alert(text, lang, require_four_slots=False, enforce_spoken_budget=spoken)
    return audit.sanitized_text, audit.passed, list(audit.blocked_indian_tamil_terms)


# ---- situation brief -----------------------------------------------------------------------------------


class BriefOut(BaseModel):
    text: str = Field(description="2-3 short sentences, at most 70 words, no markdown")
    actions: list[str] = Field(description="Up to 3 short actions for officers, imperative mood")


def brief_facts(basin: BasinService, key: str) -> dict[str, Any]:
    res = basin.result(key)
    sc = basin.scenario(key)
    names = {t["id"]: t for t in basin.registry.raw["tanks"]}
    m = res["metrics"]
    facts: dict[str, Any] = {
        "scenario": sc.title_en,
        "start": sc.start_iso,
        "days": round(sc.hours / 24),
        "tanks_in_basin": len(names),
        "metrics": m,
    }
    if res["kind"] == "flood":
        worst = sorted(res["tanks"].items(), key=lambda kv: kv[1]["min_freeboard_base_m"])[:5]
        facts["most_at_risk"] = [
            {
                "name": names[t]["name_en"],
                "min_margin_below_bund_top_m": v["min_freeboard_base_m"],
                "buildings_downstream": names[t].get("buildings_downstream"),
            }
            for t, v in worst
        ]
        facts["gate_timing"] = res.get("timing", [])
        facts["hours_note"] = (
            "Hours count from the scenario start; "
            "trigger_h is when the 2-day forecast first showed heavy rain."
        )
        if key == "live":
            facts["live"] = basin.live_info
            facts["hours_note"] = (
                "This is LIVE: the start is now. Levels today are estimated from the latest Sentinel-1 "
                "radar pass run forward on the rain since; rain ahead is today's forecast. trigger_h is null "
                "when no heavy rain (80 mm in 24 h) is forecast, which means no gate action is needed. "
                "Write in the present and future tense."
            )
    else:
        worst = sorted(
            res["tanks"].items(),
            key=lambda kv: (
                kv[1]["base"]["dead_storage_day"] is None,
                999 if kv[1]["base"]["dead_storage_day"] is None else kv[1]["base"]["dead_storage_day"],
            ),
        )[:5]
        facts["first_to_run_dry_without_plan"] = [
            {"name": names[t]["name_en"], "day": v["base"]["dead_storage_day"]} for t, v in worst
        ]
    return facts


def situation_brief(ai: GeminiService, basin: BasinService, key: str, lang: Lang) -> dict[str, Any]:
    """A short brief written by Gemini from the model's facts only.

    Every number in the brief is checked against the facts before it is served. If one does not match, Gemini
    is asked once more with the offending numbers named; if the second draft still fails, no AI text is served
    and the app shows its own summary built from the model's numbers.
    """
    from ellanga_api.ai.grounding import ungrounded

    facts = brief_facts(basin, key)
    system = (
        "You are Ellanga, decision support for Sri Lanka's village tank cascades. "
        "Write for district irrigation officers and farmer-society leaders. "
        "Use ONLY the facts given; never invent numbers; round sensibly (no false precision). "
        "Spilling over a spillway is normal; danger is water near the bund top. "
        "Plain language, no jargon, no markdown. "
        f"Write in {LANG_NAMES[lang]}. {VOCAB}"
    )
    prompt = json.dumps(facts, ensure_ascii=False)
    bad: list[float] = []
    for attempt in range(2):
        named = ", ".join(f"{n:g}" for n in bad)
        extra = (
            ""
            if attempt == 0
            else f" Your previous draft used numbers that are not in the facts ({named}). "
            "Use only numbers that appear in the facts."
        )
        out = ai.generate_json(
            model=ai.settings.model_arbitrator,
            system=system + extra,
            prompt=prompt,
            schema=BriefOut,
            thinking="low",
            temperature=0.2,
            max_tokens=4000,
            cache_key=f"brief|{key}|{lang}|{basin.fingerprint}|{attempt}",
        )
        bad = ungrounded(out.text + " " + " ".join(out.actions[:3]), facts)
        if not bad:
            break
    if bad:
        log.warning("Brief %s/%s quoted numbers not in the facts (%s); serving the summary", key, lang, bad)
        return {"text": "", "actions": [], "model": None, "source": "template", "ungrounded": bad}
    text, passed, blocked = _tamil_safe(out.text, lang)
    actions = [_tamil_safe(a, lang)[0] for a in out.actions[:3]]
    return {
        "text": text,
        "actions": actions,
        "model": ai.settings.model_arbitrator,
        "source": "gemini",
        "lexical_audit_passed": passed,
        "rewrites": blocked,
    }


# ---- village alerts with speech ------------------------------------------------------------------------


class AlertOut(BaseModel):
    text: str = Field(description="One spoken alert, at most 45 words: place, danger, action, deadline")


def village_alert(
    ai: GeminiService, basin: BasinService, tank_id: str, key: str, time_index: int, lang: Lang
) -> dict[str, Any]:
    d = basin.tank_payload(tank_id, key)
    sc = d.get("scenario", {})
    step = basin.result(key)["step_hours"]
    hour = time_index * step
    flood = "risk_plan" in sc and "min_freeboard_plan_m" in sc
    facts = {
        "tank": {"en": d["name_en"], "si": d.get("name_si"), "ta": d.get("name_ta")}[lang] or d["name_en"],
        "near_village": d.get("nearest_place"),
        "scenario": key,
        "hour_from_start": hour,
        "fill_pct_now": sc.get("fill_plan", [None])[min(time_index, len(sc.get("fill_plan", [0])) - 1)]
        if sc
        else None,
        "buildings_downstream": d.get("buildings_downstream"),
        "plan_action": (d.get("cascade_plan") or {}).get("action", {}) or {},
    }
    if flood:
        crit = sc.get("first_critical_h_plan")
        start = dt.datetime.fromisoformat(basin.scenario(key).start_iso)
        facts.update(
            {
                "now_local": (start + dt.timedelta(hours=hour)).strftime("%A %d %B, %I %p"),
                "danger_expected_local": (start + dt.timedelta(hours=crit)).strftime("%A %d %B, %I %p")
                if crit is not None
                else None,
                "hours_until_danger": max(0, crit - hour) if crit is not None else None,
                "min_margin_below_bund_top_m": sc.get("min_freeboard_plan_m"),
                "deadline_rule": "Say by when to act, from danger_expected_local ('now' if it has passed).",
            }
        )
    else:
        facts.update(
            {
                "runs_dry_day_without_plan": sc.get("base", {}).get("dead_storage_day"),
                "bethma_fraction": sc.get("bethma_fraction"),
            }
        )
    system = (
        "Write one short spoken safety alert for villagers below a tank in Sri Lanka, "
        "in the order: place, danger, what to do, by when. "
        "At most 45 words, calm and concrete, no numbers people cannot act on, no markdown. "
        "Use only the facts given. "
        f"Write in {LANG_NAMES[lang]}. {VOCAB}"
    )
    out = ai.generate_json(
        model=ai.settings.model_primary,
        system=system,
        prompt=json.dumps(facts, ensure_ascii=False),
        schema=AlertOut,
        thinking="low",
        temperature=0.2,
        max_tokens=2000,
        cache_key=f"alert|{tank_id}|{key}|{time_index}|{lang}|{basin.fingerprint}",
    )
    text, passed, blocked = _tamil_safe(out.text.strip(), lang, spoken=True)
    audio_url = None
    try:
        wav = ai.speak(text, voice="Kore", style=STYLE[lang])
        audio_url = f"/api/audio/{wav.name}"
    except AIUnavailable:
        pass
    return {
        "text": text,
        "lang": lang,
        "model": ai.settings.model_primary,
        "lexical_audit_passed": passed,
        "rewrites": blocked,
        "audio_url": audio_url,
    }


# ---- field report triage -------------------------------------------------------------------------------


_DECISIONS: dict[str, float] = {"paused_until": 0.0}


def _api_error(resp: httpx.Response) -> str:
    try:
        return str(resp.json().get("error", {}).get("message", ""))[:160]
    except ValueError:
        return resp.text[:160]


class TriageOut(BaseModel):
    p_active_piping: float = Field(ge=0, le=1)
    p_muddy_seepage: float = Field(ge=0, le=1)
    p_sluice_undermining: float = Field(ge=0, le=1)
    p_overtopping: float = Field(ge=0, le=1)
    failure_mode: Literal["clear_seepage", "internal_piping", "slope_slump", "spillway_scour", "benign"]
    urgency_0_4: float = Field(ge=0, le=4)
    advice: str = Field(
        description="2 short sentences of advice for the person at the tank, in the requested language"
    )


def _within_budget(ai: GeminiService) -> bool:
    try:
        ai._check_budget()
    except Exception:  # over the daily cap: skip to the next tier (the rubric needs no model)
        return False
    return True


def triage_report(
    ai: GeminiService,
    settings: Settings,
    tank_id: str,
    text: str,
    image_b64: str | None,
    image_mime: str,
    fill_pct: float,
    lang: Lang,
) -> dict[str, Any]:
    """Gemini Decisions API (calibrated) first, then Gemini 4 Hydrogen multimodal on Vertex, then a rubric."""
    # 1. Gemini Decisions API (calibrated probabilities, Developer API key); paused 10 minutes after a
    #    refusal. It counts against the same daily AI budget as every other model call.
    if settings.gemini_api_key and time.time() >= _DECISIONS["paused_until"] and _within_budget(ai):
        try:
            payload = build_decisions_payload(tank_id, text, image_b64, image_mime, current_fill_pct=fill_pct)
            t0 = time.perf_counter()
            r = httpx.post(
                DECISIONS_API_URL,
                headers={"x-goog-api-key": settings.gemini_api_key},
                json=payload,
                timeout=20,
            )
            if r.status_code != 200:
                _DECISIONS["paused_until"] = time.time() + 600
                ai._record(settings.model_decision, False, f"HTTP {r.status_code}: {_api_error(r)}")
            else:
                ai._record(settings.model_decision, True, ms=(time.perf_counter() - t0) * 1000)
                res = _parse_live_decisions_response(tank_id=tank_id, payload=r.json(), latency_ms=0.0)
                return {
                    "source": "gemini-decisions-api",
                    "model": settings.model_decision,
                    "calibrated": True,
                    "p_active_piping": res.p_active_piping,
                    "p_muddy_seepage": res.p_turbid_muddy_seepage,
                    "p_sluice_undermining": res.p_sluice_undermining,
                    "p_overtopping": res.p_crest_overtopping,
                    "failure_mode": res.failure_mode,
                    "urgency_0_4": res.structural_urgency_0_4,
                    "advice": res.recommended_action,
                    "confidence": res.confidence,
                }
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            _DECISIONS["paused_until"] = time.time() + 600
            ai._record(settings.model_decision, False, f"{type(exc).__name__}: {str(exc)[:160]}")
    # 2. Gemini 4 Hydrogen on Vertex AI (multimodal, structured output; probabilities are model judgements)
    if ai.available:
        from google.genai import types

        parts: list[Any] = []
        if image_b64:
            try:
                photo = base64.b64decode(image_b64.split(",", 1)[-1], validate=True)
                parts.append(types.Part.from_bytes(data=photo, mime_type=image_mime or "image/jpeg"))
            except (binascii.Error, ValueError):
                pass  # unreadable photo: triage the text alone
        level = "full and spilling over its spillway" if fill_pct >= 100 else f"{fill_pct:.0f}% full"
        parts.append(f"Tank: {tank_id}. The tank is {level}. Field report: {text}")
        system = (
            "You are an earthen dam-safety engineer triaging a farmer's report about a Sri Lankan "
            "village tank bund. Judge only what the text and photo show. Give probabilities for each "
            "sign, the most likely failure mode, urgency 0 (none) "
            f"to 4 (evacuate now), and two sentences of practical advice in {LANG_NAMES[lang]}. {VOCAB}"
        )
        try:
            out = ai.generate_json(
                model=settings.model_primary,
                system=system,
                prompt=parts,
                schema=TriageOut,
                thinking="low",
                temperature=0.1,
                max_tokens=4000,
                cache_key=None,
            )
            advice, _, _ = _tamil_safe(out.advice, lang)
            return {
                "source": "gemini-vertex",
                "model": settings.model_primary,
                "calibrated": False,
                **out.model_dump(exclude={"advice"}),
                "advice": advice,
            }
        except AIUnavailable:
            pass
    # 3. Fixed rubric (works offline; conservative when the tank is nearly full)
    rubric = _deterministic_offline_rubric(
        tank_id=tank_id, transcript=text, image_b64=image_b64, current_fill_pct=fill_pct, latency_ms=0.0
    )
    return {
        "source": "offline-rubric",
        "model": None,
        "calibrated": False,
        "p_active_piping": rubric.p_active_piping,
        "p_muddy_seepage": rubric.p_turbid_muddy_seepage,
        "p_sluice_undermining": rubric.p_sluice_undermining,
        "p_overtopping": rubric.p_crest_overtopping,
        "failure_mode": rubric.failure_mode,
        "urgency_0_4": rubric.structural_urgency_0_4,
        "advice": rubric.recommended_action,
    }


# ---- plan explanations ---------------------------------------------------------------------------------


class ExplainOut(BaseModel):
    text: str = Field(description="3-4 short sentences explaining the plan and why, no markdown")


def cascade_facts(basin: BasinService, key: str, cascade_id: str) -> dict[str, Any]:
    """Cascade-level facts (not basin totals) for explaining one cascade's plan."""
    res = basin.result(key)
    plan = res["cascade_plans"].get(cascade_id)
    cascade = next((c for c in basin.registry.cascades if c["id"] == cascade_id), None)
    if plan is None or cascade is None:
        raise KeyError(f"No cascade '{cascade_id}'")
    meta = {t["id"]: t for t in basin.registry.raw["tanks"]}
    members = cascade["tank_ids"]
    rows = {tid: res["tanks"][tid] for tid in members}
    facts: dict[str, Any] = {
        "cascade": cascade["name_en"],
        "scenario": basin.scenario(key).title_en,
        "tanks": len(members),
        "tank_sizes": {
            k: sum(1 for t in members if meta[t]["size_class"] == k) for k in ("major", "medium", "minor")
        },
        "solver_status": plan["solver_status"],
        "solver_note": plan.get("note"),
    }
    if res["kind"] == "flood":
        m = res["metrics"]
        gated = [
            {
                "tank": meta[t]["name_en"],
                "open_to_notch": v["notch_plan"],
                "of": basin.registry.specs[t].sluice_notches,
            }
            for t, v in rows.items()
            if v["notch_plan"] > 0
        ]
        crit = [v["first_critical_h_base"] for v in rows.values() if v["first_critical_h_base"] is not None]
        leads = [v["warning_lead_h"] for v in rows.values() if v["warning_lead_h"] is not None]
        warned = [h for h in leads if h >= 0]
        term = cascade["terminal_id"]
        facts.update(
            {
                "forecast_trigger_hour": m["trigger_h"],
                "heavy_rain_starts_hour": m["heavy_rain_start_h"],
                "gated_tanks_opened_early": gated,
                "tanks_reaching_danger_level": len(crit),
                "first_danger_hour": min(crit) if crit else None,
                "shortest_warning_h": min(warned) if warned else None,
                "tanks_in_danger_before_the_forecast_warning": sum(1 for h in leads if h < 0),
                "tanks_where_water_goes_over_the_bund_top_dangerous": sum(
                    1 for v in rows.values() if v["min_freeboard_base_m"] < 0
                ),
                "outflow_from_cascade_m3": {
                    "without_plan": rows[term]["spill_volume_base_m3"],
                    "with_plan": rows[term]["spill_volume_plan_m3"],
                },
                "hours_note": "Hours count from the scenario start.",
            }
        )
    else:
        top = sorted(members, key=lambda t: -basin.registry.specs[t].command_ha)[:10]
        facts.update(
            {
                "largest_tanks": [
                    {
                        "tank": meta[t]["name_en"],
                        "command_ha": round(basin.registry.specs[t].command_ha, 1),
                        "share_cultivated_with_plan": rows[t]["bethma_fraction"],
                        "other_field_crops_ha": rows[t]["ofc_ha"],
                        "share_planted_conventionally": rows[t]["baseline_fraction"],
                    }
                    for t in top
                ],
                "planted_ha": {
                    "conventional_paddy": round(sum(v["base"]["planted_ha"] for v in rows.values())),
                    "plan_total": round(sum(v["plan"]["planted_ha"] for v in rows.values())),
                    "plan_other_field_crops": round(
                        sum(min(v["ofc_ha"], v["plan"]["planted_ha"]) for v in rows.values())
                    ),
                },
                "tanks_running_dry": {
                    "conventional": sum(1 for v in rows.values() if v["base"]["days_at_dead_storage"] > 0),
                    "plan": sum(1 for v in rows.values() if v["plan"]["days_at_dead_storage"] > 0),
                },
                "method": (
                    "Bethma: farmers share a consolidated block near the tank; "
                    "other field crops need about a third of paddy's water."
                ),
            }
        )
    return facts


def explain_cascade(
    ai: GeminiService, basin: BasinService, key: str, cascade_id: str, lang: Lang
) -> dict[str, Any]:
    facts = cascade_facts(basin, key, cascade_id)
    system = (
        "Explain an OR-Tools CP-SAT water plan for one Sri Lankan tank cascade to farmer-society "
        "leaders. Say what each kind of tank should do and why, using only the facts given (they are "
        "for this cascade only). In floods, mention that small tanks' sluices cannot drain a cyclone, "
        "so the warning time matters. Plain language, no markdown, 3-4 sentences. "
        f"Write in {LANG_NAMES[lang]}. {VOCAB}"
    )
    out = ai.generate_json(
        model=ai.settings.model_primary,
        system=system,
        prompt=json.dumps(facts, ensure_ascii=False),
        schema=ExplainOut,
        thinking="low",
        temperature=0.2,
        max_tokens=4000,
        cache_key=f"explain|{key}|{cascade_id}|{lang}|{basin.fingerprint}",
    )
    text, passed, _ = _tamil_safe(out.text, lang)
    return {
        "text": text,
        "model": ai.settings.model_primary,
        "source": "gemini",
        "lexical_audit_passed": passed,
    }
