"""OpenAPI and structured JSON (state machine / schema) ingestion."""

from __future__ import annotations

import re
from typing import Any

from .models import RequestSpec, Requirement, Severity, sha256_text

_HTTP_METHODS = ("get", "post", "put", "patch", "delete")


def parse_openapi(data: dict[str, Any], relpath: str) -> list[Requirement]:
    """Turn every OpenAPI operation into a traceable contract clause."""
    paths = data.get("paths")
    if not isinstance(paths, dict):
        return []

    requirements: list[Requirement] = []
    counter = 1
    for path, path_item in sorted(paths.items()):
        if not isinstance(path_item, dict):
            continue
        for method in _HTTP_METHODS:
            operation = path_item.get(method)
            if not isinstance(operation, dict):
                continue
            clause_id = f"API-{counter:03d}"
            counter += 1
            responses = operation.get("responses", {})
            response_codes = sorted(str(code) for code in responses) if isinstance(responses, dict) else []
            success = next((code for code in response_codes if code.startswith("2")), "200")
            body_lines = [
                f"Operation: {method.upper()} {path}",
                f"Summary: {operation.get('summary', '')}",
                f"Description: {operation.get('description', '')}",
                f"Responses: {', '.join(response_codes)}",
            ]
            params = operation.get("parameters", [])
            if isinstance(params, list):
                for param in params:
                    if isinstance(param, dict):
                        body_lines.append(f"Parameter: {param.get('name', '?')} in {param.get('in', '?')}")
            tags = {method, "openapi", "contract"}
            if isinstance(operation.get("tags"), list):
                tags.update(str(tag).lower() for tag in operation["tags"])
            if operation.get("security"):
                tags.add("auth")
                body_lines.append("Security: authenticated")
            required_props: list[str] = []
            request_body = operation.get("requestBody")
            if isinstance(request_body, dict):
                content = request_body.get("content", {})
                if isinstance(content, dict):
                    for media in content.values():
                        if not isinstance(media, dict):
                            continue
                        schema = media.get("schema", {})
                        if isinstance(schema, dict):
                            body_lines.append(f"Required fields: {', '.join(schema.get('required', []))}")
                            required_props = list(schema.get("required", []))
                            break
            payload = _example_from_schema(schema) if request_body and required_props else {}
            severity: Severity = "critical" if any(code.startswith("5") for code in response_codes) else "high"
            raw_body = "\n".join(line for line in body_lines if line.split(":", 1)[-1].strip())
            requirements.append(
                Requirement(
                    clause_id=clause_id,
                    title=str(operation.get("summary") or f"{method.upper()} {path}"),
                    body=raw_body,
                    source_file=relpath,
                    source_kind="openapi",
                    severity=severity,
                    tags=tuple(sorted(tags)),
                    request=RequestSpec(
                        method=method.upper(),
                        path=_concrete_path(path),
                        expect_status=int(success),
                        headers={"Authorization": "Bearer mock-token"},
                        payload=payload,
                    ),
                    content_hash=sha256_text(raw_body),
                )
            )
    return requirements


def parse_json_document(data: dict[str, Any], relpath: str) -> list[Requirement]:
    """Ingest a state machine document or a bare JSON Schema."""
    if "states" in data and "transitions" in data:
        return _parse_fsm(data, relpath)
    if "$schema" in data or "properties" in data:
        return _parse_schema(data, relpath)
    return []


def _parse_fsm(data: dict[str, Any], relpath: str) -> list[Requirement]:
    endpoint = str(data.get("x-specforge", {}).get("endpoint", "/api/v1/tickets/TKT-1/transitions"))
    severity_raw = str(data.get("x-specforge", {}).get("severity", "high"))
    severity: Severity = severity_raw if severity_raw in {"critical", "high", "medium", "low"} else "high"  # type: ignore[assignment]
    requirements: list[Requirement] = []
    counter = 1
    for group, expected in (("transitions", 200), ("forbidden_transitions", 409)):
        for item in data.get(group, []):
            if not isinstance(item, dict):
                continue
            source = str(item.get("from", "?"))
            target = str(item.get("to", "?"))
            clause_id = f"FSM-{counter:03d}"
            counter += 1
            raw_body = (
                f"State transition: {source} -> {target}\n"
                f"Allowed: {expected == 200}\n"
                f"Guards: {', '.join(str(g) for g in item.get('guards', []))}\n"
                f"Reason: {item.get('reason', 'n/a')}"
            )
            requirements.append(
                Requirement(
                    clause_id=clause_id,
                    title=f"{source} -> {target}",
                    body=raw_body,
                    source_file=relpath,
                    source_kind="json-schema",
                    severity=severity,
                    tags=tuple(sorted({"state", "fsm", "edge" if expected != 200 else "happy"})),
                    request=RequestSpec(
                        method="POST",
                        path=endpoint,
                        expect_status=expected,
                        headers={"Authorization": "Bearer mock-token"},
                        payload={"from": source, "to": target},
                    ),
                    content_hash=sha256_text(raw_body),
                )
            )
    return requirements


def _parse_schema(data: dict[str, Any], relpath: str) -> list[Requirement]:
    requirements: list[Requirement] = []
    for index, name in enumerate(sorted(data.get("required", [])), start=1):
        schema = data.get("properties", {}).get(name, {})
        raw_body = f"Required property: {name}\nConstraint: {schema}"
        requirements.append(
            Requirement(
                clause_id=f"SCH-{index:03d}",
                title=f"Required property {name}",
                body=raw_body,
                source_file=relpath,
                source_kind="json-schema",
                tags=("contract", "validation"),
                content_hash=sha256_text(raw_body),
            )
        )
    return requirements


def _concrete_path(path: str) -> str:
    """Substitute path parameters with fixture ids understood by mock mode."""
    if "{id}" not in path:
        return path
    replacement = "ORD-EXAMPLE" if "order" in path.lower() else "TKT-1"
    return re.sub(r"\{id\}", replacement, path)


def _example_from_schema(schema: dict[str, Any]) -> dict[str, Any]:
    example: dict[str, Any] = {}
    for name in schema.get("required", []):
        prop = schema.get("properties", {}).get(name, {})
        if not isinstance(prop, dict):
            example[name] = "value"
            continue
        if "example" in prop:
            example[name] = prop["example"]
        elif "enum" in prop and prop["enum"]:
            example[name] = prop["enum"][0]
        elif prop.get("type") == "integer":
            example[name] = 1
        elif prop.get("type") == "number":
            example[name] = 1.0
        elif prop.get("type") == "boolean":
            example[name] = True
        else:
            example[name] = "SKU-1" if name == "sku" else "mock-value"
    return example
