"""Pydantic models shared by the spec parser."""

from __future__ import annotations

import hashlib
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Severity = Literal["critical", "high", "medium", "low"]
SourceKind = Literal["markdown", "openapi", "json-schema"]


def sha256_text(text: str) -> str:
    """Stable content hash used for spec diffing and cache keys."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class RequestSpec(BaseModel):
    """Concrete request description extracted from a spec clause."""

    model_config = ConfigDict(frozen=True)

    method: str = "GET"
    path: str = "/health"
    expect_status: int = 200
    headers: dict[str, str] = Field(default_factory=dict)
    payload: dict[str, Any] = Field(default_factory=dict)


class Requirement(BaseModel):
    """A single, independently testable specification clause."""

    model_config = ConfigDict(frozen=True)

    clause_id: str
    title: str
    body: str
    source_file: str
    source_kind: SourceKind
    severity: Severity = "medium"
    tags: tuple[str, ...] = ()
    depends_on: tuple[str, ...] = ()
    request: RequestSpec | None = None
    line: int = 0
    content_hash: str = ""

    @property
    def tag_set(self) -> frozenset[str]:
        return frozenset(self.tags)


class SpecSnapshot(BaseModel):
    """Immutable baseline of all ingested requirements."""

    root: str = "specs"
    requirements: dict[str, Requirement] = Field(default_factory=dict)
    files: dict[str, str] = Field(default_factory=dict)

    @property
    def signature(self) -> str:
        joined = "|".join(f"{key}:{value.content_hash}" for key, value in sorted(self.requirements.items()))
        return sha256_text(joined)

    def subset(self, clause_ids: frozenset[str] | set[str]) -> SpecSnapshot:
        return SpecSnapshot(
            root=self.root,
            requirements={key: value for key, value in self.requirements.items() if key in clause_ids},
            files=dict(self.files),
        )


class SpecDiff(BaseModel):
    """Delta between a base and head snapshot, including transitive impact."""

    base_signature: str = ""
    head_signature: str = ""
    added: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()
    changed: tuple[str, ...] = ()
    impacted: tuple[str, ...] = ()

    @property
    def has_changes(self) -> bool:
        return bool(self.added or self.removed or self.changed)


class TraceEntry(BaseModel):
    clause_id: str
    title: str
    source_file: str
    line: int = 0
    severity: Severity
    tags: tuple[str, ...] = ()
    scenarios: list[str] = Field(default_factory=list)
    tests: list[str] = Field(default_factory=list)
    status: Literal["not_run", "passed", "failed", "error", "skipped"] = "not_run"


class RTM(BaseModel):
    """Requirement Traceability Matrix."""

    entries: list[TraceEntry] = Field(default_factory=list)

    @property
    def covered(self) -> int:
        return sum(1 for entry in self.entries if entry.scenarios)

    @property
    def passed(self) -> int:
        return sum(1 for entry in self.entries if entry.status == "passed")
