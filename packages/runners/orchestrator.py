"""End-to-end execution: parse -> generate -> run -> report."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import yaml

from ..reporter.github_comment import render_github_comment
from ..reporter.json_reporter import write_report
from ..reporter.junit import write_junit
from ..reporter.markdown import render_markdown
from ..reporter.models import Failure, Report
from ..scenario_gen.k6_gen import write_scripts
from ..scenario_gen.llm import provider_from_env
from ..scenario_gen.planner import build_plan
from ..scenario_gen.pytest_gen import write_suites
from ..spec_parser.diff import diff_snapshots
from ..spec_parser.github_source import GitHubSpecSource, LocalSpecSource
from ..spec_parser.models import SpecSnapshot
from ..spec_parser.rtm import build_rtm
from .gates import GateEvaluation, Thresholds, skipped_evaluation
from .guardrails import Guardrails, parse_profiles
from .k6_runner import run_k6
from .models import PytestResults, RunResult
from .pytest_runner import run_pytest

_ROOT = Path(__file__).resolve().parents[2]


@dataclass
class RunOptions:
    spec_path: str = "specs"
    out_dir: str = "artifacts"
    generated_dir: str = "generated"
    mode: str = "full"
    target_env: str = "mock"
    profile: str = "load"
    allow_load: bool = False
    base_ref: str | None = None
    impacted_only: bool = False
    base_url: str | None = None
    thresholds_path: str = "specs/thresholds.yaml"
    focus: str = ""
    extra_pytest_args: list[str] = field(default_factory=list)


def execute(options: RunOptions) -> Report:
    config = _load_config(_absolute(options.thresholds_path))
    guardrails = Guardrails.from_mapping(config.get("guardrails"))
    thresholds = Thresholds.from_mapping(config.get("gates"))
    profiles = parse_profiles(config.get("profiles"))
    endpoint = str(config.get("endpoints", {}).get("primary", "/health"))

    guardrails.validate(
        target_env=options.target_env,
        mode=options.mode,
        profile=options.profile,
        allow_load=options.allow_load,
    )

    output = _absolute(options.out_dir)
    output.mkdir(parents=True, exist_ok=True)
    snapshot = LocalSpecSource(_absolute(options.spec_path)).snapshot()
    base_snapshot, diff_payload = _load_base(options, snapshot)

    clause_ids: set[str] | None = None
    if options.impacted_only and diff_payload.get("has_changes"):
        candidates = set(diff_payload.get("impacted", [])) & set(snapshot.requirements)
        if candidates:
            clause_ids = candidates
    if options.focus:
        focused = {
            clause_id
            for clause_id in snapshot.requirements
            if options.focus.lower() in " ".join(snapshot.requirements[clause_id].tags).lower()
        }
        if focused:
            clause_ids = focused if clause_ids is None else clause_ids & focused

    full_plan = build_plan(
        snapshot,
        provider=provider_from_env(),
        profiles=tuple(profiles) or ("smoke", "load", "spike", "soak"),
    )
    active_plan = full_plan.for_mode(options.mode)
    if clause_ids is not None:
        active_plan = active_plan.for_clauses(clause_ids)

    generated = _absolute(options.generated_dir)
    write_suites(active_plan if options.mode != "load" else full_plan, snapshot, generated)
    write_scripts(
        full_plan,
        generated,
        endpoint=endpoint,
        gates=thresholds.as_dict(),
        guardrails=guardrails.as_dict(),
    )

    _write_json(output / "spec-snapshot.json", snapshot.model_dump(mode="json"))
    _write_json(output / "plan.json", active_plan.model_dump(mode="json"))
    _write_json(output / "spec-diff.json", diff_payload)

    runs: dict[str, RunResult] = {}
    pytest_results = PytestResults()
    if options.mode in {"smoke", "full", "edge", "all"}:
        run_result = run_pytest(
            [str(generated / "tests")],
            output,
            extra_args=options.extra_pytest_args,
        )
        runs["pytest"] = run_result
        pytest_results = _results_from_sidecar(output / "pytest-results.json", run_result)

    evaluation = skipped_evaluation()
    if options.mode in {"load", "all"}:
        caps = profiles.get(options.profile)
        vus = caps.vus if caps else None
        duration = caps.duration_seconds if caps else None
        if vus is not None:
            vus = min(vus, guardrails.max_vus)
        if duration is not None:
            duration = min(duration, guardrails.max_duration_seconds)
        script = generated / "k6" / f"{options.profile}.js"
        if not script.exists():
            script = _ROOT / "k6_scripts" / f"{options.profile}.js"
        run_result, evaluation = run_k6(
            script=script,
            out_dir=output,
            profile=options.profile,
            target_env=options.target_env,
            mode=options.mode,
            allow_load=options.allow_load,
            guardrails=guardrails,
            thresholds=thresholds,
            endpoint=endpoint,
            base_url=options.base_url,
            vus=vus,
            duration_seconds=duration,
        )
        runs["k6"] = run_result

    rtm = build_rtm(snapshot, full_plan, pytest_results)
    failures = _collect_failures(rtm.entries, pytest_results, evaluation)
    overall = _overall_status(runs, evaluation)
    report = Report(
        run_id=f"sf-{uuid4().hex[:10]}",
        generated_at=datetime.now(UTC).isoformat(timespec="seconds"),
        target_env=options.target_env,
        mode=options.mode,
        profile=options.profile,
        spec_path=options.spec_path,
        spec_signature=snapshot.signature,
        base_signature=diff_payload.get("base_signature", ""),
        diff=diff_payload,
        rtm=rtm,
        runs=runs,
        gates=evaluation,
        failures=failures,
        summary={
            "clauses": len(snapshot.requirements),
            "scenarios": len(full_plan.scenarios),
            "executed_scenarios": len(active_plan.scenarios),
            "tests": len(pytest_results.tests),
            "passed_tests": sum(1 for case in pytest_results.tests if case.outcome == "passed"),
            "failed_tests": sum(1 for case in pytest_results.tests if case.outcome in {"failed", "error"}),
            "gates_passed": sum(1 for gate in evaluation.gates if gate.passed),
            "gates_total": len(evaluation.gates),
        },
        overall_status=overall,  # type: ignore[arg-type]
    )

    write_report(report, output / "report.json")
    pytest_xml = output / "junit.xml"
    write_junit(report, output / "junit-final.xml", pytest_xml if pytest_xml.exists() else None)
    (output / "summary.md").write_text(render_markdown(report), encoding="utf-8")
    (output / "github-comment.md").write_text(
        render_github_comment(report, repo=_github_repository()),
        encoding="utf-8",
    )
    return report


def _load_base(options: RunOptions, head: SpecSnapshot) -> tuple[SpecSnapshot, dict[str, Any]]:
    try:
        if options.base_ref:
            base = GitHubSpecSource.from_env(ref=options.base_ref).snapshot()
        else:
            cached = _absolute(options.out_dir) / "spec-snapshot.json"
            if cached.exists():
                base = SpecSnapshot.model_validate(json.loads(cached.read_text(encoding="utf-8")))
            else:
                base = head
    except Exception as exc:  # diff is advisory; never block execution
        return head, {
            "base_signature": "",
            "head_signature": head.signature,
            "added": [],
            "removed": [],
            "changed": [],
            "impacted": [],
            "has_changes": False,
            "error": str(exc),
        }

    diff = diff_snapshots(base, head)
    payload = diff.model_dump(mode="json")
    payload["has_changes"] = diff.has_changes
    return base, payload


def _collect_failures(entries: Any, pytest_results: PytestResults, evaluation: GateEvaluation) -> list[Failure]:
    lookup = {entry.clause_id: entry for entry in entries}
    failures: list[Failure] = []
    for case in pytest_results.tests:
        if case.outcome not in {"failed", "error"}:
            continue
        entry = lookup.get(case.clause_id)
        failures.append(
            Failure(
                clause_id=case.clause_id or "UNMAPPED",
                title=entry.title if entry else "Unknown clause",
                source_file=entry.source_file if entry else "",
                line=entry.line if entry else 0,
                test=case.nodeid,
                message=case.message,
                origin="pytest",
            )
        )
    for gate in evaluation.failures:
        failures.append(
            Failure(
                clause_id="K6-GATE",
                title=gate.metric,
                source_file="",
                message=f"actual={gate.actual}{gate.unit}, limit={gate.limit}{gate.unit} ({gate.comparison})",
                origin="k6",
            )
        )
    return failures


def _overall_status(runs: dict[str, RunResult], evaluation: GateEvaluation) -> str:
    statuses = {run.status for run in runs.values()}
    if not evaluation.passed or "failed" in statuses or "error" in statuses:
        return "failed"
    if statuses and statuses <= {"skipped", "not_run"}:
        return "skipped"
    return "passed"


def _load_config(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    return loaded if isinstance(loaded, dict) else {}


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")


def _results_from_sidecar(path: Path, fallback: RunResult) -> PytestResults:
    if not path.exists():
        return PytestResults(exit_code=fallback.exit_code, status=fallback.status, stdout_tail=fallback.detail)
    payload = json.loads(path.read_text(encoding="utf-8"))
    from .models import PytestCase

    tests = [PytestCase.model_validate(item) for item in payload.get("tests", [])]
    return PytestResults(tests=tests, exit_code=int(payload.get("exit_code", 0)), status=fallback.status)


def _absolute(path: str) -> Path:
    candidate = Path(path)
    return candidate if candidate.is_absolute() else _ROOT / candidate


def _github_repository() -> str:
    import os

    return os.environ.get("GITHUB_REPOSITORY", "")
