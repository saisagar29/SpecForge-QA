"""Provider-agnostic LLM/synthesis interface with safe defaults.

Synthesis is *off* by default. The mock provider is deterministic and uses no
network. The OpenAI-compatible provider is a thin REST adapter with all
configuration supplied through environment variables - no hardcoded secrets.
"""

from __future__ import annotations

import json
import os
from typing import Any, Protocol
from urllib.request import Request, urlopen

from pydantic import BaseModel, Field

from ..spec_parser.models import Requirement
from .models import Assertion

_SYSTEM_PROMPT = (
    "You generate adversarial test scenarios from a software requirement. "
    "Return a JSON array only. Each item has: title, description, kind "
    "(happy|functional|contract|edge|state|sla), method, path, expect_status, "
    "headers (object), payload (object), assertions (array of {path, op, value}). "
    "Do not invent credentials or secrets; use 'Bearer mock-token'."
)


class ScenarioDraft(BaseModel):
    title: str = "LLM scenario"
    description: str = ""
    kind: str = "edge"
    method: str = "GET"
    path: str = "/health"
    expect_status: int = 200
    headers: dict[str, str] = Field(default_factory=dict)
    payload: dict[str, Any] = Field(default_factory=dict)
    assertions: list[Assertion] = Field(default_factory=list)


class SynthesisProvider(Protocol):
    """Pluggable contract for scenario synthesis backends."""

    name: str

    def synthesize(self, requirement: Requirement) -> list[ScenarioDraft]: ...


class NullSynthesisProvider:
    """Default provider: adds nothing, keeping synthesis reproducible."""

    name = "none"

    def synthesize(self, requirement: Requirement) -> list[ScenarioDraft]:
        return []


class MockSynthesisProvider:
    """Deterministic stand-in for exercising the LLM integration in CI."""

    name = "mock"

    def synthesize(self, requirement: Requirement) -> list[ScenarioDraft]:
        return [
            ScenarioDraft(
                title=f"{requirement.clause_id} robustness probe",
                description="Mock synthesis: empty payload validation probe",
                kind="edge",
                method=(requirement.request.method if requirement.request else "GET"),
                path=(requirement.request.path if requirement.request else "/health"),
                expect_status=422,
                headers={"X-SpecForge-Empty": "1"},
                payload={},
                assertions=[Assertion(path="error", op="exists")],
            )
        ]


class OpenAICompatibleProvider:
    """Generic chat-completions adapter; works with any compatible endpoint."""

    name = "openai-compatible"

    def __init__(self, base_url: str, model: str, api_key: str) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._api_key = api_key

    def synthesize(self, requirement: Requirement) -> list[ScenarioDraft]:
        user_prompt = json.dumps(
            {
                "clause_id": requirement.clause_id,
                "title": requirement.title,
                "body": requirement.body,
                "tags": requirement.tags,
                "request": requirement.request.model_dump(mode="json") if requirement.request else None,
            }
        )
        body = json.dumps(
            {
                "model": self._model,
                "messages": [
                    {"role": "system", "content": _SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": 0,
            }
        ).encode("utf-8")
        request = Request(
            f"{self._base_url}/chat/completions",
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self._api_key}",
            },
            method="POST",
        )
        with urlopen(request, timeout=30) as response:  # noqa: S310 - URL supplied by operator env
            payload = json.loads(response.read().decode("utf-8"))
        content = payload["choices"][0]["message"]["content"]
        decoded = json.loads(content)
        if not isinstance(decoded, list):
            raise ValueError("synthesis provider returned a non-list payload")
        return [ScenarioDraft.model_validate(item) for item in decoded]


def provider_from_env() -> SynthesisProvider:
    """Create a provider from environment configuration, defaulting to no-op."""
    name = os.environ.get("SPECFORGE_LLM_PROVIDER", "none").strip().lower()
    if name in {"", "none", "off"}:
        return NullSynthesisProvider()
    if name == "mock":
        return MockSynthesisProvider()
    if name == "openai-compatible":
        base_url = os.environ.get("SPECFORGE_LLM_BASE_URL", "")
        api_key = os.environ.get("SPECFORGE_LLM_API_KEY", "")
        model = os.environ.get("SPECFORGE_LLM_MODEL", "specforge-synth")
        if not base_url or not api_key:
            raise ValueError("SPECFORGE_LLM_BASE_URL and SPECFORGE_LLM_API_KEY are required")
        return OpenAICompatibleProvider(base_url=base_url, model=model, api_key=api_key)
    raise ValueError(f"unknown synthesis provider: {name}")
