"""Unified report model."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from ..runners.models import GateEvaluation, RunResult, RunStatus
from ..spec_parser.models import RTM


class Failure(BaseModel):
    clause_id: str
    title: str
    source_file: str
    line: int = 0
    test: str = ""
    message: str = ""
    origin: str = "pytest"


class Report(BaseModel):
    run_id: str
    generated_at: str
    target_env: str
    mode: str
    profile: str
    spec_path: str
    spec_signature: str
    base_signature: str = ""
    diff: dict[str, Any] = Field(default_factory=dict)
    rtm: RTM
    runs: dict[str, RunResult] = Field(default_factory=dict)
    gates: GateEvaluation
    failures: list[Failure] = Field(default_factory=list)
    summary: dict[str, int] = Field(default_factory=dict)
    overall_status: RunStatus = "passed"
