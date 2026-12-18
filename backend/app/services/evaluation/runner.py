"""Regression runs: execute the normal pipeline over a reference dataset and score it.

Runs never touch production data: they call the analyzer directly (no duplicate checks, no Excel,
no production document records). Results are persisted to SQLite for comparison over time.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import session_scope, utcnow
from app.core.errors import AppError
from app.models import RegressionCaseResult, RegressionRun
from app.services.evaluation.datasets import DatasetRepository
from app.services.evaluation.metrics import CaseEvaluation, aggregate, evaluate_case
from app.services.pipeline import DocumentAnalyzer
from app.services.prompts.service import resolve_snapshot

logger = logging.getLogger(__name__)

REGRESSION_THRESHOLD = 0.01  # a drop of more than one percentage point is flagged
COMPARED_METRICS = [
    ("overall", "accuracy"),
    ("document_fields", "accuracy"),
    ("line_fields", "accuracy"),
    ("monetary", "accuracy"),
    ("classification_accuracy", None),
    ("supplier_accuracy", None),
    ("document_number_accuracy", None),
    ("date_accuracy", None),
    ("line_f1", None),
]


def _metric(metrics: dict[str, Any], key: str, sub: str | None) -> float | None:
    value = metrics.get(key)
    if sub is not None:
        value = value.get(sub) if isinstance(value, dict) else None
    return value


class RegressionRunner:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        analyzer: DocumentAnalyzer,
        datasets: DatasetRepository,
        *,
        provider_name: str,
        model: str,
        mode: str,
        concurrency: int,
    ):
        self.session_factory = session_factory
        self.analyzer = analyzer
        self.datasets = datasets
        self.provider_name = provider_name
        self.model = model
        self.mode = mode
        self.concurrency = concurrency

    def start(
        self, prompt_version_id: int, dataset_key: str, submit: Callable[[Callable[[], Any]], Any] | None = None
    ) -> int:
        dataset = self.datasets.get(dataset_key)
        with session_scope(self.session_factory) as session:
            resolve_snapshot(session, prompt_version_id)  # validates the version exists
            run = RegressionRun(
                prompt_version_id=prompt_version_id,
                dataset_key=dataset.key,
                status="RUNNING",
                mode=self.mode,
                provider=self.provider_name,
                model=self.model,
                total_cases=len(dataset.case_ids),
            )
            session.add(run)
            session.flush()
            run_id = run.id
        job = lambda: self.execute(run_id)  # noqa: E731
        if submit is None:
            job()
        else:
            submit(job)
        return run_id

    def execute(self, run_id: int) -> None:
        try:
            self._execute(run_id)
        except Exception as exc:
            logger.exception("Regression run %s failed", run_id)
            with session_scope(self.session_factory) as session:
                run = session.get(RegressionRun, run_id)
                if run is not None:
                    run.status = "FAILED"
                    run.error_message = (
                        exc.message if isinstance(exc, AppError) else f"Internal error: {type(exc).__name__}"
                    )
                    run.finished_at = utcnow()

    def _execute(self, run_id: int) -> None:
        with session_scope(self.session_factory) as session:
            run = session.get(RegressionRun, run_id)
            assert run is not None
            prompt = resolve_snapshot(session, run.prompt_version_id)
            dataset = self.datasets.get(run.dataset_key)

        def run_case(case_id: str) -> CaseEvaluation:
            case = self.datasets.load_case(case_id)
            analysis = self.analyzer.analyze(case.file_path.read_bytes(), case.filename, prompt)
            extracted = analysis.extraction.to_json_dict() if analysis.extraction else None
            evaluation = evaluate_case(case.expected, extracted)
            meta = analysis.metadata()
            with session_scope(self.session_factory) as session:
                session.add(
                    RegressionCaseResult(
                        run_id=run_id,
                        case_id=case_id,
                        filename=case.filename,
                        pipeline_status=analysis.status.value,
                        metrics_json=json.dumps(evaluation.metrics(), ensure_ascii=False),
                        comparison_json=json.dumps(evaluation.comparison(), ensure_ascii=False, default=str),
                        extraction_json=json.dumps(extracted, ensure_ascii=False, default=str) if extracted else None,
                        issues_json=json.dumps(analysis.report.to_list(), ensure_ascii=False)
                        if analysis.report
                        else None,
                        error_message=analysis.error_message,
                        duration_ms=meta["duration_ms"],
                        input_tokens=meta["input_tokens"],
                        output_tokens=meta["output_tokens"],
                    )
                )
                run_row = session.get(RegressionRun, run_id)
                assert run_row is not None
                run_row.completed_cases += 1
            return evaluation

        with ThreadPoolExecutor(max_workers=self.concurrency, thread_name_prefix="regression-case") as pool:
            evaluations = list(pool.map(run_case, dataset.case_ids))

        with session_scope(self.session_factory) as session:
            run = session.get(RegressionRun, run_id)
            assert run is not None
            run.metrics_json = json.dumps(aggregate(evaluations), ensure_ascii=False)
            run.status = "COMPLETED"
            run.finished_at = utcnow()


def find_baseline(session: Session, run: RegressionRun, active_version_id: int | None) -> RegressionRun | None:
    """Most recent completed run of the *active* prompt version on the same dataset."""
    if active_version_id is None:
        return None
    return session.scalar(
        select(RegressionRun)
        .where(
            RegressionRun.dataset_key == run.dataset_key,
            RegressionRun.prompt_version_id == active_version_id,
            RegressionRun.status == "COMPLETED",
            RegressionRun.id != run.id,
        )
        .order_by(RegressionRun.id.desc())
        .limit(1)
    )


def compare_runs(base: RegressionRun, candidate: RegressionRun) -> dict[str, Any]:
    base_metrics = json.loads(base.metrics_json or "{}")
    cand_metrics = json.loads(candidate.metrics_json or "{}")
    deltas = []
    regressions = []
    for key, sub in COMPARED_METRICS:
        b, c = _metric(base_metrics, key, sub), _metric(cand_metrics, key, sub)
        delta = round(c - b, 4) if b is not None and c is not None else None
        name = f"{key}.{sub}" if sub else key
        deltas.append({"metric": name, "baseline": b, "candidate": c, "delta": delta})
        if delta is not None and delta < -REGRESSION_THRESHOLD:
            regressions.append(name)

    base_cases = {r.case_id: json.loads(r.metrics_json or "{}") for r in base.results}
    cases = []
    for result in candidate.results:
        before = base_cases.get(result.case_id)
        after = json.loads(result.metrics_json or "{}")
        b = before["overall"]["accuracy"] if before else None
        c = after.get("overall", {}).get("accuracy")
        delta = round(c - b, 4) if b is not None and c is not None else None
        cases.append({"case_id": result.case_id, "baseline": b, "candidate": c, "delta": delta})
        if delta is not None and delta < -REGRESSION_THRESHOLD:
            regressions.append(f"case:{result.case_id}")
    return {
        "baseline_run_id": base.id,
        "candidate_run_id": candidate.id,
        "same_dataset": base.dataset_key == candidate.dataset_key,
        "metrics": deltas,
        "cases": cases,
        "regressions": regressions,
        "verdict": "worse"
        if regressions
        else ("better" if any((d["delta"] or 0) > REGRESSION_THRESHOLD for d in deltas) else "same"),
    }
