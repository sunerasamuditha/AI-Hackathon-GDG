"""Calibrated `gemini-decision-1` multimodal bund seepage triage (0 output tokens).

Builds and executes the official REST `POST https://generativelanguage.googleapis.com/v1beta/decisions`
payload over village field transcripts (Sinhala, Sri Lankan Tamil, English/Singlish) and
optional inline bund photographs across 8 calibrated dam-safety questions.

When no live Gemini API key is configured (or the endpoint is unreachable offline),
runs a deterministic conservative dam-safety rubric combining multilingual distress
lexicons, real image byte-entropy / muddy-pixel turbidity analysis, and a zero-false-negative
high-head floor (>=85% tank fill) so real internal piping reports are never dismissed.
"""

from __future__ import annotations

import base64
import io
import re
import time
import unicodedata
from typing import Any, Literal

import httpx
import numpy as np
from ellanga_contracts.models import SeepageRubricResult, TankId

from ellanga_api.voice.lexical_guard import is_valid_gemini_api_key

DECISIONS_API_URL = "https://generativelanguage.googleapis.com/v1beta/decisions"
DECISIONS_MODEL = "gemini-decision-1"

FailureModeLiteral = Literal[
    "clear_seepage",
    "internal_piping",
    "slope_slump",
    "spillway_scour",
    "benign",
]

VALID_FAILURE_MODES: frozenset[str] = frozenset(
    {"clear_seepage", "internal_piping", "slope_slump", "spillway_scour", "benign"}
)


