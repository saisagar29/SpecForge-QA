# Orders API — Product Specification

Scope: public ordering surface used by buyers. All clauses are independently testable.

## ORD-001 — Create order (happy path)
**Requirement:** A buyer can create an order with a SKU and a quantity between 1 and 1000 inclusive.
**Given:** a valid bearer token and role `buyer`
**When:** `POST /api/v1/orders` with `{"sku":"SKU-1","quantity":2,"currency":"USD"}`
**Then:** the API returns `201` with an `id` and `status=created`
**Request:** POST /api/v1/orders {"sku":"SKU-1","quantity":2,"currency":"USD"}
**Expect:** 201
**Severity:** critical
**Tags:** happy, contract, auth

## ORD-002 — Retry with idempotency key
**Requirement:** Replaying a create request with the same `Idempotency-Key` must not create a second order.
**Given:** an order was created with `Idempotency-Key: idem-1`
**When:** the identical request is replayed with the same key
**Then:** the API returns `200` with the original order `id`
**Request:** POST /api/v1/orders {"sku":"SKU-1","quantity":2,"currency":"USD"}
**Expect:** 201
**Severity:** critical
**Tags:** idempotency, edge, retry

## ORD-003 — RBAC mismatch is rejected
**Requirement:** A caller with role `viewer` must not be able to create orders.
**Given:** a valid bearer token with role `viewer`
**When:** `POST /api/v1/orders`
**Then:** the API returns `403` and no order is created
**Request:** POST /api/v1/orders {"sku":"SKU-1","quantity":1,"currency":"USD"}
**Expect:** 403
**Headers:** X-Role: viewer
**Severity:** high
**Tags:** auth, rbac, edge

## ORD-004 — Quantity boundary values
**Requirement:** Quantities of 0 and 1001 are outside the supported range and must be rejected with `422`.
**Given:** a valid buyer token
**When:** `POST /api/v1/orders` with `quantity` of `0` or `1001`
**Then:** the API returns `422` and a machine-readable `error=quantity_out_of_range`
**Request:** POST /api/v1/orders {"sku":"SKU-1","quantity":0,"currency":"USD"}
**Expect:** 422
**Severity:** high
**Tags:** boundary, edge, validation

## ORD-005 — Partial downstream failure
**Requirement:** If the inventory service fails on the first attempt, a retry with the same idempotency key succeeds without duplicating the order.
**Given:** `X-SpecForge-Fail: downstream` on the first attempt
**When:** the caller retries without the failure header
**Then:** the first response is `502` and the retry is `200` with exactly one order persisted
**Request:** POST /api/v1/orders {"sku":"SKU-1","quantity":1,"currency":"USD"}
**Expect:** 201
**Severity:** critical
**Tags:** partial_failure, retry, edge

## ORD-006 — Order lookup
**Requirement:** A buyer can retrieve their own order by id; unknown ids return `404`.
**Given:** an existing order id
**When:** `GET /api/v1/orders/{id}`
**Then:** the API returns `200` with the order, or `404` for an unknown id
**Request:** GET /api/v1/orders/ORD-EXAMPLE
**Expect:** 200
**Severity:** medium
**Tags:** happy, contract
