"""Deterministic Sri Lankan Tamil lexical linter, Sinhala Kathika ZWJ validator,
20-second cognitive budget enforcer, and cross-lingual semantic fidelity gate.

Zero-fake / deterministic safety invariants:
- Blocks Indian-Tamil agricultural/irrigation vocabulary drift and rewrites to
  authentic Sri Lankan Tamil irrigation broadcast register.
- Validates Sinhala Zero-Width Joiner (U+200D) conjunct integrity and rejects
  orphaned dependent vowel signs (pilla / matras) or stray viramas.
- Enforces the <=20-second broadcast cognitive budget (<=45 words at ~2.25 wps)
  and mandatory 4-slot order: [LOCATION] -> [RISK] -> [ACTION] -> [DEADLINE].
- Computes cross-lingual semantic fidelity using `gemini-embedding-2` when a
  valid API key is configured, backed by a deterministic multilingual 4-slot
  concept alignment score so offline/CI tests verify tau >= 0.82 honestly.
"""

from __future__ import annotations

import math
import os
import re
import unicodedata
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field

AlertLang = Literal["en", "si", "ta"]

# Broadcast cadence: ~2.25 words/sec -> 45 words == 20.0 seconds hard cognitive cap.
BROADCAST_SPEECH_RATE_WPS: float = 2.25
MAX_BROADCAST_WORDS: int = 45
MAX_BROADCAST_SECONDS: float = 20.0
SEMANTIC_FIDELITY_THRESHOLD: float = 0.82

# Unicode boundaries for Tamil (U+0B80..U+0BFF) and Sinhala (U+0D80..U+0DFF).
_TA_LEFT = r"(?<![\u0B80-\u0BFF])"
_TA_RIGHT = r"(?![\u0B80-\u0BFF])"

_SINHALA_CONSONANTS = frozenset(chr(cp) for cp in range(0x0D9A, 0x0DC7))
_SINHALA_INDEPENDENT_VOWELS = frozenset(chr(cp) for cp in range(0x0D85, 0x0D97))
_SINHALA_DEPENDENT_VOWELS = frozenset([chr(cp) for cp in range(0x0DCF, 0x0DE0)] + [chr(0x0DF2), chr(0x0DF3)])
_SINHALA_ANUSVARA_VISARGA = frozenset({"\u0d82", "\u0d83"})
_SINHALA_AL_LAKUNA = "\u0dca"
_ZWJ = "\u200d"
_ZWNJ = "\u200c"
_SINHALA_KOMBUWA = "\u0dd9"  # Can precede 0DCF/0DCA/0DDF in decomposed sequences
_SINHALA_KOMBUWA_FOLLOWERS = frozenset({"\u0dcf", "\u0dca", "\u0ddf"})


class LexicalRewrite(BaseModel):
    """Single deterministic Indian-Tamil to Sri Lankan Tamil rewrite trace."""

    source_term: str
    replacement_term: str
    canonical_blocked: str
    reason: str


class LexicalAuditResult(BaseModel):
    """Complete deterministic linguistic safety & cognitive budget audit."""

    original_text: str
    sanitized_text: str
    lang: AlertLang
    passed: bool
    blocked_indian_tamil_terms: list[str] = Field(default_factory=list)
    remaining_indian_tamil_terms: list[str] = Field(default_factory=list)
    rewrites: list[LexicalRewrite] = Field(default_factory=list)
    sinhala_zwj_valid: bool = True
    sinhala_zwj_issues: list[str] = Field(default_factory=list)
    authentic_terms_found: list[str] = Field(default_factory=list)
    word_count: int = Field(ge=0)
    estimated_seconds: float = Field(ge=0.0)
    within_20s_budget: bool
    slots_detected: dict[str, bool] = Field(default_factory=dict)
    all_four_slots_present: bool = False
    slot_order_valid: bool = False
    issues: list[str] = Field(default_factory=list)


class SemanticFidelityResult(BaseModel):
    """Cross-lingual semantic fidelity verification output (tau >= 0.82)."""

    score: float = Field(ge=0.0, le=1.0)
    threshold: float = SEMANTIC_FIDELITY_THRESHOLD
    passed: bool
    method: Literal["gemini-embedding-2", "deterministic-multilingual-4slot"]
    slot_alignment_score: float = Field(ge=0.0, le=1.0)
    embedding_cosine: float | None = None
    matched_slots: dict[str, bool] = Field(default_factory=dict)


