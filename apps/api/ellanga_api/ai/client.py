"""Shared Gemini access for Ellanga (Vertex AI with Application Default Credentials).

Every AI feature goes through `GeminiService` so that calls are cached (identical requests cost nothing),
capped per day (budget protection), and counted, letting the app say truthfully when AI was used.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel

from ellanga_api.config import Settings

log = logging.getLogger("ellanga.ai")
T = TypeVar("T", bound=BaseModel)


class AIUnavailable(RuntimeError):
    """Raised when Gemini cannot be used (not configured, over budget, or the call failed)."""


class GeminiService:
    def __init__(self, settings: Settings, cache_dir: Path) -> None:
        self.settings = settings
        self.cache_dir = cache_dir / "ai"
        self.daily_cap = int(os.getenv("ELLANGA_AI_DAILY_CALLS", "1500"))
        self._client: Any = None
        self._lock = threading.Lock()
        self._key_locks: dict[str, threading.Lock] = {}
        self._day = dt.date.today()
        self.status: dict[str, Any] = {
            "calls": 0,
            "cached": 0,
            "ok": 0,
            "errors": 0,
            "last_error": None,
            "last_ok_utc": None,
            "by_model": {},
        }

    @property
    def available(self) -> bool:
        return self.settings.vertex_ready

    def client(self) -> Any:
        if not self.available:
            raise AIUnavailable("Gemini on Vertex AI is not configured on this server.")
        with self._lock:
            if self._client is None:
                from google import genai

                self._client = genai.Client(
                    vertexai=True,
                    project=self.settings.google_cloud_project,
                    location=self.settings.google_cloud_location,
                )
            return self._client

    # ---- bookkeeping ---------------------------------------------------------------------------------

    def _check_budget(self) -> None:
        with self._lock:
            today = dt.date.today()
            if today != self._day:
                self._day, self.status["calls"] = today, 0
            if self.status["calls"] >= self.daily_cap:
                raise AIUnavailable(
                    "Today's AI budget for this demo is used up; showing the model's own numbers."
                )
            self.status["calls"] += 1

    def _record(self, model: str, ok: bool, error: str | None = None, ms: float = 0.0) -> None:
        with self._lock:
            m = self.status["by_model"].setdefault(model, {"ok": 0, "errors": 0, "last_ms": None})
            if ok:
                self.status["ok"] += 1
                m["ok"] += 1
                if ms > 0:
                    m["last_ms"] = round(ms)
                self.status["last_ok_utc"] = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
            else:
                self.status["errors"] += 1
                m["errors"] += 1
                self.status["last_error"] = error

    def _key_lock(self, path: Path) -> threading.Lock:
        """One lock per cached answer, so simultaneous identical requests make a single model call."""
        with self._lock:
            return self._key_locks.setdefault(path.name, threading.Lock())

    def _cache_path(self, key: str, suffix: str) -> Path:
        return self.cache_dir / f"{hashlib.sha256(key.encode()).hexdigest()[:32]}{suffix}"

    # ---- generation ----------------------------------------------------------------------------------

    def generate_json(
        self,
        *,
        model: str,
        system: str,
        prompt: str | list[Any],
        schema: type[T],
        thinking: str = "low",
        temperature: float = 0.3,
        max_tokens: int = 4096,
        cache_key: str | None = None,
    ) -> T:
        # The cache key covers the instructions and the facts too, so a changed prompt is never served stale.
        prompt_sig = hashlib.sha256(
            (system + "\x1e" + (prompt if isinstance(prompt, str) else "")).encode()
        ).hexdigest()
        cache = (
            self._cache_path(f"{model}|{schema.__name__}|{cache_key}|{prompt_sig}", ".json")
            if cache_key
            else None
        )
        if cache is None:
            return self._generate(model, system, prompt, schema, thinking, temperature, max_tokens, None)
        with self._key_lock(cache):
            if cache.is_file():
                with self._lock:
                    self.status["cached"] += 1
                return schema.model_validate_json(cache.read_text(encoding="utf-8"))
            return self._generate(model, system, prompt, schema, thinking, temperature, max_tokens, cache)

    def _generate(
        self,
        model: str,
        system: str,
        prompt: str | list[Any],
        schema: type[T],
        thinking: str,
        temperature: float,
        max_tokens: int,
        cache: Path | None,
    ) -> T:
        from google.genai import types

        self._check_budget()
        t0 = time.perf_counter()
        try:
            resp = self.client().models.generate_content(
                model=model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system,
                    temperature=temperature,
                    max_output_tokens=max_tokens,
                    response_mime_type="application/json",
                    response_schema=schema,
                    thinking_config=types.ThinkingConfig(thinking_level=thinking),
                ),
            )
            parsed = schema.model_validate_json(resp.text or "")
        except AIUnavailable:
            raise
        except Exception as exc:  # network, quota, safety block or schema mismatch (often a cut-off answer)
            self._record(model, False, f"{type(exc).__name__}: {str(exc)[:200]}")
            log.warning("Gemini %s failed: %s", model, str(exc)[:500])
            raise AIUnavailable(f"{model} did not answer ({type(exc).__name__}).") from exc
        self._record(model, True, ms=(time.perf_counter() - t0) * 1000)
        if cache:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(parsed.model_dump_json(), encoding="utf-8")
        return parsed

    def speak(self, text: str, voice: str = "Kore", style: str | None = None) -> Path:
        """Synthesize speech with Gemini TTS; returns the cached WAV path."""
        model = self.settings.model_tts
        cache = self._cache_path(f"{model}|{voice}|{style}|{text}", ".wav")
        with self._key_lock(cache):
            if cache.is_file():
                with self._lock:
                    self.status["cached"] += 1
                return cache
            return self._speak(model, text, voice, style, cache)

    def _speak(self, model: str, text: str, voice: str, style: str | None, cache: Path) -> Path:
        from google.genai import types

        self._check_budget()
        t0 = time.perf_counter()
        # Text only: Gemini TTS reads everything in `contents` aloud, including any style or delivery note
        # placed before the text (and it refuses a system instruction), so the voice choice is the only style.
        _ = style
        try:
            resp = self.client().models.generate_content(
                model=model,
                contents=text,
                config=types.GenerateContentConfig(
                    response_modalities=["AUDIO"],
                    speech_config=types.SpeechConfig(
                        voice_config=types.VoiceConfig(
                            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)
                        )
                    ),
                ),
            )
            data = resp.candidates[0].content.parts[0].inline_data.data
        except Exception as exc:
            self._record(model, False, f"{type(exc).__name__}: {str(exc)[:200]}")
            raise AIUnavailable(f"{model} did not answer ({type(exc).__name__}).") from exc
        self._record(model, True, ms=(time.perf_counter() - t0) * 1000)
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(data)
        return cache

    def public_status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "available": self.available,
                "daily_cap": self.daily_cap,
                **json.loads(json.dumps(self.status)),
            }
