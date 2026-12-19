from __future__ import annotations

import json
from pathlib import Path

from packages.reporter.github_comment import render_github_comment
from packages.reporter.json_reporter import load_report, write_report
from packages.reporter.markdown import render_markdown
from packages.reporter.models import Failure, Report
from packages.runners.gates import GateEvaluation, GateResult
from packages.runners.models import RunResult
from packages.scenario_gen.planner import build_plan
from packages.spec_parser.github_source import LocalSpecSource
from packages.spec_parser.models import RTM, TraceEntry
from packages.spec_parser.rtm import build_rtm

ROOT = Path(__file__).resolve().parents[1]


def _report() -> Report:
    snapshot = LocalSpecSource(ROOT / "specs").snapshot()
    rtm = build_rtm(snapshot, build_plan(snapshot))
    return Report(
        run_id="sf-test",
        generated_at="2026-01-01T00:00:00+00:00",
        target_env="mock",
        mode="full",
        profile="load",
        spec_path="specs",
        spec_signature=snapshot.signature,
        rtm=rtm,
        runs={"pytest": RunResult(name="pytest", status="failed", detail="1 failed")},
        gates=GateEvaluation(gates=[GateResult(metric="p95_latency_ms", actual=500, limit=350, passed=False)]),
        failures=[
            Failure(
                clause_id="ORD-001",
                title="Create order",
                source_file="specs/product/orders-api.md",
                line=3,
                test="test_ord_001.py::test_x",
                message="assert 502 == 201",
            )
        ],
        overall_status="failed",
    )


def test_json_report_round_trip(tmp_path: Path) -> None:
    report = _report()
    path = write_report(report, tmp_path / "report.json")
    assert json.loads(Path(path).read_text(encoding="utf-8"))["run_id"] == "sf-test"
    assert load_report(path).overall_status == "failed"


def test_markdown_and_github_comment_map_failures() -> None:
    report = _report()
    markdown = render_markdown(report)
    comment = render_github_comment(report, repo="acme/specforge-qa")
    assert "ORD-001" in markdown
    assert "specs/product/orders-api.md#L3" in markdown
    assert "p95_latency_ms" in comment
    assert "<!-- specforge-report -->" in comment
    assert len(comment) < 60000


def test_rtm_model_counts() -> None:
    rtm = RTM(entries=[TraceEntry(clause_id="X-001", title="t", source_file="s", severity="high", scenarios=["s1"])])
    assert rtm.covered == 1
    assert rtm.passed == 0
