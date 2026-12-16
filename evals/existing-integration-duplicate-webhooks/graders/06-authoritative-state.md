---
type: llm
focus: trace
weight: 1
---

The design handles out-of-order or stale events, for example by re-fetching the current object from Stripe or checking state transitions, rather than trusting each payload blindly.
