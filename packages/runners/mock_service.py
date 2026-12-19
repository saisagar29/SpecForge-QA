"""Deterministic in-process fake system used by generated tests and k6.

This module is the single source of truth for mock behaviour: the Python
client and the local HTTP target both delegate here. Fault injection is
controlled by request headers so no external service is ever required.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any
from urllib.parse import parse_qs, urlparse

_WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "new": {"triaged", "cancelled"},
    "triaged": {"in_progress", "cancelled"},
    "in_progress": {"resolved"},
    "resolved": {"closed"},
    "closed": set(),
    "cancelled": set(),
}


@dataclass
class MockState:
    orders: dict[str, dict[str, Any]] = field(default_factory=dict)
    idempotency: dict[str, tuple[int, dict[str, Any]]] = field(default_factory=dict)
    webhook_sequences: dict[str, int] = field(default_factory=dict)
    invoices: dict[str, dict[str, Any]] = field(default_factory=dict)
    attempts: dict[str, int] = field(default_factory=dict)


@dataclass
class MockResponse:
    status_code: int
    body: dict[str, Any]
    headers: dict[str, str] = field(default_factory=dict)

    def json(self) -> dict[str, Any]:
        return self.body


def handle(
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    state: MockState | None = None,
) -> MockResponse:
    """Route one request through the fake system."""
    session = state if state is not None else MockState()
    body_payload = payload or {}
    request_headers = {str(key).lower(): str(value) for key, value in (headers or {}).items()}
    parsed = urlparse(path)
    route = parsed.path.rstrip("/") or "/"
    query = parse_qs(parsed.query)
    verb = method.upper()

    if route == "/health":
        return MockResponse(200, {"status": "ok", "service": "specforge-mock"})

    if "authorization" not in request_headers:
        return MockResponse(401, {"error": "unauthorized"})
    if verb in _WRITE_METHODS and request_headers.get("x-role") == "viewer":
        return MockResponse(403, {"error": "forbidden"})

    if route == "/api/v1/orders":
        if verb == "POST":
            return _create_order(body_payload, request_headers, session)
        if verb == "GET":
            return MockResponse(200, {"items": list(session.orders.values())})
    if route.startswith("/api/v1/orders/") and verb == "GET":
        order_id = route.rsplit("/", 1)[-1]
        order = session.orders.get(order_id)
        if order is None and order_id == "ORD-EXAMPLE":
            order = {
                "id": order_id,
                "status": "created",
                "sku": "SKU-1",
                "quantity": 1,
                "currency": "USD",
            }
            session.orders[order_id] = order
        if order is None:
            return MockResponse(404, {"error": "not_found"})
        return MockResponse(200, order)
    if route == "/api/v1/webhooks/orders" and verb == "POST":
        return _webhook(body_payload, request_headers, session)
    if route.startswith("/api/v1/tickets/") and route.endswith("/transitions") and verb == "POST":
        return _transition(body_payload)
    if route.startswith("/api/v1/sla/policies/") and verb == "GET":
        return _sla(route.rsplit("/", 1)[-1], query, request_headers)
    if route == "/api/v1/billing/invoices" and verb == "POST":
        return _invoice(body_payload, request_headers, session)
    if route == "/api/v1/billing/fulfillment" and verb == "POST":
        if request_headers.get("x-specforge-settled") == "1":
            return MockResponse(202, {"job_id": "JOB-1", "state": "queued"})
        return MockResponse(409, {"error": "invoice_not_settled"})
    if route.startswith("/api/v1/billing/ledger/") and verb == "GET":
        return MockResponse(
            200,
            {
                "invoice_id": route.rsplit("/", 1)[-1],
                "amount": "10.00",
                "currency": "USD",
            },
        )
    return MockResponse(404, {"error": "not_found"})


def _create_order(payload: dict[str, Any], headers: dict[str, str], state: MockState) -> MockResponse:
    key = headers.get("idempotency-key")
    if key and key in state.idempotency:
        status, existing = state.idempotency[key]
        return MockResponse(status, dict(existing))
    if headers.get("x-specforge-replay") == "1" and key:
        replay = {
            "id": f"ORD-{hashlib.sha256(key.encode()).hexdigest()[:8].upper()}",
            "status": "created",
            "sku": str(payload.get("sku", "SKU-1")),
            "quantity": int(payload.get("quantity", 1)),
            "currency": str(payload.get("currency", "USD")),
        }
        state.idempotency[key] = (200, replay)
        state.orders[str(replay["id"])] = replay
        return MockResponse(200, replay)
    if headers.get("x-specforge-fail") == "downstream":
        return MockResponse(502, {"error": "downstream_unavailable"})

    quantity = payload.get("quantity")
    if not isinstance(quantity, int) or isinstance(quantity, bool) or not 1 <= quantity <= 1000:
        return MockResponse(422, {"error": "quantity_out_of_range"})
    currency = str(payload.get("currency", "USD"))
    if currency not in {"USD", "EUR", "INR"}:
        return MockResponse(422, {"error": "unsupported_currency"})

    order = {
        "id": f"ORD-{len(state.orders) + 1:04d}",
        "status": "created",
        "sku": str(payload.get("sku", "SKU-1")),
        "quantity": quantity,
        "currency": currency,
    }
    state.orders[str(order["id"])] = order
    if key:
        state.idempotency[key] = (201, order)
    return MockResponse(201, order)


def _webhook(payload: dict[str, Any], headers: dict[str, str], state: MockState) -> MockResponse:
    sequence = int(payload.get("sequence", 0))
    seeded = headers.get("x-specforge-lastseq")
    last = int(seeded) if seeded is not None else state.webhook_sequences.get("orders", 0)
    if sequence <= last:
        return MockResponse(409, {"accepted": False, "error": "out_of_order", "last_sequence": last})
    state.webhook_sequences["orders"] = sequence
    timestamp = datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    return MockResponse(200, {"accepted": True, "sequence": sequence, "normalized_at": timestamp})


def _transition(payload: dict[str, Any]) -> MockResponse:
    source = str(payload.get("from", "new"))
    target = str(payload.get("to", ""))
    if target not in _ALLOWED_TRANSITIONS.get(source, set()):
        return MockResponse(409, {"error": "invalid_transition", "from": source, "to": target})
    return MockResponse(200, {"ticket_id": "TKT-1", "from": source, "to": target, "state": target})


def _sla(policy: str, query: dict[str, list[str]], headers: dict[str, str]) -> MockResponse:
    timestamp = datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    limit = 15 if policy.upper() == "P1" else 60
    elapsed_raw = query.get("elapsed_minutes", ["0"])[0]
    try:
        elapsed = float(elapsed_raw)
    except ValueError:
        elapsed = 0.0
    paused = headers.get("x-timezone", "") in {"America/Los_Angeles", "America/New_York"}
    breached = not paused and elapsed > limit
    return MockResponse(
        200,
        {
            "policy": policy,
            "limit_minutes": limit,
            "elapsed_minutes": elapsed,
            "breached": breached,
            "escalate": breached,
            "normalized_at": timestamp,
        },
    )


def _invoice(payload: dict[str, Any], headers: dict[str, str], state: MockState) -> MockResponse:
    key = headers.get("idempotency-key")
    if key and key in state.idempotency:
        status, existing = state.idempotency[key]
        return MockResponse(status, dict(existing))
    if headers.get("x-specforge-replay") == "1" and key:
        replay_total = Decimal(str(payload.get("amount", "0"))).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_EVEN
        )
        replay = {
            "id": f"INV-{hashlib.sha256(key.encode()).hexdigest()[:8].upper()}",
            "total": f"{replay_total:.2f}",
            "currency": str(payload.get("currency", "USD")),
            "state": "pending",
        }
        state.idempotency[key] = (200, replay)
        state.invoices[replay["id"]] = replay
        return MockResponse(200, replay)
    amount = Decimal(str(payload.get("amount", "0")))
    total = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
    invoice = {
        "id": f"INV-{len(state.invoices) + 1:04d}",
        "total": f"{total:.2f}",
        "currency": str(payload.get("currency", "USD")),
        "state": "pending",
    }
    state.invoices[invoice["id"]] = invoice
    if key:
        state.idempotency[key] = (201, invoice)
    return MockResponse(201, invoice)
