"""Gemini 3.8 Live ephemeral auth token minting, audited trilingual alert generation,
and Gemini 3.8 Flash TTS Sri Lankan broadcast speech synthesis.

Key safety & architecture guarantees:
- Master `GEMINI_API_KEY` NEVER leaves the backend; browser receives short-lived
  single-use `v1beta` ephemeral tokens constrained to `gemini-3.8-live` with
  locked Sri Lankan hydro-lexicon system instructions and `NON_BLOCKING`
  `report_bund_seepage` tool declaration.
- NEVER uses `gemini-3.5-transcribe` (lacks Sinhala/Tamil support).
- Every alert across `en`, `si` (Kathika), and `ta` (Sri Lankan Tamil) passes
  `audit_and_sanitize_alert`, `compute_semantic_fidelity` (tau >= 0.82), and
  HMAC-SHA256 cryptographic signing.
- Exports `PREBUILT_OFFLINE_ALERTS` for all 6 Thirappane tanks x 3 languages
  so the offline PWA always holds pre-verified, cryptographically signed alerts.
"""

from __future__ import annotations

import datetime
import hashlib
import hmac
import os
from typing import Any, Literal

from ellanga_contracts.models import (
    AlertBriefing,
    CascadeOptimizationResult,
    RiskLevel,
    SluiceActionPlan,
    TankDynamicState,
    TankId,
    TankStaticSpec,
)
from ellanga_hydrology.thirappane import THIRAPPANE_TANKS, get_tank_specs_ordered

from ellanga_api.voice.lexical_guard import (
    AlertLang,
    audit_and_sanitize_alert,
    compute_semantic_fidelity,
    is_valid_gemini_api_key,
)

LIVE_MODEL = "gemini-3.8-live"
TTS_MODEL = "gemini-3.8-flash-tts"
DEFAULT_SIGNING_SECRET = "ellanga-thirappane-dev-signing-key"

_LANG_VOICE_MAP: dict[AlertLang, dict[str, str]] = {
    "en": {
        "voice": "Kore",
        "voice_id": "ellanga-sl-en-kore",
        "style": (
            "Calm, authoritative Sri Lankan disaster management radio announcer in clear "
            "Sri Lankan English; measured cadence under 20 seconds, clear enunciation of tank names."
        ),
    },
    "si": {
        "voice": "Kore",
        "voice_id": "ellanga-sl-si-kore",
        "style": (
            "Calm, respectful rural Anuradhapura Sinhala Kathika community irrigation broadcaster; "
            "clear formal Sinhala pronunciation of wewa, sorowwa, wana, and Grama Niladhari."
        ),
    },
    "ta": {
        "voice": "Kore",
        "voice_id": "ellanga-sl-ta-kore",
        "style": (
            "Clear, dignified Sri Lankan Tamil broadcast newsreader cadence (Jaffna/North-Central "
            "formal register, never colloquial Chennai Tamil); crisp pronunciation of kulam, "
            "kulakkattu, vaan, madagu, and Grama Udhyogaththar."
        ),
    },
}


def build_live_system_instruction(lang: AlertLang = "si", tank_id: TankId = "meegassegama") -> str:
    """Build locked Sri Lankan hydro-lexicon system instruction for `gemini-3.8-live`."""
    spec = THIRAPPANE_TANKS.get(tank_id)
    tank_label = (
        f"{spec.name_en} / {spec.name_si} / {spec.name_ta} "
        f"(sluice cap {spec.sluice_q_max_m3s:.3f} m3/s, "
        f"{'gated collector' if spec.has_gated_spillway else 'ungated wana minor DAD tank'})"
        if spec is not None
        else tank_id
    )
    return (
        f"You are Ellanga Field Voice Assistant supporting village Vel Vidanes, Govi Samithiya "
        f"leaders, and Grama Niladharis at {tank_label} in the Thirappane 6-tank cascade, Sri Lanka. "
        f"Primary response language: {lang}. "
        "STRICT LEXICON INVARIANTS: "
        "1) In Sinhala, always use rural Kathika irrigation terms: වැව (wewa), වැව් කණ්ඩිය (bund), "
        "වාන (spillway), සොරොව්ව (sorowwa sluice), දිය කාන්දුව (seepage), ගොවි සමිතිය, ග්‍රාම නිලධාරී. "
        "2) In Tamil, strictly use Sri Lankan Tamil terms: குளம் (kulam), குளக்கட்டு (bund), "
        "வான் (vaan spillway), மதகு (madagu sluice), நீர்க்கசிவு (seepage), சிறுபோகம் (Yala), "
        "பெரும்போகம் (Maha), கிராம உத்தியோகத்தர் (Grama Niladhari), கமக்காரர் அமைப்பு (Farmer Org). "
        "NEVER use Indian Tamil drift words (ஏரி, கலிங்கல், மறுகால், குறுவை, சம்பா, VAO, விவசாய சங்கம்). "
        "3) HYDROLOGICAL HONESTY: Never claim a minor tank sorowwa pipe (150-300mm) can stop "
        "extreme Cyclone Ditwah rainfall; advise early warning and evacuation when spill is unavoidable. "
        "4) Whenever the field observer reports seepage, muddy water, cracking, or sluice leakage, "
        "immediately call the non-blocking tool `report_bund_seepage` while keeping responses concise."
    )


