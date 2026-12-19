from __future__ import annotations

from pathlib import Path

from packages.scenario_gen.llm import MockSynthesisProvider
from packages.scenario_gen.planner import build_plan
from packages.scenario_gen.pytest_gen import render_suites
from packages.spec_parser.github_source import LocalSpecSource

ROOT = Path(__file__).resolve().parents[1]


def test_plan_is_deterministic_and_traceable() -> None:
    snapshot = LocalSpecSource(ROOT / "specs").snapshot()
    first = build_plan(snapshot)
    second = build_plan(snapshot)
    assert [scenario.id for scenario in first.scenarios] == [scenario.id for scenario in second.scenarios]
    assert len({scenario.id for scenario in first.scenarios}) == len(first.scenarios)
    assert all(scenario.clause_id in snapshot.requirements for scenario in first.scenarios)


def test_generated_suites_are_valid_python_and_marked() -> None:
    snapshot = LocalSpecSource(ROOT / "specs").snapshot()
    plan = build_plan(snapshot, provider=MockSynthesisProvider())
    files = render_suites(plan, snapshot)
    assert "tests/conftest.py" in files
    for name, source in files.items():
        if name.endswith(".py"):
            compile(source, name, "exec")
    assert any("@pytest.mark.spec(" in source for source in files.values())
    assert any("'SC-" in source and "-L01'" in source for source in files.values())


def test_plan_mode_and_clause_filters() -> None:
    snapshot = LocalSpecSource(ROOT / "specs").snapshot()
    plan = build_plan(snapshot)
    smoke = plan.for_mode("smoke")
    edge = plan.for_mode("edge")
    assert smoke.scenarios
    assert all(scenario.kind in {"happy", "functional"} for scenario in smoke.scenarios)
    assert all(scenario.kind in {"edge", "state", "sla"} for scenario in edge.scenarios)
    focused = plan.for_clauses({"ORD-001"})
    assert {scenario.clause_id for scenario in focused.scenarios} == {"ORD-001"}
