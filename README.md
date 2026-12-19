# SpecForge QA

Automated quality engineering for **product** systems (REST/GraphQL APIs, event pipelines, UI/E2E flows) and **service** systems (SLA workflows, ticketing state machines, webhook/integration chains, billing/fulfillment lifecycles).

SpecForge turns repository-hosted specifications into executable `pytest` suites and `k6` load profiles, runs them against an offline mock target or a non-prod endpoint, and emits a report that maps every failure back to the exact spec clause.

- ✅ Python 3.11+, Pydantic v2, strict type hints
- ✅ Deterministic scenario synthesis + pluggable, provider-agnostic LLM interface (off by default)
- ✅ Adversarial catalog: boundaries, idempotency retries, out-of-order webhooks, partial failures, auth/RBAC, timezone/currency rounding, SLA breaches, invalid state transitions
- ✅ GitHub-first: spec diffing, RTM, PR comments, `workflow_dispatch`, IssueOps slash commands
- ✅ Zero paid SaaS lock-in; no hardcoded secrets; mock/offline mode out of the box
- ✅ Non-prod allowlist, explicit load opt-in, hard VU/RPS/duration caps

---

## Quickstart (offline, no k6 required)

```bash
python -m pip install -e ".[dev]"

# 1. Ingest specs, diff against the previous snapshot, build the RTM
specforge parse --spec-path specs --out artifacts

# 2. Generate pytest + k6 suites from the specs
specforge generate --spec-path specs --out generated

# 3. Run the functional/edge suite against the in-process mock target
specforge run --mode full

# 4. Reformat the report
specforge report --format markdown
```

`specforge run --mode full` writes `artifacts/report.json`, `artifacts/junit-final.xml`, `artifacts/summary.md`, and `artifacts/github-comment.md`.

To run the bundled self-tests:

```bash
python -m pytest tests -q
```

---

## Execution modes

| Mode | pytest | k6 | Notes |
| --- | --- | --- | --- |
| `smoke` | happy/functional only | no | fastest PR gate |
| `full` | all generated functional + edge cases | no | default CLI mode |
| `edge` | adversarial cases only | no | boundaries, retries, RBAC, SLA, FSM |
| `load` | no | yes | requires `--allow-load` |
| `all` | yes | yes | requires `--allow-load` |

Load example (k6 skipped gracefully if the binary is not installed):

```bash
specforge run --mode load --profile spike --allow-load --target-env mock
```

The Python runner starts a local HTTP mock target automatically when `target_env=mock`, so k6 has a real endpoint at `http://127.0.0.1:<port>`. To hit a real non-prod environment:

```bash
specforge run --mode all --allow-load --target-env staging --base-url https://staging.example.com
```

Install k6 from <https://k6.io/docs/get-started/installation/>. Gate thresholds live in `specs/thresholds.yaml` (`p95_ms`, `p99_ms`, `error_rate_max`, `throughput_min_rps`) and are evaluated from `artifacts/k6-summary.json` even if k6 itself exits non-zero.

---

## CLI reference

```text
specforge parse    [--spec-path specs] [--out artifacts] [--base-ref SHA] [--json PATH]
specforge generate [--spec-path specs] [--out generated] [--mode full] [--impacted-only]
specforge run      [--mode full] [--target-env mock] [--profile load]
                   [--allow-load] [--base-ref SHA] [--base-url URL]
                   [--impacted-only] [--focus TAG] [--thresholds specs/thresholds.yaml]
specforge report   [--input artifacts/report.json] [--format json|markdown|github-comment|junit] [--out PATH]
specforge issueops --comment "/specforge ..." [--repo-root .] [--json PATH]
```

`--impacted-only` reads `artifacts/spec-diff.json` (written by `parse`) and runs only scenarios for changed or added clauses plus their transitive dependents via `**Depends:**`.

---

## Authoring specs

Markdown clauses use a stable ID and fenced metadata fields:

```markdown
## ORD-004 — Quantity boundary values
**Requirement:** Quantities of 0 and 1001 must be rejected.
**When:** `POST /api/v1/orders` with `quantity=0`
**Then:** `422` with `error=quantity_out_of_range`
**Request:** POST /api/v1/orders {"sku":"SKU-1","quantity":0,"currency":"USD"}
**Expect:** 422
**Headers:** X-Role: buyer
**Severity:** high
**Tags:** boundary, edge, validation
**Depends:** ORD-001
```

Supported sources in `specs/`:

