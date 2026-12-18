"""Live smoke test against the configured real provider (Gemini by default).

Skipped unless RUN_LIVE_TESTS=1 and the provider's key are set (environment or .env):

    RUN_LIVE_TESTS=1 GEMINI_API_KEY=... pytest -m live tests/test_live_smoke.py -s

Uses only the synthetic reference documents (safe for the Gemini free tier).
"""

from __future__ import annotations

import os

import pytest

from app.context import MisconfiguredProvider, build_provider
from app.core.config import Settings
from app.services.evaluation.metrics import evaluate_case
from app.services.extraction.engine import ExtractionEngine, PromptSnapshot
from app.services.pipeline import DocumentAnalyzer
from app.services.prompts.defaults import PROMPT_V1
from tests.conftest import DOCUMENTS, load_expected

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(os.getenv("RUN_LIVE_TESTS") != "1", reason="live test: set RUN_LIVE_TESTS=1 and an API key"),
]


@pytest.mark.parametrize(
    ("case_id", "filename"),
    [("inv_galil_2026_10", "inv_galil_2026_10.pdf"), ("inv_yam_2026_10_photo", "inv_yam_2026_10_photo.jpg")],
)
def test_live_extraction(case_id: str, filename: str) -> None:
    settings = Settings(app_mode="live")
    provider = build_provider(settings)
    if isinstance(provider, MisconfiguredProvider):
        pytest.skip(f"live test: {settings.api_key_env_name} is not set")
    analyzer = DocumentAnalyzer(settings, ExtractionEngine(provider))
    prompt = PromptSnapshot(version_id=0, prompt_key="document_extraction", version_number=1, content=PROMPT_V1)
    result = analyzer.analyze((DOCUMENTS / filename).read_bytes(), filename, prompt)
    assert result.extraction is not None, result.error_message
    metrics = evaluate_case(load_expected(case_id), result.extraction.to_json_dict()).metrics()
    print(
        f"\n{case_id}: status={result.status.value} accuracy={metrics['overall']['accuracy']} meta={result.metadata()}"
    )
    assert result.extraction.document_type.value == load_expected(case_id)["document_type"]
    assert metrics["overall"]["accuracy"] >= 0.8
