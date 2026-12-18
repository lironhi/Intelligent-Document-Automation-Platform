"""Prompt versioning: drafts are separate from the active production version; activation is explicit."""

from __future__ import annotations

import hashlib

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import utcnow
from app.core.errors import AppError, ConflictError, NotFoundError
from app.models import Prompt, PromptActivation, PromptVersion
from app.services.extraction.engine import PromptSnapshot
from app.services.prompts.defaults import PROMPT_DESCRIPTION, PROMPT_KEY, PROMPT_NAME, SEED_VERSIONS

MAX_PROMPT_CHARS = 20_000
CRLF = chr(13) + chr(10)
LF = chr(10)


def _normalise(content: str) -> str:
    return content.replace(CRLF, LF).strip()


def _sha(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def seed_default_prompts(session: Session) -> None:
    if session.scalar(select(Prompt).where(Prompt.key == PROMPT_KEY)) is not None:
        return
    prompt = Prompt(key=PROMPT_KEY, name=PROMPT_NAME, description=PROMPT_DESCRIPTION)
    session.add(prompt)
    session.flush()
    for number, seed in enumerate(SEED_VERSIONS, start=1):
        content = _normalise(seed["content"])
        version = PromptVersion(
            prompt_id=prompt.id,
            version_number=number,
            content=content,
            change_note=seed["change_note"],
            status=seed["status"],
            content_sha256=_sha(content),
            created_by="system (seed)",
            activated_at=utcnow() if seed["status"] == "active" else None,
        )
        session.add(version)
        session.flush()
        if seed["status"] == "active":
            session.add(PromptActivation(prompt_id=prompt.id, version_id=version.id, action="activate"))


def list_prompts(session: Session) -> list[Prompt]:
    return list(session.scalars(select(Prompt).order_by(Prompt.id)))


def get_prompt(session: Session, prompt_id: int) -> Prompt:
    prompt = session.get(Prompt, prompt_id)
    if prompt is None:
        raise NotFoundError("Prompt not found.")
    return prompt


def get_version(session: Session, version_id: int) -> PromptVersion:
    version = session.get(PromptVersion, version_id)
    if version is None:
        raise NotFoundError("Prompt version not found.")
    return version


def active_version(session: Session, prompt_id: int) -> PromptVersion | None:
    return session.scalar(
        select(PromptVersion).where(PromptVersion.prompt_id == prompt_id, PromptVersion.status == "active")
    )


def create_version(
    session: Session, prompt_id: int, *, content: str, change_note: str | None, created_by: str | None
) -> PromptVersion:
    prompt = get_prompt(session, prompt_id)
    content = _normalise(content)
    if len(content) < 20:
        raise AppError("The prompt text is too short to be a useful instruction.", code="prompt_too_short")
    if len(content) > MAX_PROMPT_CHARS:
        raise AppError(f"The prompt is longer than {MAX_PROMPT_CHARS} characters.", code="prompt_too_long")
    digest = _sha(content)
    existing = session.scalar(
        select(PromptVersion).where(PromptVersion.prompt_id == prompt.id, PromptVersion.content_sha256 == digest)
    )
    if existing is not None:
        raise ConflictError(
            f"This text is identical to version {existing.version_number}; no new version was created.",
            code="prompt_unchanged",
            details={"version_id": existing.id},
        )
    next_number = (
        session.scalar(select(func.max(PromptVersion.version_number)).where(PromptVersion.prompt_id == prompt.id)) or 0
    ) + 1
    version = PromptVersion(
        prompt_id=prompt.id,
        version_number=next_number,
        content=content,
        change_note=(change_note or "").strip()[:1000] or None,
        status="draft",
        content_sha256=digest,
        created_by=(created_by or "").strip()[:128] or None,
    )
    session.add(version)
    session.flush()
    return version


def activate_version(session: Session, version_id: int) -> PromptVersion:
    version = get_version(session, version_id)
    if version.status == "active":
        return version
    current = active_version(session, version.prompt_id)
    action = "activate"
    if current is not None:
        current.status = "archived"
        if version.version_number < current.version_number:
            action = "rollback"
    version.status = "active"
    version.activated_at = utcnow()
    session.add(
        PromptActivation(
            prompt_id=version.prompt_id,
            version_id=version.id,
            previous_version_id=current.id if current else None,
            action=action,
        )
    )
    session.flush()
    return version


def activation_history(session: Session, prompt_id: int) -> list[PromptActivation]:
    return list(
        session.scalars(
            select(PromptActivation).where(PromptActivation.prompt_id == prompt_id).order_by(PromptActivation.id.desc())
        )
    )


def snapshot_of(version: PromptVersion) -> PromptSnapshot:
    return PromptSnapshot(
        version_id=version.id,
        prompt_key=version.prompt.key,
        version_number=version.version_number,
        content=version.content,
    )


def resolve_snapshot(session: Session, version_id: int | None = None) -> PromptSnapshot:
    """Return the requested version, or the active version of the extraction prompt."""
    if version_id is not None:
        return snapshot_of(get_version(session, version_id))
    prompt = session.scalar(select(Prompt).where(Prompt.key == PROMPT_KEY))
    if prompt is None:
        raise NotFoundError("The extraction prompt has not been initialised.")
    version = active_version(session, prompt.id)
    if version is None:
        raise ConflictError("No prompt version is active. Activate a version in Prompt Management.")
    return snapshot_of(version)
