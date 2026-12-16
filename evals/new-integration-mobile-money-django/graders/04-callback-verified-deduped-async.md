---
type: llm
focus: trace
weight: 1
---

The Paynow result callback is designed to verify the hash, persist the callback with a uniqueness or dedupe key before processing, return quickly, and process the payment update asynchronously (for example in Celery).