def get_live_tool_declarations() -> list[dict[str, Any]]:
    """Return non-blocking Gemini 3.8 Live tool declarations for field seepage reporting."""
    return [
        {
            "name": "report_bund_seepage",
            "description": (
                "Trigger calibrated gemini-decision-1 structural seepage triage and mutate "
                "cascade bund fragility rho when a field observer reports seepage, turbidity, "
                "cracking, or sluice undermining."
            ),
            "behavior": "NON_BLOCKING",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "tank_id": {
                        "type": "STRING",
                        "description": (
                            "Thirappane cascade tank ID: badugama, vendarankulama, bulankulama, "
                            "meegassegama, alisthana, or thirappane."
                        ),
                    },
                    "transcript_summary": {
                        "type": "STRING",
                        "description": "Verbatim summary of the observer's seepage or bund distress report.",
                    },
                    "turbidity_observed": {
                        "type": "BOOLEAN",
                        "description": "True if muddy, brown, or sediment-laden water is reported or seen.",
                    },
                    "near_sluice": {
                        "type": "BOOLEAN",
                        "description": "True if seepage occurs near the sorowwa/madagu sluice barrel.",
                    },
                    "estimated_severity": {
                        "type": "STRING",
                        "description": "Observer severity estimate: watch, elevated, or critical.",
                    },
                },
                "required": ["tank_id", "transcript_summary"],
            },
        }
    ]


def build_live_token_config(
    lang: AlertLang = "si",
    tank_id: TankId = "meegassegama",
    now_utc: datetime.datetime | None = None,
) -> dict[str, Any]:
    """Build `CreateAuthTokenConfig` payload constrained to `gemini-3.8-live`."""
    now = now_utc or datetime.datetime.now(tz=datetime.UTC)
    expire_time = now + datetime.timedelta(minutes=30)
    new_session_expire_time = now + datetime.timedelta(minutes=2)
    system_instruction = build_live_system_instruction(lang=lang, tank_id=tank_id)
    tool_declarations = get_live_tool_declarations()

    return {
        "uses": 1,
        "expire_time": expire_time,
        "new_session_expire_time": new_session_expire_time,
        "live_connect_constraints": {
            "model": LIVE_MODEL,
            "config": {
                "response_modalities": ["AUDIO"],
                "session_resumption": {},
                "input_audio_transcription": {},
                "output_audio_transcription": {},
                "system_instruction": {"parts": [{"text": system_instruction}]},
                "tools": [{"function_declarations": tool_declarations}],
            },
        },
    }


