"""Result models shared by runners and reporters."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

RunStatus = Literal["passed", "failed", "error", "skipped", "not_run"]


class PytestCase(BaseModel):
    nodeid: str
    clause_id: str = ""
    outcome: Literal["passed", "failed", "error", "skipped"] = "passed"
    duration_ms: float = 0.0
    message: str = ""


class PytestResults(BaseModel):
    tests: list[PytestCase] = Field(default_factory=list)
    exit_code: int = 0
    status: RunStatus = "not_run"
    stdout_tail: str = ""


class RunResult(BaseModel):
    name: str
    status: RunStatus
    command: str = ""
    exit_code: int = 0
    duration_ms: float = 0.0
    detail: str = ""
    artifacts: list[str] = Field(default_factory=list)
    cases: list[PytestCase] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.status in {"passed", "skipped", "not_run"}


class GateResult(BaseModel):
    metric: str
    actual: float
    limit: float
    comparison: Literal["max", "min"] = "max"
    unit: str = ""
    passed: bool = True

    def as_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


class GateEvaluation(BaseModel):
    gates: list[GateResult] = Field(default_factory=list)
    passed: bool = True

    @property
    def failures(self) -> list[GateResult]:
        return [gate for gate in self.gates if not gate.passed]
