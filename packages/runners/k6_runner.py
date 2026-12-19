"""k6 subprocess runner with guardrails and mock-target lifecycle."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from .gates import GateEvaluation, Thresholds, evaluate_gates, skipped_evaluation
from .guardrails import Guardrails
from .mock_target import ThreadedMockTarget, wait_for
from .models import RunResult


def run_k6(
    *,
    script: str | Path,
    out_dir: str | Path,
    profile: str,
    target_env: str,
    mode: str,
    allow_load: bool,
    guardrails: Guardrails,
    thresholds: Thresholds,
    endpoint: str = "/health",
    base_url: str | None = None,
    vus: int | None = None,
    duration_seconds: int | None = None,
) -> tuple[RunResult, GateEvaluation]:
    """Run one k6 profile; never executes before guardrails pass."""
    guardrails.validate(
        target_env=target_env,
        mode=mode,
        profile=profile,
        allow_load=allow_load,
        vus=vus,
        duration_seconds=duration_seconds,
    )
    output = Path(out_dir)
    output.mkdir(parents=True, exist_ok=True)
    summary_path = output / "k6-summary.json"
    target: ThreadedMockTarget | None = None

    if target_env == "mock" or not base_url:
        target = ThreadedMockTarget(port=8080)
        resolved_url = target.start()
        wait_for(resolved_url)
    else:
        resolved_url = base_url.rstrip("/")

    binary = shutil.which("k6")
    if binary is None:
        stub = {
            "skipped": True,
            "reason": "k6 binary not found; install k6 from https://k6.io/docs/get-started/installation/",
            "metrics": {},
        }
        summary_path.write_text(json.dumps(stub, indent=2), encoding="utf-8")
        result = RunResult(
            name="k6",
            status="skipped",
            detail=str(stub["reason"]),
            artifacts=[summary_path.as_posix()],
            metrics={"profile": profile, "base_url": resolved_url, "vus": vus or 0},
        )
        if target is not None:
            target.stop()
        return result, skipped_evaluation()

    env = os.environ.copy()
    env["BASE_URL"] = resolved_url
    env["ENDPOINT"] = endpoint
    if vus is not None:
        env["VUS"] = str(min(vus, guardrails.max_vus))

    # k6's file resolver does not handle UNC paths (common in WSL mounts on Windows).
    # Stage the self-contained generated script and its summary in a native temp dir.
    with tempfile.TemporaryDirectory(prefix="specforge-k6-") as stage:
        stage_dir = Path(stage)
        staged_script = stage_dir / Path(script).name
        staged_script.write_text(Path(script).read_text(encoding="utf-8"), encoding="utf-8")
        staged_summary = stage_dir / "k6-summary.json"
        command = [binary, "run", "--summary-export", str(staged_summary), str(staged_script)]

        started = time.perf_counter()
        try:
            completed = subprocess.run(
                command,
                cwd=stage_dir,
                env=env,
                capture_output=True,
                text=True,
                timeout=(duration_seconds or 120) + 120,
                check=False,
            )
            exit_code = completed.returncode
            tail = (completed.stdout + "\n" + completed.stderr)[-4000:]
        except subprocess.TimeoutExpired as exc:
            exit_code = 124
            tail = str(exc)[-2000:]
        duration_ms = (time.perf_counter() - started) * 1000.0

        summary: dict[str, Any] = {}
        if staged_summary.exists():
            try:
                loaded = json.loads(staged_summary.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    summary = loaded
            except json.JSONDecodeError:
                summary = {}
        if not summary:
            staged_summary.write_text(json.dumps({"metrics": {}, "stdout_tail": tail}, indent=2), encoding="utf-8")
        summary_path.write_text(staged_summary.read_text(encoding="utf-8"), encoding="utf-8")

    evaluation = evaluate_gates(summary, thresholds)

    result = RunResult(
        name="k6",
        status="passed" if exit_code == 0 else "failed",
        command=" ".join(command),
        exit_code=exit_code,
        duration_ms=duration_ms,
        detail=f"profile={profile}, vus={vus or 'default'}, gates={'pass' if evaluation.passed else 'fail'}",
        artifacts=[summary_path.as_posix()],
        metrics={"profile": profile, "base_url": resolved_url, "vus": vus or 0},
    )
    if target is not None:
        target.stop()
    return result, evaluation