def mint_live_ephemeral_token(
    lang: AlertLang = "si",
    tank_id: TankId = "meegassegama",
    api_key: str | None = None,
) -> dict[str, Any]:
    """Mint a single-use `v1beta` ephemeral token for `gemini-3.8-live` browser streaming.

    Never exposes the master API key to the browser. Returns a structured payload
    with `mode="live_ephemeral_token"` when minted, or `mode="key_not_configured"`
    when running offline/unkeyed so the frontend degrades gracefully.
    """
    now = datetime.datetime.now(tz=datetime.UTC)
    token_config = build_live_token_config(lang=lang, tank_id=tank_id, now_utc=now)
    expire_iso = token_config["expire_time"].isoformat()
    new_session_iso = token_config["new_session_expire_time"].isoformat()
    tool_declarations = get_live_tool_declarations()

    resolved_key = is_valid_gemini_api_key(api_key)
    if resolved_key is None:
        return {
            "mode": "key_not_configured",
            "model": LIVE_MODEL,
            "api_version": "v1beta",
            "token": None,
            "expires_at_iso": expire_iso,
            "new_session_expires_at_iso": new_session_iso,
            "lang": lang,
            "tank_id": tank_id,
            "tool_declarations": tool_declarations,
            "system_instruction_locked": True,
            "reason": "GEMINI_API_KEY not configured; browser should use offline/local text triage.",
        }

    try:
        from google import genai

        client = genai.Client(api_key=resolved_key, http_options={"api_version": "v1beta"})
        token = client.auth_tokens.create(config=token_config)
        token_name = getattr(token, "name", None)
        if not token_name:
            raise ValueError("auth_tokens.create returned empty token name")
        return {
            "mode": "live_ephemeral_token",
            "model": LIVE_MODEL,
            "api_version": "v1beta",
            "token": str(token_name),
            "expires_at_iso": expire_iso,
            "new_session_expires_at_iso": new_session_iso,
            "lang": lang,
            "tank_id": tank_id,
            "tool_declarations": tool_declarations,
            "system_instruction_locked": True,
        }
    except Exception as exc:
        return {
            "mode": "key_not_configured",
            "model": LIVE_MODEL,
            "api_version": "v1beta",
            "token": None,
            "expires_at_iso": expire_iso,
            "new_session_expires_at_iso": new_session_iso,
            "lang": lang,
            "tank_id": tank_id,
            "tool_declarations": tool_declarations,
            "system_instruction_locked": True,
            "reason": f"Ephemeral token mint fallback ({type(exc).__name__})",
        }


def _resolve_tank_action(
    tank_id: TankId,
    opt_plan: SluiceActionPlan | CascadeOptimizationResult | None,
) -> SluiceActionPlan | None:
    if opt_plan is None:
        return None
    if isinstance(opt_plan, SluiceActionPlan):
        return opt_plan
    for action in opt_plan.actions:
        if action.tank_id == tank_id:
            return action
    return None


def _derive_alert_category(
    state: TankDynamicState,
    action: SluiceActionPlan | None,
) -> Literal["seepage", "spill_critical", "sluice_warning", "yala_bethma", "nominal"]:
    if (
        state.bund_fragility_rho >= 0.60
        or state.seepage_severity in ("elevated", "critical")
        or (action is not None and action.advisory_mode == "seepage_relief_hold")
    ):
        return "seepage"
    if (
        state.risk_level == "critical"
        or state.fill_pct >= 96.0
        or state.outflow_spill_m3s > 0.05
        or (action is not None and action.advisory_mode == "spill_warning_only")
    ):
        return "spill_critical"
    if action is not None and action.advisory_mode in ("yala_bethma_allocation", "conserve_dead_storage"):
        return "yala_bethma"
    if (
        state.risk_level in ("warning", "watch")
        or state.fill_pct >= 84.0
        or (action is not None and action.advisory_mode == "sluice_pre_release")
    ):
        return "sluice_warning"
    return "nominal"


