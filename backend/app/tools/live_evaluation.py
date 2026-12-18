"""LIVE evaluation of the extraction pipeline against the hand-labelled reference dataset.

Runs the production ``DocumentAnalyzer`` (same file checks, preprocessing, prompt guardrail, provider,
strict schema and financial validation as email ingestion) on the bundled reference documents and
scores every result with the regression metrics. Nothing is written to the database, the Excel
workbook or the uploads folder.

    cd backend
    python -m app.tools.live_evaluation check     # API key + model availability (model metadata, no tokens billed)
    python -m app.tools.live_evaluation smoke     # one real Hebrew invoice; prints the validated extraction
    python -m app.tools.live_evaluation run       # whole dataset with the configured provider and model
    python -m app.tools.live_evaluation run --models gemini-3.1-flash-lite,claude-sonnet-5-5 --dataset holdout

The provider of each model follows its name (gemini-* -> Gemini, claude-* -> Anthropic) and needs that
provider's own key. Gemini requests respect GEMINI_REQUESTS_PER_MINUTE (free tier friendly).

LIVE reports (Markdown + JSON) go to docs/live_evaluation/ (inside the Docker image: /app/data/evaluations).
``--demo`` runs the identical code with the DEMO fixture provider to check the tooling itself: those
reports are stamped SIMULATED and are written to data/evaluations/ (git-ignored) so they cannot be
mistaken for live results.
"""

from __future__ import annotations

import argparse
import io
import json
import math
import statistics
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import anthropic
from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types

from app.core.config import Settings
from app.core.errors import ConfigurationError
from app.services.evaluation.datasets import DatasetRepository, ReferenceCase
from app.services.evaluation.metrics import CaseEvaluation, Counts, aggregate, evaluate_case
from app.services.extraction.engine import ExtractionEngine, PromptSnapshot
from app.services.extraction.providers.anthropic_provider import AnthropicProvider
from app.services.extraction.providers.base import ExtractionProvider
from app.services.extraction.providers.fixture_provider import FixtureProvider
from app.services.extraction.providers.gemini_provider import NETWORK_ERRORS, GeminiProvider
from app.services.pipeline import AnalysisResult, DocumentAnalyzer
from app.services.prompts.defaults import PROMPT_KEY, PROMPT_V1, PROMPT_V2

REPO = Path(__file__).resolve().parents[3]
LIVE_OUT = REPO / "docs" / "live_evaluation"
SMOKE_CASE = "inv_galil_2026_10"
PROMPTS = {"v1": (1, PROMPT_V1), "v2": (2, PROMPT_V2)}

MISSING_KEY_HELP = """\
LIVE evaluation needs your own API key for the selected provider. Nothing was sent.

  1. cp .env.example .env            (in the repository root; .env is git-ignored)
  2. set   GEMINI_API_KEY=<your key>       (Google AI Studio; default model gemini-3.1-flash-lite)
     or    LLM_PROVIDER=anthropic and ANTHROPIC_API_KEY=<your key>
  3. local:  cd backend && python -m app.tools.live_evaluation check
     Docker: docker compose up -d --build && docker compose exec backend python -m app.tools.live_evaluation check

Free tier: Google may use the content to improve its products - send only synthetic or authorised
documents (the bundled reference set is synthetic).
"""


# --- Running ---------------------------------------------------------------------------


@dataclass
class CaseRun:
    case: ReferenceCase
    analysis: AnalysisResult
    evaluation: CaseEvaluation


def provider_for_model(model: str) -> str | None:
    if model.startswith("gemini"):
        return "gemini"
    if model.startswith("claude"):
        return "anthropic"
    return None


def build_settings(*, demo: bool, model: str | None, effort: str | None) -> Settings:
    overrides: dict[str, Any] = {"app_mode": "demo" if demo else "live", "log_level": "WARNING"}
    if model:
        overrides["llm_model"] = model
        if provider := provider_for_model(model):
            overrides["llm_provider"] = provider
    if effort:
        overrides["llm_effort"] = effort
    return Settings(**overrides)


def build_provider(settings: Settings) -> ExtractionProvider:
    if settings.app_mode == "demo":
        return FixtureProvider(settings.fixtures_dir / "demo_responses")
    # Both raise ConfigurationError without a key - never a fallback to fixtures or another provider.
    if settings.llm_provider == "gemini":
        return GeminiProvider(settings)
    return AnthropicProvider(settings)


