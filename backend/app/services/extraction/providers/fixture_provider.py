"""DEMO mode provider: returns pre-authored responses for the bundled sample documents only.

Responses are looked up by the SHA-256 of the document bytes. Unknown documents are rejected —
this provider never fabricates an extraction for a file it does not know.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from app.core.errors import ProviderResponseError, UnknownFixtureDocumentError
from app.services.extraction.providers.base import ProviderRequest, ProviderResponse


class FixtureProvider:
    name = "demo-fixtures"
    model = "simulated"
    simulated = True

    def __init__(self, responses_dir: Path):
        self.responses_dir = responses_dir
        manifest_path = responses_dir / "manifest.json"
        self._by_sha: dict[str, str] = {}
        if manifest_path.exists():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self._by_sha = dict(manifest.get("by_sha256", {}))

    @property
    def known_documents(self) -> int:
        return len(self._by_sha)

    def describe(self) -> dict[str, Any]:
        return {
            "provider": self.name,
            "model": self.model,
            "simulated": True,
            "known_documents": self.known_documents,
        }

    def extract(self, request: ProviderRequest) -> ProviderResponse:
        started = time.perf_counter()
        case_id = self._by_sha.get(request.document_sha256)
        if case_id is None:
            raise UnknownFixtureDocumentError(
                "DEMO MODE only has simulated AI responses for the bundled sample documents. "
                "This file is not one of them, so no extraction was produced. "
                "Switch to LIVE MODE (APP_MODE=live with your own GEMINI_API_KEY) to process arbitrary documents."
            )
        path = (self.responses_dir / f"{case_id}.json").resolve()
        if not path.is_relative_to(self.responses_dir.resolve()) or not path.exists():
            raise ProviderResponseError(f"Demo fixture response for '{case_id}' is missing.")
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload.pop("_demo_note", None)
        return ProviderResponse(
            payload=payload,
            provider=self.name,
            model=self.model,
            simulated=True,
            duration_ms=int((time.perf_counter() - started) * 1000),
            notes=["Simulated AI response (DEMO MODE fixture) — not produced by a live model."],
        )
