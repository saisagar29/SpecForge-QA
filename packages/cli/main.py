"""SpecForge QA command-line interface."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from ..reporter.github_comment import render_github_comment
from ..reporter.json_reporter import load_report
from ..reporter.junit import write_junit
from ..reporter.markdown import render_markdown
from ..reporter.models import Report
from ..runners.gates import Thresholds
from ..runners.guardrails import Guardrails
from ..runners.orchestrator import RunOptions, execute
from ..scenario_gen.k6_gen import write_scripts
from ..scenario_gen.llm import provider_from_env
from ..scenario_gen.planner import build_plan
from ..scenario_gen.pytest_gen import write_suites
from ..spec_parser.diff import diff_snapshots
from ..spec_parser.github_source import GitHubSpecSource, LocalSpecSource
from ..spec_parser.rtm import build_rtm
from .issueops import apply_payload

_ROOT = Path(__file__).resolve().parents[2]


def _absolute(path: str) -> Path:
    candidate = Path(path)
    return candidate if candidate.is_absolute() else _ROOT / candidate


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="specforge", description="Spec-driven quality engineering")
    sub = parser.add_subparsers(dest="command", required=True)

    parse_cmd = sub.add_parser("parse", help="Ingest specs and print the RTM/impact")
    parse_cmd.add_argument("--spec-path", default="specs")
    parse_cmd.add_argument("--out", default="artifacts")
    parse_cmd.add_argument("--base-ref", default=None)
    parse_cmd.add_argument("--json", dest="json_path", default=None)

    gen = sub.add_parser("generate", help="Generate pytest and k6 suites")
    gen.add_argument("--spec-path", default="specs")
    gen.add_argument("--out", default="generated")
    gen.add_argument("--mode", default="full")
    gen.add_argument("--impacted-only", action="store_true")
    gen.add_argument("--json", dest="json_path", default=None)

    run = sub.add_parser("run", help="Execute functional, edge and/or load suites")
    run.add_argument("--spec-path", default="specs")
    run.add_argument("--out", default="artifacts")
    run.add_argument("--generated", default="generated")
    run.add_argument("--mode", choices=["smoke", "full", "edge", "load", "all"], default="full")
    run.add_argument("--target-env", default="mock")
    run.add_argument("--profile", choices=["smoke", "load", "spike", "soak"], default="load")
    run.add_argument("--allow-load", action="store_true", help="explicit opt-in required for load/all")
    run.add_argument("--base-ref", default=None)
    run.add_argument("--base-url", default=None)
    run.add_argument("--impacted-only", action="store_true")
    run.add_argument("--focus", default="")
    run.add_argument("--thresholds", default="specs/thresholds.yaml")

    report = sub.add_parser("report", help="Format an existing report")
    report.add_argument("--input", default="artifacts/report.json")
    report.add_argument("--format", choices=["json", "markdown", "github-comment", "junit"], default="markdown")
    report.add_argument("--out", default=None)

    issueops = sub.add_parser("issueops", help="Apply a GitHub Mobile slash command")
    issueops.add_argument("--comment", required=True)
    issueops.add_argument("--repo-root", default=".")
    issueops.add_argument("--json", dest="json_path", default=None)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    handlers: dict[str, Any] = {
        "parse": _cmd_parse,
        "generate": _cmd_generate,
        "run": _cmd_run,
        "report": _cmd_report,
        "issueops": _cmd_issueops,
    }
    return int(handlers[args.command](args))


def _cmd_parse(args: argparse.Namespace) -> int:
    output = _absolute(args.out)
    output.mkdir(parents=True, exist_ok=True)
    snapshot = LocalSpecSource(_absolute(args.spec_path)).snapshot()
    base = snapshot
    error = ""
    if args.base_ref:
        try:
            base = GitHubSpecSource.from_env(ref=args.base_ref).snapshot()
        except Exception as exc:  # advisory
            error = str(exc)
    diff = diff_snapshots(base, snapshot).model_dump(mode="json")
    diff["has_changes"] = diff_snapshots(base, snapshot).has_changes
    if error:
        diff["error"] = error
    plan = build_plan(snapshot, provider=provider_from_env())
    rtm = build_rtm(snapshot, plan)

    payload = {
        "snapshot": snapshot.model_dump(mode="json"),
        "diff": diff,
        "rtm": rtm.model_dump(mode="json"),
    }
    _write(args.json_path or output / "parse.json", payload)
    _write(output / "spec-snapshot.json", snapshot.model_dump(mode="json"))
    _write(output / "spec-diff.json", diff)
    _write(output / "rtm.json", rtm.model_dump(mode="json"))
    print(
        f"Parsed {len(snapshot.requirements)} clauses from {len(snapshot.files)} files; "
        f"changed={len(diff['changed'])}, impacted={len(diff['impacted'])}"
    )
    return 0


def _cmd_generate(args: argparse.Namespace) -> int:
    snapshot = LocalSpecSource(_absolute(args.spec_path)).snapshot()
    plan = build_plan(snapshot, provider=provider_from_env())
    if args.impacted_only:
        cached = _absolute("artifacts") / "spec-diff.json"
        if cached.exists():
            payload = json.loads(cached.read_text(encoding="utf-8"))
            impacted = set(payload.get("impacted", [])) & set(snapshot.requirements)
            if impacted:
                plan = plan.for_clauses(impacted)
    plan = plan.for_mode(args.mode)
    output = _absolute(args.out)
    files = write_suites(plan, snapshot, output)
    config = _load_config(_absolute("specs/thresholds.yaml"))
    guardrails = Guardrails.from_mapping(config.get("guardrails"))
    thresholds = Thresholds.from_mapping(config.get("gates"))
    endpoint = str(config.get("endpoints", {}).get("primary", "/health"))
    files += write_scripts(plan, output, endpoint, thresholds.as_dict(), guardrails.as_dict())
    _write(args.json_path or output / "plan.json", plan.model_dump(mode="json"))
    print(f"Generated {len(plan.scenarios)} scenarios across {len(files)} files")
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    options = RunOptions(
        spec_path=args.spec_path,
        out_dir=args.out,
        generated_dir=args.generated,
        mode=args.mode,
        target_env=args.target_env,
        profile=args.profile,
        allow_load=args.allow_load,
        base_ref=args.base_ref,
        impacted_only=args.impacted_only,
        base_url=args.base_url,
        focus=args.focus,
        thresholds_path=args.thresholds,
    )
    try:
        report = execute(options)
    except Exception as exc:
        print(f"SpecForge run aborted: {exc}", file=sys.stderr)
        return 2
    print(f"SpecForge {report.overall_status}: {report.run_id} (report: {_absolute(args.out) / 'report.json'})")
    return 0 if report.overall_status in {"passed", "skipped"} else 1


def _cmd_report(args: argparse.Namespace) -> int:
    report: Report = load_report(_absolute(args.input))
    if args.format == "json":
        content = json.dumps(report.model_dump(mode="json"), indent=2)
    elif args.format == "markdown":
        content = render_markdown(report)
    elif args.format == "github-comment":
        content = render_github_comment(report)
    else:
        target = _absolute(args.out or "artifacts/junit.xml")
        write_junit(report, target)
        print(f"Wrote {target}")
        return 0
    if args.out:
        destination = _absolute(args.out)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(content, encoding="utf-8")
        print(f"Wrote {destination}")
    else:
        print(content)
    return 0


def _cmd_issueops(args: argparse.Namespace) -> int:
    try:
        payload = apply_payload(args.comment, _absolute(args.repo_root))
    except ValueError as exc:
        print(f"Rejected command: {exc}", file=sys.stderr)
        return 2
    content = json.dumps(payload, indent=2, sort_keys=True)
    if args.json_path:
        destination = _absolute(args.json_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(content, encoding="utf-8")
        print(f"Wrote {destination}")
    else:
        print(content)
    return 0


def _write(path: str | Path, payload: Any) -> None:
    destination = _absolute(str(path))
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")


def _load_config(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    import yaml

    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    return loaded if isinstance(loaded, dict) else {}


if __name__ == "__main__":
    raise SystemExit(main())
