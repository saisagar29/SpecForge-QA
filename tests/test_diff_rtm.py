from __future__ import annotations

from pathlib import Path

from packages.scenario_gen.planner import build_plan
from packages.spec_parser.diff import diff_snapshots
from packages.spec_parser.github_source import LocalSpecSource
from packages.spec_parser.rtm import build_rtm

ROOT = Path(__file__).resolve().parents[1]


def test_diff_propagates_impact_to_dependents() -> None:
    head = LocalSpecSource(ROOT / "specs").snapshot()
    base = head.model_copy(deep=True)
    original = base.requirements["BIL-001"]
    changed = original.model_copy(
        update={"body": original.body + "\nnew detail", "content_hash": "changed-hash"}
    )
    base.requirements["BIL-001"] = changed

    diff = diff_snapshots(base, head)
    assert "BIL-001" in diff.changed
    assert "BIL-005" in diff.impacted
    assert diff.has_changes


def test_diff_detects_added_and_removed() -> None:
    base = LocalSpecSource(ROOT / "specs").snapshot()
    head = base.model_copy(deep=True)
    del head.requirements["ORD-006"]
    head.requirements["ORD-099"] = ORD_099(base.requirements["ORD-006"])
    diff = diff_snapshots(base, head)
    assert diff.added == ("ORD-099",)
    assert diff.removed == ("ORD-006",)


def test_rtm_maps_clauses_to_scenarios() -> None:
    snapshot = LocalSpecSource(ROOT / "specs").snapshot()
    plan = build_plan(snapshot)
    rtm = build_rtm(snapshot, plan)
    assert len(rtm.entries) == len(snapshot.requirements)
    entry = next(entry for entry in rtm.entries if entry.clause_id == "ORD-002")
    assert entry.scenarios
    assert entry.source_file == "specs/product/orders-api.md"
    assert rtm.covered == len(snapshot.requirements)


def ORD_099(template: object) -> object:  # noqa: N802 - fixture factory name
    from packages.spec_parser.models import Requirement

    assert isinstance(template, Requirement)
    return template.model_copy(update={"clause_id": "ORD-099", "content_hash": "new"})
