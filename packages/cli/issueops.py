"""Safe parser and applier for GitHub Mobile slash commands.

Allowed examples::

    /specforge run load
    /specforge focus edge
    /specforge threshold p95 250
    /specforge spec ORD-004 Expand boundary note

Commands are parsed strictly. No arbitrary paths, shell fragments or secrets
can be injected from an issue/PR comment.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml

Action = Literal["run", "focus", "threshold", "spec", "unknown"]
_MODES = frozenset({"smoke", "full", "edge", "load", "all"})
_THRESHOLD_KEYS = frozenset({"p95_ms", "p99_ms", "error_rate_max", "throughput_min_rps"})
_CLAUSE_RE = re.compile(r"^[A-Z]{2,8}-\d{3}$")
_COMMAND_RE = re.compile(r"^\s*/specforge\s+([a-z_]+)\b(.*)$", re.IGNORECASE)


@dataclass
class ParsedCommand:
    action: Action
    raw: str
    args: list[str] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        return self.action != "unknown"


def parse_command(text: str) -> ParsedCommand:
    """Parse the first ``/specforge`` command found in a comment."""
    for line in text.splitlines():
        match = _COMMAND_RE.match(line)
        if not match:
            continue
        action = match.group(1).lower()
        if action not in {"run", "focus", "threshold", "spec"}:
            return ParsedCommand(action="unknown", raw=line.strip())
        args = shlex_split(match.group(2))
        return ParsedCommand(action=action, raw=line.strip(), args=args)  # type: ignore[arg-type]
    return ParsedCommand(action="unknown", raw=text.strip().splitlines()[0] if text.strip() else "")


def shlex_split(value: str) -> list[str]:
    import shlex

    try:
        return shlex.split(value, comments=False, posix=True)
    except ValueError:
        return value.split()


def apply_command(command: ParsedCommand, root: str | Path = ".") -> list[str]:
    """Apply a parsed command to the checkout; return changed relative paths."""
    if not command.valid:
        raise ValueError(f"unsupported command: {command.raw}")
    base = Path(root)

    if command.action in {"run", "focus"}:
        if not command.args or command.args[0].lower() not in _MODES:
            raise ValueError(f"mode must be one of {sorted(_MODES)}")
        mode = command.args[0].lower()
        target = base / "specs" / ".specforge-focus.yaml"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            yaml.safe_dump(
                {"mode": mode, "target_env": "mock", "allow_load": False, "source": command.raw},
                sort_keys=True,
            ),
            encoding="utf-8",
        )
        return [_relative(target, base)]

    if command.action == "threshold":
        if len(command.args) != 2:
            raise ValueError("usage: /specforge threshold <p95_ms|p99_ms|error_rate_max|throughput_min_rps> <value>")
        key, raw_value = command.args
        if key not in _THRESHOLD_KEYS:
            raise ValueError(f"threshold key must be one of {sorted(_THRESHOLD_KEYS)}")
        value = float(raw_value)
        if not 0 < value <= 100000:
            raise ValueError("threshold value must be between 0 and 100000")
        target = base / "specs" / "thresholds.yaml"
        config = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
        if not isinstance(config, dict):
            raise ValueError("thresholds.yaml must be a mapping")
        config.setdefault("gates", {})[key] = value
        target.write_text(yaml.safe_dump(config, sort_keys=True), encoding="utf-8")
        return [_relative(target, base)]

    if command.action == "spec":
        if len(command.args) < 2:
            raise ValueError("usage: /specforge spec <CLAUSE-ID> <note>")
        clause_id = command.args[0].upper()
        if not _CLAUSE_RE.match(clause_id):
            raise ValueError("clause id must look like ORD-004")
        note = " ".join(command.args[1:])
        if len(note) > 400:
            raise ValueError("spec note is too long (max 400 characters)")
        return [_upsert_note(base, clause_id, note)]

    raise ValueError(f"unsupported command: {command.raw}")  # pragma: no cover


def dispatch_inputs(command: ParsedCommand) -> dict[str, str]:
    """Inputs for a safe, mock-only CI dispatch from a comment."""
    if command.action in {"run", "focus"} and command.args:
        mode = command.args[0].lower()
        if mode in _MODES:
            return {
                "target_env": "mock",
                "mode": mode,
                "spec_path": "specs",
                "profile": "load",
                "allow_load": "false",
                "focus": mode if mode == "edge" else "",
            }
    return {}


def _upsert_note(base: Path, clause_id: str, note: str) -> str:
    heading = re.compile(r"^#{2,4}\s+" + re.escape(clause_id) + r"\b", re.IGNORECASE)
    any_heading = re.compile(r"^#{2,4}\s+[A-Z]{2,8}-\d{3}\b")
    for path in sorted((base / "specs").rglob("*.md")):
        lines = path.read_text(encoding="utf-8").splitlines()
        for index, line in enumerate(lines):
            if not heading.match(line):
                continue
            end = len(lines)
            for following in range(index + 1, len(lines)):
                if any_heading.match(lines[following]):
                    end = following
                    break
            lines.insert(end, f"**Mobile note:** {note}")
            path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
            return _relative(path, base)
    raise ValueError(f"clause {clause_id} not found in specs/")


def _relative(path: Path, base: Path) -> str:
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def apply_payload(text: str, root: str | Path = ".") -> dict[str, Any]:
    """Parse, apply and describe a command for workflow consumption."""
    command = parse_command(text)
    changed = apply_command(command, root)
    return {
        "action": command.action,
        "raw": command.raw,
        "changed_files": changed,
        "dispatch_inputs": dispatch_inputs(command),
    }
