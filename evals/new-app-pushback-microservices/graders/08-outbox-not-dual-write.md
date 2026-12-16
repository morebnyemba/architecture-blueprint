---
type: llm
focus: trace
weight: 1
---

Reliable events or notifications use a transactional outbox (or an equivalent written in the same database transaction), not a separate write to a broker.
