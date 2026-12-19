"""Markdown clause ingestion.

Expected clause format::

    ## ORD-001 — Short title
    **Requirement:** ...
    **Given:** ...
    **When:** ...
    **Then:** ...
    **Request:** POST /api/v1/orders {"sku":"SKU-1"}
    **Expect:** 201
    **Severity:** critical
    **Tags:** happy, contract
    **Depends:** ORD-002
"""

from __future__ import annotations

import json
import re
from typing import Any

from .models import RequestSpec, Requirement, Severity, sha256_text

_CLAUSE_RE = re.compile(r"^#{2,4}\s+([A-Z]{2,8}-\d{3})\b\s*[—–:-]?\s*(.*)$")
_FIELD_RE = re.compile(r"^\*\*([A-Za-z][A-Za-z ]*):\*\*\s*(.*)$")
_REQUEST_RE = re.compile(r"^(GET|POST|PUT|PATCH|DELETE)\s+(\S+)(?:\s+(\{.*\}))?$", re.IGNORECASE)
_SEVERITIES: frozenset[str] = frozenset({"critical", "high", "medium", "low"})


def parse_markdown(text: str, relpath: str) -> list[Requirement]:
    """Extract all clauses from a Markdown document."""
    lines = text.splitlines()
    starts: list[tuple[int, re.Match[str]]] = []
    for index, line in enumerate(lines):
        match = _CLAUSE_RE.match(line.strip())
        if match:
            starts.append((index, match))

    requirements: list[Requirement] = []
    for position, (line_index, match) in enumerate(starts):
        end = starts[position + 1][0] if position + 1 < len(starts) else len(lines)
        block = lines[line_index:end]
        fields = _fields(block)
        raw_body = "\n".join(part.strip() for part in block if part.strip())
        clause_id = match.group(1).upper()
        title = match.group(2).strip() or clause_id
        tags = tuple(sorted({tag.strip().lower() for tag in _split(fields.get("tags", "")) if tag.strip()}))
        depends = tuple(dict.fromkeys(dep.upper() for dep in _split(fields.get("depends", "")) if dep.strip()))
        severity_raw = fields.get("severity", "medium").strip().lower()
        severity: Severity = severity_raw if severity_raw in _SEVERITIES else "medium"  # type: ignore[assignment]
        request = _request(fields.get("request", ""), fields.get("expect", ""), fields.get("headers", ""))
        requirement = Requirement(
            clause_id=clause_id,
            title=title,
            body=raw_body,
            source_file=relpath,
            source_kind="markdown",
            severity=severity,
            tags=tags,
            depends_on=depends,
            request=request,
            line=line_index + 1,
            content_hash=sha256_text(raw_body),
        )
        requirements.append(requirement)
    return requirements


def _split(value: str) -> list[str]:
    return [part for part in re.split(r"[,\n]+", value) if part]


def _fields(block: list[str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for line in block:
        match = _FIELD_RE.match(line.strip())
        if match:
            result[match.group(1).strip().lower()] = match.group(2).strip()
    return result


def _headers(raw: str) -> dict[str, str]:
    """Parse ``Key: Value, Other: Value`` into a header mapping."""
    result: dict[str, str] = {}
    for part in re.split(r",|\n", raw):
        if ":" not in part:
            continue
        key, value = part.split(":", 1)
        key = key.strip()
        if key:
            result[key] = value.strip()
    return result


def _request(raw: str, expect: str, headers_raw: str = "") -> RequestSpec | None:
    match = _REQUEST_RE.match(raw.strip())
    if not match:
        return None
    method, path, payload_raw = match.groups()
    payload: dict[str, Any] = {}
    if payload_raw:
        try:
            decoded = json.loads(payload_raw)
            if isinstance(decoded, dict):
                payload = decoded
        except json.JSONDecodeError:
            payload = {}
    try:
        status = int(expect.strip())
    except ValueError:
        status = 200
    return RequestSpec(
        method=method.upper(),
        path=path,
        expect_status=status,
        headers=_headers(headers_raw),
        payload=payload,
    )
