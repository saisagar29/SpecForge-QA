"""Canonical JSON report output."""

from __future__ import annotations

import json
from pathlib import Path

from .models import Report


def write_report(report: Report, path: str | Path) -> str:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report.model_dump(mode="json"), indent=2, sort_keys=True), encoding="utf-8")
    return target.as_posix()


def load_report(path: str | Path) -> Report:
    return Report.model_validate(json.loads(Path(path).read_text(encoding="utf-8")))
