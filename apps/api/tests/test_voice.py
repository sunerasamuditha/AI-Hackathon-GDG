"""Comprehensive pytest suite for Ellanga Voice, Decisions API, TTS & Linguistic Safety."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re

import httpx
import pytest
from ellanga_api.voice import (
    DECISIONS_MODEL,
    LIVE_MODEL,
    PREBUILT_OFFLINE_ALERTS,
    assess_bund_seepage,
    audit_and_sanitize_alert,
    build_decisions_payload,
    build_live_token_config,
    check_sinhala_zwj_integrity,
    compute_mutated_rho,
    compute_semantic_fidelity,
    evaluate_offline_village_risk,
    generate_audited_alert,
    mint_live_ephemeral_token,
)
from ellanga_contracts.models import SluiceActionPlan, TankDynamicState
from ellanga_hydrology.thirappane import THIRAPPANE_TANKS, TOPOLOGICAL_ORDER

# ---------------------------------------------------------------------------
# 1. Sri Lankan Tamil vs. Indian Tamil Lexical Linter & Rewriter
# ---------------------------------------------------------------------------


def test_indian_tamil_drift_fully_blocked_and_rewritten() -> None:
    drifted_alert = (
        "மீகஸ்ஸேகம ஏரி மற்றும் கரை நிரம்பி கலிங்கல் வழிகிறது வெள்ள அபாயம். "
        "குறுவை மற்றும் சம்பா விவசாய சங்கம் மற்றும் VAO அல்லது கிராம நிர்வாக அலுவலர் "
        "தொடர்பு பண்ணுங்க பாதுகாப்பாக வாங்க உடனடியாக."
    )
    res = audit_and_sanitize_alert(drifted_alert, lang="ta", require_four_slots=True)

    assert res.passed is True
    assert res.remaining_indian_tamil_terms == []
    # Every required Indian-Tamil drift term was caught
    for blocked in (
        "ஏரி",
        "கரை",
        "கலிங்கல்",
        "குறுவை",
        "சம்பா",
        "விவசாய சங்கம்",
        "VAO",
        "கிராம நிர்வாக அலுவலர்",
        "பண்ணுங்க",
        "வாங்க",
    ):
        assert blocked in res.blocked_indian_tamil_terms

    # Authentic Sri Lankan Tamil terms appear in sanitized output
    for sl_term in (
        "குளம்",
        "குளக்கட்டு",
        "வான்",
        "சிறுபோகம்",
        "பெரும்போகம்",
        "கமக்காரர் அமைப்பு",
        "கிராம உத்தியோகத்தர்",
        "செய்யுங்கள்",
        "வாருங்கள்",
    ):
        assert sl_term in res.sanitized_text

    # Zero residual Indian-Tamil tokens
    for forbidden in ("ஏரி", "கலிங்கல்", "குறுவை", "சம்பா", "VAO", "விவசாய சங்கம்", "பண்ணுங்க", "வாங்க"):
        assert forbidden not in res.sanitized_text

    # Also verify compound 'ஏரிக்கரை' flags both 'ஏரி' and 'கரை' -> 'குளக்கட்டு'
    compound_res = audit_and_sanitize_alert(
        "மீகஸ்ஸேகம ஏரிக்கரை நீர்க்கசிவு அபாயம் மணல் மூட்டை வைக்கவும் உடனடியாக.",
        lang="ta",
        require_four_slots=True,
    )
    assert compound_res.passed is True
    assert "குளக்கட்டு" in compound_res.sanitized_text
    assert "ஏரி" in compound_res.blocked_indian_tamil_terms
    assert "கரை" in compound_res.blocked_indian_tamil_terms


def test_marukal_spillway_and_inflected_eri_rewritten() -> None:
    alert = (
        "திரப்பனை ஏரியில் நீர்மட்டம் உயர்ந்து மறுகால் வழிகிறது வெள்ள எச்சரிக்கை. "
        "கரையில் மணல் மூட்டை வைத்து தெரிவிக்கவும் 2 மணி நேரத்திற்குள்."
    )
    res = audit_and_sanitize_alert(alert, lang="ta", require_four_slots=True)
    assert res.passed is True
    assert "குளத்தில்" in res.sanitized_text
    assert "வான்" in res.sanitized_text
    assert "குளக்கட்டில்" in res.sanitized_text
    assert "மறுகால்" in res.blocked_indian_tamil_terms
    assert "ஏரி" in res.blocked_indian_tamil_terms
    assert "கரை" in res.blocked_indian_tamil_terms


# ---------------------------------------------------------------------------
# 2. Sinhala Kathika & Zero-Width Joiner (U+200D) Integrity Validator
# ---------------------------------------------------------------------------


def test_sinhala_zwj_integrity_passes_authentic_kathika() -> None:
    clean_si = (
        "මීගස්සේගම වැව් කණ්ඩිය (96%): සොරොව්ව අසල දිය කාන්දුව අවදානම ඉහළයි. "
        "වැලි කොට්ට යොදා පරීක්ෂා කර ගොවි සමිතිය හා ග්‍රාම නිලධාරී දැනුවත් කරන්න වහාම."
    )
    valid, issues = check_sinhala_zwj_integrity(clean_si)
    assert valid is True
    assert issues == []

    audit = audit_and_sanitize_alert(clean_si, lang="si", require_four_slots=True)
    assert audit.passed is True
    assert audit.sinhala_zwj_valid is True
    for term in ("වැව් කණ්ඩිය", "සොරොව්ව", "දිය කාන්දුව", "ගොවි සමිතිය", "ග්‍රාම නිලධාරී"):
        assert term in audit.authentic_terms_found


def test_sinhala_zwj_flags_orphaned_vowel_sign_and_broken_zwj() -> None:
    orphaned_vowel = "මීගස්සේගම වැව \u0DCF පිටාර ගංවතුර අවදානම ඉවත් කරන්න වහාම."
    valid_v, issues_v = check_sinhala_zwj_integrity(orphaned_vowel)
    assert valid_v is False
    assert any("orphaned_sinhala_vowel_sign" in issue for issue in issues_v)

    audit_v = audit_and_sanitize_alert(orphaned_vowel, lang="si", require_four_slots=True)
    assert audit_v.passed is False
    assert audit_v.sinhala_zwj_valid is False

    broken_zwj = "මීගස්සේගම වැව \u200D ග්‍රාම නිලධාරී පිටාර අවදානම ඉවත් කරන්න වහාම."
    valid_z, issues_z = check_sinhala_zwj_integrity(broken_zwj)
    assert valid_z is False
    assert any("broken_zwj_conjunct" in issue for issue in issues_z)


# ---------------------------------------------------------------------------
# 3. <=20-Second Cognitive Budget & Mandatory 4-Slot Order Enforcement
# ---------------------------------------------------------------------------


def test_cognitive_budget_enforced_under_20s() -> None:
    over_budget_en = (
        "Meegassegama Wewa (98% full): Critical flood and spillway overflow risk is currently active "
        "across the entire downstream valley and every farmer household along the left bank and right "
        "bank paddy tracts must immediately gather essential documents, livestock, farm tools, and "
        "evacuate to the elevated school shelter while alerting the Grama Niladhari and Govi Samithiya "
        "committee leaders within 2 hours before the storm surge arrives."
    )
    audit = audit_and_sanitize_alert(over_budget_en, lang="en", require_four_slots=True)
    assert audit.word_count > 45
    assert audit.estimated_seconds > 20.0
    assert audit.within_20s_budget is False
    assert audit.passed is False


def test_mandatory_four_slot_order_rejected_when_inverted() -> None:
    inverted = (
        "Immediately evacuate low-lying homes due to high flood risk at Meegassegama Wewa."
    )
    audit = audit_and_sanitize_alert(inverted, lang="en", require_four_slots=True)
    assert audit.all_four_slots_present is True
    assert audit.slot_order_valid is False
    assert audit.passed is False


# ---------------------------------------------------------------------------
# 4. Cross-Lingual Semantic Fidelity Gate
# ---------------------------------------------------------------------------


def test_semantic_fidelity_high_for_faithful_translation_and_low_for_mismatch() -> None:
    intent_en = (
        "Meegassegama Wewa bund (94% full): High seepage and piping risk near sorowwa. "
        "Deploy sandbags, inspect toe, and alert Grama Niladhari immediately."
    )
    faithful_ta = (
        "மீகஸ்ஸேகம குளக்கட்டு (94%): மதகு அருகில் நீர்க்கசிவு உடைப்பு அபாயம் அதிகம். "
        "மணல் மூட்டை வைத்து பரிசோதிக்கவும், கிராம உத்தியோகத்தருக்கு தெரிவிக்கவும் உடனடியாக."
    )
    mismatched_ta = (
        "பதுகம குளம் (35%): சிறுபோகம் வறட்சி நீர்மட்டம் குறைவு. "
        "நீரை சேமிக்கவும் இன்று முன்."
    )

    good = compute_semantic_fidelity(intent_en, faithful_ta, lang="ta", api_key=None)
    assert good.passed is True
    assert good.score >= 0.82
    assert good.method == "deterministic-multilingual-4slot"

    bad = compute_semantic_fidelity(intent_en, mismatched_ta, lang="ta", api_key=None)
    assert bad.passed is False
    assert bad.score < 0.82


# ---------------------------------------------------------------------------
# 5. Gemini Decision 1 Bund Seepage Triage (REST Payload + Offline Rubric)
# ---------------------------------------------------------------------------


def test_decisions_payload_matches_official_v1beta_schema() -> None:
    fake_img_b64 = base64.b64encode(b"P6\n2 2\n255\n" + bytes([150, 95, 55] * 4)).decode("ascii")
    payload = build_decisions_payload(
        tank_id="meegassegama",
        transcript="සොරොව්ව අසල මඩ සහිත දිය කාන්දුවක්",
        image_b64=fake_img_b64,
        image_mime="image/jpeg",
        current_fill_pct=93.5,
    )

    assert payload["model"] == DECISIONS_MODEL == "gemini-decision-1"
    assert isinstance(payload["input"], list)
    assert len(payload["input"]) == 2
    assert payload["input"][0]["type"] == "text"
    assert payload["input"][1]["type"] == "image"
    assert payload["input"][1]["mime_type"] == "image/jpeg"

    questions = payload["questions"]
    assert set(questions.keys()) == {
        "active_piping",
        "turbid_muddy_seepage",
        "sluice_undermining",
        "crest_overtopping",
        "photo_audio_consistent",
        "structural_urgency",
        "sandbag_crew_priority",
        "failure_mode",
    }
    for noul_key in (
        "active_piping",
        "turbid_muddy_seepage",
        "sluice_undermining",
        "crest_overtopping",
        "photo_audio_consistent",
    ):
        assert questions[noul_key]["type"] == "noul"
    for score_key in ("structural_urgency", "sandbag_crew_priority"):
        assert questions[score_key]["type"] == "score"
        assert len(questions[score_key]["criteria"]) == 5  # 0..4 rubric levels
    assert questions["failure_mode"]["type"] == "choice"
    assert set(questions["failure_mode"]["criteria"].keys()) == {
        "clear_seepage",
        "internal_piping",
        "slope_slump",
        "spillway_scour",
        "benign",
    }


@pytest.mark.parametrize(
    "transcript",
    [
        # Sinhala Aluth Divulwewa piping report
        "මීගස්සේගම වැව් බැම්මේ සොරොව්ව ළඟින් බොර මඩ වතුර දිය කාන්දුවක් එනවා, බැම්ම පැලී ඇත.",
        # Sri Lankan Tamil piping report
        "குளக்கட்டு மதகு அருகில் சேறு கலந்த நீர்க்கசிவு மற்றும் உடைப்பு அபாயம் காணப்படுகிறது.",
        # Singlish / English piping report
        "Aluth Divulwewa style muddy brown water diya kanduwa near sorowwa barrel, sand boil forming!",
    ],
)
async def test_assess_bund_seepage_flags_multilingual_piping_reports(transcript: str) -> None:
    muddy_ppm = b"P6\n4 4\n255\n" + bytes([145, 92, 52] * 16)
    img_b64 = base64.b64encode(muddy_ppm).decode("ascii")

    result = await assess_bund_seepage(
        tank_id="meegassegama",
        transcript=transcript,
        image_b64=img_b64,
        current_fill_pct=92.0,
        api_key=None,
    )
    assert result.source_model == "deterministic-offline-rubric"
    assert result.failure_mode == "internal_piping"
    assert result.mutated_rho >= 0.70
    assert result.p_active_piping >= 0.80
    assert result.p_turbid_muddy_seepage >= 0.80
    assert result.structural_urgency_0_4 >= 3.0


async def test_assess_bund_seepage_parses_live_decisions_api_response() -> None:
    def _mock_handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://generativelanguage.googleapis.com/v1beta/decisions"
        body = json.loads(request.content.decode("utf-8"))
        assert body["model"] == "gemini-decision-1"
        return httpx.Response(
            200,
            json={
                "answers": {
                    "active_piping": {"type": "noul", "noul": 0.92, "confidence": 0.92},
                    "turbid_muddy_seepage": {"type": "noul", "noul": 0.88, "confidence": 0.88},
                    "sluice_undermining": {"type": "noul", "noul": 0.80, "confidence": 0.80},
                    "crest_overtopping": {"type": "noul", "noul": 0.12, "confidence": 0.88},
                    "photo_audio_consistent": {"type": "noul", "noul": 0.95, "confidence": 0.95},
                    "structural_urgency": {"type": "score", "score": 3.7, "confidence": 0.85},
                    "sandbag_crew_priority": {"type": "score", "score": 3.9, "confidence": 0.90},
                    "failure_mode": {
                        "type": "choice",
                        "choice": "internal_piping",
                        "confidence": 0.94,
                        "probabilities": {"internal_piping": 0.94, "clear_seepage": 0.06},
                    },
                }
            },
        )

    transport = httpx.MockTransport(_mock_handler)
    async with httpx.AsyncClient(transport=transport) as client:
        res = await assess_bund_seepage(
            tank_id="meegassegama",
            transcript="Muddy seepage near sorowwa",
            current_fill_pct=93.0,
            api_key="live-valid-unit-test-token-1234567890",
            http_client=client,
        )

    expected_rho = compute_mutated_rho(0.92, 0.88, 0.80)
    assert res.source_model == "gemini-decision-1"
    assert res.failure_mode == "internal_piping"
    assert res.mutated_rho == expected_rho
    assert res.mutated_rho >= 0.85


# ---------------------------------------------------------------------------
# 6. Gemini 3.8 Live Ephemeral Token & Audited Trilingual Alerts + TTS
# ---------------------------------------------------------------------------


def test_live_ephemeral_token_config_and_unkeyed_fallback() -> None:
    cfg = build_live_token_config(lang="ta", tank_id="thirappane")
    assert cfg["uses"] == 1
    assert cfg["live_connect_constraints"]["model"] == LIVE_MODEL == "gemini-3.8-live"
    assert "gemini-3.5-transcribe" not in json.dumps(cfg, default=str)

    tools = cfg["live_connect_constraints"]["config"]["tools"][0]["function_declarations"]
    assert tools[0]["name"] == "report_bund_seepage"
    assert tools[0]["behavior"] == "NON_BLOCKING"

    sys_text = cfg["live_connect_constraints"]["config"]["system_instruction"]["parts"][0]["text"]
    assert "குளம்" in sys_text and "வான்" in sys_text and "සොරොව්ව" in sys_text

    res = mint_live_ephemeral_token(lang="si", tank_id="meegassegama", api_key=None)
    assert res["mode"] == "key_not_configured"
    assert res["model"] == "gemini-3.8-live"
    assert res["token"] is None
    assert res["system_instruction_locked"] is True


@pytest.mark.parametrize("lang", ["en", "si", "ta"])
def test_generate_audited_alert_trilingual_invariants(lang: str) -> None:
    spec = THIRAPPANE_TANKS["meegassegama"]
    state = TankDynamicState(
        tank_id="meegassegama",
        timestamp_iso="2026-11-28T08:00:00Z",
        storage_m3=spec.capacity_m3 * 0.97,
        fill_pct=97.0,
        water_level_m=3.60,
        freeboard_m=1.04,
        inflow_m3s=1.8,
        outflow_sluice_m3s=0.275,
        outflow_spill_m3s=0.45,
        sluice_notch=4,
        bund_fragility_rho=0.25,
        risk_level="critical",
        hours_to_spill=2.0,
    )
    plan = SluiceActionPlan(
        tank_id="meegassegama",
        recommended_notch=4,
        max_notches=4,
        target_release_m3s=0.275,
        physical_q_max_m3s=0.275,
        pre_release_feasible=False,
        advisory_mode="spill_warning_only",
        explanation_en="Minor tank sorowwa cannot offset cyclone peak inflow; issue spill warning.",
    )
    secret = "test-signing-secret-ellanga"
    alert = generate_audited_alert(
        tank_spec=spec,
        state=state,
        opt_plan=plan,
        lang=lang,  # type: ignore[arg-type]
        synthesize_audio=False,
        api_key=None,
        signing_secret=secret,
    )

    assert alert.lexical_audit_passed is True
    assert alert.blocked_indian_tamil_terms == []
    assert alert.semantic_fidelity_score >= 0.82
    assert alert.word_count <= 45
    assert alert.estimated_seconds <= 20.0
    assert re.fullmatch(r"[0-9a-f]{64}", alert.signed_sha256) is not None

    # Verify cryptographic HMAC-SHA256 signature integrity
    canonical = f"{alert.alert_id}|{alert.tank_id}|{alert.lang}|{alert.severity}|{alert.text}".encode()
    expected_sig = hmac.new(secret.encode("utf-8"), canonical, hashlib.sha256).hexdigest()
    assert alert.signed_sha256 == expected_sig


def test_prebuilt_offline_alerts_cover_all_6_tanks_in_3_languages() -> None:
    assert set(PREBUILT_OFFLINE_ALERTS.keys()) == set(TOPOLOGICAL_ORDER)
    for tid in TOPOLOGICAL_ORDER:
        for lang in ("en", "si", "ta"):
            alert = PREBUILT_OFFLINE_ALERTS[tid][lang]
            assert alert.lexical_audit_passed is True
            assert alert.semantic_fidelity_score >= 0.82
            assert alert.word_count <= 45
            assert alert.estimated_seconds <= 20.0
            assert len(alert.signed_sha256) == 64
            assert alert.delivery_status == "queued_offline"


# ---------------------------------------------------------------------------
# 7. Offline Ollama Village Gateway + Hard Deterministic Safety Override
# ---------------------------------------------------------------------------


async def test_offline_gateway_hard_siren_override_when_ollama_absent() -> None:
    res_fill = await evaluate_offline_village_risk(
        tank_id="meegassegama",
        fill_pct=96.2,
        bund_fragility_rho=0.30,
        rainfall_mm_hr=48.0,
        lang="si",
        enable_ollama=False,
    )
    assert res_fill.trigger_siren is True
    assert res_fill.hard_safety_override is True
    assert res_fill.risk_level == "critical"
    assert res_fill.delivery_status == "escalated_local_siren"
    assert res_fill.ollama_used is False
    assert res_fill.lexical_audit_passed is True

    res_rho = await evaluate_offline_village_risk(
        tank_id="bulankulama",
        fill_pct=82.0,
        bund_fragility_rho=0.76,
        lang="ta",
        enable_ollama=True,
        ollama_base_url="http://127.0.0.1:19999",  # Unreachable local port
        probe_timeout_s=0.2,
    )
    assert res_rho.trigger_siren is True
    assert res_rho.hard_safety_override is True
    assert res_rho.risk_level == "critical"
    assert res_rho.ollama_status == "unreachable"
    assert res_rho.lexical_audit_passed is True


async def test_offline_gateway_overrides_permissive_ollama_response() -> None:
    def _permissive_ollama(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "gemma4:e2b"}]})
        if request.url.path == "/api/generate":
            # Simulate an unsafe LLM response trying to suppress siren at 97% fill!
            return httpx.Response(
                200,
                json={
                    "response": json.dumps(
                        {
                            "risk_level": "nominal",
                            "trigger_siren": False,
                            "alert_text_local": "Everything is fine.",
                        }
                    )
                },
            )
        return httpx.Response(404)

    transport = httpx.MockTransport(_permissive_ollama)
    async with httpx.AsyncClient(transport=transport) as client:
        res = await evaluate_offline_village_risk(
            tank_id="thirappane",
            fill_pct=97.5,
            bund_fragility_rho=0.40,
            lang="ta",
            enable_ollama=True,
            http_client=client,
        )

    assert res.ollama_used is True
    assert res.ollama_status == "connected"
    assert res.hard_safety_override is True
    assert res.trigger_siren is True
    assert res.risk_level == "critical"
    assert res.delivery_status == "escalated_local_siren"
    assert res.lexical_audit_passed is True