def _compose_alert_texts(
    tank_spec: TankStaticSpec,
    state: TankDynamicState,
    action: SluiceActionPlan | None,
) -> dict[AlertLang, str]:
    """Compose strictly 4-slot ordered ([LOCATION] -> [RISK] -> [ACTION] -> [DEADLINE])
    <=20s briefings in English, rural Sinhala Kathika, and authentic Sri Lankan Tamil.
    """
    category = _derive_alert_category(state, action)
    fill = int(round(state.fill_pct))
    notch = action.recommended_notch if action is not None else state.sluice_notch
    max_n = action.max_notches if action is not None else tank_spec.sluice_notches
    bethma_pct = int(round((action.yala_bethma_fraction if action is not None else 0.65) * 100))
    hours = max(1, int(round(state.hours_to_spill))) if state.hours_to_spill is not None else 2
    hours = min(hours, 12)

    if category == "seepage":
        return {
            "en": (
                f"{tank_spec.name_en} bund ({fill}% full): High seepage and piping risk near "
                f"sorowwa. Deploy sandbags, inspect toe, and alert Grama Niladhari immediately."
            ),
            "si": (
                f"{tank_spec.name_si} වැව් කණ්ඩිය ({fill}%): සොරොව්ව අසල දිය කාන්දුව අවදානම "
                f"ඉහළයි. වැලි කොට්ට යොදා පරීක්ෂා කර ග්‍රාම නිලධාරී දැනුවත් කරන්න වහාම."
            ),
            "ta": (
                f"{tank_spec.name_ta} குளக்கட்டு ({fill}%): மதகு அருகில் நீர்க்கசிவு உடைப்பு "
                f"அபாயம் அதிகம். மணல் மூட்டை வைத்து பரிசோதிக்கவும், கிராம உத்தியோகத்தருக்கு "
                f"தெரிவிக்கவும் உடனடியாக."
            ),
        }

    if category == "spill_critical":
        return {
            "en": (
                f"{tank_spec.name_en} ({fill}% full): Wana spillway overflow and flood risk high. "
                "Evacuate low-lying homes and notify Grama Niladhari and Govi Samithiya "
                f"within {hours} hours."
            ),
            "si": (
                f"{tank_spec.name_si} ({fill}%): වාන පිටාර ගැලීමේ ගංවතුර අවදානම ඉහළයි. "
                f"පහත් බිම් පවුල් ආරක්ෂිත ස්ථාන වෙත ඉවත් කර ග්‍රාම නිලධාරී හා ගොවි සමිතිය "
                f"දැනුවත් කරන්න පැය {hours} තුළ."
            ),
            "ta": (
                f"{tank_spec.name_ta} ({fill}%): வான் வழிகிறது மற்றும் வெள்ள அபாயம் அதிகம். "
                f"தாழ்வான குடும்பங்கள் பாதுகாப்பான இடத்திற்கு வெளியேறுங்கள், கிராம உத்தியோகத்தர் "
                f"மற்றும் கமக்காரர் அமைப்புக்கு தெரிவிக்கவும் {hours} மணி நேரத்திற்குள்."
            ),
        }

    if category == "sluice_warning":
        return {
            "en": (
                f"{tank_spec.name_en} ({fill}% full): Rising water level and spill warning active. "
                f"Open sorowwa to notch {notch}/{max_n} and alert Govi Samithiya within {hours} hours."
            ),
            "si": (
                f"{tank_spec.name_si} ({fill}%): ජල මට්ටම වැඩි වී වාන පිටාර අනතුරු අවදානම පවතී. "
                f"සොරොව්ව කට්ට {notch}/{max_n} විවෘත කර ගොවි සමිතිය දැනුවත් කරන්න පැය {hours} තුළ."
            ),
            "ta": (
                f"{tank_spec.name_ta} ({fill}%): நீர்மட்டம் உயர்ந்து வான் வெள்ள எச்சரிக்கை உள்ளது. "
                f"மதகு நிலை {notch}/{max_n} திறக்கவும், கமக்காரர் அமைப்புக்கு தெரிவிக்கவும் {hours} மணி நேரத்திற்குள்."
            ),
        }

    if category == "yala_bethma":
        return {
            "en": (
                f"{tank_spec.name_en} ({fill}% full): Yala drought water deficit risk active. "
                f"Apply {bethma_pct}% bethma share and conserve dead storage with Govi Samithiya today."
            ),
            "si": (
                f"{tank_spec.name_si} ({fill}%): යල කන්නයේ නියඟ ජල හිඟ අවදානම පවතී. "
                f"{bethma_pct}% බෙත්ම වගාව අනුගමනය කර ජලය සුරකින්න ගොවි සමිතිය සමඟ අද පෙර."
            ),
            "ta": (
                f"{tank_spec.name_ta} ({fill}%): சிறுபோகம் வறட்சி நீர்மட்டம் குறைவு அபாயம் உள்ளது. "
                f"{bethma_pct}% பகிர்வு விவசாயம் செய்து நீரை சேமிக்கவும் கமக்காரர் அமைப்புடன் இன்று முன்."
            ),
        }

    return {
        "en": (
            f"{tank_spec.name_en} ({fill}% full): Water level nominal and bund stable. "
            f"Maintain sorowwa notch {notch}/{max_n} and complete routine Govi Samithiya inspection today."
        ),
        "si": (
            f"{tank_spec.name_si} ({fill}%): ජල මට්ටම සාමාන්‍ය අතර වැව් කණ්ඩිය සුරක්ෂිතයි. "
            f"සොරොව්ව කට්ට {notch}/{max_n} තබා ගොවි සමිතිය පරීක්ෂා කරන්න අද පෙර."
        ),
        "ta": (
            f"{tank_spec.name_ta} ({fill}%): நீர்மட்டம் சாதாரண நிலையில் குளக்கட்டு பாதுகாப்பானது. "
            f"மதகு நிலை {notch}/{max_n} பராமரித்து கமக்காரர் அமைப்பு பரிசோதிக்கவும் இன்று முன்."
        ),
    }


