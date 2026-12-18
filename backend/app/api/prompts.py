from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.api.schemas import ERROR_RESPONSES, ActivationOut, PromptOut, PromptVersionIn, PromptVersionOut
from app.models import DocumentRecord, PromptVersion
from app.services.extraction.prompting import GUARDRAIL
from app.services.extraction.schema import DOCUMENT_FIELDS, LINE_FIELDS
from app.services.prompts import service

router = APIRouter(prefix="/api/prompts", tags=["prompts"], responses=ERROR_RESPONSES)


def _usage(session: Session) -> dict[int, int]:
    rows = session.execute(
        select(DocumentRecord.prompt_version_id, func.count()).group_by(DocumentRecord.prompt_version_id)
    )
    return {version_id: count for version_id, count in rows if version_id is not None}


def _version_out(version: PromptVersion, usage: dict[int, int]) -> PromptVersionOut:
    return PromptVersionOut(
        id=version.id,
        prompt_id=version.prompt_id,
        version_number=version.version_number,
        content=version.content,
        change_note=version.change_note,
        status=version.status,
        created_by=version.created_by,
        created_at=version.created_at,
        activated_at=version.activated_at,
        documents_processed=usage.get(version.id, 0),
    )


@router.get("", response_model=list[PromptOut], summary="Extraction prompts with their active version")
def list_prompts(session: Session = Depends(get_session)) -> list[PromptOut]:
    usage = _usage(session)
    out = []
    for prompt in service.list_prompts(session):
        active = service.active_version(session, prompt.id)
        out.append(
            PromptOut(
                id=prompt.id,
                key=prompt.key,
                name=prompt.name,
                description=prompt.description,
                active_version=_version_out(active, usage) if active else None,
                version_count=len(prompt.versions),
                draft_count=sum(1 for v in prompt.versions if v.status == "draft"),
            )
        )
    return out


@router.get("/guardrail", summary="Code-owned guardrail and schema that prompt edits cannot change")
def guardrail() -> dict[str, object]:
    return {"guardrail": GUARDRAIL, "document_fields": DOCUMENT_FIELDS, "line_fields": LINE_FIELDS}


@router.get("/{prompt_id}/versions", response_model=list[PromptVersionOut], summary="Version history (newest first)")
def list_versions(prompt_id: int, session: Session = Depends(get_session)) -> list[PromptVersionOut]:
    prompt = service.get_prompt(session, prompt_id)
    usage = _usage(session)
    return [_version_out(v, usage) for v in sorted(prompt.versions, key=lambda v: -v.version_number)]


@router.post(
    "/{prompt_id}/versions",
    response_model=PromptVersionOut,
    status_code=status.HTTP_201_CREATED,
    summary="Save an edited prompt as a new DRAFT version (does not activate it)",
)
def create_version(prompt_id: int, body: PromptVersionIn, session: Session = Depends(get_session)) -> PromptVersionOut:
    version = service.create_version(
        session, prompt_id, content=body.content, change_note=body.change_note, created_by=body.created_by
    )
    return _version_out(version, {})


@router.post(
    "/versions/{version_id}/activate",
    response_model=PromptVersionOut,
    summary="Activate a version for production (also used to roll back to an earlier version)",
)
def activate_version(version_id: int, session: Session = Depends(get_session)) -> PromptVersionOut:
    version = service.activate_version(session, version_id)
    return _version_out(version, _usage(session))


@router.get("/{prompt_id}/activations", response_model=list[ActivationOut], summary="Activation / rollback audit trail")
def activations(prompt_id: int, session: Session = Depends(get_session)) -> list[ActivationOut]:
    service.get_prompt(session, prompt_id)
    numbers = {
        v.id: v.version_number
        for v in session.scalars(select(PromptVersion).where(PromptVersion.prompt_id == prompt_id))
    }
    return [
        ActivationOut(
            id=a.id,
            version_id=a.version_id,
            version_number=numbers.get(a.version_id),
            previous_version_number=numbers.get(a.previous_version_id) if a.previous_version_id else None,
            action=a.action,
            created_at=a.created_at,
        )
        for a in service.activation_history(session, prompt_id)
    ]
