"""GitHub PR/Issue comment formatter with safe size limits."""

from __future__ import annotations

from .markdown import render_markdown
from .models import Report

_MAX_COMMENT_CHARS = 60000


def render_github_comment(report: Report, *, repo: str = "") -> str:
    comment = render_markdown(
        report,
        title=f"## SpecForge QA — `{report.mode}` on `{report.target_env}`",
    )
    header = (
        "<!-- specforge-report -->\n"
        f"SpecForge run `{report.run_id}` · spec `{report.spec_signature[:12]}`\n\n"
    )
    body = header + comment
    if repo:
        body += f"\n_Repository: `{repo}`_\n"
    if len(body) > _MAX_COMMENT_CHARS:
        body = body[: _MAX_COMMENT_CHARS - 200] + "\n\n_…truncated; see artifacts/report.json for full data._\n"
    return body
