from __future__ import annotations

import json
import re
from typing import Any

from fastapi import APIRouter, Depends, Query, Response, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_ctx, get_session
from app.api.schemas import ERROR_RESPONSES, DatasetOut, RegressionRunDetailOut, RegressionRunIn, RegressionRunOut
from app.context import AppContext
from app.core.errors import AppError, NotFoundError
from app.models import Prompt, PromptVersion, RegressionRun
from app.services.evaluation.runner import compare_runs, find_baseline
from app.services.prompts.defaults import PROMPT_KEY
from app.services.prompts.service import active_version

router = APIRouter(prefix="/api/regression", tags=["regression"], responses=ERROR_RESPONSES)


def _run_out(run: RegressionRun, versions: dict[int, PromptVersion]) -> dict[str, Any]:
    version = versions.get(run.prompt_version_id)
    return {
        "id": run.id,
        "prompt_version_id": run.prompt_version_id,
        "prompt_version_number": version.version_number if version else None,
        "prompt_status": version.status if version else None,
        "dataset_key": run.dataset_key,
        "status": run.status,
        "mode": run.mode,
        "provider": run.provider,
        "model": run.model,
        "total_cases": run.total_cases,
        "completed_cases": run.completed_cases,
        "metrics": json.loads(run.metrics_json) if run.metrics_json else None,
        "error_message": run.error_message,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
    }


def _versions(session: Session) -> dict[int, PromptVersion]:
    return {v.id: v for v in session.scalars(select(PromptVersion))}


def _active_version_id(session: Session) -> int | None:
    prompt = session.scalar(select(Prompt).where(Prompt.key == PROMPT_KEY))
    version = active_version(session, prompt.id) if prompt else None
    return version.id if version else None


@router.get("/datasets", response_model=list[DatasetOut], summary="Reference datasets with ground truth")
def list_datasets(ctx: AppContext = Depends(get_ctx)) -> list[DatasetOut]:
    out = []
    for dataset in ctx.datasets.list():
        cases = []
        for case_id in dataset.case_ids:
            try:
                case = ctx.datasets.load_case(case_id)
                cases.append(
                    {
                        "case_id": case_id,
                        "filename": case.filename,
                        "description": case.description,
                        "document_type": case.expected.get("document_type"),
                    }
                )
            except AppError:
                cases.append({"case_id": case_id, "filename": None, "description": "missing", "document_type": None})
        out.append(DatasetOut(key=dataset.key, name=dataset.name, description=dataset.description, cases=cases))
    return out


@router.post(
    "/runs",
    response_model=RegressionRunOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start a regression run (runs in the background unless wait=true)",
)
def start_run(
    body: RegressionRunIn,
    response: Response,
    wait: bool = Query(default=False),
    ctx: AppContext = Depends(get_ctx),
    session: Session = Depends(get_session),
) -> RegressionRunOut:
    run_id = ctx.regression.start(
        body.prompt_version_id, body.dataset_key, submit=None if wait else ctx.submit_regression_job
    )
    if wait:
        response.status_code = status.HTTP_201_CREATED
    session.expire_all()
    run = session.get(RegressionRun, run_id)
    assert run is not None
    return RegressionRunOut(**_run_out(run, _versions(session)))


@router.get("/runs", response_model=list[RegressionRunOut], summary="Regression run history")
def list_runs(
    limit: int = Query(default=50, ge=1, le=500), session: Session = Depends(get_session)
) -> list[RegressionRunOut]:
    versions = _versions(session)
    runs = session.scalars(select(RegressionRun).order_by(RegressionRun.id.desc()).limit(limit))
    return [RegressionRunOut(**_run_out(run, versions)) for run in runs]


@router.get(
    "/runs/{run_id}",
    response_model=RegressionRunDetailOut,
    summary="Run details, per-document results and baseline comparison",
)
def get_run(run_id: int, session: Session = Depends(get_session)) -> RegressionRunDetailOut:
    run = session.get(RegressionRun, run_id)
    if run is None:
        raise NotFoundError("Regression run not found.")
    versions = _versions(session)
    cases = [
        {
            "case_id": r.case_id,
            "filename": r.filename,
            "pipeline_status": r.pipeline_status,
            "metrics": json.loads(r.metrics_json) if r.metrics_json else None,
            "comparison": json.loads(r.comparison_json) if r.comparison_json else None,
            "extraction": json.loads(r.extraction_json) if r.extraction_json else None,
            "issues": json.loads(r.issues_json) if r.issues_json else [],
            "error_message": r.error_message,
            "duration_ms": r.duration_ms,
            "input_tokens": r.input_tokens,
            "output_tokens": r.output_tokens,
        }
        for r in run.results
    ]
    baseline = None
    if run.status == "COMPLETED":
        base = find_baseline(session, run, _active_version_id(session))
        if base is not None:
            baseline = compare_runs(base, run)
            baseline["baseline_prompt_version_number"] = versions[base.prompt_version_id].version_number
    return RegressionRunDetailOut(**_run_out(run, versions), cases=cases, baseline=baseline)


@router.get("/compare", summary="Compare two completed runs metric by metric and document by document")
def compare(base: int, candidate: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    base_run = session.get(RegressionRun, base)
    cand_run = session.get(RegressionRun, candidate)
    if base_run is None or cand_run is None:
        raise NotFoundError("Regression run not found.")
    if base_run.status != "COMPLETED" or cand_run.status != "COMPLETED":
        raise AppError("Both runs must be completed to compare them.", code="run_not_completed")
    return compare_runs(base_run, cand_run)


@router.get("/cases/{case_id}/file", summary="Original file of a reference document (for the Playground)")
def case_file(case_id: str, ctx: AppContext = Depends(get_ctx)) -> FileResponse:
    if not re.fullmatch(r"[a-z0-9_]{1,80}", case_id):
        raise NotFoundError("Reference document not found.")
    case = ctx.datasets.load_case(case_id)
    media = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg"}.get(case.file_path.suffix.lstrip("."))
    return FileResponse(
        case.file_path,
        media_type=media or "application/octet-stream",
        filename=case.filename,
        content_disposition_type="inline",
        headers={"X-Content-Type-Options": "nosniff"},
    )
