"""Grounding guard: every number Gemini writes must come from the facts it was given.

Used at runtime (situation briefs are checked before they are served) and by the evaluation suite. A number is
grounded when some fact matches it after the kinds of rounding a writer uses: thousands or millions, hours as
days, fractions as percentages, rounding to the digits written, and 2.5 % either way for larger numbers.

Two traps this avoids:
  - small decimals: a freeboard of "0.12 m" must match a fact near 0.12, never "anything below half a unit";
    the tolerance follows the digits written (0.12 allows +-0.005), not a fixed floor
  - suffixes: Sinhala and Tamil attach case endings to numbers ("25ක්", "25-ஆம்") and writers attach units
    ("300mm", "500ha"); a number counts wherever its digits end, whatever letter follows
"""

from __future__ import annotations

import re
from typing import Any

# Digits not preceded by a digit (or a digit plus a decimal/thousands mark), optionally with thousands groups
# and decimals, and not followed by another digit. Letters on either side (units, case endings) are allowed.
NUM = re.compile(r"(?<!\d)(?<!\d[.,])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?!\d)")
YEARS = (2025, 2026, 2027)
SMALL_COUNTS = (0, 1, 2, 3, 4, 24, 48, 72)  # "two days", "24 hours": always allowed
# Facts that are about the run, not the basin (they would ground any number that happens to match them)
VOLATILE_KEYS = frozenset({"simulation_ms", "solve_ms", "wall_ms", "compute_s", "mass_balance_error_m3"})


def _parse(raw: str) -> float:
    return float(raw.replace(",", ""))


def numbers_in(obj: Any) -> list[float]:
    found: list[float] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k not in VOLATILE_KEYS:
                found += numbers_in(v)
    elif isinstance(obj, list):
        for v in obj:
            found += numbers_in(v)
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
        found.append(float(obj))
    elif isinstance(obj, str):
        found += [_parse(x) for x in NUM.findall(obj)]
    return found


def written_numbers(text: str) -> list[tuple[float, int]]:
    """Numbers in prose with the count of decimals written (the precision the writer claims)."""
    out = []
    for raw in NUM.findall(text):
        decimals = len(raw.split(".", 1)[1]) if "." in raw else 0
        out.append((_parse(raw), decimals))
    return out


def _readings(f: float, value: float) -> list[float]:
    """The ways a writer may quote fact f: as is, in thousands or millions (large facts only), hours as days
    or days as hours, a fraction as a percentage, or a percentage as a fraction. Each scale only applies to
    facts it makes sense for, so a long list of facts cannot ground an arbitrary large number."""
    a = abs(f)
    out = [f]
    if a >= 1e3:
        out.append(f / 1e3)
    if a >= 1e6:
        out.append(f / 1e6)
    if a >= 24:
        out.append(f / 24.0)  # hours -> days
    if 0 < a <= 60:
        out.append(f * 24.0)  # days -> hours
    if 0 < a <= 1:
        out.append(f * 100.0)  # fraction -> percent
    if a >= 1 and abs(value) <= 1:
        out.append(f / 100.0)  # percent -> fraction
    return out


def grounded(value: float, facts: list[float], decimals: int = 0) -> bool:
    """A number is grounded if some fact matches it after the kinds of rounding a writer uses.

    Tolerance: half a unit of the last digit written (rounding), or 2.5 % for numbers of 10 and more (a writer
    rounding 3,282 to "3,300" or 59 to "about 60"). A fact of zero never grounds anything but zero.
    """
    if value in SMALL_COUNTS and decimals == 0:
        return True
    rounding = 0.5 * 10.0**-decimals
    for f in facts:
        for g in _readings(f, value):
            if g == 0.0:
                continue
            tol = max(rounding, 0.025 * abs(g)) if abs(g) >= 10.0 else rounding
            if abs(value - g) <= tol + 1e-9:
                return True
    return False


def ungrounded(text: str, facts_obj: Any) -> list[float]:
    """Numbers in `text` that no fact supports (calendar years are ignored)."""
    facts = numbers_in(facts_obj)
    return [n for n, d in written_numbers(text) if n not in YEARS and not grounded(n, facts, d)]
