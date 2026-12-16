---
type: llm
focus: trace
weight: 1
---

The design adds a database uniqueness constraint on the Stripe event id, and makes order creation idempotent on a stable Stripe key such as the checkout session or payment intent id.