# Ordered longest-match-first Indian-Tamil -> Sri Lankan Tamil deterministic rules.
# Each tuple: (compiled_regex, replacement, canonical_blocked_terms, reason)
_INDIAN_TO_SL_TAMIL_RULES: list[tuple[re.Pattern[str], str, tuple[str, ...], str]] = [
    # Administrative officials
    (
        re.compile(_TA_LEFT + r"கிராம\s+நிர்வாக\s+அலுவலர்கள்" + _TA_RIGHT),
        "கிராம உத்தியோகத்தர்கள்",
        ("கிராம நிர்வாக அலுவலர்",),
        "Tamil Nadu VAO title -> Sri Lankan Grama Niladhari",
    ),
    (
        re.compile(_TA_LEFT + r"கிராம\s+நிர்வாக\s+அலுவலருக்கு" + _TA_RIGHT),
        "கிராம உத்தியோகத்தருக்கு",
        ("கிராம நிர்வாக அலுவலர்",),
        "Tamil Nadu VAO title -> Sri Lankan Grama Niladhari",
    ),
    (
        re.compile(_TA_LEFT + r"கிராம\s+நிர்வாக\s+அலுவலரை" + _TA_RIGHT),
        "கிராம உத்தியோகத்தரை",
        ("கிராம நிர்வாக அலுவலர்",),
        "Tamil Nadu VAO title -> Sri Lankan Grama Niladhari",
    ),
    (
        re.compile(_TA_LEFT + r"கிராம\s+நிர்வாக\s+அலுவலர்" + _TA_RIGHT),
        "கிராம உத்தியோகத்தர்",
        ("கிராம நிர்வாக அலுவலர்",),
        "Tamil Nadu VAO title -> Sri Lankan Grama Niladhari",
    ),
    (
        re.compile(r"(?<![A-Za-z])V\.?A\.?O\.?(?![A-Za-z])", re.IGNORECASE),
        "கிராம உத்தியோகத்தர்",
        ("VAO",),
        "Indian Village Administrative Officer acronym -> Sri Lankan Grama Niladhari",
    ),
    # Farmer Organization (Govi Samithiya)
    (
        re.compile(_TA_LEFT + r"விவசாய(?:ச்|கள்|ிகள்|ி)?\s+சங்கத்திற்கு" + _TA_RIGHT),
        "கமக்காரர் அமைப்புக்கு",
        ("விவசாய சங்கம்",),
        "Indian farmer association -> Sri Lankan Kamakkarar Amaippu",
    ),
    (
        re.compile(_TA_LEFT + r"விவசாய(?:ச்|கள்|ிகள்|ி)?\s+சங்கத்தின்" + _TA_RIGHT),
        "கமக்காரர் அமைப்பின்",
        ("விவசாய சங்கம்",),
        "Indian farmer association -> Sri Lankan Kamakkarar Amaippu",
    ),
    (
        re.compile(_TA_LEFT + r"விவசாய(?:ச்|கள்|ிகள்|ி)?\s+சங்கம்" + _TA_RIGHT),
        "கமக்காரர் அமைப்பு",
        ("விவசாய சங்கம்",),
        "Indian farmer association -> Sri Lankan Kamakkarar Amaippu",
    ),
    # Compound tank bund forms BEFORE standalone tank/bund rules
    (
        re.compile(_TA_LEFT + r"(?:ஏரிக்கரையில்|ஏரி\s+கரையில்)" + _TA_RIGHT),
        "குளக்கட்டில்",
        ("ஏரி", "கரை"),
        "Indian Eri+Karai bund -> Sri Lankan Kulakkattu",
    ),
    (
        re.compile(_TA_LEFT + r"(?:ஏரிக்கரையின்|ஏரி\s+கரையின்)" + _TA_RIGHT),
        "குளக்கட்டின்",
        ("ஏரி", "கரை"),
        "Indian Eri+Karai bund -> Sri Lankan Kulakkattu",
    ),
    (
        re.compile(_TA_LEFT + r"(?:ஏரிக்கரை|ஏரி\s+கரை)" + _TA_RIGHT),
        "குளக்கட்டு",
        ("ஏரி", "கரை"),
        "Indian Eri+Karai bund -> Sri Lankan Kulakkattu",
    ),
    (
        re.compile(_TA_LEFT + r"(?:குளக்கரையில்|குளக்\s+கரையில்)" + _TA_RIGHT),
        "குளக்கட்டில்",
        ("கரை",),
        "Tank bund -> Sri Lankan Kulakkattu",
    ),
    (
        re.compile(_TA_LEFT + r"(?:குளக்கரையின்|குளக்\s+கரையின்)" + _TA_RIGHT),
        "குளக்கட்டின்",
        ("கரை",),
        "Tank bund -> Sri Lankan Kulakkattu",
    ),
    (
        re.compile(_TA_LEFT + r"(?:குளக்கரை|குளக்\s+கரை)" + _TA_RIGHT),
        "குளக்கட்டு",
        ("கரை",),
        "Tank bund -> Sri Lankan Kulakkattu",
    ),
    # Village tank (Eri -> Kulam)
    (
        re.compile(_TA_LEFT + r"ஏரியிலிருந்து" + _TA_RIGHT),
        "குளத்திலிருந்து",
        ("ஏரி",),
        "Indian Eri -> Sri Lankan Kulam",
    ),
    (
        re.compile(_TA_LEFT + r"ஏரிகளில்" + _TA_RIGHT),
        "குளங்களில்",
        ("ஏரி",),
        "Indian Eri -> Sri Lankan Kulam",
    ),
    (
        re.compile(_TA_LEFT + r"ஏரிகளின்" + _TA_RIGHT),
        "குளங்களின்",
        ("ஏரி",),
        "Indian Eri -> Sri Lankan Kulam",
    ),
    (
        re.compile(_TA_LEFT + r"ஏரிகளை" + _TA_RIGHT),
        "குளங்களை",
        ("ஏரி",),
        "Indian Eri -> Sri Lankan Kulam",
    ),
    (
        re.compile(_TA_LEFT + r"ஏரிகளுக்கு" + _TA_RIGHT),
        "குளங்களுக்கு",
        ("ஏரி",),
        "Indian Eri -> Sri Lankan Kulam",
    ),
    (
        re.compile(_TA_LEFT + r"ஏரியிலும்" + _TA_RIGHT),
        "குளத்திலும்",
        ("ஏரி",),
        "Indian Eri -> Sri Lankan Kulam",
    ),
    (
        re.compile(_TA_LEFT + r"ஏரியும்" + _TA_RIGHT),
        "குளமும்",
        ("ஏரி",),
        "Indian Eri -> Sri Lankan Kulam",
    ),
    (
        re.compile(_TA_LEFT + r"ஏரியில்" + _TA_RIGHT),
        "குளத்தில்",
        ("ஏரி",),
        "Indian Eri -> Sri Lankan Kulam",
    ),
    (
        re.compile(_TA_LEFT + r"ஏரியின்" + _TA_RIGHT),
        "குளத்தின்",
        ("ஏரி",),
        "Indian Eri -> Sri Lankan Kulam",
    ),
    (
        re.compile(_TA_LEFT + r"ஏரிக்கு" + _TA_RIGHT),
        "குளத்திற்கு",
        ("ஏரி",),
        "Indian Eri -> Sri Lankan Kulam",
    ),
    (
        re.compile(_TA_LEFT + r"ஏரியை" + _TA_RIGHT),
        "குளத்தை",
        ("ஏரி",),
        "Indian Eri -> Sri Lankan Kulam",
    ),
    (
        re.compile(_TA_LEFT + r"ஏரிகள்" + _TA_RIGHT),
        "குளங்கள்",
        ("ஏரி",),
        "Indian Eri -> Sri Lankan Kulam",
    ),
    (
        re.compile(_TA_LEFT + r"ஏரி" + _TA_RIGHT),
        "குளம்",
        ("ஏரி",),
        "Indian Eri -> Sri Lankan Kulam",
    ),
    # Spillway (Kalingal / Marukal -> Vaan)
    (
        re.compile(_TA_LEFT + r"கலிங்கலிலிருந்து" + _TA_RIGHT),
        "வானிலிருந்து",
        ("கலிங்கல்",),
        "Indian Kalingal spillway -> Sri Lankan Vaan",
    ),
    (
        re.compile(_TA_LEFT + r"கலிங்கலின்" + _TA_RIGHT),
        "வானின்",
        ("கலிங்கல்",),
        "Indian Kalingal spillway -> Sri Lankan Vaan",
    ),
    (
        re.compile(_TA_LEFT + r"கலிங்கலை" + _TA_RIGHT),
        "வானை",
        ("கலிங்கல்",),
        "Indian Kalingal spillway -> Sri Lankan Vaan",
    ),
    (
        re.compile(_TA_LEFT + r"கலிங்கலில்" + _TA_RIGHT),
        "வானில்",
        ("கலிங்கல்",),
        "Indian Kalingal spillway -> Sri Lankan Vaan",
    ),
    (
        re.compile(_TA_LEFT + r"கலிங்கல்" + _TA_RIGHT),
        "வான்",
        ("கலிங்கல்",),
        "Indian Kalingal spillway -> Sri Lankan Vaan",
    ),
    (
        re.compile(_TA_LEFT + r"மறுகாலில்" + _TA_RIGHT),
        "வானில்",
        ("மறுகால்",),
        "Indian Marukal spillway -> Sri Lankan Vaan",
    ),
    (
        re.compile(_TA_LEFT + r"மறுகால்" + _TA_RIGHT),
        "வான்",
        ("மறுகால்",),
        "Indian Marukal spillway -> Sri Lankan Vaan",
    ),
    # Cropping seasons (Kuruvai -> Sirupogam / Yala; Samba -> Perumpogam / Maha)
    (
        re.compile(_TA_LEFT + r"குறுவைப்?\s*(?:பருவம்|பருவ|போகம்)" + _TA_RIGHT),
        "சிறுபோகம்",
        ("குறுவை",),
        "Indian Kuruvai season -> Sri Lankan Sirupogam (Yala)",
    ),
    (
        re.compile(_TA_LEFT + r"குறுவையில்" + _TA_RIGHT),
        "சிறுபோகத்தில்",
        ("குறுவை",),
        "Indian Kuruvai season -> Sri Lankan Sirupogam (Yala)",
    ),
    (
        re.compile(_TA_LEFT + r"குறுவை" + _TA_RIGHT),
        "சிறுபோகம்",
        ("குறுவை",),
        "Indian Kuruvai season -> Sri Lankan Sirupogam (Yala)",
    ),
    (
        re.compile(_TA_LEFT + r"சம்பா\s*(?:பருவம்|பருவ|போகம்|சாகுபடி)" + _TA_RIGHT),
        "பெரும்போகம்",
        ("சம்பா",),
        "Indian Samba season -> Sri Lankan Perumpogam (Maha)",
    ),
    # Inflected season phrases ("சம்பா பருவத்திற்கு"): rewrite the season name, keep the noun and its ending
    (
        re.compile(_TA_LEFT + r"சம்பா(?=\s*சாகுபடி)"),
        "பெரும்போகச்",
        ("சம்பா",),
        "Indian Samba season -> Sri Lankan Perumpogam (Maha)",
    ),
    (
        re.compile(_TA_LEFT + r"சம்பா(?=\s*(?:பருவ|போக))"),
        "பெரும்போகப்",
        ("சம்பா",),
        "Indian Samba season -> Sri Lankan Perumpogam (Maha)",
    ),
    # Colloquial Chennai/TN verbs -> formal Sri Lankan broadcast Tamil
    (
        re.compile(_TA_LEFT + r"பண்ணுங்கள்" + _TA_RIGHT),
        "செய்யுங்கள்",
        ("பண்ணுங்க",),
        "Colloquial Indian Tamil verb -> formal SL broadcast Tamil",
    ),
    (
        re.compile(_TA_LEFT + r"பண்ணுங்க" + _TA_RIGHT),
        "செய்யுங்கள்",
        ("பண்ணுங்க",),
        "Colloquial Indian Tamil verb -> formal SL broadcast Tamil",
    ),
]

