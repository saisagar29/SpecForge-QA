"""k6 summary -> gate evaluation."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .models import GateEvaluation, GateResult

__all__ = ["GateEvaluation", "GateResult", "SummaryStub", "Thresholds", "evaluate_gates", "skipped_evaluation"]


class Thresholds(BaseModel):
    model_config = ConfigDict(frozen=True)

    p95_ms: float = 350
    p99_ms: float = 800
    error_rate_max: float = 0.01
    throughput_min_rps: float = 5

    @classmethod
    def from_mapping(cls, raw: dict[str, Any] | None) -> Thresholds:
        if not raw:
            return cls()
        filtered = {key: value for key, value in raw.items() if key in cls.model_fields}
        return cls.model_validate(filtered)

    def as_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


def evaluate_gates(summary: dict[str, Any], thresholds: Thresholds) -> GateEvaluation:
    """Evaluate p95/p99, error rate and throughput against configured gates."""
    metrics = summary.get("metrics", {}) if isinstance(summary, dict) else {}
    if not isinstance(metrics, dict):
        metrics = {}

    # k6 v0.x nests metrics under "values"; k6 v2.x exposes flat metric objects.
    p95 = _first(
        metrics,
        "http_req_duration.values.p(95)",
        "http_req_duration.values.p95",
        "http_req_duration.p(95)",
        "http_req_duration.p95",
    )
    p99 = _first(
        metrics,
        "http_req_duration.values.p(99)",
        "http_req_duration.values.p99",
        "http_req_duration.p(99)",
        "http_req_duration.p99",
    )
    failures = _first(metrics, "http_req_failed.values.rate", "http_req_failed.rate", "http_req_failed.value")
    throughput = _first(metrics, "http_reqs.values.rate", "http_reqs.rate")

    gates = [
        GateResult(
            metric="p95_latency_ms",
            actual=p95,
            limit=float(thresholds.p95_ms),
            comparison="max",
            unit="ms",
            passed=p95 <= float(thresholds.p95_ms),
        ),
        GateResult(
            metric="p99_latency_ms",
            actual=p99,
            limit=float(thresholds.p99_ms),
            comparison="max",
            unit="ms",
            passed=p99 <= float(thresholds.p99_ms),
        ),
        GateResult(
            metric="error_rate",
            actual=failures,
            limit=float(thresholds.error_rate_max),
            comparison="max",
            unit="ratio",
            passed=failures <= float(thresholds.error_rate_max),
        ),
        GateResult(
            metric="throughput_rps",
            actual=throughput,
            limit=float(thresholds.throughput_min_rps),
            comparison="min",
            unit="rps",
            passed=throughput >= float(thresholds.throughput_min_rps),
        ),
    ]
    return GateEvaluation(gates=gates, passed=all(gate.passed for gate in gates))


def skipped_evaluation() -> GateEvaluation:
    return GateEvaluation(gates=[], passed=True)


def _first(data: dict[str, Any], *paths: str) -> float:
    for path in paths:
        value: Any = data
        for part in path.split("."):
            if not isinstance(value, dict) or part not in value:
                value = None
                break
            value = value[part]
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
    return 0.0


class SummaryStub(BaseModel):
    """Helper for tests and dry-run mode."""

    skipped: bool = True
    reason: str = "k6 not installed"
    metrics: dict[str, Any] = Field(default_factory=dict)
