"""Scenario synthesis models."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ScenarioKind = Literal["happy", "functional", "contract", "edge", "state", "sla", "load"]
AssertionOp = Literal["eq", "neq", "gte", "lte", "exists", "contains", "endswith", "is_true"]


class Assertion(BaseModel):
    """A body assertion expressed as a dotted JSON path."""

    model_config = ConfigDict(frozen=True)

    path: str
    op: AssertionOp = "eq"
    value: Any = None
    description: str = ""


class Scenario(BaseModel):
    id: str = ""
    clause_id: str
    kind: ScenarioKind
    title: str
    description: str = ""
    tags: tuple[str, ...] = ()
    method: str = "GET"
    path: str = "/health"
    expect_status: int = 200
    headers: dict[str, str] = Field(default_factory=dict)
    payload: dict[str, Any] = Field(default_factory=dict)
    assertions: list[Assertion] = Field(default_factory=list)
    generator: Literal["deterministic", "llm"] = "deterministic"

    @property
    def tag_set(self) -> frozenset[str]:
        return frozenset(self.tags)

    def signature(self) -> str:
        import json

        material = [
            self.method,
            self.path,
            str(self.expect_status),
            json.dumps(self.payload, sort_keys=True, default=str),
        ]
        return "|".join(material)


class TestPlan(BaseModel):
    scenarios: list[Scenario] = Field(default_factory=list)
    profiles: tuple[str, ...] = ("smoke", "load", "spike", "soak")
    snapshot_signature: str = ""
    generated_at: str = ""

    def for_mode(self, mode: str) -> TestPlan:
        if mode == "smoke":
            scenarios = [s for s in self.scenarios if s.kind in {"happy", "functional"}]
        elif mode == "edge":
            scenarios = [s for s in self.scenarios if s.kind in {"edge", "state", "sla"}]
        else:
            scenarios = list(self.scenarios)
        return self.model_copy(update={"scenarios": scenarios})

    def for_clauses(self, clause_ids: frozenset[str] | set[str]) -> TestPlan:
        return self.model_copy(update={"scenarios": [s for s in self.scenarios if s.clause_id in clause_ids]})