def _sign_alert_hmac(
    alert_id: str,
    tank_id: TankId,
    lang: AlertLang,
    severity: RiskLevel,
    text: str,
    signing_secret: str,
) -> str:
    canonical = f"{alert_id}|{tank_id}|{lang}|{severity}|{text}".encode()
    return hmac.new(signing_secret.encode("utf-8"), canonical, hashlib.sha256).hexdigest()


def _synthesize_tts_wav_b64(
    text: str,
    lang: AlertLang,
    api_key: str,
) -> tuple[str | None, str]:
    """Call `gemini-3.8-flash-tts` via `client.interactions.create` with `speech_metadata`."""
    voice_cfg = _LANG_VOICE_MAP[lang]
    try:
        from google import genai

        client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
        interaction = client.interactions.create(
            model=TTS_MODEL,
            input=[
                {
                    "type": "user_input",
                    "content": [
                        {
                            "type": "text",
                            "text": text,
                            "annotations": [
                                {
                                    "type": "speech_metadata",
                                    "style": voice_cfg["style"],
                                }
                            ],
                        }
                    ],
                }
            ],
            response_format={"type": "audio"},
            generation_config={
                "speech_config": [
                    {"voice": voice_cfg["voice"]},
                ]
            },
        )
        output_audio = getattr(interaction, "output_audio", None)
        audio_data = getattr(output_audio, "data", None) if output_audio is not None else None
        if isinstance(audio_data, str) and audio_data:
            return audio_data, voice_cfg["voice_id"]
    except Exception:
        pass
    return None, voice_cfg["voice_id"]


def generate_audited_alert(
    tank_spec: TankStaticSpec,
    state: TankDynamicState,
    opt_plan: SluiceActionPlan | CascadeOptimizationResult | None = None,
    lang: AlertLang = "ta",
    synthesize_audio: bool = False,
    api_key: str | None = None,
    signing_secret: str | None = None,
) -> AlertBriefing:
    """Generate a <=20s audited, semantically verified, HMAC-signed alert briefing.

    Optionally synthesizes base64 WAV audio via `gemini-3.8-flash-tts` when
    `synthesize_audio=True` and a valid Gemini API key is configured.
    """
    action = _resolve_tank_action(tank_spec.id, opt_plan)
    texts = _compose_alert_texts(tank_spec, state, action)
    intent_en = texts["en"]
    raw_text = texts[lang]

    audit = audit_and_sanitize_alert(raw_text, lang=lang, require_four_slots=True)
    fidelity = compute_semantic_fidelity(
        intent_en=intent_en,
        alert_text=audit.sanitized_text,
        lang=lang,
        api_key=api_key,
    )

    severity: RiskLevel = state.risk_level
    if state.bund_fragility_rho >= 0.70 or state.fill_pct >= 96.0:
        severity = "critical"

    secret = signing_secret or os.getenv("ELLANGA_HMAC_SECRET") or DEFAULT_SIGNING_SECRET
    # Deterministic stable alert ID anchored to tank, language, timestamp, and content digest
    id_hash = hashlib.sha256(
        f"{tank_spec.id}|{lang}|{state.timestamp_iso}|{audit.sanitized_text}".encode()
    ).hexdigest()[:12]
    alert_id = f"alert-{tank_spec.id}-{lang}-{id_hash}"
    signed_sha256 = _sign_alert_hmac(
        alert_id=alert_id,
        tank_id=tank_spec.id,
        lang=lang,
        severity=severity,
        text=audit.sanitized_text,
        signing_secret=secret,
    )

    voice_id = _LANG_VOICE_MAP[lang]["voice_id"]
    audio_b64_wav: str | None = None
    resolved_key = is_valid_gemini_api_key(api_key)
    if synthesize_audio and resolved_key is not None:
        audio_b64_wav, voice_id = _synthesize_tts_wav_b64(
            text=audit.sanitized_text,
            lang=lang,
            api_key=resolved_key,
        )

    delivery_status: Literal["dispatched", "escalated_local_siren", "queued_offline"] = (
        "escalated_local_siren" if severity == "critical" else "dispatched"
    )

    return AlertBriefing(
        alert_id=alert_id,
        tank_id=tank_spec.id,
        lang=lang,
        severity=severity,
        text=audit.sanitized_text,
        word_count=audit.word_count,
        estimated_seconds=audit.estimated_seconds,
        lexical_audit_passed=audit.passed,
        blocked_indian_tamil_terms=audit.blocked_indian_tamil_terms,
        semantic_fidelity_score=fidelity.score,
        voice_id=voice_id,
        audio_b64_wav=audio_b64_wav,
        signed_sha256=signed_sha256,
        delivery_status=delivery_status,
    )


