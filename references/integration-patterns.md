# Integration patterns

Read this for any `NEW_INTEGRATION` or `EXISTING_INTEGRATION`, and for any payment or webhook flow. Every item here turns into either a design decision in the document or a guardrail for the agent.

## Contents
1. Integration boundary (anti-corruption layer)
2. Outbound calls (we call them)
3. Inbound webhooks (they call us)
4. Polling and reconciliation
5. Auth and secrets
6. Payment-specific rules
7. Testing integrations
8. Observability
9. Audit checklist for EXISTING_INTEGRATION
10. Migration-safe changes

---

## 1. Integration boundary

- One adapter module per provider, e.g. `integrations/<provider>/` with `client.py` (transport), `mapper.py` (provider ↔ canonical types), `webhooks.py` (inbound), `exceptions.py`.
- The domain depends on an **interface** (`PaymentGateway`, `SmsSender`, `CrmSync`), never on the provider SDK. That lets you swap providers, use fakes in tests and route to several providers.
- Provider-specific identifiers are stored in a mapping table (`external_refs(provider, external_id, local_type, local_id)`), not as extra columns spread across domain tables.
- Keep raw provider payloads (inbound and outbound), for a limited time and with PII handled, so you can debug and replay.

## 2. Outbound calls

- **Timeouts on every call**: separate connect and read timeouts. No library defaults; some default to no timeout at all.
- **Retries**: only for idempotent or safe operations, or when the provider supports idempotency keys. Exponential backoff with jitter, a capped number of attempts. Classify errors:
  - retryable: network errors, timeouts, 429, 502, 503, 504
  - terminal: 400, 401, 403, 404, 422 → surface them, don't retry
  - unknown outcome (a timeout after the request was sent) → **query the provider for the status before retrying a non-idempotent call**
- **Idempotency keys** on every mutating call the provider supports. Derive the key from your own intent ID (e.g. `payment_intent.id`), so a retry from any process reuses it.
- **Rate limits**: a client-side token bucket (shared through Redis if there are several workers); honor `Retry-After`.
- **Circuit breaker** around providers that can fail independently, with a defined fallback (queue for later, degrade the feature, or fail fast with a clear user message).
- **Keep calls out of the request path** unless the user must see the result right away. Otherwise enqueue them.
- **No DB transaction held open across a network call.** Persist intent → commit → call → persist result.

## 3. Inbound webhooks

Processing pipeline (the order matters):
1. Receive at a dedicated endpoint; read the **raw body** (signature checks need the exact bytes).
2. **Verify the signature or HMAC** with a constant-time compare; check the timestamp tolerance to stop replays. Reject → 400/401.
3. **Persist** the raw event (`webhook_events`: provider, event_id, type, payload, received_at, status), with a unique constraint on `(provider, event_id)`. That gives you **deduplication**.
4. **Acknowledge quickly** (2xx) once it's persisted. Don't do business logic inline, because providers time out and retry.
5. **Process asynchronously** (worker/task). Processing is idempotent.
6. **Assume out-of-order and duplicate delivery.** Prefer re-fetching the authoritative object from the provider API over trusting the payload's snapshot. Guard state transitions with a state machine, so a late "pending" can't overwrite "succeeded".
7. Failures → retry with backoff → dead-letter status, with alerting and a replay command.

Also consider an IP allowlist if the provider publishes source IPs (defense in depth, never the only control), a separate subdomain or path for rate limiting at the proxy, and request size limits.

## 4. Polling and reconciliation

- Webhooks get lost. **Every integration whose state matters needs a reconciliation job**: a periodic poll that compares local state with the provider and fixes or flags any drift.
- Poll with a cursor or `updated_since` watermark, store the watermark, and overlap windows a little to allow for clock skew.
- For payments: a daily or more frequent settlement reconciliation against the provider's transaction report; unmatched items go to a review queue.

## 5. Auth and secrets

- Secrets come from environment or a secret manager, never from the repo. Name the env vars in the document (`PROVIDER_API_KEY`, `PROVIDER_WEBHOOK_SECRET`).
- OAuth2: store refresh tokens encrypted; refresh before expiry; **serialize refreshes** (a lock) so concurrent workers don't invalidate each other's tokens.
- Rotation: support two valid webhook secrets during a rotation window.
- Least privilege: request only the scopes the feature needs.

## 6. Payment-specific rules

- Money is stored as **integer minor units + ISO 4217 currency**. No floats anywhere, including JSON (use integers or strings).
- Payment lifecycle as an explicit state machine, e.g. `created → pending → (succeeded | failed | expired) → (refunded | partially_refunded)`, with allowed transitions enforced in code and the DB.
- **Never mark something paid from a client redirect or return-URL alone.** Confirm through a verified webhook or a server-side status query.
- Mobile-money and USSD-push flows are asynchronous and often slow; design the pending, timeout and expiry handling and the user experience while waiting. Poll the status with backoff as a backup to callbacks.
- Internal balances or wallets → double-entry ledger (see reference-architectures §A).
- Record an audit trail of who did what, and when, for every state change.
- Card data: avoid touching it (hosted fields or redirect) to keep PCI DSS scope small; say in the document which PCI SAQ scope you're aiming for. `[VERIFY]` with the provider.

## 7. Testing integrations

- A fake adapter behind the interface for unit tests.
- Recorded fixtures (real sandbox responses, sanitized) for mapper and parser tests, including error payloads.
- Contract tests that run against the sandbox in CI on a schedule, not on every PR (they're flaky and rate-limited).
- Webhook tests: valid signature, invalid signature, replayed timestamp, duplicate event_id, out-of-order events.
- A failure-injection test: a provider timeout after the request was sent → no double charge.

## 8. Observability

- A correlation ID passed through: inbound request → task → outbound call (include it in provider metadata where supported).
- Metrics for each provider: call count, latency p95, error rate by class, retry count, circuit state, webhook lag, reconciliation drift count.
- Structured logs with provider request IDs; redact PII and secrets.
- Alerts: error-rate spikes, a growing dead-letter queue, reconciliation drift above threshold, webhook silence (no events for longer than the expected interval).

## 9. Audit checklist for EXISTING_INTEGRATION

Check the current code against sections 2–8 and record each gap in the document's "Current State" with paths:
- [ ] timeouts set? [ ] retries bounded and classified? [ ] idempotency keys?
- [ ] webhook signature verified on the raw body? [ ] dedupe on event_id? [ ] async processing?
- [ ] state machine guards against out-of-order delivery? [ ] reconciliation job exists?
- [ ] secrets outside the repo? [ ] PII redacted in logs? [ ] tests use fixtures or fakes?
- [ ] provider API version pinned, and deprecation date known `[VERIFY]`?

## 10. Migration-safe changes

- Introduce the new adapter behind the same interface; switch with a feature flag, by tenant or by percentage.
- Dual-run or shadow mode: call both, compare, act only on the old one until the diff rate is acceptable.
- Webhook endpoint changes: accept on both old and new endpoints during the transition, dedupe across them.
- Write a rollback plan: which flag to flip, and which data needs reconciling after a rollback.
