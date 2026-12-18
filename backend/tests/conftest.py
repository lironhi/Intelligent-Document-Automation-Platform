from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.errors import ExtractionError
from app.main import create_app
from app.services.extraction.providers.base import ProviderRequest, ProviderResponse

REPO = Path(__file__).resolve().parents[2]
FIXTURES = REPO / "fixtures"
EMAILS = FIXTURES / "emails"
DOCUMENTS = FIXTURES / "documents"


def load_expected(case_id: str) -> dict[str, Any]:
    return json.loads((FIXTURES / "ground_truth" / f"{case_id}.json").read_text(encoding="utf-8"))["expected"]


def file_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture(autouse=True)
def ignore_local_env_file(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    # The developer's .env may hold LIVE settings and a real API key: unit tests must not depend on it
    # (or use the key). Only tests marked `live` read it.
    if request.node.get_closest_marker("live") is None:
        monkeypatch.setitem(Settings.model_config, "env_file", None)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        app_mode="demo",
        data_dir=tmp_path / "data",
        fixtures_dir=FIXTURES,
        log_level="WARNING",
        regression_concurrency=2,
        anthropic_api_key=None,
        gemini_api_key=None,
    )


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def ingest(client: TestClient, name: str, **params: Any) -> dict[str, Any]:
    raw = (EMAILS / name).read_bytes()
    response = client.post(
        "/api/emails/ingest", content=raw, headers={"content-type": "message/rfc822"}, params=params or None
    )
    assert response.status_code in (201, 202), response.text
    return response.json()


class ScriptedProvider:
    """Test double: returns a scripted payload or raises a scripted error. Records requests."""

    name = "scripted"
    model = "scripted-model"
    simulated = False

    def __init__(self, payload: dict[str, Any] | None = None, error: ExtractionError | None = None):
        self.payload = payload
        self.error = error
        self.requests: list[ProviderRequest] = []

    def describe(self) -> dict[str, Any]:
        return {"provider": self.name, "model": self.model, "simulated": False}

    def extract(self, request: ProviderRequest) -> ProviderResponse:
        self.requests.append(request)
        if self.error is not None:
            raise self.error
        return ProviderResponse(
            payload=copy.deepcopy(self.payload or {}),
            provider=self.name,
            model=self.model,
            simulated=False,
            duration_ms=1,
        )


@pytest.fixture
def make_client(tmp_path: Path) -> Iterator[Callable[..., TestClient]]:
    """Build a client with a custom provider (and optionally shared data dir)."""
    clients: list[TestClient] = []

    def factory(provider: Any = None, *, data_dir: Path | None = None, **overrides: Any) -> TestClient:
        settings = Settings(
            app_mode=overrides.pop("app_mode", "demo"),
            data_dir=data_dir or tmp_path / "data",
            fixtures_dir=FIXTURES,
            log_level="WARNING",
            regression_concurrency=1,
            **overrides,
        )
        test_client = TestClient(create_app(settings, provider=provider))
        test_client.__enter__()
        clients.append(test_client)
        return test_client

    yield factory
    for test_client in clients:
        test_client.__exit__(None, None, None)
