"""Deterministic adversarial edge-case catalog.

Every generator is pure: the same requirement always yields the same scenarios.
No network calls and no secrets are involved.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..spec_parser.models import RequestSpec, Requirement
from .models import Assertion, Scenario

Generator = Callable[[Requirement, RequestSpec, dict[str, str]], Scenario | None]

_KIND_PREFIX = {"happy": "H", "functional": "F", "contract": "C", "edge": "E", "state": "S", "sla": "T"}


def deterministic_scenarios(requirement: Requirement) -> list[Scenario]:
    """Produce happy, contract and adversarial scenarios for one clause."""
    request = requirement.request or RequestSpec()
    base_headers = _headers(request)
    kind = "happy" if "happy" in requirement.tag_set else "functional"
    scenarios: list[Scenario] = [
        _base_scenario(requirement, request, base_headers, kind, "Baseline clause verification"),
    ]

    if "contract" in requirement.tag_set or requirement.source_kind == "openapi":
        contract = _base_scenario(requirement, request, base_headers, "contract", "Contract/status verification")
        contract.assertions.append(Assertion(path="id", op="exists", description="response has a stable identifier"))
        scenarios.append(contract)

    tags = requirement.tag_set
    text = requirement.body.lower()
    for name, generator in _catalog().items():
        if not _applies(name, tags, text):
            continue
        generated = generator(requirement, request, base_headers)
        if generated is not None:
            scenarios.append(generated)

    seen: set[str] = set()
    unique: list[Scenario] = []
    for scenario in scenarios:
        key = scenario.signature()
        if key in seen:
            continue
        seen.add(key)
        unique.append(scenario)
    for index, scenario in enumerate(unique, start=1):
        prefix = _KIND_PREFIX.get(scenario.kind, "E")
        scenario.id = f"SC-{requirement.clause_id}-{prefix}{index:02d}"
    return unique


def _base_scenario(
    requirement: Requirement,
    request: RequestSpec,
    headers: dict[str, str],
    kind: str,
    description: str,
) -> Scenario:
    assertions = [Assertion(path="", op="exists", description="response payload is present")]
    if "sla" in requirement.tag_set:
        breached = "breach" in requirement.tag_set
        assertions.append(Assertion(path="breached", op="eq", value=breached))
        if breached:
            assertions.append(Assertion(path="escalate", op="eq", value=True))
    if "timezone" in requirement.tag_set:
        assertions.append(Assertion(path="normalized_at", op="endswith", value="Z"))
    if "currency" in requirement.tag_set and "BIL-001" in requirement.clause_id:
        assertions.append(Assertion(path="total", op="eq", value="10.00"))
    return Scenario(
        clause_id=requirement.clause_id,
        kind=kind,  # type: ignore[arg-type]
        title=f"{requirement.clause_id} {kind} path",
        description=description,
        tags=requirement.tags,
        method=request.method,
        path=request.path,
        expect_status=request.expect_status,
        headers=dict(headers),
        payload=dict(request.payload),
        assertions=assertions,
    )


def _headers(request: RequestSpec) -> dict[str, str]:
    headers = dict(request.headers)
    lowered = {key.lower(): value for key, value in headers.items()}
    if lowered.get("x-specforge-noauth") == "1":
        return headers
    if any(key == "authorization" for key in lowered):
        return headers
    if request.expect_status == 401:
        return headers
    headers["Authorization"] = "Bearer mock-token"
    return headers


def _with(
    requirement: Requirement,
    request: RequestSpec,
    base_headers: dict[str, str],
    **changes: Any,
) -> dict[str, Any]:
    values: dict[str, Any] = {
        "clause_id": requirement.clause_id,
        "kind": "edge",
        "title": requirement.title,
        "description": "adversarial case",
        "tags": requirement.tags,
        "method": request.method,
        "path": request.path,
        "expect_status": request.expect_status,
        "headers": dict(base_headers),
        "payload": dict(request.payload),
        "assertions": [],
    }
    values.update(changes)
    return values


def _gen_missing_auth(req: Requirement, request: RequestSpec, headers: dict[str, str]) -> Scenario | None:
    if request.expect_status == 401:
        return None
    clone = {key.lower(): value for key, value in headers.items()}
    clone.pop("authorization", None)
    return Scenario(
        **_with(
            req,
            request,
            headers,
            title="missing bearer token is rejected",
            kind="edge",
            expect_status=401,
            headers=clone,
            assertions=[],
        )
    )


def _gen_rbac(req: Requirement, request: RequestSpec, headers: dict[str, str]) -> Scenario | None:
    if request.method not in {"POST", "PUT", "PATCH", "DELETE"} or request.expect_status == 403:
        return None
    clone = dict(headers)
    clone["X-Role"] = "viewer"
    return Scenario(
        **_with(
            req,
            request,
            headers,
            title="viewer role cannot mutate",
            expect_status=403,
            headers=clone,
        )
    )


def _gen_boundary(req: Requirement, request: RequestSpec, headers: dict[str, str]) -> Scenario | None:
    if "quantity" not in request.payload:
        return None
    clone = dict(request.payload)
    clone["quantity"] = 0
    return Scenario(
        **_with(
            req,
            request,
            headers,
            title="quantity below minimum",
            expect_status=422,
            payload=clone,
            assertions=[Assertion(path="error", op="exists")],
        )
    )


def _gen_idempotency(req: Requirement, request: RequestSpec, headers: dict[str, str]) -> Scenario | None:
    clone = dict(headers)
    clone["Idempotency-Key"] = "idem-generated-1"
    clone["X-SpecForge-Replay"] = "1"
    return Scenario(
        **_with(
            req,
            request,
            headers,
            title="replayed idempotency key",
            expect_status=200,
            headers=clone,
            assertions=[Assertion(path="id", op="exists")],
        )
    )


def _gen_partial_failure(req: Requirement, request: RequestSpec, headers: dict[str, str]) -> Scenario | None:
    clone = dict(headers)
    clone["X-SpecForge-Fail"] = "downstream"
    return Scenario(
        **_with(
            req,
            request,
            headers,
            title="downstream failure surfaces as 502",
            expect_status=502,
            headers=clone,
            assertions=[Assertion(path="error", op="eq", value="downstream_unavailable")],
        )
    )


def _gen_out_of_order(req: Requirement, request: RequestSpec, headers: dict[str, str]) -> Scenario | None:
    clone = dict(headers)
    clone["X-SpecForge-LastSeq"] = "5"
    return Scenario(
        **_with(
            req,
            request,
            headers,
            title="out-of-order webhook rejected",
            expect_status=409,
            headers=clone,
            assertions=[Assertion(path="accepted", op="eq", value=False)],
        )
    )


def _gen_timezone(req: Requirement, request: RequestSpec, headers: dict[str, str]) -> Scenario | None:
    clone = dict(headers)
    clone["X-Timezone"] = "Asia/Kolkata"
    return Scenario(
        **_with(
            req,
            request,
            headers,
            title="timezone normalized to UTC",
            expect_status=200,
            headers=clone,
            assertions=[Assertion(path="normalized_at", op="endswith", value="Z")],
        )
    )


def _gen_currency(req: Requirement, request: RequestSpec, headers: dict[str, str]) -> Scenario | None:
    if "amount" not in request.payload:
        return None
    clone = dict(request.payload)
    clone["amount"] = "10.005"
    return Scenario(
        **_with(
            req,
            request,
            headers,
            title="half-to-even currency rounding",
            expect_status=request.expect_status,
            payload=clone,
            assertions=[Assertion(path="total", op="eq", value="10.00")],
        )
    )


def _gen_sla_breach(req: Requirement, request: RequestSpec, headers: dict[str, str]) -> Scenario | None:
    # A breach probe must not inherit a "clock paused" timezone header.
    probe_headers = {key: value for key, value in headers.items() if key.lower() != "x-timezone"}
    path = request.path
    if "?" in path:
        base, query = path.split("?", 1)
        pairs = [part for part in query.split("&") if not part.startswith("elapsed_minutes=")]
        path = f"{base}?{'&'.join(pairs + ['elapsed_minutes=16'])}" if pairs else f"{base}?elapsed_minutes=16"
    else:
        path = f"{path}?elapsed_minutes=16"
    return Scenario(
        **_with(
            req,
            request,
            probe_headers,
            title="SLA breach escalation",
            kind="sla",
            path=path,
            expect_status=200,
            assertions=[
                Assertion(path="breached", op="eq", value=True),
                Assertion(path="escalate", op="eq", value=True),
            ],
        )
    )


def _gen_invalid_transition(req: Requirement, request: RequestSpec, headers: dict[str, str]) -> Scenario | None:
    if "transitions" not in request.path:
        return None
    return Scenario(
        **_with(
            req,
            request,
            headers,
            title="invalid state transition rejected",
            kind="state",
            expect_status=409,
            payload={"from": "closed", "to": "new"},
        )
    )


def _catalog() -> dict[str, Generator]:
    return {
        "auth": _gen_missing_auth,
        "rbac": _gen_rbac,
        "boundary": _gen_boundary,
        "idempotency": _gen_idempotency,
        "partial_failure": _gen_partial_failure,
        "out_of_order": _gen_out_of_order,
        "timezone": _gen_timezone,
        "currency": _gen_currency,
        "sla": _gen_sla_breach,
        "state": _gen_invalid_transition,
    }


def _applies(name: str, tags: frozenset[str], text: str) -> bool:
    if name in tags:
        return True
    keywords = {
        "auth": ("401", "bearer", "credential"),
        "rbac": ("403", "role", "rbac"),
        "boundary": ("boundary", "minimum", "maximum"),
        "idempotency": ("idempot", "replay"),
        "partial_failure": ("partial", "downstream", "502"),
        "out_of_order": ("out-of-order", "out_of_order", "sequence"),
        "timezone": ("timezone", "utc"),
        "currency": ("rounding", "half-to-even", "10.005"),
        "sla": ("breach", "sla"),
        "state": ("transition", "state machine"),
    }
    return any(word in text for word in keywords.get(name, ()))
