"""Subprocess wrapper around pytest with artifact collection."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from collections.abc import Sequence
from pathlib import Path

from .models import PytestCase, PytestResults, RunResult

_ROOT = Path(__file__).resolve().parents[2]


def run_pytest(
    paths: Sequence[str],
    out_dir: str | Path,
    *,
    extra_args: Sequence[str] = (),
    timeout_seconds: int = 600,
) -> RunResult:
    output = Path(out_dir)
    output.mkdir(parents=True, exist_ok=True)
    sidecar = output / "pytest-results.json"
    junit = output / "junit.xml"

    env = os.environ.copy()
    env["SPECFORGE_PYTEST_RESULTS"] = str(sidecar)
    env.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    command = [
        sys.executable,
        "-m",
        "pytest",
        *[str(path) for path in paths],
        "-p",
        "packages.runners.pytest_plugin",
        f"--junitxml={junit}",
        "-q",
        *list(extra_args),
    ]

    started = time.perf_counter()
    try:
        completed = subprocess.run(
            command,
            cwd=_ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        exit_code = completed.returncode
        stdout_tail = (completed.stdout + "\n" + completed.stderr)[-4000:]
    except subprocess.TimeoutExpired as exc:
        exit_code = 124
        stdout_tail = str(exc)[-2000:]
    duration_ms = (time.perf_counter() - started) * 1000.0

    results = _load_results(sidecar, exit_code, stdout_tail)
    if exit_code == 0:
        status = "passed"
    elif exit_code == 5:
        status = "skipped"
    else:
        status = "failed"
    return RunResult(
        name="pytest",
        status=status,  # type: ignore[arg-type]
        command=" ".join(command),
        exit_code=exit_code,
        duration_ms=duration_ms,
        detail=f"{len(results.tests)} tests, {sum(1 for case in results.tests if case.outcome == 'failed')} failed",
        artifacts=[sidecar.as_posix(), junit.as_posix()],
        cases=results.tests,
    )


def _load_results(sidecar: Path, exit_code: int, stdout_tail: str) -> PytestResults:
    if not sidecar.exists():
        return PytestResults(exit_code=exit_code, status="error", stdout_tail=stdout_tail)
    import json

    try:
        payload = json.loads(sidecar.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return PytestResults(exit_code=exit_code, status="error", stdout_tail=stdout_tail)
    cases = [PytestCase.model_validate(item) for item in payload.get("tests", [])]
    status: str = "passed" if exit_code == 0 else "skipped" if exit_code == 5 else "failed"
    return PytestResults(tests=cases, exit_code=exit_code, status=status, stdout_tail=stdout_tail)  # type: ignore[arg-type]
