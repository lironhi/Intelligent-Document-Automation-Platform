"""The LIVE evaluation CLI: dry runs are stamped SIMULATED, and LIVE never runs (or falls back) without a key."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.tools import live_evaluation


@pytest.fixture(autouse=True)
def no_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    # Environment variables win over a local .env, so these tests can never reach the real API.
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")


def test_demo_run_writes_reports_stamped_simulated(tmp_path: Path) -> None:
    code = live_evaluation.main(
        ["run", "--demo", "--cases", "inv_galil_2026_10,inv_yam_2026_10_photo", "--out", str(tmp_path)]
    )
    assert code == 0
    [md] = list(tmp_path.glob("*.md"))
    [js] = list(tmp_path.glob("*.json"))
    assert md.name.startswith("SIMULATED_") and js.name.startswith("SIMULATED_")
    text = md.read_text(encoding="utf-8")
    assert "SIMULATED — not a live AI result" in text
    assert "Every difference from ground truth" in text
    # The photo fixture carries a deliberate quantity misread; it must surface as a difference.
    assert "| `inv_yam_2026_10_photo` | line 'פילה מושט' | quantity | 8.5 | 6.5 | incorrect |" in text
    data = json.loads(js.read_text(encoding="utf-8"))
    summary = data["results"]["simulated"]
    assert data["header"]["simulated"] is True
    assert summary["schema_valid"] == 2 and summary["cost"]["total_usd"] is None


@pytest.mark.parametrize("argv", [["check"], ["smoke"], ["run", "--cases", "inv_galil_2026_10"]])
def test_live_commands_refuse_without_key(argv: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    if argv[0] == "run":
        argv = [*argv, "--out", str(tmp_path)]
    assert live_evaluation.main(argv) == 2
    assert "Nothing was sent" in capsys.readouterr().out
    assert not list(tmp_path.iterdir())  # no report, no silent fallback to fixtures


def test_demo_smoke_passes_schema_validation(capsys: pytest.CaptureFixture[str]) -> None:
    assert live_evaluation.main(["smoke", "--demo"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("SIMULATED") and "Schema validation: PASSED" in out


def test_check_names_the_missing_key_of_each_provider(capsys: pytest.CaptureFixture[str]) -> None:
    assert live_evaluation.main(["check", "--models", "gemini-3.1-flash-lite,claude-sonnet-5-5"]) == 2
    assert "GEMINI_API_KEY is not set" in capsys.readouterr().out


def test_provider_follows_the_model_name() -> None:
    assert live_evaluation.provider_for_model("gemini-3.1-flash-lite") == "gemini"
    assert live_evaluation.provider_for_model("claude-opus-5-5") == "anthropic"
    settings = live_evaluation.build_settings(demo=False, model="claude-sonnet-5-5", effort=None)
    assert (settings.llm_provider, settings.llm_model) == ("anthropic", "claude-sonnet-5-5")