def prompt_snapshot(version: str) -> PromptSnapshot:
    number, content = PROMPTS[version]
    return PromptSnapshot(version_id=0, prompt_key=PROMPT_KEY, version_number=number, content=content)


def run_cases(
    settings: Settings, cases: list[ReferenceCase], prompt: PromptSnapshot, concurrency: int
) -> list[CaseRun]:
    analyzer = DocumentAnalyzer(settings, ExtractionEngine(build_provider(settings)))

    def run_one(case: ReferenceCase) -> CaseRun:
        analysis = analyzer.analyze(case.file_path.read_bytes(), case.filename, prompt)
        extracted = analysis.extraction.to_json_dict() if analysis.extraction else None
        run = CaseRun(case, analysis, evaluate_case(case.expected, extracted))
        acc = run.evaluation.metrics()["overall"]["accuracy"]
        print(
            f"  {case.case_id:<28} {analysis.status.value:<13} accuracy={_pct(acc):>7} "
            f"{analysis.duration_ms / 1000:6.1f}s",
            flush=True,
        )
        return run

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        return list(pool.map(run_one, cases))


# --- Summaries -------------------------------------------------------------------------


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def _frac(counts: Counts) -> str:
    return f"{_pct(counts.to_dict()['accuracy'])} ({counts.correct}/{counts.scored})"


def _percentile(values: list[int], pct: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(pct * len(ordered)) - 1)]


def _latency(values: list[int]) -> dict[str, Any]:
    return {
        "n": len(values),
        "mean_ms": round(statistics.fmean(values)) if values else None,
        "median_ms": round(statistics.median(values)) if values else None,
        "p95_ms": _percentile(values, 0.95),
        "max_ms": max(values) if values else None,
    }


def _line_problem(case_id: str, *, expected: Any, actual: Any, outcome: str) -> dict[str, Any]:
    return {
        "case": case_id,
        "where": "line items",
        "field": "line",
        "expected": expected,
        "actual": actual,
        "outcome": outcome,
    }


def summarise(runs: list[CaseRun]) -> dict[str, Any]:
    per_field: dict[str, Counts] = defaultdict(Counts)
    problems: list[dict[str, Any]] = []
    for run in runs:
        cid = run.case.case_id
        for f in run.evaluation.document_fields:
            per_field[f.field].add(f.outcome)
            if f.outcome != "correct":
                problems.append({"case": cid, "where": "document", **f.to_dict()})
        for pair in run.evaluation.line_pairs:
            if pair["match"] == "unmatched":
                problems.append(_line_problem(cid, expected=pair["product"], actual=None, outcome="missing_line"))
            elif pair["match"] == "unexpected":
                problems.append(_line_problem(cid, expected=None, actual=pair["product"], outcome="extra_line"))
            for f in pair["fields"]:
                per_field[f"line.{f['field']}"].add(f["outcome"])
                if f["outcome"] != "correct":
                    problems.append({"case": cid, "where": f"line '{pair['product']}'", **f})

    def merged(*names: str) -> Counts:
        total = Counts()
        for name in names:
            total.merge(per_field.get(name, Counts()))
        return total

    metas = [run.analysis.metadata() for run in runs]
    costs = [m["estimated_cost_usd"] for m in metas]
    known_costs = [Decimal(c) for c in costs if c is not None]
    agg = aggregate([run.evaluation for run in runs])
    return {
        "aggregate": agg,
        "per_field": {name: counts.to_dict() for name, counts in sorted(per_field.items())},
        "groups": {
            "vat": merged("vat_rate", "vat_amount").to_dict(),
            "document_totals": merged("subtotal", "discount", "vat_amount", "total_amount").to_dict(),
            "supplier_fields": merged("supplier_name", "supplier_tax_id").to_dict(),
        },
        "statuses": dict(Counter(run.analysis.status.value for run in runs)),
        "schema_valid": sum(run.analysis.extraction is not None for run in runs),
        "failures": [
            {"case": run.case.case_id, "code": run.analysis.error_code, "message": run.analysis.error_message}
            for run in runs
            if run.analysis.extraction is None
        ],
        "extra_lines": agg["extracted_lines"] - agg["matched_lines"],
        "latency_total": _latency([run.analysis.duration_ms for run in runs]),
        "latency_llm": _latency([m["llm_duration_ms"] for m in metas if m["llm_duration_ms"] is not None]),
        "tokens": {
            "input": sum(m["input_tokens"] or 0 for m in metas),
            "output": sum(m["output_tokens"] or 0 for m in metas),
            "cache_read": sum(m["cache_read_input_tokens"] or 0 for m in metas),
        },
        "cost": {
            "documents_priced": len(known_costs),
            "documents": len(runs),
            "total_usd": str(sum(known_costs, Decimal(0))) if known_costs else None,
            "mean_usd": str((sum(known_costs, Decimal(0)) / len(known_costs)).quantize(Decimal("0.0001")))
            if known_costs
            else None,
        },
        "served_models": dict(Counter(m["model"] for m in metas if m["model"])),
        "provider_notes": sorted({note for m in metas for note in (m["provider_notes"] or [])}),
        "problems": problems,
        "cases": [
            {
                "case": run.case.case_id,
                "file": run.case.filename,
                "status": run.analysis.status.value,
                "error_code": run.analysis.error_code,
                "metrics": run.evaluation.metrics(),
                "issues": run.analysis.report.to_list() if run.analysis.report else [],
                "meta": meta,
                "extraction": run.analysis.extraction.to_json_dict() if run.analysis.extraction else None,
                "raw_payload": run.analysis.raw_payload,
            }
            for run, meta in zip(runs, metas, strict=True)
        ],
    }


