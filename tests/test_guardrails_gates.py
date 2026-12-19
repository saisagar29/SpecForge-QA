from __future__ import annotations

import pytest

from packages.runners.gates import Thresholds, evaluate_gates
from packages.runners.guardrails import GuardrailError, Guardrails
from packages.scenario_gen.k6_gen import render_k6_script

SUMMARY = {
    "metrics": {
        "http_req_duration": {"values": {"p(95)": 120.0, "p(99)": 400.0}},
        "http_req_failed": {"values": {"rate": 0.0}},
        "http_reqs": {"values": {"rate": 42.0}},
    }
}


def test_guardrails_deny_production_and_require_opt_in() -> None:
    rules = Guardrails()
    with pytest.raises(GuardrailError):
        rules.validate(target_env="prod", mode="smoke")
    with pytest.raises(GuardrailError):
        rules.validate(target_env="mock", mode="load", allow_load=False)
    with pytest.raises(GuardrailError):
        rules.validate(target_env="mock", mode="load", allow_load=True, vus=500)
    rules.validate(target_env="staging", mode="all", allow_load=True, vus=10, duration_seconds=30)


def test_gates_evaluate_all_four_metrics() -> None:
    evaluation = evaluate_gates(SUMMARY, Thresholds())
    assert evaluation.passed
    assert {gate.metric for gate in evaluation.gates} == {
        "p95_latency_ms",
        "p99_latency_ms",
        "error_rate",
        "throughput_rps",
    }
    failing = evaluate_gates(
        {"metrics": {"http_req_duration": {"values": {"p(95)": 900.0}}}},
        Thresholds(p95_ms=350),
    )
    assert not failing.passed
    assert failing.failures[0].metric == "p95_latency_ms"


def test_generated_k6_script_contains_caps_and_thresholds() -> None:
    script = render_k6_script(
        profile="spike",
        endpoint="/health",
        gates={"p95_ms": 350, "p99_ms": 800, "error_rate_max": 0.01, "throughput_min_rps": 5},
        guardrails={"max_vus": 50, "max_duration_seconds": 300},
        vus=999,
    )
    assert "p(95)<350" in script
    assert "rate>5" in script
    assert "VU<=50" in script
