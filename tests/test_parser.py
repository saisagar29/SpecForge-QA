from __future__ import annotations

from pathlib import Path

from packages.spec_parser import build_snapshot
from packages.spec_parser.github_source import LocalSpecSource
from packages.spec_parser.markdown import parse_markdown
from packages.spec_parser.openapi import parse_json_document, parse_openapi

ROOT = Path(__file__).resolve().parents[1]
MARKDOWN = """# Demo

## DEM-001 — Happy path
**Requirement:** Accept valid input.
**Request:** POST /api/v1/demo {"quantity":2}
**Expect:** 201
**Headers:** X-Role: buyer, X-Timezone: UTC
**Severity:** critical
**Tags:** happy, auth, idempotency
**Depends:** DEM-002

## DEM-002 — Dependent clause
**Requirement:** Emit an event.
"""


def test_markdown_clause_extraction() -> None:
    clauses = parse_markdown(MARKDOWN, "specs/demo.md")
    assert [clause.clause_id for clause in clauses] == ["DEM-001", "DEM-002"]
    first = clauses[0]
    assert first.severity == "critical"
    assert "happy" in first.tags
    assert first.depends_on == ("DEM-002",)
    assert first.request is not None
    assert first.request.method == "POST"
    assert first.request.expect_status == 201
    assert first.request.payload == {"quantity": 2}
    assert first.request.headers == {"X-Role": "buyer", "X-Timezone": "UTC"}


def test_openapi_and_fsm_ingestion() -> None:
    import json

    openapi = json.loads((ROOT / "specs/product/orders.openapi.json").read_text(encoding="utf-8"))
    api_clauses = parse_openapi(openapi, "specs/product/orders.openapi.json")
    assert len(api_clauses) == 3
    assert api_clauses[0].clause_id == "API-001"
    assert api_clauses[0].request is not None
    assert api_clauses[0].request.path == "/api/v1/orders"

    fsm = json.loads((ROOT / "specs/service/support-ticket.fsm.json").read_text(encoding="utf-8"))
    fsm_clauses = parse_json_document(fsm, "specs/service/support-ticket.fsm.json")
    assert len(fsm_clauses) == 6
    assert any(clause.request and clause.request.expect_status == 409 for clause in fsm_clauses)


def test_local_snapshot_has_all_sample_clauses() -> None:
    snapshot = LocalSpecSource(ROOT / "specs").snapshot()
    assert len(snapshot.requirements) >= 20
    assert {"ORD-001", "EVT-002", "SLA-003", "BIL-001", "FSM-001", "API-001"} <= set(snapshot.requirements)
    assert all(path.startswith("specs/") for path in snapshot.files)


def test_build_snapshot_ignores_outside_files() -> None:
    snapshot = build_snapshot({"README.md": "x", "specs/a.md": "## AAA-001 — Test\n**Requirement:** y"})
    assert set(snapshot.requirements) == {"AAA-001"}
