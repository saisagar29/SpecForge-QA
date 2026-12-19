"""Requirement Traceability Matrix construction."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from ..runners.models import PytestResults
from ..scenario_gen.models import TestPlan
from .models import RTM, SpecSnapshot, TraceEntry


def build_rtm(snapshot: SpecSnapshot, plan: TestPlan, results: PytestResults | None = None) -> RTM:
    scenarios_by_clause: dict[str, list[str]] = defaultdict(list)
    for scenario in plan.scenarios:
        scenarios_by_clause[scenario.clause_id].append(scenario.id)

    tests_by_clause: dict[str, list[str]] = defaultdict(list)
    outcome_by_clause: dict[str, str] = {}
    if results is not None:
        for case in results.tests:
            clause = case.clause_id
            if not clause:
                continue
            tests_by_clause[clause].append(case.nodeid)
            if case.outcome in {"failed", "error"}:
                outcome_by_clause[clause] = "failed"
            elif case.outcome == "passed" and clause not in outcome_by_clause:
                outcome_by_clause[clause] = "passed"

    entries: list[TraceEntry] = []
    for clause_id, requirement in sorted(snapshot.requirements.items()):
        status = outcome_by_clause.get(clause_id, "not_run")
        entries.append(
            TraceEntry(
                clause_id=clause_id,
                title=requirement.title,
                source_file=requirement.source_file,
                line=requirement.line,
                severity=requirement.severity,
                tags=requirement.tags,
                scenarios=sorted(scenarios_by_clause.get(clause_id, [])),
                tests=sorted(tests_by_clause.get(clause_id, [])),
                status=status,  # type: ignore[arg-type]
            )
        )
    return RTM(entries=entries)


def rtm_to_dict(rtm: RTM) -> dict[str, Any]:
    return rtm.model_dump(mode="json")