- `*.md` — product specs, SLA runbooks, lifecycle docs
- `*.json` with `openapi` — contract source (each operation becomes a clause)
- `*.json` with `states`/`transitions` — service state machine (allowed + forbidden transitions)
- `thresholds.yaml` — k6 gates, profiles and guardrail caps

See `specs/product/` and `specs/service/` for complete examples.

---

## GitHub setup

### 1. Permissions and configuration

1. Enable **Settings → Actions → General → Workflow permissions → Read and write**.
2. Add a repository variable `SPECFORGE_TARGET_URL` only if you have a staging endpoint. Leave it unset for mock mode.
3. `GITHUB_TOKEN` is used for spec diffing and PR comments; no extra secret is required.
4. Install with `pip install -e ".[dev]"` in CI (the workflows do this for you).

### 2. Automatic triggers

- `push` to `specs/**`, `packages/**`, `k6_scripts/**`, or `pyproject.toml` → `specforge-ci.yml`
- `pull_request` touching those paths → spec diff against the PR base, full gate, upserted PR comment
- Manual `workflow_dispatch` → configurable `target_env`, `mode`, `spec_path`, `profile`, `allow_load`

### 3. GitHub Mobile

Open **Actions → SpecForge Mobile Dispatch → Run workflow** on your phone. The target environment is a fixed choice list (`mock`, `qa`, `dev`, `staging`); production is not selectable. Load modes still require the explicit `allow_load` checkbox and are re-validated by Python guardrails before k6 starts.

### 4. Slash commands (Issues and PRs)

Comment from GitHub Mobile or the web UI:

```text
/specforge run smoke
/specforge run load            # dispatch is forced to mock-only; load is not auto-approved
/specforge focus edge
/specforge threshold p95_ms 250
/specforge spec ORD-004 Clarify boundary note
```

`specforge-issueops.yml` only accepts commands from `OWNER`, `MEMBER`, or `COLLABORATOR`. For edit commands it creates a branch, commits the requested YAML/spec change and opens a PR with you as assignee. For `run`/`focus` it dispatches a **mock-only** CI run with `allow_load=false`.

---

## Safety guardrails

Configured in `specs/thresholds.yaml` and enforced in `packages/runners/guardrails.py` before any runner starts:

| Guardrail | Default | Purpose |
| --- | --- | --- |
| `allowed_envs` | `local, mock, qa, dev, staging` | deny-by-default target selection |
| `denied_envs` | `prod, production, live` | hard block even if allowlist is edited |
| `require_load_opt_in` | `true` | `--allow-load` / workflow checkbox mandatory |
| `max_vus` | `50` | caps k6 concurrency |
| `max_rps` | `200` | caps generated request rate |
| `max_duration_seconds` | `300` | caps soak/spike duration |

Mobile dispatches additionally constrain `target_env` to a choice list and never forward `allow_load=true` from IssueOps. Generated k6 scripts embed the same caps.

---

## Artifacts

| File | Description |
| --- | --- |
| `artifacts/report.json` | canonical report: runs, RTM, gates, failures, summary |
| `artifacts/junit-final.xml` | pytest JUnit + k6 gate test cases |
| `artifacts/summary.md` | human-readable Markdown summary |
| `artifacts/github-comment.md` | ready-to-post PR/Issue comment (clause links, size-limited) |
| `artifacts/k6-summary.json` | k6 summary used for threshold evaluation |
| `artifacts/spec-diff.json` | added/changed/removed/impacted clauses |
| `artifacts/plan.json` | generated scenario plan |

---

## Provider-agnostic LLM synthesis

Synthesis is disabled by default (`SPECFORGE_LLM_PROVIDER=none`), which keeps generation deterministic. Set:

```bash
SPECFORGE_LLM_PROVIDER=openai-compatible
SPECFORGE_LLM_BASE_URL=https://your-provider.example/v1
SPECFORGE_LLM_MODEL=your-model
SPECFORGE_LLM_API_KEY=...   # from your secret manager, never committed
```

The adapter only uses `urllib` and the generic `/chat/completions` contract. `SPECFORGE_LLM_PROVIDER=mock` exercises the same code path offline. See `docs/architecture.md` for extension boundaries.

---

## Repository layout

See `docs/architecture.md`. In short: `packages/spec_parser` → `packages/scenario_gen` → `packages/runners` → `packages/reporter`, orchestrated by `packages/cli/main.py`; `k6_scripts/` holds base profiles; `.github/workflows/` holds the GitHub-native control plane.

## License

MIT
