from __future__ import annotations

from urllib.request import urlopen

from packages.runners.mock_service import MockState, handle
from packages.runners.mock_target import ThreadedMockTarget, _render_dashboard


def test_dummy_site_routes_without_external_services() -> None:
    state = MockState()
    assert handle("GET", "/health", state=state).body["status"] == "ok"
    assert handle("GET", "/api/v1/orders", state=state).status_code == 401

    headers = {"Authorization": "Bearer mock-token", "X-Role": "buyer"}
    created = handle("POST", "/api/v1/orders", {"sku": "SKU-1", "quantity": 2}, headers, state)
    assert created.status_code == 201
    listed = handle("GET", "/api/v1/orders", headers=headers, state=state)
    assert len(listed.body["items"]) == 1
    replay = handle(
        "POST",
        "/api/v1/orders",
        {"sku": "SKU-1", "quantity": 2},
        {**headers, "Idempotency-Key": "same", "X-Specforge-Replay": "1"},
        state,
    )
    assert replay.status_code == 200


def test_dashboard_renders_live_state() -> None:
    state = MockState()
    state.orders["ORD-0001"] = {"id": "ORD-0001", "sku": "SKU-9", "quantity": 3, "currency": "INR"}
    markup = _render_dashboard(state)
    assert "SpecForge QA" in markup
    assert "ORD-0001" in markup
    assert "SKU-9" in markup


def test_local_http_target_serves_dashboard_and_api() -> None:
    target = ThreadedMockTarget(port=8090)
    url = target.start()
    try:
        with urlopen(f"{url}/", timeout=5) as response:
            assert "Dummy Product" in response.read().decode()
        with urlopen(f"{url}/health", timeout=5) as response:
            assert response.status == 200
    finally:
        target.stop()
