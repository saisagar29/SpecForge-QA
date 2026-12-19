"""Plan generation: spec snapshot -> deterministic + optional LLM scenarios."""

from __future__ import annotations

from datetime import UTC, datetime

from ..spec_parser.models import SpecSnapshot
from .catalog import deterministic_scenarios
from .llm import NullSynthesisProvider, SynthesisProvider
from .models import Scenario, TestPlan


def build_plan(
    snapshot: SpecSnapshot,
    provider: SynthesisProvider | None = None,
    profiles: tuple[str, ...] = ("smoke", "load", "spike", "soak"),
) -> TestPlan:
    synthesis = provider or NullSynthesisProvider()
    scenarios: list[Scenario] = []

    for clause_id, requirement in sorted(snapshot.requirements.items()):
        scenarios.extend(deterministic_scenarios(requirement))
        for index, draft in enumerate(synthesis.synthesize(requirement), start=1):
            scenarios.append(
                Scenario(
                    id=f"SC-{clause_id}-L{index:02d}",
                    clause_id=clause_id,
                    kind=draft.kind,  # type: ignore[arg-type]
                    title=draft.title,
                    description=draft.description,
                    tags=requirement.tags,
                    method=draft.method,
                    path=draft.path,
                    expect_status=draft.expect_status,
                    headers=draft.headers,
                    payload=draft.payload,
                    assertions=draft.assertions,
                    generator="llm",
                )
            )

    return TestPlan(
        scenarios=scenarios,
        profiles=profiles,
        snapshot_signature=snapshot.signature,
        generated_at=datetime.now(UTC).isoformat(timespec="seconds"),
    )
