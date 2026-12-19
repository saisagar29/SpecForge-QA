"""pytest plugin that emits a clause-aware JSON sidecar.

Loaded automatically by the Python runner with ``-p packages.runners.pytest_plugin``.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

_RESULTS: list[dict[str, Any]] = []


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: Any) -> Any:
    outcome = yield
    report = outcome.get_result()
    if getattr(report, "when", "") != "call":
        return
    clause_id = ""
    scenario_id = ""
    for key, value in item.user_properties:
        if key == "spec_clause":
            clause_id = str(value)
        elif key == "scenario_id":
            scenario_id = str(value)
    if not clause_id:
        marker = item.get_closest_marker("spec")
        if marker is not None and marker.args:
            clause_id = str(marker.args[0])
    _RESULTS.append(
        {
            "nodeid": report.nodeid,
            "clause_id": clause_id,
            "scenario_id": scenario_id,
            "outcome": report.outcome,
            "duration_ms": float(getattr(report, "duration", 0.0)) * 1000.0,
            "message": str(getattr(report, "longrepr", "") or "")[:2000],
        }
    )


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    destination = Path(os.environ.get("SPECFORGE_PYTEST_RESULTS", "artifacts/pytest-results.json"))
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps({"tests": _RESULTS, "exit_code": int(exitstatus)}, indent=2),
        encoding="utf-8",
    )


def reset() -> None:
    """Clear cached results (used by in-process tests)."""
    _RESULTS.clear()
