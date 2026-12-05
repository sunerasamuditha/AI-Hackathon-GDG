"""The brief guard: a Gemini brief with a number that is not in the model's facts is never served."""

from __future__ import annotations

from types import SimpleNamespace

from ellanga_api.ai.features import BriefOut, situation_brief
from ellanga_api.ai.grounding import ungrounded


class ScriptedGemini:
    """Stands in for GeminiService in this test: returns prepared drafts in order."""

    available = True
    settings = SimpleNamespace(model_arbitrator="gemini-4-neon")

    def __init__(self, drafts: list[str]) -> None:
        self.drafts = drafts
        self.calls = 0

    def generate_json(self, **_: object) -> BriefOut:
        text = self.drafts[min(self.calls, len(self.drafts) - 1)]
        self.calls += 1
        return BriefOut(text=text, actions=[])


def test_numbers_are_checked_against_the_facts() -> None:
    facts = {"rain_mm": 347.3, "tanks": 249, "buildings": 2095}
    assert ungrounded("About 347 mm fell on 249 tanks; 2,095 buildings are exposed.", facts) == []
    assert ungrounded("About 300 mm fell.", facts) == [300.0]


def test_a_grounded_brief_is_served(client) -> None:  # type: ignore[no-untyped-def]
    basin = client.app.state.basin
    rain = basin.result("ditwah_2025")["metrics"]["basin_peak_24h_mm"]
    ai = ScriptedGemini([f"The heaviest day brought {round(rain)} mm across 249 tanks."])
    out = situation_brief(ai, basin, "ditwah_2025", "en")  # type: ignore[arg-type]
    assert out["source"] == "gemini" and ai.calls == 1


def test_an_invented_number_gets_one_retry_then_the_summary(client) -> None:  # type: ignore[no-untyped-def]
    basin = client.app.state.basin
    ai = ScriptedGemini(["A wall of 9876 mm of rain hit 12345 tanks."])
    out = situation_brief(ai, basin, "ditwah_2025", "en")  # type: ignore[arg-type]
    assert out["source"] == "template" and out["text"] == ""
    assert ai.calls == 2, "the guard asks once more before giving up on Gemini"
