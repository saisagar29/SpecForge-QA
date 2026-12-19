"""Local HTTP target for k6. Start with ``python -m packages.runners.mock_target``."""

from __future__ import annotations

import argparse
import html
import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .mock_service import MockState, handle


class ThreadedMockTarget:
    """Thin HTTP wrapper around the deterministic mock service."""

    def __init__(self, port: int = 8080, state: MockState | None = None) -> None:
        self._state = state if state is not None else MockState()
        self._server = self._bind(port)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self.base_url = f"http://127.0.0.1:{self._server.server_port}"

    def _bind(self, requested: int) -> ThreadingHTTPServer:
        last_error: OSError | None = None
        for port in range(requested, requested + 12):
            try:
                return ThreadingHTTPServer(("127.0.0.1", port), _make_handler(self._state))
            except OSError as exc:  # port already in use
                last_error = exc
        raise RuntimeError(f"cannot bind local mock target near port {requested}") from last_error

    def start(self) -> str:
        self._thread.start()
        return self.base_url

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()


def _make_handler(state: MockState) -> type[BaseHTTPRequestHandler]:
    class MockHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self) -> None:  # noqa: N802 - http.server API
            self._respond("GET")

        def do_POST(self) -> None:  # noqa: N802 - http.server API
            self._respond("POST")

        def do_PUT(self) -> None:  # noqa: N802 - http.server API
            self._respond("PUT")

        def do_PATCH(self) -> None:  # noqa: N802 - http.server API
            self._respond("PATCH")

        def do_DELETE(self) -> None:  # noqa: N802 - http.server API
            self._respond("DELETE")

        def _respond(self, method: str) -> None:
            if method == "GET" and (self.path.split("?", 1)[0].rstrip("/") or "/") in {"/", "/index.html"}:
                self._send_html(_render_dashboard(state))
                return
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length else b""
            payload: dict[str, Any] = {}
            if raw:
                try:
                    decoded = json.loads(raw)
                    if isinstance(decoded, dict):
                        payload = decoded
                except json.JSONDecodeError:
                    payload = {}
            result = handle(method, self.path, payload, dict(self.headers.items()), state)
            encoded = json.dumps(result.body).encode("utf-8")
            self.send_response(result.status_code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def _send_html(self, markup: str) -> None:
            encoded = markup.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def log_message(self, format: str, *args: object) -> None:
            return None

    return MockHandler


def _render_dashboard(state: MockState) -> str:
    """Small browsable page so the dummy product can be inspected in a browser."""
    endpoints = [
        ("GET", "/health", "Liveness probe (no auth needed)"),
        ("GET", "/api/v1/orders", "List orders created by the test run"),
        ("GET", "/api/v1/orders/ORD-EXAMPLE", "Read a single order"),
        ("POST", "/api/v1/orders", "Create an order (needs auth + X-Role: buyer)"),
        ("POST", "/api/v1/webhooks/orders", "Order webhook with sequence numbers"),
        ("POST", "/api/v1/tickets/TKT-1/transitions", "Ticket state machine transition"),
        ("GET", "/api/v1/sla/policies/P1?elapsed_minutes=20", "SLA breach probe"),
        ("POST", "/api/v1/billing/invoices", "Create an invoice"),
        ("GET", "/api/v1/billing/ledger/INV-0001", "Read invoice ledger"),
    ]
    rows = "\n".join(
        f"<tr><td>{html.escape(verb)}</td><td><code>{html.escape(path)}</code></td>"
        f"<td>{html.escape(note)}</td></tr>"
        for verb, path, note in endpoints
    )
    orders = "\n".join(
        f"<tr><td><code>{html.escape(str(order.get('id', '')))}</code></td>"
        f"<td>{html.escape(str(order.get('sku', '')))}</td>"
        f"<td>{html.escape(str(order.get('quantity', '')))}</td>"
        f"<td>{html.escape(str(order.get('currency', '')))}</td></tr>"
        for order in state.orders.values()
    ) or '<tr><td colspan="4">No orders yet — run the suite to create some.</td></tr>'
    return f"""<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>SpecForge QA — Dummy Product</title>
<style>
body {{ font-family: system-ui, sans-serif; margin: 2rem; color: #1b1f24; }}
h1 {{ color: #2563eb; }}
table {{ border-collapse: collapse; margin: 1rem 0 2rem; min-width: 46rem; }}
th, td {{ border: 1px solid #d0d7de; padding: .45rem .7rem; text-align: left; }}
th {{ background: #f6f8fa; }}
code {{ background: #f6f8fa; padding: .1rem .3rem; border-radius: 4px; }}
.badge {{ display: inline-block; background: #dcfce7; color: #166534; padding: .2rem .6rem;
border-radius: 999px; font-weight: 600; }}
</style></head>
<body>
<h1>SpecForge QA — Dummy Product Site</h1>
<p><span class="badge">running</span> Deterministic fake service used by generated pytest suites and k6.</p>
<h2>Live orders ({len(state.orders)})</h2>
<table><thead><tr><th>ID</th><th>SKU</th><th>Qty</th><th>Currency</th></tr></thead>
<tbody>{orders}</tbody></table>
<h2>Available endpoints</h2>
<table><thead><tr><th>Method</th><th>Path</th><th>Notes</th></tr></thead>
<tbody>{rows}</tbody></table>
<p>Authenticated requests need <code>Authorization: Bearer mock-token</code> and
<code>X-Role: buyer</code> for writes. Inspect the report at
<code>artifacts/report.json</code> in the repository.</p>
</body></html>"""


def wait_for(base_url: str, timeout: float = 5.0) -> None:
    """Block until the local server accepts connections."""
    import time

    host, port_text = base_url.rsplit(":", 1)
    host = host.removeprefix("http://")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, int(port_text)), timeout=0.2):
                return
        except OSError:
            time.sleep(0.02)
    raise RuntimeError(f"mock target did not become ready at {base_url}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Start a local SpecForge mock target")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    target = ThreadedMockTarget(port=args.port)
    url = target.start()
    print(f"SpecForge mock target listening on {url}")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        target.stop()


if __name__ == "__main__":
    main()
