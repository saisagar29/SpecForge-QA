"""Provider-agnostic spec source with local and GitHub REST implementations.

No third-party SDK or paid service is required. The GitHub implementation uses
the public REST API through :mod:`urllib` and works with ``GITHUB_TOKEN`` or
an unauthenticated token for public repositories.
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any, Protocol
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from . import build_snapshot
from .models import SpecSnapshot

_ALLOWED_SUFFIXES = (".md", ".json")


class SpecSource(Protocol):
    """Minimal interface implemented by every spec backend."""

    def snapshot(self) -> SpecSnapshot: ...


class LocalSpecSource:
    """Read specs from a checked-out directory."""

    def __init__(self, root: str | Path = "specs") -> None:
        self._root = Path(root)

    def snapshot(self) -> SpecSnapshot:
        files: dict[str, str] = {}
        if self._root.exists():
            for path in sorted(self._root.rglob("*")):
                if not path.is_file() or path.name.startswith("."):
                    continue
                if path.suffix.lower() not in _ALLOWED_SUFFIXES:
                    continue
                files[path.relative_to(self._root.parent).as_posix()] = path.read_text(encoding="utf-8")
        root_name = self._root.relative_to(self._root.parent).as_posix().rstrip("/")
        return build_snapshot(files, root=root_name)


class GitHubSpecSource:
    """Read specs at a GitHub ref without cloning the repository."""

    def __init__(
        self,
        repository: str,
        ref: str,
        token: str | None = None,
        api_base: str = "https://api.github.com",
        root: str = "specs",
    ) -> None:
        if "/" not in repository:
            raise ValueError("repository must be 'owner/name'")
        self._repository = repository
        self._ref = ref
        self._token = token
        self._api_base = api_base.rstrip("/")
        self._root = root

    @classmethod
    def from_env(cls, ref: str | None = None, root: str = "specs") -> GitHubSpecSource:
        repository = os.environ.get("GITHUB_REPOSITORY", "")
        if not repository:
            raise ValueError("GITHUB_REPOSITORY is not set")
        selected = ref or os.environ.get("SPECFORGE_BASE_SHA") or os.environ.get("GITHUB_SHA", "HEAD")
        return cls(
            repository=repository,
            ref=selected,
            token=os.environ.get("GITHUB_TOKEN") or None,
            root=root,
        )

    def snapshot(self) -> SpecSnapshot:
        tree = self._get(f"/repos/{self._repository}/git/trees/{self._ref}?recursive=1")
        files: dict[str, str] = {}
        for entry in tree.get("tree", []):
            if entry.get("type") != "blob":
                continue
            path = str(entry.get("path", ""))
            if not path.startswith(f"{self._root}/") or path.startswith(f"{self._root}/."):
                continue
            if not path.endswith(_ALLOWED_SUFFIXES):
                continue
            blob = self._get(f"/repos/{self._repository}/git/blobs/{entry['sha']}")
            content = blob.get("content", "")
            if blob.get("encoding") == "base64":
                content = base64.b64decode(content).decode("utf-8")
            files[path] = content
        return build_snapshot(files, root=self._root)

    def _get(self, endpoint: str) -> dict[str, Any]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "specforge-qa/0.1",
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        request = Request(f"{self._api_base}{endpoint}", headers=headers)
        try:
            with urlopen(request, timeout=20) as response:  # noqa: S310 - fixed https base by default
                payload = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise RuntimeError(f"GitHub API error {exc.code} for {endpoint}") from exc
        if not isinstance(payload, dict):
            raise RuntimeError(f"unexpected GitHub API response for {endpoint}")
        return payload
