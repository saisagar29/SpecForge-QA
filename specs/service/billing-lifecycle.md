# Billing & Fulfillment — Service Lifecycle Specification

## BIL-001 — Currency rounding is deterministic
**Requirement:** Monetary amounts are rounded half-to-even to two decimal places and must not drift across retries.
**Given:** an invoice amount of `10.005` in `USD`
**When:** `POST /api/v1/billing/invoices`
**Then:** `total` is `10.00` and `currency` is `USD`
**Request:** POST /api/v1/billing/invoices {"amount":"10.005","currency":"USD","customer":"C-1"}
**Expect:** 201
**Severity:** critical
**Tags:** currency, rounding, edge, contract

## BIL-002 — Invoice creation is idempotent
**Requirement:** Replaying the same invoice request with the same idempotency key returns the original invoice.
**Given:** an invoice created with `Idempotency-Key: inv-1`
**When:** the request is retried
**Then:** the response is `200` with the same `id` and `total`
**Request:** POST /api/v1/billing/invoices {"amount":"10.005","currency":"USD","customer":"C-1"}
**Expect:** 201
**Severity:** high
**Tags:** idempotency, retry, edge

## BIL-003 — Fulfillment starts only after settlement
**Requirement:** A fulfillment job is queued only after the invoice is `settled`; unsettled invoices must not queue jobs.
**Given:** an invoice in state `pending`
**When:** `POST /api/v1/billing/fulfillment` is called
**Then:** the API returns `409` and no job is queued
**Request:** POST /api/v1/billing/fulfillment {"invoice_id":"INV-EXAMPLE"}
**Expect:** 409
**Severity:** high
**Tags:** state, lifecycle, edge

## BIL-004 — Unauthorized billing access
**Requirement:** Callers without a bearer token receive `401` for all billing endpoints.
**Given:** no `Authorization` header
**When:** `POST /api/v1/billing/invoices`
**Then:** the API returns `401`
**Request:** POST /api/v1/billing/invoices {"amount":"1.00","currency":"USD","customer":"C-1"}
**Expect:** 401
**Severity:** high
**Tags:** auth, edge

## BIL-005 — Dependent clause: invoice rounding feeds ledger
**Requirement:** Ledger entries use the rounded `total` from BIL-001, never the raw amount.
**Depends:** BIL-001
**Given:** invoice total `10.00` from raw amount `10.005`
**When:** the ledger entry is read
**Then:** `amount` equals `10.00`
**Request:** GET /api/v1/billing/ledger/INV-EXAMPLE
**Expect:** 200
**Severity:** medium
**Tags:** currency, contract
