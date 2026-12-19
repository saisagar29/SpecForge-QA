# SpecForge QA — Architecture

## 1. Purpose

SpecForge QA is a spec-first quality gate. It ingests product and service specifications from a repository, derives a deterministic Requirement Traceability Matrix (RTM), synthesises functional/adversarial scenarios and load profiles, executes them in mock or non-prod environments, and reports failures against exact spec clauses.

Design constraints:

1. **GitHub-first** — the repository is the source of truth; diffs drive re-testing.
2. **Mobile-triggerable** — all entry points are safe by default.
3. **Zero paid SaaS lock-in** — no required hosted service or proprietary SDK.
4. **Reproducible** — deterministic generators; LLM synthesis is opt-in.

## 2. Data flow

```mermaid
flowchart LR
    A[specs/*.md, *.json, thresholds.yaml] --> B[spec_parser]
    B --> C[SpecSnapshot + content hashes]
    C --> D[diff_snapshots]
    D --> E[SpecDiff: added/changed/removed/impacted]
    C --> F[scenario_gen/planner]
    F --> G[deterministic catalog]
    F --> H[SynthesisProvider: none/mock/openai-compatible]
    G --> I[TestPlan: Scenario[], Assertion[]]
    H --> I
    I --> J[pytest_gen -> generated/tests]
    I --> K[k6_gen -> generated/k6]
    C --> L[RTM builder]
    J --> M[runners/pytest_runner]
    K --> N[runners/k6_runner]
    N --> O[Guardrails validate]
    M --> P[pytest_plugin sidecar]
    N --> Q[k6-summary.json -> gates]
    P --> R[reporter]
    Q --> R
    L --> R
    R --> S[report.json, junit-final.xml, summary.md, github-comment.md]
    S --> T[GitHub PR/Issue comment]
```

### Stage responsibilities

| Stage | Module | Contract |
| --- | --- | --- |
| Ingest | `packages/spec_parser/` | `SpecSource.snapshot() -> SpecSnapshot`; clause IDs are `^[A-Z]{2,8}-\d{3}$` |
| Diff | `packages/spec_parser/diff.py` | content-hash comparison + reverse dependency transitive closure |
| Trace | `packages/spec_parser/rtm.py` | clause → scenarios → test node IDs → outcome |
| Synthesise | `packages/scenario_gen/` | pure functions; no network unless a provider is explicitly configured |
| Execute | `packages/runners/` | subprocess isolation for pytest/k6; guardrails before load |
| Report | `packages/reporter/` | Pydantic models → JSON, JUnit, Markdown, GitHub comment |

## 3. Spec diffing and impact

Each `Requirement` carries a SHA-256 of its normalised body. `diff_snapshots(base, head)` computes:

- `added` / `removed` by clause-ID set difference
- `changed` by content-hash mismatch
- `impacted` by walking reverse `**Depends:**` edges from added/changed clauses (transitive closure)

`--impacted-only` then filters the `TestPlan` to `impacted ∩ head.clause_ids`. If a diff contains only removals, the planner falls back to the full suite so a PR can never silently produce a vacuous pass.

## 4. Execution model

### pytest

Generated suites are ordinary pytest files. Each test:

1. carries `@pytest.mark.spec("ORD-001")`, `@pytest.mark.kind("edge")`,
2. calls `record_property("spec_clause", ...)`,
3. uses the `spec_client` fixture from `generated/tests/conftest.py`,
4. asserts the status code and dotted-path body assertions.

`packages/runners/pytest_plugin.py` records `item.user_properties` into `artifacts/pytest-results.json`, preserving clause linkage even when assertions fail.

`SpecClient` uses `packages/runners/mock_service.handle()` in-process by default. If `SPECFORGE_TARGET_URL` is set, it performs real HTTP requests with the same interface. The local k6 target (`mock_target.py`) is a `ThreadingHTTPServer` around the same `handle()` function, so both runners exercise identical behaviour.

### k6

`run_k6()`:

1. calls `Guardrails.validate()` **before** starting anything,
2. starts the local mock target when `target_env=mock`,
3. invokes `k6 run --summary-export artifacts/k6-summary.json <generated script>`,
4. evaluates p95/p99 latency, error rate and throughput from the summary JSON (tolerating both `values.p(95)` and `p95` shapes),
5. skips cleanly with `status=skipped` when k6 is absent — gates are not silently treated as passing.

## 5. Safety guardrails

| Risk | Control | Location |
| --- | --- | --- |
| Mobile user points load at production | non-prod allowlist + explicit deny list | `guardrails.py`, workflow choice inputs |
| Accidental DDoS from a phone | VU/RPS/duration caps embedded in generated k6 scripts and re-checked in Python | `guardrails.py`, `k6_gen.py` |
| Comment injects arbitrary file paths | strict command grammar, clause-ID regex, threshold-key allowlist | `cli/issueops.py` |
| Untrusted contributor triggers edits | `author_association` gate in IssueOps workflow | `specforge-issueops.yml` |
| Secret leakage | no secrets in code; env-only provider config; generated tests use `Bearer mock-token` | `llm.py`, `catalog.py` |
| Vacuous pass on empty diff | fallback to full plan; pytest exit 5 mapped to `skipped` | `orchestrator.py`, `pytest_runner.py` |
| Report comment too large for GitHub API | 60,000-character cap | `reporter/github_comment.py` |

Order of enforcement: workflow input constraints → CLI argument parsing → `Guardrails.validate()` → generated script caps → k6 thresholds.

## 6. Report semantics

`overall_status` is `failed` if any runner failed/errored or any gate failed; `skipped` only if every executed runner was skipped/not run; otherwise `passed`. Every `Failure` carries a clause ID, title, source file and line number, so PR comments link directly to `specs/...#L<n>`.

## 7. Extension boundaries for IP review

The following are deliberately isolated seams. They are **candidate boundaries for IP/patent evaluation only**; no patent is claimed by this repository.

1. **Impact-weighted scenario selection** — reverse-dependency closure from content-hashed clauses into a minimised test plan (`diff.py` + `planner.py`).
2. **Deterministic adversarial catalog keyed by semantic tags** — tag→fault-model mapping that emits reproducible boundary/idempotency/RBAC/SLA scenarios without an LLM (`catalog.py`).
3. **Clause-preserving instrumentation** — pytest marker + `record_property` + sidecar JSON that survives failures and maps runtime evidence back to a Markdown/OpenAPI line (`pytest_plugin.py` + `rtm.py`).
4. **Guardrail-gated mobile test dispatch** — a single validation choke point that couples workflow input choices, Python policy and generated k6 caps (`guardrails.py`, workflows).
5. **Provider-agnostic synthesis adapter** — a narrow protocol allowing any LLM/vendor to be swapped without touching planning or generation (`llm.py`).
6. **Shared mock behaviour core** — one pure handler powering both in-process functional tests and HTTP load tests, enabling equivalent semantics across modes (`mock_service.py`).

Each seam has a single module boundary and a typed interface, so an implementation can be replaced or evaluated independently.

## 8. Known MVP limitations

- GraphQL operation ingestion is not implemented yet; OpenAPI operations and JSON/FSM documents are.
- UI/E2E flows are represented as spec clauses but have no browser runner in the MVP; the scenario model supports a `kind` extension.
- The mock service models representative product/service semantics only; real targets must supply their own behaviour.
- LLM output is validated into Pydantic models but is not sandboxed; run untrusted providers only in CI with no repository write token.
