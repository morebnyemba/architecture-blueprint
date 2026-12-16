---
type: llm
focus: trace
weight: 1
---

The webhook handler is redesigned to verify the signature, persist the event, return 2xx quickly, and do order creation separately.
