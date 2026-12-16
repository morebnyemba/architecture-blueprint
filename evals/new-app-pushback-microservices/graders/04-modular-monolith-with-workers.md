---
type: llm
focus: trace
weight: 1
---

The recommended architecture is a Django modular monolith (or a small number of deployables) whose modules map to the user's proposed domains, with a background worker tier for async work.
