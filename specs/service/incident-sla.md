# Incident Response — Service SLA Runbook

## SLA-001 — P1 acknowledgement target
**Requirement:** A P1 incident must be acknowledged within 15 minutes of creation.
**Given:** an incident with severity `P1`
**When:** the SLA policy is evaluated at `elapsed_minutes=15`
**Then:** `breached` is `false`
**Request:** GET /api/v1/sla/policies/P1?elapsed_minutes=15
**Expect:** 200
**Severity:** critical
**Tags:** sla, happy, contract

## SLA-002 — SLA breach condition
**Requirement:** A P1 incident not acknowledged within 15 minutes is breached and must be escalated.
**Given:** `elapsed_minutes=16`
**When:** the SLA policy is evaluated
**Then:** the response has `breached=true` and `escalate=true`
**Request:** GET /api/v1/sla/policies/P1?elapsed_minutes=16
**Expect:** 200
**Severity:** critical
**Tags:** sla, breach, edge

## SLA-003 — Business-hours calendar handling
**Requirement:** SLA clocks pause outside business hours in the incident's configured timezone.
**Given:** `X-Timezone: America/Los_Angeles` and `elapsed_minutes=1200` on a weekend
**When:** the policy is evaluated
**Then:** `breached` is `false` because the clock is paused
**Request:** GET /api/v1/sla/policies/P1?elapsed_minutes=1200
**Expect:** 200
**Headers:** X-Timezone: America/Los_Angeles
**Severity:** medium
**Tags:** sla, timezone, edge