# --- Reports ---------------------------------------------------------------------------


def _seconds(ms: int | None) -> str:
    return "n/a" if ms is None else f"{ms / 1000:.1f} s"


def headline_rows(summary: dict[str, Any]) -> list[tuple[str, str]]:
    agg, groups, fields = summary["aggregate"], summary["groups"], summary["per_field"]
    overall, lines = agg["overall"], agg["line_fields"]

    def counts(name: str) -> str:
        d = fields.get(name)
        return "n/a" if not d else f"{_pct(d['accuracy'])} ({d['correct']}/{d['scored']})"

    cost = summary["cost"]
    lat, llm = summary["latency_total"], summary["latency_llm"]
    return [
        ("Document classification", _pct(agg["classification_accuracy"]) + f" of {agg['cases']} documents"),
        (
            "Supplier identification",
            _pct(agg["supplier_accuracy"]) + f" · name {counts('supplier_name')} · tax ID {counts('supplier_tax_id')}",
        ),
        ("Document numbers", _pct(agg["document_number_accuracy"])),
        ("Dates (document + delivery)", _pct(agg["date_accuracy"])),
        ("Financial amounts (all monetary fields)", _frac_dict(agg["monetary"])),
        ("Document totals (subtotal/discount/VAT/total)", _frac_dict(groups["document_totals"])),
        ("VAT (rate + amount)", _frac_dict(groups["vat"])),
        (
            "Product lines: recall / precision / F1",
            f"{_pct(agg['line_recall'])} / {_pct(agg['line_precision'])} / {_pct(agg['line_f1'])}"
            f" ({agg['matched_lines']} of {agg['expected_lines']} expected lines matched)",
        ),
        ("Line-item field accuracy", _frac_dict(lines)),
        ("Overall field accuracy", _frac_dict(overall)),
        (
            "Missing fields (expected, not extracted)",
            f"{overall['missing']} of {overall['correct'] + overall['incorrect'] + overall['missing']}"
            f" expected values ({_pct(overall['missing_rate'])})",
        ),
        (
            "Hallucinated values (extracted, expected empty)",
            f"{overall['unexpected']} field value(s) ({_pct(overall['unexpected_rate'])})"
            f" + {summary['extra_lines']} extra line(s)",
        ),
        ("Wrong values (both present, different)", str(overall["incorrect"])),
        ("Schema-valid AI responses", f"{summary['schema_valid']} of {agg['cases']}"),
        ("Pipeline outcome", ", ".join(f"{k} {v}" for k, v in sorted(summary["statuses"].items()))),
        (
            "Latency per document (whole pipeline, incl. rate-limit waits)",
            f"median {_seconds(lat['median_ms'])} · p95 {_seconds(lat['p95_ms'])} · max {_seconds(lat['max_ms'])}",
        ),
        (
            "Latency of the model call (excl. rate-limit waits)",
            f"median {_seconds(llm['median_ms'])} · p95 {_seconds(llm['p95_ms'])} · max {_seconds(llm['max_ms'])}",
        ),
        (
            "Estimated API cost",
            "n/a (simulated)"
            if cost["total_usd"] is None
            else f"${cost['mean_usd']} per document · ${Decimal(cost['total_usd']):.4f} for the run"
            f" · ≈ ${Decimal(cost['mean_usd']) * 1000:.0f} per 1,000 documents",
        ),
    ]