# Word-initial stems that never belong in Sri Lankan irrigation Tamil, whatever case ending follows; a form no
# rule rewrites (e.g. ஏரியோடு) is reported as remaining so the text fails the audit instead of passing unseen.
_INDIAN_TAMIL_STEMS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ஏரி", re.compile(_TA_LEFT + r"ஏரி[\u0B80-\u0BFF]*")),
    ("கலிங்கல்", re.compile(_TA_LEFT + r"கலிங்கல்[\u0B80-\u0BFF]*")),
    ("குறுவை", re.compile(_TA_LEFT + r"குறுவை[\u0B80-\u0BFF]*")),
)

AUTHENTIC_SL_TAMIL_GLOSSARY: tuple[str, ...] = (
    "குளம்",
    "குளக்கட்டு",
    "வான்",
    "மதகு",
    "நீர்க்கசிவு",
    "சிறுபோகம்",
    "பெரும்போகம்",
    "கிராம உத்தியோகத்தர்",
    "கமக்காரர் அமைப்பு",
    "செய்யுங்கள்",
    "வாருங்கள்",
)

AUTHENTIC_SINHALA_KATHIKA_GLOSSARY: tuple[str, ...] = (
    "වැව",
    "වැව් කණ්ඩිය",
    "වාන",
    "සොරොව්ව",
    "දිය කාන්දුව",
    "ගොවි සමිතිය",
    "ග්‍රාම නිලධාරී",
    "බෙත්ම",
    "යල",
    "මහ",
)