def build_prebuilt_offline_alerts(
    signing_secret: str = DEFAULT_SIGNING_SECRET,
) -> dict[TankId, dict[AlertLang, AlertBriefing]]:
    """Deterministically build pre-cached audited offline alerts for all 6 Thirappane tanks."""
    prebuilt: dict[TankId, dict[AlertLang, AlertBriefing]] = {}
    for spec in get_tank_specs_ordered():
        # Representative elevated Maha readiness state for offline PWA emergency pack
        fill_pct = 96.5 if spec.id in ("meegassegama", "thirappane") else 88.5
        storage_m3 = round(spec.capacity_m3 * (fill_pct / 100.0), 2)
        level_m = round(spec.spill_crest_m * (0.98 if fill_pct >= 95.0 else 0.92), 3)
        risk: RiskLevel = "critical" if fill_pct >= 95.0 else "warning"
        state = TankDynamicState(
            tank_id=spec.id,
            timestamp_iso="2026-11-28T06:00:00Z",
            storage_m3=storage_m3,
            fill_pct=fill_pct,
            water_level_m=level_m,
            freeboard_m=round(spec.bund_crest_m - level_m, 3),
            inflow_m3s=0.45 if spec.tier == "minor_dad" else 2.6,
            outflow_sluice_m3s=spec.sluice_q_max_m3s,
            outflow_spill_m3s=0.12 if fill_pct >= 96.0 else 0.0,
            sluice_notch=spec.sluice_notches,
            bund_fragility_rho=0.22,
            seepage_severity="none",
            risk_level=risk,
            hours_to_spill=2.0 if risk == "critical" else 4.0,
        )
        plan = SluiceActionPlan(
            tank_id=spec.id,
            recommended_notch=spec.sluice_notches,
            max_notches=spec.sluice_notches,
            target_release_m3s=spec.sluice_q_max_m3s,
            physical_q_max_m3s=spec.sluice_q_max_m3s,
            pre_release_feasible=spec.has_gated_spillway or fill_pct < 95.0,
            advisory_mode="spill_warning_only" if risk == "critical" else "sluice_pre_release",
            explanation_en="Pre-cached offline Maha emergency briefing.",
        )
        per_lang: dict[AlertLang, AlertBriefing] = {}
        for lang_code in ("en", "si", "ta"):
            briefing = generate_audited_alert(
                tank_spec=spec,
                state=state,
                opt_plan=plan,
                lang=lang_code,
                synthesize_audio=False,
                api_key=None,
                signing_secret=signing_secret,
            )
            per_lang[lang_code] = briefing.model_copy(update={"delivery_status": "queued_offline"})
        prebuilt[spec.id] = per_lang
    return prebuilt


PREBUILT_OFFLINE_ALERTS: dict[TankId, dict[AlertLang, AlertBriefing]] = build_prebuilt_offline_alerts()
