"""Safety guardrails for mobile/GitHub-triggered executions."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

Mode = Literal["smoke", "full", "edge", "load", "all"]


class GuardrailError(RuntimeError):
    """Raised before a runner is allowed to execute."""


class Guardrails(BaseModel):
    model_config = ConfigDict(frozen=True)

    allowed_envs: frozenset[str] = frozenset({"local", "mock", "qa", "dev", "staging"})
    denied_envs: frozenset[str] = frozenset({"prod", "production", "live"})
    require_load_opt_in: bool = True
    max_vus: int = 50
    max_rps: int = 200
    max_duration_seconds: int = 300

    @classmethod
    def from_mapping(cls, raw: dict[str, Any] | None) -> Guardrails:
        if not raw:
            return cls()
        filtered = {key: value for key, value in raw.items() if key in cls.model_fields}
        return cls.model_validate(filtered)

    # Pydantic's legacy BaseModel.validate classmethod is unrelated to this policy check.
    def validate(  # type: ignore[override]
        self,
        *,
        target_env: str,
        mode: Mode | str,
        profile: str = "load",
        allow_load: bool = False,
        vus: int | None = None,
        rps: int | None = None,
        duration_seconds: int | None = None,
    ) -> None:
        env = target_env.strip().lower()
        if env in self.denied_envs:
            raise GuardrailError(f"target_env '{env}' is explicitly denied; production load is not permitted")
        if env not in self.allowed_envs:
            raise GuardrailError(f"target_env '{env}' is not in the non-prod allowlist")
        if mode in {"load", "all"} and self.require_load_opt_in and not allow_load:
            raise GuardrailError("load execution requires explicit --allow-load / allow_load opt-in")
        if vus is not None and vus > self.max_vus:
            raise GuardrailError(f"VU count {vus} exceeds cap {self.max_vus}")
        if rps is not None and rps > self.max_rps:
            raise GuardrailError(f"RPS {rps} exceeds cap {self.max_rps}")
        if duration_seconds is not None and duration_seconds > self.max_duration_seconds:
            raise GuardrailError(f"duration {duration_seconds}s exceeds cap {self.max_duration_seconds}s")

    def as_dict(self) -> dict[str, Any]:
        data = self.model_dump(mode="json")
        data["allowed_envs"] = sorted(self.allowed_envs)
        data["denied_envs"] = sorted(self.denied_envs)
        return data


class ProfileCaps(BaseModel):
    vus: int = 10
    duration_seconds: int = 30


def parse_profiles(raw: dict[str, Any] | None) -> dict[str, ProfileCaps]:
    profiles: dict[str, ProfileCaps] = {}
    for name, values in (raw or {}).items():
        if isinstance(values, dict):
            profiles[str(name)] = ProfileCaps.model_validate(values)
    return profiles