# 4-slot keyword families for order enforcement and deterministic cross-lingual scoring.
_SLOT_PATTERNS: dict[str, list[re.Pattern[str]]] = {
    "location": [
        re.compile(
            r"\b(?:badugama|vendarankulama|bulankulama|meegassegama|alisthana|"
            r"thirappane|aluth\s+divulwewa|wewa|tank|cascade|bund)\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?:බදුගම|වෙන්දරන්කුලම|බුලන්කුලම|මීගස්සේගම|අලිස්තාන|තිරප්පනේ|"
            r"වැව්\s+කණ්ඩිය|වැව්|වැව)"
        ),
        re.compile(
            r"(?:பதுகம|வெந்தரன்குளம்|புலன்குளம்|மீகஸ்ஸேகம|அலிஸ்தான|திரப்பனை|"
            r"குளக்கட்டு|குளத்தில்|குளம்)"
        ),
    ],
    "risk": [
        re.compile(
            r"\b(?:spill|spillway|overflow|flood|seepage|piping|breach|critical|"
            r"warning|watch|drought|deficit|rising|overtopping|nominal|stable|risk|high\s+water)\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?:පිටාර|ගංවතුර|දිය\s+කාන්දුව|කාන්දුව|අවදානම|අනතුරු|නියඟ|"
            r"ජල\s+හිඟ|ජල\s+මට්ටම|සාමාන්‍ය|සුරක්ෂිත)"
        ),
        re.compile(
            r"(?:வான்\s+வழிகிறது|வழிகிறது|வெள்ள|நீர்க்கசிவு|கசிவு|உடைப்பு|"
            r"அபாயம்|எச்சரிக்கை|வறட்சி|நீர்மட்டம்|குறைவு|சாதாரண|பாதுகாப்பானது)"
        ),
    ],
    "action": [
        re.compile(
            r"\b(?:open|close|evacuate|move|sandbag|sandbags|inspect|clear|"
            r"conserve|apply|switch|alert|notify|maintain|prepare|hold|deploy|release|monitor)\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?:විවෘත|වසන්න|ඉවත්|වැලි\s+කොට්ට|පරීක්ෂා|දැනුවත්|සුරකින්න|"
            r"අනුගමනය|තබා|සූදානම්|ක්‍රියාත්මක)"
        ),
        re.compile(
            r"(?:திறக்கவும்|மூடவும்|வெளியேறுங்கள்|மணல்\s+மூட்டை|பரிசோதிக்கவும்|"
            r"தெரிவிக்கவும்|சேமிக்கவும்|பராமரித்து|செய்யுங்கள்|வாருங்கள்|செய்து|தயாராக)"
        ),
    ],
    "deadline": [
        re.compile(
            r"\b(?:within\s+\d+|in\s+\d+\s*(?:hours?|hrs?|minutes?|mins?)|"
            r"\d+\s*(?:hours?|hrs?|minutes?|mins?)|immediately|now|today|tonight|before\s+\w+)\b",
            re.IGNORECASE,
        ),
        re.compile(r"(?:පැය\s*\d+|\d+\s*පැය|මිනිත්තු|වහාම|දැන්|අද|රාත්‍රී|පෙර|තුළ)"),
        re.compile(r"(?:\d+\s*மணி|மணி\s*நேரத்திற்குள்|நிமிட|உடனடியாக|இப்போது|இன்று|இரவு|முன்|க்குள்)"),
    ],
}

