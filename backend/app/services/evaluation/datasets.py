"""Reference datasets: documents + manually defined ground truth stored as JSON under fixtures/."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.errors import NotFoundError


@dataclass(frozen=True)
class ReferenceCase:
    case_id: str
    file_path: Path
    filename: str
    description: str
    expected: dict[str, Any]


@dataclass(frozen=True)
class Dataset:
    key: str
    name: str
    description: str
    case_ids: list[str]


class DatasetRepository:
    def __init__(self, fixtures_dir: Path):
        self.root = fixtures_dir.resolve()
        self.truth_dir = self.root / "ground_truth"

    def _manifest(self) -> dict[str, Any]:
        path = self.truth_dir / "datasets.json"
        if not path.exists():
            return {"datasets": []}
        return json.loads(path.read_text(encoding="utf-8"))

    def list(self) -> list[Dataset]:
        return [
            Dataset(d["key"], d["name"], d.get("description", ""), list(d["cases"]))
            for d in self._manifest()["datasets"]
        ]

    def get(self, key: str) -> Dataset:
        for dataset in self.list():
            if dataset.key == key:
                return dataset
        raise NotFoundError(f"Dataset '{key}' not found.")

    def load_case(self, case_id: str) -> ReferenceCase:
        path = (self.truth_dir / f"{case_id}.json").resolve()
        if not path.is_relative_to(self.truth_dir) or not path.exists():
            raise NotFoundError(f"Ground truth for case '{case_id}' not found.")
        data = json.loads(path.read_text(encoding="utf-8"))
        file_path = (self.root / data["file"]).resolve()
        if not file_path.is_relative_to(self.root) or not file_path.exists():
            raise NotFoundError(f"Reference document for case '{case_id}' not found.")
        return ReferenceCase(
            case_id=case_id,
            file_path=file_path,
            filename=file_path.name,
            description=data.get("description", ""),
            expected=data["expected"],
        )
