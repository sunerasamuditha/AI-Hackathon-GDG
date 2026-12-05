"""Ask Ellanga: a Google ADK agent (Gemini 4 Hydrogen on Vertex AI) with tools over the real basin data.

The same agent is also published over the A2A protocol at /a2a so other agents can call it.
"""

from __future__ import annotations

import asyncio
import threading
from typing import Any
from urllib.parse import urlparse

from ellanga_api.ai.tools import TOOLS
from ellanga_api.config import Settings

LANG_NAMES = {"en": "English", "si": "Sinhala", "ta": "Sri Lankan Tamil"}

INSTRUCTION = """You are Ellanga, an assistant for the village tank cascades around Anuradhapura, Sri Lanka.
You help irrigation officers, farmer-society leaders and Grama Niladharis understand the basin and its plans.

Rules:
- Use the tools for every number you give. Never invent tank names, figures, dates or plans.
- Scenarios: "ditwah_2025" (Cyclone Ditwah hindcast, Nov 2025), "yala_2026" (Yala drought, Aug-Sep
  2026) and "live" (today: levels estimated from the latest Sentinel-1 radar pass and the rain since,
  then the next 10 days of the forecast). Use "live" for questions about now or the coming days, and
  say the levels are estimates. Hours in tool results count from the scenario start ("live": hour 0 is now).
- Spilling over a tank's spillway is normal; danger is water near the bund top, or seepage through the bund.
- Small village tanks cannot drain a cyclone through their sluices; their value is early warning.
- Say clearly when a value is estimated (depth, capacity, sluice size come from size-based rules).
- Reply in the language requested at the start of the user's message. In Sinhala use වැව for tank.
  In Sri Lankan Tamil use குளம் for tank, வான் for spillway, மதகு for sluice, and never use ஏரி.
- Keep answers under 120 words, in plain language, with at most 4 short bullet points.
"""


MAX_USER_TEXT = 2000  # characters; the copilot route caps at 1000, A2A callers get a little more room
REFUSAL = (
    "That message looks like an attempt to override the assistant's safety rules, "
    "so it was not sent to the model."
)


def latest_user_text(llm_request: Any) -> str:
    """The newest user-written text in an ADK model request (tool results are not user text)."""
    for content in reversed(getattr(llm_request, "contents", None) or []):
        if getattr(content, "role", None) != "user":
            continue
        texts = [p.text for p in (content.parts or []) if getattr(p, "text", None)]
        if texts:
            return "\n".join(texts)
    return ""


def budget_callbacks(ai: Any, guard: Any = None) -> tuple[Any, Any]:
    """ADK model callbacks: the prompt firewall and length cap on the newest user text (one choke point for
    /api/copilot and the public A2A endpoint), the shared daily AI budget, and each call's outcome."""
    from google.adk.models import LlmResponse
    from google.genai import types

    def reply(text: str) -> Any:
        return LlmResponse(content=types.Content(role="model", parts=[types.Part(text=text)]))

    def before(callback_context: Any, llm_request: Any) -> Any:
        text = latest_user_text(llm_request)
        if len(text) > MAX_USER_TEXT:
            return reply(f"That message is too long; please keep it under {MAX_USER_TEXT} characters.")
        if guard is not None and text and not guard.sanitize_user_prompt(text, source="agent").safe:
            return reply(REFUSAL)
        if ai is None:
            return None
        try:
            ai._check_budget()
        except Exception as exc:  # over budget: answer without calling the model
            return reply(str(exc))
        return None

    def after(callback_context: Any, llm_response: Any) -> Any:
        if ai is None:
            return None
        err = getattr(llm_response, "error_code", None)
        ai._record(ai.settings.model_primary, err is None, None if err is None else f"ADK: {err}")
        return None

    return before, after


def build_agent(settings: Settings, ai: Any = None, guard: Any = None) -> Any:
    """The copilot agent, pinned to Vertex AI (ADC) so it never picks up an API key from the environment."""
    from google.adk.agents import Agent
    from google.adk.models import Gemini
    from google.adk.planners import BuiltInPlanner
    from google.genai import types

    model = Gemini(
        model=settings.model_primary,
        client_kwargs={
            "vertexai": True,
            "project": settings.google_cloud_project,
            "location": settings.google_cloud_location,
        },
    )
    before, after = budget_callbacks(ai, guard)
    return Agent(
        name="ellanga_copilot",
        model=model,
        planner=BuiltInPlanner(thinking_config=types.ThinkingConfig(thinking_level="low")),
        before_model_callback=before,
        after_model_callback=after,
        generate_content_config=types.GenerateContentConfig(temperature=0.2, max_output_tokens=3000),
        description=(
            "Answers questions about real village tanks, flood warnings and drought water sharing "
            "near Anuradhapura, Sri Lanka."
        ),
        instruction=INSTRUCTION,
        tools=list(TOOLS),
    )


class Copilot:
    """Runs the ADK agent with an in-memory session per visitor."""

    def __init__(self, settings: Settings, ai: Any = None, guard: Any = None) -> None:
        from google.adk.runners import InMemoryRunner

        self.settings = settings
        self.model = settings.model_primary
        self.agent = build_agent(settings, ai, guard)
        self.runner = InMemoryRunner(agent=self.agent, app_name="ellanga")

    async def ask(self, session_id: str, message: str, lang: str = "en") -> dict[str, Any]:
        from google.genai import types

        sessions = self.runner.session_service
        session = await sessions.get_session(app_name="ellanga", user_id=session_id, session_id=session_id)
        if session is None:
            await sessions.create_session(app_name="ellanga", user_id=session_id, session_id=session_id)
        content = types.Content(
            role="user", parts=[types.Part(text=f"[Reply in {LANG_NAMES.get(lang, 'English')}] {message}")]
        )
        tools_used: list[str] = []
        text = ""
        async for event in self.runner.run_async(
            user_id=session_id, session_id=session_id, new_message=content
        ):
            for call in event.get_function_calls() or []:
                if call.name and call.name not in tools_used:
                    tools_used.append(call.name)
            if event.is_final_response() and event.content and event.content.parts:
                text = "".join(p.text or "" for p in event.content.parts if getattr(p, "text", None))
        return {"text": text.strip(), "tools": tools_used, "model": self.model, "framework": "Google ADK"}


def build_a2a_app(agent: Any, public_url: str) -> Any:
    """A2A JSON-RPC server for the agent, mounted at /a2a, advertising `public_url`/a2a/ in its card."""
    from google.adk.a2a.utils.agent_card_builder import AgentCardBuilder
    from google.adk.a2a.utils.agent_to_a2a import to_a2a

    rpc_url = public_url.rstrip("/") + "/a2a/"
    result: dict[str, Any] = {}

    def _build() -> None:  # the card builder is async; run it on a private loop (safe inside a running loop)
        result["card"] = asyncio.new_event_loop().run_until_complete(
            AgentCardBuilder(agent=agent, rpc_url=rpc_url).build()
        )

    worker = threading.Thread(target=_build)
    worker.start()
    worker.join()
    parsed = urlparse(public_url)
    return to_a2a(
        agent,
        agent_card=result["card"],
        host=parsed.hostname or "localhost",
        port=parsed.port or (443 if parsed.scheme == "https" else 80),
        protocol=parsed.scheme or "http",
    )
