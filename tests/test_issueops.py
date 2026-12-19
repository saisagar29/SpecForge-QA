from __future__ import annotations

from pathlib import Path

import yaml

from packages.cli.issueops import apply_command, apply_payload, dispatch_inputs, parse_command

ROOT = Path(__file__).resolve().parents[1]


def test_parse_commands() -> None:
    assert parse_command("/specforge run load").action == "run"
    assert parse_command("please\n/specforge focus edge").args == ["edge"]
    assert parse_command("/specforge threshold p95_ms 250").action == "threshold"
    assert parse_command("/specforge delete everything").valid is False
    assert "/specforge" in parse_command("").raw or parse_command("").raw == ""


def test_focus_and_threshold_edits_are_safe(tmp_path: Path) -> None:
    (tmp_path / "specs").mkdir()
    (tmp_path / "specs/thresholds.yaml").write_text((ROOT / "specs/thresholds.yaml").read_text(encoding="utf-8"))

    changed = apply_command(parse_command("/specforge focus edge"), tmp_path)
    assert changed == ["specs/.specforge-focus.yaml"]
    focus = yaml.safe_load((tmp_path / "specs/.specforge-focus.yaml").read_text(encoding="utf-8"))
    assert focus["mode"] == "edge"
    assert focus["allow_load"] is False

    changed = apply_command(parse_command("/specforge threshold p95_ms 250"), tmp_path)
    assert changed == ["specs/thresholds.yaml"]
    config = yaml.safe_load((tmp_path / "specs/thresholds.yaml").read_text(encoding="utf-8"))
    assert config["gates"]["p95_ms"] == 250.0


def test_spec_note_is_inserted_under_clause(tmp_path: Path) -> None:
    source = tmp_path / "specs"
    source.mkdir()
    target = source / "demo.md"
    target.write_text("## ORD-004 - Boundary\n**Requirement:** x\n\n## ORD-005 - Next\n**Requirement:** y\n")
    changed = apply_command(parse_command("/specforge spec ORD-004 mobile note"), tmp_path)
    assert changed == ["specs/demo.md"]
    content = target.read_text(encoding="utf-8")
    assert "**Mobile note:** mobile note" in content
    assert content.index("**Mobile note:**") < content.index("## ORD-005")


def test_rejects_unsafe_inputs(tmp_path: Path) -> None:
    import pytest

    with pytest.raises(ValueError):
        apply_command(parse_command("/specforge run production"), tmp_path)
    with pytest.raises(ValueError):
        apply_command(parse_command("/specforge threshold ../../etc/passwd 1"), tmp_path)
    with pytest.raises(ValueError):
        apply_command(parse_command("/specforge spec ../../ORD-001 note"), tmp_path)
    assert dispatch_inputs(parse_command("/specforge run load"))["allow_load"] == "false"


def test_apply_payload_returns_dispatch_inputs(tmp_path: Path) -> None:
    (tmp_path / "specs").mkdir()
    payload = apply_payload("/specforge focus edge", tmp_path)
    assert payload["action"] == "focus"
    assert payload["dispatch_inputs"]["target_env"] == "mock"
