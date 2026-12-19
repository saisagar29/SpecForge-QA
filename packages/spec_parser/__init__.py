"""Specification ingestion, diffing and traceability."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .markdown import parse_markdown
from .models import SpecSnapshot, sha256_text
from .openapi import parse_json_document, parse_openapi

__all__ = ["SpecSnapshot", "build_snapshot", "sha256_text"]


def build_snapshot(files: Mapping[str, str], root: str = "specs") -> SpecSnapshot:
    """Build a snapshot from a mapping of POSIX-style relative paths to text.

    Only ``specs/`` files are ingested so unrelated repository content cannot
    influence the requirement baseline.
    """
    requirements: dict[str, Any] = {}
    hashes: dict[str, str] = {}

    for relpath, text in sorted(files.items()):
        normalized = relpath.replace("\\", "/")
        if not normalized.startswith(f"{root}/"):
            continue
        if normalized.startswith(f"{root}/."):
            continue
        hashes[normalized] = sha256_text(text)
        parsed: list[Any] = []
        if normalized.endswith(".md"):
            parsed = parse_markdown(text, normalized)
        elif normalized.endswith(".json"):
            data = _load_json(text)
            if data is not None:
                if "openapi" in data or "swagger" in data:
                    parsed = parse_openapi(data, normalized)
                else:
                    parsed = parse_json_document(data, normalized)
        for requirement in parsed:
            if requirement.clause_id in requirements:
                raise ValueError(f"duplicate clause id: {requirement.clause_id}")
            requirements[requirement.clause_id] = requirement

    snapshot = SpecSnapshot(root=root, requirements=requirements, files=hashes)
    return snapshot


def _load_json(text: str) -> dict[str, Any] | None:
    import json

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None
