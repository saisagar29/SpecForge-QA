# Event Pipeline — Product Specification

## EVT-001 — Webhook events are accepted in order
**Requirement:** The event receiver acknowledges webhook deliveries with monotonically increasing sequence numbers.
**Given:** a valid bearer token
**When:** `POST /api/v1/webhooks/orders` with `{"sequence":1,"event":"order.created"}`
**Then:** the API returns `200` with `accepted=true`
**Request:** POST /api/v1/webhooks/orders {"sequence":1,"event":"order.created"}
**Expect:** 200
**Severity:** high
**Tags:** happy, contract, event

## EVT-002 — Out-of-order webhooks are rejected
**Requirement:** A delivery with a sequence number lower than the last accepted sequence must be rejected with `409`.
**Given:** sequence `5` was already accepted
**When:** sequence `3` is delivered
**Then:** the API returns `409` and `accepted=false`
**Request:** POST /api/v1/webhooks/orders {"sequence":3,"event":"order.updated"}
**Expect:** 409
**Headers:** X-SpecForge-LastSeq: 5
**Severity:** critical
**Tags:** out_of_order, edge, event, retry

## EVT-003 — Timezone normalization
**Requirement:** Event timestamps are normalized to UTC regardless of the caller's timezone header.
**Given:** `X-Timezone: Asia/Kolkata`
**When:** an event is delivered
**Then:** the response contains `normalized_at` ending in `Z`
**Request:** POST /api/v1/webhooks/orders {"sequence":2,"event":"order.created"}
**Expect:** 200
**Headers:** X-Timezone: Asia/Kolkata
**Severity:** medium
**Tags:** timezone, edge, event