def _frac_dict(d: dict[str, Any]) -> str:
    return f"{_pct(d['accuracy'])} ({d['correct']}/{d['scored']})"


def render_markdown(results: dict[str, dict[str, Any]], header: dict[str, Any]) -> str:
    simulated = header["simulated"]
    out: list[str] = []
    title = "Extraction evaluation — " + ("SIMULATED (DEMO fixtures)" if simulated else "LIVE")
    out.append(f"# {title}\n")
    if simulated:
        out.append(
            "> **SIMULATED — not a live AI result.** The DEMO provider replays stored responses; these numbers "
            "only check the evaluation tooling.\n"
        )
    out.append(
        f"- Date (UTC): {header['started_at']}\n- Prompt: {header['prompt']}\n- Dataset: `{header['dataset']}` "
        f"({header['cases']} hand-labelled synthetic documents)\n- Effort: {header['effort']} · Gemini media "
        f"resolution: {header['media_resolution']} · concurrency {header['concurrency']} · "
        f"google-genai {genai.__version__} · anthropic {anthropic.__version__}\n"
        "- Cost = token usage × public paid-tier list price (estimate, not an invoice; Gemini free-tier "
        "requests are not billed).\n"
    )
    models = list(results)
    if len(models) > 1:
        out.append("## Model comparison\n")
        out.append("| Metric | " + " | ".join(f"`{m}`" for m in models) + " |")
        out.append("|---|" + "---|" * len(models))
        rows = {m: headline_rows(results[m]) for m in models}
        for i, (label, _) in enumerate(rows[models[0]]):
            out.append(f"| {label} | " + " | ".join(rows[m][i][1] for m in models) + " |")
        out.append("")
    for model in models:
        s = results[model]
        out.append(f"## `{model}`\n")
        if s["served_models"] and set(s["served_models"]) != {model}:
            out.append(f"Served by: {s['served_models']} (fallback or alias).\n")
        out.append("| Metric | Result |\n|---|---|")
        out.extend(f"| {label} | {value} |" for label, value in headline_rows(s))
        out.append("")
        if s["failures"]:
            out.append("**Documents without a schema-valid extraction**\n")
            out.extend(f"- `{f['case']}`: {f['code']} — {f['message']}" for f in s["failures"])
            out.append("")
        out.append("### Per document\n")
        out.append("| Document | Status | Field accuracy | Missing | Hallucinated | Lines matched | Latency | Cost |")
        out.append("|---|---|---|---|---|---|---|---|")
        for case in s["cases"]:
            m, meta = case["metrics"], case["meta"]
            cost = f"${Decimal(meta['estimated_cost_usd']):.4f}" if meta["estimated_cost_usd"] else "n/a"
            out.append(
                f"| `{case['case']}` | {case['status']} | {_pct(m['overall']['accuracy'])} | "
                f"{m['overall']['missing']} | {m['overall']['unexpected']} | {m['matched_lines']}/{m['expected_lines']}"
                f" | {_seconds(meta['duration_ms'])} | {cost} |"
            )
        out.append(
            "\n### Per field\n\n| Field | Correct | Wrong | Missing | Hallucinated | Accuracy |"
            "\n|---|---|---|---|---|---|"
        )
        for name, d in s["per_field"].items():
            out.append(
                f"| {name} | {d['correct']} | {d['incorrect']} | {d['missing']} | {d['unexpected']} | "
                f"{_pct(d['accuracy'])} |"
            )
        out.append("\n### Every difference from ground truth\n")
        if not s["problems"]:
            out.append("None.")
        else:
            out.append("| Document | Where | Field | Expected | Extracted | Outcome |\n|---|---|---|---|---|---|")
            for p in s["problems"]:
                out.append(
                    f"| `{p['case']}` | {p['where']} | {p['field']} | {p['expected']} | {p['actual']} | "
                    f"{p['outcome']} |"
                )
        out.append("")
    return "\n".join(out)