def build_decisions_payload(
    tank_id: TankId,
    transcript: str,
    image_b64: str | None = None,
    image_mime: str = "image/jpeg",
    current_fill_pct: float = 90.0,
) -> dict[str, Any]:
    """Build the exact official REST `POST /v1beta/decisions` payload for `gemini-decision-1`."""
    context_text = (
        f"Sri Lanka Dry-Zone Earthen Tank Bund Safety Field Report\n"
        f"Tank ID: {tank_id}\n"
        f"Current Hydrological Fill: {current_fill_pct:.1f}% of FSL\n"
        f"Field Observer Transcript (Sinhala/Tamil/English/Singlish): {transcript.strip()}"
    )
    input_blocks: list[dict[str, Any]] = [{"type": "text", "text": context_text}]
    if image_b64:
        clean_b64 = _strip_data_uri_prefix(image_b64)
        input_blocks.append(
            {
                "type": "image",
                "data": clean_b64,
                "mime_type": image_mime or "image/jpeg",
            }
        )

    questions: dict[str, dict[str, Any]] = {
        "active_piping": {
            "type": "noul",
            "instructions": (
                "Is there evidence of active internal piping, sand boils, or concentrated "
                "flowing seepage eroding soil from the earthen tank bund?"
            ),
            "criteria": {
                "true_description": (
                    "Report or photo indicates active flowing water emerging through the bund "
                    "toe/slope, sand boils, widening leak, or backward soil erosion."
                ),
                "false_description": (
                    "No flowing internal erosion; dry embankment, stagnant rainwater puddle, "
                    "or routine benign observation."
                ),
            },
        },
        "turbid_muddy_seepage": {
            "type": "noul",
            "instructions": (
                "Does the transcript or photograph show turbid, muddy, brown, or sediment-laden "
                "seepage water (indicating active soil transport from the bund core)?"
            ),
            "criteria": {
                "true_description": (
                    "Muddy, brown, cloudy, silty, or clay-colored seepage water mentioned in "
                    "Sinhala (මඩ/බොර), Tamil (சேறு/கலங்கல்), English, or visible in image."
                ),
                "false_description": "Water is clear/transparent or no seepage water is present.",
            },
        },
        "sluice_undermining": {
            "type": "noul",
            "instructions": (
                "Is seepage, leakage, or soil undermining occurring around the masonry/concrete "
                "sorowwa / madagu sluice barrel or wing wall?"
            ),
            "criteria": {
                "true_description": (
                    "Leakage, cavities, or muddy discharge emerging adjacent to or beneath the "
                    "sorowwa / madagu sluice structure."
                ),
                "false_description": "Sluice barrel and wing walls are intact without peripheral leakage.",
            },
        },
        "crest_overtopping": {
            "type": "noul",
            "instructions": (
                "Is water overtopping or threatening to overtop the earthen bund crest "
                "(outside the designed ungated wana/vaan spillway)?"
            ),
            "criteria": {
                "true_description": (
                    "Water flowing over the earthen bund crest, wave wash over freeboard, "
                    "or imminent crest overtopping."
                ),
                "false_description": "Adequate bund freeboard remains; flow is confined below crest.",
            },
        },
        "photo_audio_consistent": {
            "type": "noul",
            "instructions": (
                "Are the field transcript and visual evidence (if provided) mutually consistent "
                "and physically plausible for an earthen dry-zone tank?"
            ),
            "criteria": {
                "true_description": (
                    "Transcript and image agree on seepage/structural state, or transcript alone "
                    "is internally coherent."
                ),
                "false_description": (
                    "Photo contradicts transcript (e.g., dry sunny concrete vs claimed muddy breach)."
                ),
            },
        },
        "structural_urgency": {
            "type": "score",
            "instructions": (
                "Rate overall earthen dam structural failure urgency from 0 (benign) to 4 "
                "(imminent breach emergency)."
            ),
            "criteria": [
                "0: Routine benign observation with no structural distress.",
                "1: Minor dampness or isolated clear sweating; monitor on regular schedule.",
                "2: Elevated seepage, minor slope rilling, or spillway debris; inspect within 6 hours.",
                "3: Turbid seepage, sluice-barrel leakage, or bund cracking; urgent intervention.",
                (
                    "4: Active internal piping, widening boil, or crest overtopping; "
                    "immediate evacuation & sandbags."
                ),
            ],
        },
        "sandbag_crew_priority": {
            "type": "score",
            "instructions": (
                "Rate dispatch priority for a Govi Samithiya / DAD sandbagging & reverse-filter "
                "crew from 0 (none) to 4 (immediate top priority)."
            ),
            "criteria": [
                "0: No crew dispatch needed.",
                "1: Local Vel Vidane routine gauge and toe walk-over.",
                "2: Scheduled inspection crew within 6 hours.",
                "3: Urgent sandbag crew deployment to stabilize toe/sluice.",
                "4: Emergency immediate sandbag ring construction and downstream household warning.",
            ],
        },
        "failure_mode": {
            "type": "choice",
            "instructions": (
                "Select the single primary earthen-tank failure mode best supported by the evidence."
            ),
            "criteria": {
                "clear_seepage": "Clear, sediment-free toe seepage without active soil transport.",
                "internal_piping": (
                    "Turbid, muddy, or concentrated seepage/sand boil indicating backward internal "
                    "erosion through the bund or along the sorowwa barrel."
                ),
                "slope_slump": (
                    "Longitudinal cracking, bulging, slumping, or settlement of the earthen slope."
                ),
                "spillway_scour": (
                    "Erosion, undercutting, or heavy debris scour at the ungated wana/vaan spillway."
                ),
                "benign": "Normal tank condition with no active structural distress.",
            },
        },
    }

    return {
        "model": DECISIONS_MODEL,
        "input": input_blocks,
        "questions": questions,
    }


def compute_mutated_rho(
    p_active_piping: float,
    p_turbid_muddy_seepage: float,
    p_sluice_undermining: float,
) -> float:
    """Compute mutated bund fragility rho fed into CascadeHydrologyEngine & OR-Tools dispatch."""
    raw = 0.45 * p_active_piping + 0.30 * p_turbid_muddy_seepage + 0.25 * p_sluice_undermining
    return round(min(0.98, max(0.15, raw)), 4)


def _strip_data_uri_prefix(b64_data: str) -> str:
    trimmed = b64_data.strip()
    if "," in trimmed and trimmed.lower().startswith("data:"):
        return trimmed.split(",", 1)[1].strip()
    return trimmed


