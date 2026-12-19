"""Human-readable Markdown summary."""

from __future__ import annotations

from .models import Report

_STATUS_ICON = {
    "passed": "✅",
    "failed": "❌",
    "error": "🚨",
    "skipped": "⚪",
    "not_run": "⚪",
}


def render_markdown(report: Report, *, title: str = "SpecForge QA report") -> str:
    lines = [
        f"# {title}",
        "",
        f"**Status:** {_STATUS_ICON.get(report.overall_status, '⚪')} `{report.overall_status}`  ",
        f"**Run:** `{report.run_id}`  ",
        f"**Environment:** `{report.target_env}`  ",
        f"**Mode:** `{report.mode}` / profile `{report.profile}`  ",
        f"**Spec signature:** `{report.spec_signature[:12]}`",
        "",
        "## Execution",
        "",
        "| Runner | Status | Detail |",
        "| --- | --- | --- |",
    ]
    for name, run in sorted(report.runs.items()):
        lines.append(f"| {name} | {_STATUS_ICON.get(run.status, '⚪')} {run.status} | {_escape(run.detail)} |")

    lines.extend(["", "## Quality gates", "", "| Gate | Actual | Limit | Result |", "| --- | ---: | ---: | --- |"])
    if report.gates.gates:
        for gate in report.gates.gates:
            result = "pass" if gate.passed else "**fail**"
            lines.append(
                f"| {gate.metric} | {gate.actual:.3f}{gate.unit} | "
                f"{gate.limit:g}{gate.unit} ({gate.comparison}) | {result} |"
            )
    else:
        lines.append("| _not evaluated_ | - | - | - |")

    lines.extend(["", "## Failures mapped to spec clauses", ""])
    if report.failures:
        for failure in report.failures:
            location = failure.source_file
            if failure.line:
                location = f"{location}#L{failure.line}"
            lines.append(
                f"- **{failure.clause_id}** — {failure.title} ([{location}]({location})): "
                f"`{_escape(failure.test)}` — {_escape(failure.message)}"
            )
    else:
        lines.append("None.")

    lines.extend(
        [
            "",
            "## Requirement Traceability Matrix",
            "",
            "| Clause | Severity | Scenarios | Tests | Status |",
            "| --- | --- | ---: | ---: | --- |",
        ]
    )
    for entry in report.rtm.entries:
        lines.append(
            f"| {entry.clause_id} | {entry.severity} | {len(entry.scenarios)} | "
            f"{len(entry.tests)} | {entry.status} |"
        )

    diff = report.diff or {}
    if diff:
        lines.extend(
            [
                "",
                "## Spec diff",
                "",
                f"- Added: {', '.join(diff.get('added', [])) or 'none'}",
                f"- Changed: {', '.join(diff.get('changed', [])) or 'none'}",
                f"- Removed: {', '.join(diff.get('removed', [])) or 'none'}",
                f"- Impacted: {', '.join(diff.get('impacted', [])) or 'none'}",
            ]
        )
    return "\n".join(lines) + "\n"


def _escape(value: str) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")
