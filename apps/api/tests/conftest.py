"""Hermetic test app: no AI keys, no network, a private plan cache shared by the whole test session."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")


@pytest.fixture(scope="session")
def settings(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    from ellanga_api.config import Settings

    return Settings(
        gemini_api_key="",
        use_vertexai=False,
        google_cloud_project="",
        maps_browser_key="",
        weather_api_key="",
        cache_dir=str(tmp_path_factory.mktemp("cache")),
        prewarm_ai=False,
        store_backend="memory",
        edge_hmac_secret="test-edge-secret",
        live_enabled=False,  # Live mode fetches today's weather; its logic is tested offline in test_live.py
    )


@pytest.fixture(scope="session")
def client(settings) -> Iterator:  # type: ignore[no-untyped-def]
    from ellanga_api.main import create_app
    from fastapi.testclient import TestClient

    app = create_app(settings, warm=False)
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return Path(__file__).resolve().parents[3]