# Cross-lingual canonical concept dictionary for deterministic semantic fidelity scoring.
_CONCEPT_MAP: dict[str, dict[str, tuple[str, ...]]] = {
    "location": {
        "badugama": ("badugama", "බදුගම", "பதுகம"),
        "vendarankulama": ("vendarankulama", "වෙන්දරන්කුලම", "வெந்தரன்குளம்"),
        "bulankulama": ("bulankulama", "බුලන්කුලම", "புலன்குளம்"),
        "meegassegama": ("meegassegama", "මීගස්සේගම", "மீகஸ்ஸேகம"),
        "alisthana": ("alisthana", "අලිස්තාන", "அலிஸ்தான"),
        "thirappane": ("thirappane", "තිරප්පනේ", "திரப்பனை"),
        "tank_generic": ("wewa", "tank", "වැව", "குளம்"),
        "bund_generic": ("bund", "වැව් කණ්ඩිය", "බැම්ම", "குளக்கட்டு"),
    },
    "risk": {
        "spill_flood": (
            "spill",
            "overflow",
            "flood",
            "overtop",
            "පිටාර",
            "ගංවතුර",
            "வழிகிறது",
            "வெள்ள",
            "வான்",
        ),
        "seepage_piping": (
            "seepage",
            "piping",
            "breach",
            "muddy",
            "දිය කාන්දුව",
            "කාන්දුව",
            "මඩ",
            "நீர்க்கசிவு",
            "கசிவு",
            "உடைப்பு",
            "சேறு",
        ),
        "drought_yala": (
            "drought",
            "deficit",
            "yala",
            "low water",
            "නියඟ",
            "හිඟ",
            "යල",
            "வறட்சி",
            "குறைவு",
            "சிறுபோகம்",
        ),
        "rising_warning": (
            "rising",
            "warning",
            "watch",
            "high",
            "වැඩි",
            "අනතුරු",
            "අවදානම",
            "உயர்ந்து",
            "எச்சரிக்கை",
            "அபாயம்",
        ),
        "nominal_stable": (
            "nominal",
            "stable",
            "safe",
            "normal",
            "සාමාන්‍ය",
            "සුරක්ෂිත",
            "சாதாரண",
            "பாதுகாப்பானது",
        ),
    },
    "action": {
        "evacuate": ("evacuate", "safe ground", "move", "ඉවත්", "ආරක්ෂිත", "வெளியேறுங்கள்", "பாதுகாப்பான"),
        "sandbag_inspect": (
            "sandbag",
            "inspect",
            "reverse-filter",
            "වැලි කොට්ට",
            "පරීක්ෂා",
            "மணல் மூட்டை",
            "பரிசோதிக்கவும்",
        ),
        "open_sluice": (
            "open",
            "sorowwa",
            "notch",
            "release",
            "විවෘත",
            "සොරොව්ව",
            "කට්ට",
            "திறக்கவும்",
            "மதகு",
        ),
        "conserve_bethma": (
            "conserve",
            "bethma",
            "dead storage",
            "ofc",
            "සුරකින්න",
            "බෙත්ම",
            "சேமிக்கவும்",
            "பகிர்வு",
        ),
        "notify_officials": (
            "grama niladhari",
            "govi samithiya",
            "notify",
            "alert",
            "ග්‍රාම නිලධාරී",
            "ගොවි සමිතිය",
            "දැනුවත්",
            "கிராம உத்தியோகத்தர்",
            "கமக்காரர் அமைப்பு",
            "தெரிவிக்கவும்",
        ),
        "maintain_routine": (
            "maintain",
            "routine",
            "monitor",
            "තබා",
            "පරීක්ෂා",
            "பராமரித்து",
            "பரிசோதிக்கவும்",
        ),
    },
    "deadline": {
        "immediate": ("immediately", "now", "urgent", "වහාම", "දැන්", "உடனடியாக", "இப்போது"),
        "hours": ("hour", "hr", "පැය", "மணி"),
        "minutes": ("minute", "min", "මිනිත්තු", "நிமிட"),
        "today_before": ("today", "tonight", "evening", "before", "අද", "රාත්‍රී", "පෙර", "இன்று", "இரவு", "முன்"),
    },
}