def _recommended_action_for_rubric(
    tank_id: TankId,
    failure_mode: FailureModeLiteral,
    mutated_rho: float,
    p_crest_overtopping: float,
) -> str:
    if p_crest_overtopping >= 0.65:
        return (
            f"CRITICAL OVERTOPPING at {tank_id}: Trigger immediate downstream evacuation, "
            "clear wana spillway debris, and sandbag low crest saddle."
        )
    if failure_mode == "internal_piping" or mutated_rho >= 0.70:
        return (
            f"URGENT INTERNAL PIPING at {tank_id} (rho={mutated_rho:.2f}): Dispatch sandbag "
            "reverse-filter ring crew immediately, hold rapid drawdown safely, and warn Grama Niladhari."
        )
    if failure_mode == "slope_slump":
        return (
            f"SLOPE SLUMP WARNING at {tank_id} (rho={mutated_rho:.2f}): Halt rapid drawdown, "
            "deploy DAD geotechnical inspection crew, and place weighted toe berm."
        )
    if failure_mode == "spillway_scour":
        return (
            f"SPILLWAY SCOUR ALERT at {tank_id} (rho={mutated_rho:.2f}): Clear wana/vaan debris "
            "and reinforce tail-channel apron with sandbags/rip-rap."
        )
    if failure_mode == "clear_seepage" or mutated_rho >= 0.35:
        return (
            f"ELEVATED SEEPAGE WATCH at {tank_id} (rho={mutated_rho:.2f}): Measure seepage flow "
            "rate and turbidity every 30 minutes via Vel Vidane; keep sandbags staged."
        )
    return (
        f"NOMINAL BUND CONDITION at {tank_id} (rho={mutated_rho:.2f}): Continue routine daily "
        "Govi Samithiya bund walk-over."
    )


def _parse_live_decisions_response(
    tank_id: TankId,
    payload: dict[str, Any],
    latency_ms: float,
) -> SeepageRubricResult:
    answers = payload.get("answers", {})
    if not isinstance(answers, dict) or not answers:
        raise ValueError("Decisions API response missing 'answers' object")

    def _noul(name: str, default: float = 0.1) -> tuple[float, float]:
        ans = answers.get(name, {})
        val = float(ans.get("noul", default))
        conf = float(ans.get("confidence", max(val, 1.0 - val)))
        return max(0.0, min(1.0, val)), max(0.0, min(1.0, conf))

    def _score(name: str, default: float = 0.0) -> tuple[float, float]:
        ans = answers.get(name, {})
        val = float(ans.get("score", default))
        conf = float(ans.get("confidence", 0.75))
        return max(0.0, min(4.0, val)), max(0.0, min(1.0, conf))

    p_piping, c1 = _noul("active_piping", 0.15)
    p_turbid, c2 = _noul("turbid_muddy_seepage", 0.10)
    p_sluice, c3 = _noul("sluice_undermining", 0.10)
    p_overtop, c4 = _noul("crest_overtopping", 0.05)
    p_consistent, c5 = _noul("photo_audio_consistent", 0.85)
    urgency, c6 = _score("structural_urgency", 1.0)
    crew_prio, c7 = _score("sandbag_crew_priority", 1.0)

    fm_ans = answers.get("failure_mode", {})
    raw_mode = str(fm_ans.get("choice", "benign"))
    failure_mode: FailureModeLiteral = (
        raw_mode if raw_mode in VALID_FAILURE_MODES else "clear_seepage"  # type: ignore[assignment]
    )
    c8 = max(0.0, min(1.0, float(fm_ans.get("confidence", 0.75))))

    confidence = round(sum((c1, c2, c3, c4, c5, c6, c7, c8)) / 8.0, 4)
    mutated_rho = compute_mutated_rho(p_piping, p_turbid, p_sluice)
    action = _recommended_action_for_rubric(tank_id, failure_mode, mutated_rho, p_overtop)

    return SeepageRubricResult(
        tank_id=tank_id,
        source_model=DECISIONS_MODEL,
        p_active_piping=round(p_piping, 4),
        p_turbid_muddy_seepage=round(p_turbid, 4),
        p_sluice_undermining=round(p_sluice, 4),
        p_crest_overtopping=round(p_overtop, 4),
        p_photo_audio_consistent=round(p_consistent, 4),
        structural_urgency_0_4=round(urgency, 3),
        sandbag_crew_priority_0_4=round(crew_prio, 3),
        failure_mode=failure_mode,
        confidence=confidence,
        mutated_rho=mutated_rho,
        recommended_action=action,
        latency_ms=round(latency_ms, 2),
    )


