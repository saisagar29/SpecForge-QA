"""Client used by generated pytest suites.

With ``SPECFORGE_TARGET_URL`` unset, requests are served in-process by
:mod:`packages.runners.mock_service`. With it set, the same class performs
real HTTP calls, so generated suites work against staging without edits.
"""

from __future__ import annotations

import json
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from .mock_service import MockResponse, MockState, handle


class SpecClient:
    def __init__(self, base_url: str | None = None, state: MockState | None = None, timeout: float = 10.0) -> None:
        self._base_url = base_url.rstrip("/") if base_url else None
        self._state = state or MockState()
        self._timeout = timeout

    @property
    def mode(self) -> str:
        return "http" if self._base_url else "in-process"

    def request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> MockResponse:
        if self._base_url is None:
            return handle(method, path, payload, headers, self._state)

        data = json.dumps(payload or {}).encode("utf-8") if payload is not None else None
        request_headers = dict(headers or {})
        if data is not None:
            request_headers.setdefault("Content-Type", "application/json")
        request = Request(
            f"{self._base_url}{path}",
            data=data,
            headers=request_headers,
            method=method.upper(),
        )
        try:
            with urlopen(request, timeout=self._timeout) as response:  # noqa: S310 - operator supplied URL
                raw = response.read().decode("utf-8")
                status = int(response.status)
        except HTTPError as exc:
            raw = exc.read().decode("utf-8")
            status = int(exc.code)
        try:
            body = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            body = {"raw": raw}
        return MockResponse(status, body if isinstance(body, dict) else {"value": body})

    def close(self) -> None:
        """Kept for parity with real clients; no resources in mock mode."""
        return None