def is_valid_gemini_api_key(api_key: str | None = None) -> str | None:
    """Return a usable Gemini API key if present and non-placeholder, else None."""
    resolved = (api_key or os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
    if len(resolved) < 20:
        return None
    lowered = resolved.lower()
    placeholders = (
        "your_",
        "your-",
        "placeholder",
        "changeme",
        "dummy",
        "fake",
        "test_key",
        "test-key",
        "example",
        "replace_me",
        "none",
        "null",
    )
    if any(p in lowered for p in placeholders):
        return None
    return resolved


def count_broadcast_words(text: str) -> int:
    """Count spoken words in an English, Sinhala, or Tamil alert string."""
    tokens = [tok for tok in re.split(r"\s+", text.strip()) if tok]
    # Exclude standalone punctuation symbols like ":" or "-"
    spoken = [tok for tok in tokens if any(ch.isalnum() or ord(ch) >= 0x0B80 for ch in tok)]
    return len(spoken)


def estimate_speech_seconds(word_count: int) -> float:
    """Estimate spoken broadcast duration in seconds at Sinhala/Tamil cadence."""
    return round(word_count / BROADCAST_SPEECH_RATE_WPS, 2)


def check_sinhala_zwj_integrity(text: str) -> tuple[bool, list[str]]:
    """Verify Zero-Width Joiner (U+200D) conjuncts and reject orphaned Sinhala vowel signs.

    Valid SLS 1134 Sinhala Unicode rules checked:
    1. U+200D (ZWJ) must participate in a valid Sinhala conjunct:
       `<Consonant> + U+0DCA + U+200D + <Consonant>` (rakaransaya / yansaya / repaya / touching)
       or `<Consonant> + U+200D + U+0DCA + <Consonant>` (touching variant).
    2. No doubled ZWJ (`U+200D U+200D`), no leading/trailing ZWJ, and no ZWJ adjacent to
       whitespace or non-Sinhala characters.
    3. Dependent vowel signs (`U+0DCF..U+0DDF`, `U+0DF2..U+0DF3`) must immediately follow
       a Sinhala consonant (`U+0D9A..U+0DC6`) or valid kombuwa base (`U+0DD9`).
    4. Al-Lakuna (`U+0DCA`) must follow a Sinhala consonant, ZWJ (touching), or kombuwa (`U+0DD9`/`U+0DDC`).
    5. Anusvara/Visarga (`U+0D82`/`U+0D83`) must follow a Sinhala consonant, independent vowel,
       or dependent vowel sign (never whitespace, punctuation, ZWJ, or Al-Lakuna).
    """
    issues: list[str] = []
    normalized = unicodedata.normalize("NFC", text)
    n = len(normalized)

    for idx, ch in enumerate(normalized):
        prev_ch = normalized[idx - 1] if idx > 0 else ""
        next_ch = normalized[idx + 1] if idx + 1 < n else ""

        if ch == _ZWJ:
            if prev_ch == _ZWJ or next_ch == _ZWJ:
                issues.append(f"duplicate_zwj at index {idx}")
                continue
            valid_virama_zwj = (
                prev_ch == _SINHALA_AL_LAKUNA
                and idx >= 2
                and normalized[idx - 2] in _SINHALA_CONSONANTS
                and next_ch in _SINHALA_CONSONANTS
            )
            valid_touching_zwj = (
                prev_ch in _SINHALA_CONSONANTS
                and next_ch == _SINHALA_AL_LAKUNA
                and idx + 2 < n
                and normalized[idx + 2] in _SINHALA_CONSONANTS
            )
            if not (valid_virama_zwj or valid_touching_zwj):
                issues.append(f"broken_zwj_conjunct at index {idx}")

        elif ch == _ZWNJ:
            if prev_ch != _SINHALA_AL_LAKUNA or next_ch not in _SINHALA_CONSONANTS:
                issues.append(f"stray_zwnj at index {idx}")

        elif ch in _SINHALA_DEPENDENT_VOWELS:
            valid_after_consonant = prev_ch in _SINHALA_CONSONANTS
            valid_kombuwa_pair = prev_ch == _SINHALA_KOMBUWA and ch in _SINHALA_KOMBUWA_FOLLOWERS
            if not (valid_after_consonant or valid_kombuwa_pair):
                issues.append(f"orphaned_sinhala_vowel_sign U+{ord(ch):04X} at index {idx}")

        elif ch == _SINHALA_AL_LAKUNA:
            valid_after_consonant = prev_ch in _SINHALA_CONSONANTS
            valid_after_zwj = prev_ch == _ZWJ and idx >= 2 and normalized[idx - 2] in _SINHALA_CONSONANTS
            valid_after_kombuwa = prev_ch in {_SINHALA_KOMBUWA, "\u0ddc"}
            if not (valid_after_consonant or valid_after_zwj or valid_after_kombuwa):
                issues.append(f"orphaned_sinhala_al_lakuna at index {idx}")

        elif ch in _SINHALA_ANUSVARA_VISARGA:
            valid_base = (
                prev_ch in _SINHALA_CONSONANTS
                or prev_ch in _SINHALA_INDEPENDENT_VOWELS
                or prev_ch in _SINHALA_DEPENDENT_VOWELS
            )
            if not valid_base:
                issues.append(f"orphaned_sinhala_sign U+{ord(ch):04X} at index {idx}")

    return len(issues) == 0, issues


def _find_slot_positions(text: str) -> dict[str, list[int]]:
    positions: dict[str, list[int]] = {}
    for slot, patterns in _SLOT_PATTERNS.items():
        starts: set[int] = set()
        for pat in patterns:
            for match in pat.finditer(text):
                starts.add(match.start())
        positions[slot] = sorted(starts)
    return positions


def _check_four_slot_order(text: str) -> tuple[dict[str, bool], bool, bool]:
    """Check whether [LOCATION] -> [RISK] -> [ACTION] -> [DEADLINE] exist in strict order."""
    positions = _find_slot_positions(text)
    detected = {slot: len(positions[slot]) > 0 for slot in ("location", "risk", "action", "deadline")}
    all_present = all(detected.values())
    if not all_present:
        return detected, False, False

    # Dynamic search for a strictly increasing sequence p_loc < p_risk < p_act < p_dead
    cur_min = positions["location"][0]
    for slot in ("risk", "action", "deadline"):
        nxt = [p for p in positions[slot] if p > cur_min]
        if not nxt:
            return detected, True, False
        cur_min = nxt[0]
    return detected, True, True


def _sanitize_indian_tamil(text: str) -> tuple[str, list[str], list[LexicalRewrite], list[str]]:
    """Deterministically rewrite Indian-Tamil drift into authentic Sri Lankan Tamil."""
    sanitized = unicodedata.normalize("NFC", text)
    rewrites: list[LexicalRewrite] = []
    blocked_ordered: list[str] = []

    for pattern, replacement, canonicals, reason in _INDIAN_TO_SL_TAMIL_RULES:
        matches = list(pattern.finditer(sanitized))
        if not matches:
            continue
        for match in matches:
            rewrites.append(
                LexicalRewrite(
                    source_term=match.group(0),
                    replacement_term=replacement,
                    canonical_blocked="+".join(canonicals),
                    reason=reason,
                )
            )
            for canonical in canonicals:
                if canonical not in blocked_ordered:
                    blocked_ordered.append(canonical)
        sanitized = pattern.sub(replacement, sanitized)

    # Re-scan sanitized text to verify 0 Indian-Tamil terms remain.
    remaining: list[str] = []
    for pattern, _, canonicals, _ in _INDIAN_TO_SL_TAMIL_RULES:
        if pattern.search(sanitized):
            for canonical in canonicals:
                if canonical not in remaining:
                    remaining.append(canonical)
    for canonical, stem in _INDIAN_TAMIL_STEMS:
        if stem.search(sanitized) and canonical not in remaining:
            remaining.append(canonical)

    return sanitized, blocked_ordered, rewrites, remaining


def audit_and_sanitize_alert(
    text: str,
    lang: AlertLang = "ta",
    *,
    require_four_slots: bool = True,
    enforce_spoken_budget: bool = True,
) -> LexicalAuditResult:
    """Audit and sanitize an alert briefing for Sri Lankan linguistic safety and cognitive load.

    `enforce_spoken_budget=False` keeps the vocabulary and script checks but drops the 45-word / 20 s
    limit, for written text such as briefs and explanations that is not read out as an alert.

    - For `lang == "ta"`: rewrites Indian-Tamil vocabulary drift into authentic
      Sri Lankan Tamil irrigation terminology and verifies zero residual leaks.
    - For `lang == "si"`: runs strict Unicode Sinhala ZWJ (U+200D) and vowel-sign
      integrity validation plus rural Kathika lexicon detection.
    - For all languages: enforces <=45 words (<=20.0s) and mandatory 4-slot order
      `[LOCATION] -> [RISK] -> [ACTION] -> [DEADLINE]`.
    """
    normalized = unicodedata.normalize("NFC", text.strip())
    issues: list[str] = []
    blocked_terms: list[str] = []
    remaining_terms: list[str] = []
    rewrites: list[LexicalRewrite] = []
    sinhala_zwj_valid = True
    sinhala_zwj_issues: list[str] = []
    authentic_found: list[str] = []

    sanitized = normalized
    if lang == "ta":
        sanitized, blocked_terms, rewrites, remaining_terms = _sanitize_indian_tamil(normalized)
        authentic_found = [term for term in AUTHENTIC_SL_TAMIL_GLOSSARY if term in sanitized]
        if remaining_terms:
            issues.append(f"residual_indian_tamil_terms: {', '.join(remaining_terms)}")
    elif lang == "si":
        sinhala_zwj_valid, sinhala_zwj_issues = check_sinhala_zwj_integrity(sanitized)
        authentic_found = [term for term in AUTHENTIC_SINHALA_KATHIKA_GLOSSARY if term in sanitized]
        if not sinhala_zwj_valid:
            issues.extend(sinhala_zwj_issues)

    word_count = count_broadcast_words(sanitized)
    estimated_seconds = estimate_speech_seconds(word_count)
    within_budget = word_count <= MAX_BROADCAST_WORDS and estimated_seconds <= MAX_BROADCAST_SECONDS
    if not within_budget:
        issues.append(
            f"cognitive_budget_exceeded: {word_count} words "
            f"({estimated_seconds:.2f}s > {MAX_BROADCAST_SECONDS:.1f}s)"
        )

    slots_detected, all_four, order_valid = _check_four_slot_order(sanitized)
    if require_four_slots:
        if not all_four:
            missing = [k for k, v in slots_detected.items() if not v]
            issues.append(f"missing_mandatory_slots: {', '.join(missing)}")
        elif not order_valid:
            issues.append("invalid_slot_order: expected [LOCATION] -> [RISK] -> [ACTION] -> [DEADLINE]")

    passed = (
        len(remaining_terms) == 0
        and sinhala_zwj_valid
        and (within_budget or not enforce_spoken_budget)
        and (not require_four_slots or (all_four and order_valid))
    )

    return LexicalAuditResult(
        original_text=text,
        sanitized_text=sanitized,
        lang=lang,
        passed=passed,
        blocked_indian_tamil_terms=blocked_terms,
        remaining_indian_tamil_terms=remaining_terms,
        rewrites=rewrites,
        sinhala_zwj_valid=sinhala_zwj_valid,
        sinhala_zwj_issues=sinhala_zwj_issues,
        authentic_terms_found=authentic_found,
        word_count=word_count,
        estimated_seconds=estimated_seconds,
        within_20s_budget=within_budget,
        slots_detected=slots_detected,
        all_four_slots_present=all_four,
        slot_order_valid=order_valid,
        issues=issues,
    )


def _extract_concepts(text: str) -> dict[str, set[str]]:
    """Extract canonical multilingual concepts across the 4 alert slots."""
    lowered = unicodedata.normalize("NFC", text).lower()
    extracted: dict[str, set[str]] = {}
    for slot, concepts in _CONCEPT_MAP.items():
        matched: set[str] = set()
        for concept_id, variants in concepts.items():
            if any(variant in lowered for variant in variants):
                matched.add(concept_id)
        extracted[slot] = matched
    return extracted


def _extract_numbers(text: str) -> set[str]:
    """Extract key numeric figures (fill %, notch, hours, bethma %) for fidelity alignment."""
    return set(re.findall(r"\b\d+(?:\.\d+)?\b", text))


def compute_slot_alignment_score(intent_en: str, alert_text: str) -> tuple[float, dict[str, bool]]:
    """Deterministic multilingual 4-slot semantic alignment score in [0.0, 1.0].

    Compares canonical concepts extracted from the English operational intent
    against the translated Sinhala/Tamil/English alert across:
      - location (0.30)
      - risk     (0.25)
      - action   (0.25)
      - deadline (0.15)
      - numerics (0.05)
    """
    src_concepts = _extract_concepts(intent_en)
    tgt_concepts = _extract_concepts(alert_text)

    weights = {
        "location": 0.30,
        "risk": 0.25,
        "action": 0.25,
        "deadline": 0.15,
    }
    total_weight = 0.0
    earned = 0.0
    matched_slots: dict[str, bool] = {}

    for slot, weight in weights.items():
        src_set = src_concepts[slot]
        tgt_set = tgt_concepts[slot]
        if not src_set:
            matched_slots[slot] = True
            continue
        total_weight += weight
        overlap = src_set & tgt_set
        if slot == "location":
            # Specific named tanks must match if present in intent_en!
            specific_tanks = src_set - {"tank_generic", "bund_generic"}
            if specific_tanks:
                tank_match = bool(specific_tanks & tgt_set)
                slot_score = 1.0 if tank_match else 0.0
                matched_slots[slot] = tank_match
            else:
                slot_score = len(overlap) / len(src_set)
                matched_slots[slot] = slot_score >= 0.5
        else:
            # Recall of intent concepts in target alert
            slot_score = min(1.0, len(overlap) / max(1, min(len(src_set), 2)))
            matched_slots[slot] = len(overlap) > 0
        earned += weight * slot_score

    src_nums = _extract_numbers(intent_en)
    tgt_nums = _extract_numbers(alert_text)
    if src_nums:
        total_weight += 0.05
        num_overlap = len(src_nums & tgt_nums) / len(src_nums)
        earned += 0.05 * num_overlap

    if total_weight <= 0.0:
        return 0.0, matched_slots
    score = round(min(1.0, max(0.0, earned / total_weight)), 4)
    return score, matched_slots


def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    a = np.asarray(vec_a, dtype=np.float64)
    b = np.asarray(vec_b, dtype=np.float64)
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom <= 1e-12 or math.isnan(denom):
        return 0.0
    cos = float(np.dot(a, b) / denom)
    return max(0.0, min(1.0, cos))


def compute_semantic_fidelity(
    intent_en: str,
    alert_text: str,
    lang: AlertLang = "ta",
    api_key: str | None = None,
) -> SemanticFidelityResult:
    """Verify cross-lingual semantic fidelity (tau >= 0.82) between English intent and alert.

    Uses `gemini-embedding-2` via `client.models.embed_content` when a valid
    `GEMINI_API_KEY` is configured, and always computes the deterministic
    multilingual 4-slot alignment score so offline/CI tests remain deterministic
    and never rely on mock/random scores.
    """
    slot_score, matched_slots = compute_slot_alignment_score(intent_en, alert_text)
    resolved_key = is_valid_gemini_api_key(api_key)

    if resolved_key is not None:
        try:
            from google import genai

            client = genai.Client(api_key=resolved_key)
            response = client.models.embed_content(
                model="gemini-embedding-2",
                contents=[intent_en, alert_text],
            )
            embeddings = response.embeddings or []
            if len(embeddings) >= 2 and embeddings[0].values and embeddings[1].values:
                cos = round(_cosine_similarity(embeddings[0].values, embeddings[1].values), 4)
                # Combine live cross-lingual embedding similarity with deterministic slot grounding.
                combined = round(min(1.0, max(0.0, 0.70 * cos + 0.30 * slot_score)), 4)
                return SemanticFidelityResult(
                    score=combined,
                    threshold=SEMANTIC_FIDELITY_THRESHOLD,
                    passed=combined >= SEMANTIC_FIDELITY_THRESHOLD,
                    method="gemini-embedding-2",
                    slot_alignment_score=slot_score,
                    embedding_cosine=cos,
                    matched_slots=matched_slots,
                )
        except Exception:
            # Graceful fallback to deterministic 4-slot semantic alignment when API unavailable.
            pass

    return SemanticFidelityResult(
        score=slot_score,
        threshold=SEMANTIC_FIDELITY_THRESHOLD,
        passed=slot_score >= SEMANTIC_FIDELITY_THRESHOLD,
        method="deterministic-multilingual-4slot",
        slot_alignment_score=slot_score,
        embedding_cosine=None,
        matched_slots=matched_slots,
    )