def write_reports(results: dict[str, dict[str, Any]], header: dict[str, Any], out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    prefix = "SIMULATED_" if header["simulated"] else ""
    name = f"{prefix}{stamp}_{header['dataset']}_{'_vs_'.join(results)}"
    md_path = out_dir / f"{name}.md"
    md_path.write_text(render_markdown(results, header), encoding="utf-8")
    (out_dir / f"{name}.json").write_text(
        json.dumps({"header": header, "results": results}, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    return md_path


# --- Commands --------------------------------------------------------------------------


def _models(arg: str | None, settings: Settings) -> list[str]:
    return [m.strip() for m in arg.split(",") if m.strip()] if arg else [settings.llm_model]


def _check_gemini(settings: Settings, model: str) -> int:
    """0 = available, 1 = model problem, 2 = key / network problem."""
    assert settings.gemini_api_key is not None
    client = genai.Client(
        api_key=settings.gemini_api_key.get_secret_value(), http_options=genai_types.HttpOptions(timeout=30_000)
    )
    try:
        info = client.models.get(model=model)
    except genai_errors.APIError as exc:
        if exc.code in (401, 403) or "API key not valid" in str(exc.message or ""):
            print(f"FAIL  the Gemini API key was rejected (HTTP {exc.code}). Check GEMINI_API_KEY.")
            return 2
        if exc.code == 404:
            print(f"FAIL  {model}: not found or not available to this key (404).")
            return 1
        print(f"FAIL  {model}: HTTP {exc.code} {exc.status}")
        return 1
    except NETWORK_ERRORS as exc:
        print(f"FAIL  cannot reach the Gemini API: {type(exc).__name__}")
        return 2
    limits = f"input {info.input_token_limit:,} / output {info.output_token_limit:,} tokens"
    print(f"OK    {model}: available to this API key ({info.display_name}; {limits})")
    return 0


def _check_anthropic(settings: Settings, model: str) -> int:
    assert settings.anthropic_api_key is not None
    client = anthropic.Anthropic(api_key=settings.anthropic_api_key.get_secret_value(), timeout=30, max_retries=1)
    try:
        info = client.models.retrieve(model)
    except anthropic.AuthenticationError:
        print("FAIL  the Anthropic API key was rejected (401). Check ANTHROPIC_API_KEY.")
        return 2
    except anthropic.PermissionDeniedError:
        print(f"FAIL  {model}: this key has no permission to use the model (403).")
        return 1
    except anthropic.NotFoundError:
        print(f"FAIL  {model}: not found or not available to this account (404).")
        return 1
    except anthropic.APIConnectionError as exc:
        print(f"FAIL  cannot reach the Anthropic API: {type(exc).__name__}")
        return 2
    print(f"OK    {model}: available to this API key ({info.display_name})")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    base = build_settings(demo=False, model=None, effort=None)
    worst = 0
    for model in _models(args.models, base):
        settings = build_settings(demo=False, model=model, effort=None)
        if settings.provider_api_key is None:
            print(f"FAIL  {model}: {settings.api_key_env_name} is not set.\n\n{MISSING_KEY_HELP}")
            return 2
        check = _check_gemini if settings.llm_provider == "gemini" else _check_anthropic
        worst = max(worst, check(settings, model))
        if worst == 2:
            return 2
    return worst


def cmd_smoke(args: argparse.Namespace) -> int:
    try:
        settings = build_settings(demo=args.demo, model=args.model, effort=args.effort)
        repo = DatasetRepository(settings.fixtures_dir)
        case = repo.load_case(args.case)
        print(
            ("SIMULATED (DEMO fixtures) - NOT A LIVE RESULT\n" if args.demo else "")
            + f"Smoke test: {case.filename} with {settings.llm_model if not args.demo else 'demo fixtures'}"
        )
        run = run_cases(settings, [case], prompt_snapshot(args.prompt), 1)[0]
    except ConfigurationError as exc:
        print(f"{exc.message}\n\n{MISSING_KEY_HELP}")
        return 2
    analysis, meta = run.analysis, run.analysis.metadata()
    if analysis.extraction is None:
        print(f"FAILED: {analysis.error_code}: {analysis.error_message}")
        return 1
    print(
        f"\nSchema validation: PASSED (strict Pydantic ExtractedDocument; {len(analysis.extraction.line_items)} lines)"
    )
    print(f"Served model: {meta['model']} · request id {meta['request_id']} · simulated={meta['simulated']}")
    print(
        f"Tokens: {meta['input_tokens']} in / {meta['output_tokens']} out"
        f" · cache read {meta['cache_read_input_tokens']} · estimated cost ${meta['estimated_cost_usd']}"
    )
    print(f"Latency: model {_seconds(meta['llm_duration_ms'])} · pipeline {_seconds(meta['duration_ms'])}")
    print(f"Pipeline status: {analysis.status.value}")
    print("\nDocument fields (expected -> extracted):")
    for f in run.evaluation.document_fields:
        mark = "ok " if f.outcome == "correct" else "!! "
        print(f"  {mark}{f.field:<22} {f.expected!s:<28} -> {f.actual!s}  [{f.outcome}]")
    m = run.evaluation.metrics()
    print(
        f"\nLines matched {m['matched_lines']}/{m['expected_lines']} · line field accuracy "
        f"{_pct(m['line_fields']['accuracy'])} · overall {_pct(m['overall']['accuracy'])}"
    )
    for issue in analysis.report.to_list() if analysis.report else []:
        print(f"  validation {issue['severity']}: {issue['code']} - {issue['message']}")
    classification_ok = run.evaluation.classification_correct
    return 0 if classification_ok else 1


def cmd_run(args: argparse.Namespace) -> int:
    base = build_settings(demo=args.demo, model=None, effort=args.effort)
    repo = DatasetRepository(base.fixtures_dir)
    case_ids = [c.strip() for c in args.cases.split(",")] if args.cases else repo.get(args.dataset).case_ids
    cases = [repo.load_case(cid) for cid in case_ids]
    prompt = prompt_snapshot(args.prompt)
    models = ["simulated"] if args.demo else _models(args.models, base)
    header = {
        "simulated": args.demo,
        "started_at": datetime.now(UTC).strftime("%Y-%m-%d %H:%M"),
        "prompt": prompt.label,
        "dataset": "custom" if args.cases else args.dataset,
        "cases": len(cases),
        "effort": base.llm_effort,
        "media_resolution": base.gemini_media_resolution,
        "concurrency": args.concurrency,
    }
    results: dict[str, dict[str, Any]] = {}
    for model in models:
        print(
            ("SIMULATED (DEMO fixtures)" if args.demo else f"LIVE {model}") + f" · {prompt.label} · {len(cases)} docs"
        )
        try:
            settings = build_settings(demo=args.demo, model=None if args.demo else model, effort=args.effort)
            started = time.perf_counter()
            runs = run_cases(settings, cases, prompt, args.concurrency)
        except ConfigurationError as exc:
            print(f"{exc.message}\n\n{MISSING_KEY_HELP}")
            return 2
        results[model] = summarise(runs)
        results[model]["wall_seconds"] = round(time.perf_counter() - started, 1)
    # Live reports go to docs/ in a repository checkout; inside the Docker image (no docs/) they go to the
    # data volume:  docker compose cp backend:/app/data/evaluations ./docs/live_evaluation
    live_out = LIVE_OUT if LIVE_OUT.parent.is_dir() else base.data_dir / "evaluations"
    out_dir = Path(args.out) if args.out else (base.data_dir / "evaluations" if args.demo else live_out)
    path = write_reports(results, header, out_dir)
    print()
    for model, summary in results.items():
        print(f"== {model}")
        for label, value in headline_rows(summary):
            print(f"  {label:<48} {value}")
    print(f"\nReport: {path}")
    return 0


def _utf8_output() -> None:
    # Windows pipes and redirects default to cp1252, which cannot encode Hebrew.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper) and stream.encoding.lower().replace("-", "") != "utf8":
            stream.reconfigure(encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    _utf8_output()
    parser = argparse.ArgumentParser(prog="python -m app.tools.live_evaluation", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="verify the API key and that the model(s) are available")
    check.add_argument("--models", help="comma-separated model ids (default: LLM_MODEL)")

    smoke = sub.add_parser("smoke", help="one real Hebrew invoice through the full analysis pipeline")
    smoke.add_argument("--case", default=SMOKE_CASE)
    smoke.add_argument("--model")

    run = sub.add_parser("run", help="score a dataset; several --models are compared side by side")
    run.add_argument("--models", help="comma-separated model ids (default: LLM_MODEL)")
    run.add_argument(
        "--dataset", default="all", help="all | development | holdout (fixtures/ground_truth/datasets.json)"
    )
    run.add_argument("--cases", help="comma-separated case ids instead of a dataset")
    run.add_argument("--concurrency", type=int, default=2)
    run.add_argument("--out", help="output directory (default: docs/live_evaluation, or data/evaluations for --demo)")

    for p in (smoke, run):
        p.add_argument("--prompt", choices=sorted(PROMPTS), default="v1")
        p.add_argument("--effort", choices=["low", "medium", "high", "xhigh", "max"])
        p.add_argument("--demo", action="store_true", help="DEMO fixture provider - output stamped SIMULATED")

    args = parser.parse_args(argv)
    return {"check": cmd_check, "smoke": cmd_smoke, "run": cmd_run}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
