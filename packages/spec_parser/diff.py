"""Spec diffing with transitive impact analysis."""

from __future__ import annotations

from .models import SpecDiff, SpecSnapshot


def diff_snapshots(base: SpecSnapshot, head: SpecSnapshot) -> SpecDiff:
    """Compare two snapshots and resolve dependents of changed clauses."""
    base_ids = set(base.requirements)
    head_ids = set(head.requirements)

    added = head_ids - base_ids
    removed = base_ids - head_ids
    changed = {
        clause_id
        for clause_id in head_ids & base_ids
        if head.requirements[clause_id].content_hash != base.requirements[clause_id].content_hash
    }

    reverse: dict[str, set[str]] = {clause_id: set() for clause_id in head_ids}
    for clause_id, requirement in head.requirements.items():
        for dependency in requirement.depends_on:
            if dependency in reverse:
                reverse[dependency].add(clause_id)

    impacted: set[str] = set()
    frontier = list(added | changed)
    while frontier:
        clause_id = frontier.pop()
        if clause_id in impacted:
            continue
        impacted.add(clause_id)
        frontier.extend(reverse.get(clause_id, set()) - impacted)

    # Removed clauses cannot be executed against head; keep them visible for the RTM.
    return SpecDiff(
        base_signature=base.signature,
        head_signature=head.signature,
        added=tuple(sorted(added)),
        removed=tuple(sorted(removed)),
        changed=tuple(sorted(changed)),
        impacted=tuple(sorted(impacted)),
    )


def diff_from_file(base_snapshot: SpecSnapshot, path: str) -> SpecDiff:
    """Load a previously persisted snapshot from JSON."""
    import json
    from pathlib import Path

    source = Path(path)
    if not source.exists():
        return SpecDiff(
            base_signature=base_signature_placeholder(base_snapshot),
            head_signature=base_snapshot.signature,
        )
    payload = json.loads(source.read_text(encoding="utf-8"))
    return diff_snapshots(SpecSnapshot.model_validate(payload), base_snapshot)


def base_signature_placeholder(head: SpecSnapshot) -> str:
    return head.signature