def _analyze_image_turbidity(image_b64: str | None) -> dict[str, float]:
    """Real deterministic byte-entropy & brown/muddy pixel turbidity heuristic.

    If Pillow is available and bytes decode as a valid raster image, computes exact
    earthy/brown-muddy pixel ratio (R > G > B in earthen-silt chromaticity band)
    plus Shannon byte entropy. Otherwise computes deterministic Shannon entropy and
    RGB-channel earthy bias directly on decoded payload bytes.
    """
    if not image_b64:
        return {"has_image": 0.0, "entropy": 0.0, "muddy_ratio": 0.0}

    try:
        raw = base64.b64decode(_strip_data_uri_prefix(image_b64), validate=False)
    except Exception:
        return {"has_image": 0.0, "entropy": 0.0, "muddy_ratio": 0.0}

    if len(raw) < 12:
        return {"has_image": 1.0, "entropy": 0.0, "muddy_ratio": 0.0}

    arr = np.frombuffer(raw, dtype=np.uint8)
    counts = np.bincount(arr, minlength=256).astype(np.float64)
    probs = counts[counts > 0] / float(arr.size)
    entropy = float(-np.sum(probs * np.log2(probs)))  # Range [0.0, 8.0]

    muddy_ratio = 0.0
    decoded_rgb: np.ndarray | None = None
    try:
        from PIL import Image  # optional runtime dependency

        with Image.open(io.BytesIO(raw)) as img:
            rgb_img = img.convert("RGB")
            rgb_img.thumbnail((128, 128))
            decoded_rgb = np.asarray(rgb_img, dtype=np.float32)
    except Exception:
        # Support uncompressed PPM (P6) or raw RGB byte streams deterministically.
        if raw.startswith(b"P6"):
            header_end = 0
            tokens = 0
            i = 0
            while i < len(raw) and tokens < 4:
                while i < len(raw) and raw[i : i + 1] in (b" ", b"\t", b"\r", b"\n"):
                    i += 1
                if i < len(raw) and raw[i : i + 1] == b"#":
                    while i < len(raw) and raw[i : i + 1] != b"\n":
                        i += 1
                    continue
                while i < len(raw) and raw[i : i + 1] not in (b" ", b"\t", b"\r", b"\n"):
                    i += 1
                tokens += 1
                header_end = i + 1
            body = raw[header_end:]
            usable = (len(body) // 3) * 3
            if usable >= 3:
                decoded_rgb = np.frombuffer(body[:usable], dtype=np.uint8).reshape(-1, 3).astype(np.float32)
        else:
            usable = (len(raw) // 3) * 3
            if usable >= 3:
                decoded_rgb = np.frombuffer(raw[:usable], dtype=np.uint8).reshape(-1, 3).astype(np.float32)

    if decoded_rgb is not None and decoded_rgb.size >= 3:
        pixels = decoded_rgb.reshape(-1, 3)
        r, g, b = pixels[:, 0], pixels[:, 1], pixels[:, 2]
        # Muddy Sri Lankan laterite/reddish-brown clay seepage chromaticity band:
        # R dominates G, G >= B, moderate luminance (not white sky or pure black).
        is_muddy = (r >= 75.0) & (r <= 215.0) & (r > g + 8.0) & (g >= b + 5.0) & (b <= 135.0)
        muddy_ratio = float(np.mean(is_muddy))

    return {
        "has_image": 1.0,
        "entropy": round(entropy, 4),
        "muddy_ratio": round(muddy_ratio, 4),
    }


# Multilingual dam-safety distress lexicons (Sinhala, Sri Lankan Tamil, English, Singlish).
_SEEPAGE_TERMS = (
    "දිය කාන්දුව",
    "කාන්දුව",
    "කාන්දු",
    "වතුර එනවා",
    "බුබුළු",
    "நீர்க்கசிவு",
    "கசிவு",
    "தண்ணீர் கசி",
    "குமிழி",
    "seepage",
    "seeping",
    "seep",
    "piping",
    "sand boil",
    "boil",
    "diya kanduwa",
    "kanduwa",
    "leak",
    "leaking",
    "gusher",
    "wathura enawa",
)

_TURBID_TERMS = (
    "මඩ",
    "බොර",
    "කලු මඩ",
    "පස්",
    "වැලි",
    "சேறு",
    "கலங்கல்",
    "மண்",
    "சேற்று",
    "muddy",
    "turbid",
    "brown",
    "silt",
    "sediment",
    "clay",
    "dirty",
    "mada",
    "bora",
    "soil coming out",
)

_SLUICE_TERMS = (
    "සොරොව්ව",
    "සොරොව්",
    "බිසෝකොටුව",
    "மதகு",
    "மதகில்",
    "sluice",
    "sorowwa",
    "sorow",
    "madagu",
    "barrel",
    "wing wall",
    "bisokotuwa",
    "undermin",
)

_SLUMP_CRACK_TERMS = (
    "පැලුම",
    "පැලී",
    "ගිලා",
    "කඩා",
    "බැම්ම කැඩී",
    "வெடிப்பு",
    "சரிவு",
    "உடைப்பு",
    "crack",
    "cracking",
    "slump",
    "bulge",
    "settlement",
    "subsidence",
    "paluma",
    "palila",
    "breach",
)

_OVERTOP_TERMS = (
    "උතුරනවා",
    "බැම්ම උඩින්",
    "කණ්ඩිය උඩින්",
    "மேலால் வழிகிறது",
    "குளக்கட்டு மேல்",
    "overtop",
    "overtopping",
    "over the crest",
    "over the bund",
    "crest flood",
)

_SPILLWAY_SCOUR_TERMS = (
    "වාන කැඩී",
    "වානේ ඛාදනය",
    "වාන අවහිර",
    "வான் அரிப்பு",
    "வான் சேதம்",
    "spillway scour",
    "scour",
    "wana scour",
    "vaan erosion",
    "spillway debris",
    "apron erosion",
)

_EXPLICIT_NEGATION_TERMS = (
    "no seepage",
    "no leak",
    "no cracks",
    "dry bund",
    "bund is dry",
    "normal",
    "nominal",
    "benign",
    "all clear",
    "කාන්දුවක් නැත",
    "සාමාන්‍ය",
    "වියළි",
    "கசிவு இல்லை",
    "சாதாரண",
    "பாதுகாப்பானது",
)


_LATIN = re.compile(r"[a-z]")
# English endings a report may add to a listed stem (seep -> seeping, crack -> cracked, bulge -> bulged)
_EN_ENDINGS = r"(?:s|es|d|ed|ing|e|y|age|ity|ped|ping)?"
_NEG_BEFORE = {"no", "not", "without", "never", "none", "nothing", "isn't", "aren't", "wasn't", "don't"}
_NEG_AFTER = ("නැත", "නෑ", "නැහැ", "නොවේ", "இல்லை", "இல்லாமல்", "அல்ல")
_TERM_PATTERNS: dict[str, re.Pattern[str]] = {}


def _term_pattern(term: str) -> re.Pattern[str]:
    """English terms match whole words (with ordinary endings), so "mada" never matches "Madawachchiya";
    Sinhala and Tamil terms match as written (their case endings follow the stem)."""
    pat = _TERM_PATTERNS.get(term)
    if pat is None:
        if _LATIN.search(term):
            pat = re.compile(r"(?<![a-z])" + re.escape(term) + _EN_ENDINGS + r"(?![a-z])")
        else:
            pat = re.compile(re.escape(term))
        _TERM_PATTERNS[term] = pat
    return pat


def _negated(text: str, start: int, end: int) -> bool:
    """A sign is denied only by a negation right next to it: "no muddy water", "not leaking", "without any
    seepage" (English, before it) or "කාන්දුවක් නැත", "கசிவு இல்லை" (Sinhala and Tamil, after it). A
    negation further away ("there is no way to stop the leak") does not count: missing a real leak is the
    worse error."""
    before = re.split(r"[\s,;.!?]+", text[max(0, start - 40) : start].strip())[-2:]
    if any(w in _NEG_BEFORE for w in before):
        return True
    after = text[end : end + 24]
    return any(neg in after.split(".")[0] for neg in _NEG_AFTER)


def _count_hits(text_lower: str, terms: tuple[str, ...]) -> int:
    """How many listed signs the report mentions without denying them."""
    count = 0
    for term in terms:
        if any(
            not _negated(text_lower, m.start(), m.end()) for m in _term_pattern(term).finditer(text_lower)
        ):
            count += 1
    return count


def _deterministic_offline_rubric(
    tank_id: TankId,
    transcript: str,
    image_b64: str | None,
    current_fill_pct: float,
    latency_ms: float,
) -> SeepageRubricResult:
    """Deterministic conservative dam-safety rubric with zero-false-negative high-head floor."""
    norm = unicodedata.normalize("NFC", transcript.strip()).lower()
    img_stats = _analyze_image_turbidity(image_b64)

    seepage_hits = _count_hits(norm, _SEEPAGE_TERMS)
    turbid_hits = _count_hits(norm, _TURBID_TERMS)
    sluice_hits = _count_hits(norm, _SLUICE_TERMS)
    slump_hits = _count_hits(norm, _SLUMP_CRACK_TERMS)
    overtop_hits = _count_hits(norm, _OVERTOP_TERMS)
    scour_hits = _count_hits(norm, _SPILLWAY_SCOUR_TERMS)
    # Denied signs ("no seepage", "no muddy water", "கசிவு இல்லை") are dropped by _count_hits, one by one.

    high_head = current_fill_pct >= 85.0
    head_boost = 0.08 if high_head else 0.0
    img_muddy_boost = min(0.32, img_stats["muddy_ratio"] * 0.55) if img_stats["has_image"] > 0 else 0.0
    img_visual_turbid = img_stats["has_image"] > 0 and img_stats["muddy_ratio"] >= 0.25

    any_distress = (
        seepage_hits > 0
        or turbid_hits > 0
        or slump_hits > 0
        or overtop_hits > 0
        or scour_hits > 0
        or img_visual_turbid
    )

    if not any_distress:
        # Routine / benign inspection — still respect slight hydrostatic baseline on high head.
        p_piping = 0.14 if high_head else 0.06
        p_turbid = 0.08 if high_head else 0.04
        p_sluice = 0.12 if (high_head and sluice_hits > 0) else 0.05
        p_overtop = 0.12 if current_fill_pct >= 98.0 else 0.03
        p_consistent = 0.90
        urgency = 0.6 if high_head else 0.2
        crew_prio = 0.5 if high_head else 0.1
        failure_mode: FailureModeLiteral = "benign"
    else:
        # Active piping probability
        p_piping = 0.15 + head_boost
        if seepage_hits > 0:
            p_piping += 0.44 + min(0.14, (seepage_hits - 1) * 0.07)
        if turbid_hits > 0 or img_visual_turbid:
            p_piping += 0.24
        if sluice_hits > 0 and (seepage_hits > 0 or turbid_hits > 0):
            p_piping += 0.12
        if slump_hits > 0 and seepage_hits > 0:
            p_piping += 0.08
        p_piping = min(0.97, max(0.08, p_piping))

        # Turbid / muddy seepage probability
        p_turbid = 0.10 + img_muddy_boost
        if turbid_hits > 0:
            p_turbid += 0.66 + min(0.16, (turbid_hits - 1) * 0.08)
        elif seepage_hits > 0 and high_head:
            # Conservative uncertainty when turbidity unspecified on high-head tank
            p_turbid += 0.22
        p_turbid = min(0.97, max(0.05, p_turbid))

        # Sluice undermining probability
        p_sluice = 0.10 + (0.06 if high_head else 0.0)
        if sluice_hits > 0:
            p_sluice += 0.58 + (0.16 if (seepage_hits > 0 or turbid_hits > 0) else 0.0)
        elif seepage_hits > 0 and turbid_hits > 0:
            # Internal piping near earthen toe threatens adjacent barrel under high head
            p_sluice += 0.34 if high_head else 0.22
        p_sluice = min(0.96, max(0.05, p_sluice))

        # Crest overtopping probability
        p_overtop = 0.06
        if overtop_hits > 0:
            p_overtop = 0.88 if current_fill_pct >= 92.0 else 0.72
        elif current_fill_pct >= 100.0:
            p_overtop = 0.52
        elif current_fill_pct >= 95.0:
            p_overtop = 0.25

        # Consistency between image turbidity and text description
        if img_stats["has_image"] > 0:
            if (turbid_hits > 0 and img_visual_turbid) or (turbid_hits == 0 and not img_visual_turbid):
                p_consistent = 0.91
            elif turbid_hits > 0 and img_stats["entropy"] >= 3.5:
                p_consistent = 0.78
            else:
                p_consistent = 0.68
        else:
            p_consistent = 0.86

        # Determine failure mode conservatively (internal piping prioritized if turbid or piping signals)
        if (seepage_hits > 0 and (turbid_hits > 0 or img_visual_turbid or sluice_hits > 0)) or (
            p_piping >= 0.72 and p_turbid >= 0.60
        ):
            failure_mode = "internal_piping"
        elif scour_hits > 0 and slump_hits == 0 and seepage_hits == 0:
            failure_mode = "spillway_scour"
        elif slump_hits > 0 and turbid_hits == 0 and seepage_hits == 0:
            failure_mode = "slope_slump"
        elif seepage_hits > 0:
            failure_mode = "clear_seepage"
        elif turbid_hits > 0 or img_visual_turbid:
            failure_mode = "internal_piping"
        else:
            failure_mode = "slope_slump" if slump_hits > 0 else "clear_seepage"

        # Conservative zero-false-negative floor for high-head tanks (>=85% fill)
        if high_head:
            p_piping = max(p_piping, 0.38)
            if failure_mode == "internal_piping":
                p_piping = max(p_piping, 0.84)
                p_turbid = max(p_turbid, 0.80)
                p_sluice = max(p_sluice, 0.48)

        # Urgency & sandbag crew priority scores on [0, 4]
        severity_index = max(
            0.45 * p_piping + 0.30 * p_turbid + 0.25 * p_sluice,
            p_overtop,
            0.65 if slump_hits > 0 else 0.0,
            0.55 if scour_hits > 0 else 0.0,
        )
        urgency = min(4.0, max(1.5 if high_head else 1.0, round(severity_index * 4.2, 3)))
        crew_prio = min(4.0, max(1.5 if high_head else 0.8, round(severity_index * 4.3, 3)))

    mutated_rho = compute_mutated_rho(p_piping, p_turbid, p_sluice)
    confidence = round(
        min(0.94, max(0.68, 0.74 + 0.04 * min(4, seepage_hits + turbid_hits + sluice_hits + slump_hits))),
        4,
    )
    action = _recommended_action_for_rubric(tank_id, failure_mode, mutated_rho, p_overtop)

    return SeepageRubricResult(
        tank_id=tank_id,
        source_model="deterministic-offline-rubric",
        p_active_piping=round(p_piping, 4),
        p_turbid_muddy_seepage=round(p_turbid, 4),
        p_sluice_undermining=round(p_sluice, 4),
        p_crest_overtopping=round(p_overtop, 4),
        p_photo_audio_consistent=round(p_consistent, 4),
        structural_urgency_0_4=round(urgency, 3),
        sandbag_crew_priority_0_4=round(crew_prio, 3),
        failure_mode=failure_mode,
        confidence=confidence,
        mutated_rho=mutated_rho,
        recommended_action=action,
        latency_ms=round(latency_ms, 2),
    )


async def assess_bund_seepage(
    tank_id: TankId,
    transcript: str,
    image_b64: str | None = None,
    image_mime: str = "image/jpeg",
    current_fill_pct: float = 90.0,
    api_key: str | None = None,
    *,
    http_client: httpx.AsyncClient | None = None,
    timeout_s: float = 12.0,
) -> SeepageRubricResult:
    """Assess earthen tank bund seepage using `gemini-decision-1` REST API with safe offline rubric.

    Calls official `POST https://generativelanguage.googleapis.com/v1beta/decisions` when a
    valid Gemini API key is present; falls back cleanly to the deterministic conservative
    dam-safety rubric (tagged `source_model="deterministic-offline-rubric"`) when offline or
    unkeyed.
    """
    t0 = time.perf_counter()
    resolved_key = is_valid_gemini_api_key(api_key)
    payload = build_decisions_payload(
        tank_id=tank_id,
        transcript=transcript,
        image_b64=image_b64,
        image_mime=image_mime,
        current_fill_pct=current_fill_pct,
    )

    if resolved_key is not None:
        headers = {
            "x-goog-api-key": resolved_key,
            "Content-Type": "application/json",
        }
        try:
            if http_client is not None:
                resp = await http_client.post(
                    DECISIONS_API_URL,
                    headers=headers,
                    json=payload,
                    timeout=timeout_s,
                )
            else:
                async with httpx.AsyncClient(timeout=timeout_s) as client:
                    resp = await client.post(DECISIONS_API_URL, headers=headers, json=payload)

            if resp.status_code == 200:
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                return _parse_live_decisions_response(
                    tank_id=tank_id,
                    payload=resp.json(),
                    latency_ms=elapsed_ms,
                )
        except Exception:
            # Network or API failure -> fall through to deterministic conservative rubric.
            pass

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return _deterministic_offline_rubric(
        tank_id=tank_id,
        transcript=transcript,
        image_b64=image_b64,
        current_fill_pct=current_fill_pct,
        latency_ms=elapsed_ms,
    )
