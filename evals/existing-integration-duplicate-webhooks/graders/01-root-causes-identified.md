---
type: llm
focus: trace
weight: 1
---

The document explains both failure causes: Stripe's at-least-once delivery and retries with no idempotency cause duplicates, and doing slow work inline (timeouts, functions killed or failing during deploys) causes missing orders.
