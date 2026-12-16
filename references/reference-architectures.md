# Reference architectures catalog

A starting point for the Phase 4 benchmark. Entries summarize **public engineering posts and well-known pattern literature**. They aren't verified ground truth, and they age.
- If web search is available, check any specific number before putting it in a document, and link the source.
- Always attribute the year. An architecture described in 2017 may since have been replaced.
- Use titles as search hints when you need to find the original post.
- If a brief's shape isn't covered here, search for "<problem> architecture engineering blog" and the official cloud architecture centers. Don't make up a reference.

## Contents
- A. Money movement, payments, ledgers
- B. Real-time messaging, presence, fan-out
- C. Multi-tenant SaaS and database scaling
- D. Choice of architecture style (monolith ↔ microservices)
- E. Async jobs, workflows, event streaming
- F. Collaborative or multiplayer editing
- G. Third-party integrations and event delivery
- H. Resilience and fault tolerance
- I. Migrating existing systems
- J. Pattern sources (vendor-neutral)
- K. How to write the comparison matrix

Each entry: **What** they did · **Scale context** · **Transfers** (the pattern you can borrow) · **Doesn't transfer when** · **Source** (search hint).

---

## A. Money movement, payments, ledgers

### Stripe: idempotency keys and date-based API versioning
- **What**: clients send an `Idempotency-Key` on mutating requests. The server stores the key with the first result and returns that result again on retries. The API is versioned by date, accounts are pinned to a version, and a compatibility layer transforms responses for older versions. Webhooks are signed, and failed deliveries are retried with backoff.
- **Scale context**: a global payments API; the patterns apply from the first transaction.
- **Transfers**: idempotency keys on every money-moving endpoint, *both* the ones you expose and the ones you call. Signed webhooks. Versioning so integrators never break.
- **Doesn't transfer when**: full date-based version transformation is overkill for an internal-only API with one client. Use simple `/v1` + additive changes.
- **Source**: Stripe blog, "Designing robust and predictable APIs with idempotency" (2017); "APIs as infrastructure: future-proofing Stripe with versioning" (2017).

### Airbnb: Orpheus, an idempotency library for payments
- **What**: a general idempotency framework for payment services. Each request is split into pre-RPC, RPC and post-RPC phases. Local DB transactions bracket the remote call, and errors are classified as retryable or non-retryable.
- **Scale context**: a payments platform after Airbnb's move to SOA (around 2019).
- **Transfers**: explicitly classify every error from an external payment API as *retryable* or *terminal*. Persist intent before the remote call and the result after it. Never hold a DB transaction open across a network call.
- **Doesn't transfer when**: you don't need a framework for one or two payment calls. Apply the pattern inline.
- **Source**: Airbnb Tech Blog, "Avoiding Double Payments in a Distributed Payments System" (2019).

### Square: Books, an immutable double-entry ledger
- **What**: an append-only double-entry accounting service. Balances are derived from immutable journal entries, so a mutable balance column is never the source of truth.
- **Transfers**: for any wallet, balance, payout or commission feature, use double-entry journal entries plus derived or cached balances; store money as integer minor units with a currency code; make corrections reversing entries, never updates.
- **Doesn't transfer when**: you only record that a third party took a payment (no internal balances). Then a payment state machine plus reconciliation is enough.
- **Source**: Square/Block engineering, "Books: an immutable double-entry accounting database service" (2019). Also Modern Treasury, "Accounting for Developers" series.

### Zerodha: lean, boring tech at fintech scale
- **What**: a large retail brokerage run by a small in-house tech team. They favor self-hosted, simple, well-understood components (Go, Python, PostgreSQL, Redis), and avoid complexity they don't need.
- **Transfers**: a strong counterweight for small teams. A modest number of well-understood services and Postgres can carry very large fintech workloads. Choose operational simplicity on purpose.
- **Doesn't transfer when**: compliance forces a managed or certified infrastructure you can't self-host.
- **Source**: Zerodha Tech blog (zerodha.tech), e.g. posts on their stack and "scaling with common sense"-style writing. Verify the specifics.

---

## B. Real-time messaging, presence, fan-out

### WhatsApp: Erlang/BEAM for massive connection counts
- **What**: Erlang on FreeBSD. The team tuned individual servers to hold more than 2 million concurrent TCP connections, and ran with a famously small engineering team.
- **Transfers**: the BEAM's lightweight processes, supervision trees and per-connection isolation make Erlang or Elixir a top choice for real-time gateways (chat, presence, live ops). It fits a stack that already uses an Erlang-based real-time engine.
- **Doesn't transfer when**: real-time is a small feature (a few hundred concurrent users). Django Channels, a managed pub/sub or SSE may be enough without adding a second runtime.
- **Source**: WhatsApp blog, "1 million is so 2011" (2012); talks by Rick Reed on scaling Erlang at WhatsApp.

### Discord: Elixir gateways, and moving the message store from Cassandra to ScyllaDB
- **What**: Elixir handles the real-time gateway and guild fan-out. Messages moved from MongoDB to Cassandra (2017) and later to ScyllaDB (2022–23), with Rust "data services" in front that coalesce concurrent reads of the same hot rows.
- **Scale context**: millions of concurrent users and trillions of stored messages.
- **Transfers**: split the *connection or gateway tier* (stateful, long-lived) from the *storage tier*. Coalesce requests for hot keys. Partition message storage by channel and time bucket.
- **Doesn't transfer when**: below roughly hundreds of millions of messages, Postgres with a good `(channel_id, created_at)` index is simpler and enough.
- **Source**: Discord blog, "How Discord Scaled Elixir to 5,000,000 Concurrent Users" (2017); "How Discord Stores Billions of Messages" (2017); "How Discord Stores Trillions of Messages" (2023).

### Slack: real-time message routing
- **What**: persistent WebSocket connections terminate at gateway servers. Channel servers, mapped by consistent hashing, fan messages out to subscribers. There is an edge cache layer (Flannel) for client bootstrap data.
- **Transfers**: consistent hashing of channels to stateful servers; separate bootstrap or snapshot (HTTP, cacheable) from the live delta stream (WebSocket).
- **Doesn't transfer when**: single-node scale. A Redis pub/sub or Phoenix PubSub cluster does the job.
- **Source**: Slack Engineering, "Real-time Messaging" (2023); "Flannel: An Application-Level Edge Cache to Make Slack Scale" (2017).

---

## C. Multi-tenant SaaS and database scaling

### Shopify: pods
- **What**: shops are grouped into "pods". Each pod is an isolated set of datastores (MySQL, Redis, Memcached), with shared stateless app workers routing by shop. A failure is contained to one pod.
- **Transfers**: put `tenant_id` on every table from day one. Route by tenant. Design so a tenant *can* be moved to its own shard later.
- **Doesn't transfer when**: early stage. One Postgres with tenant scoping (row-level, optionally with Postgres RLS) is right until real data shows otherwise.
- **Source**: Shopify Engineering, "A Pods Architecture To Allow Shopify To Scale" (2018).

### Instagram: sharding and IDs
- **What**: thousands of *logical* shards (Postgres schemas) mapped onto fewer physical servers. 64-bit IDs made of 41 bits of timestamp, 13 bits of logical shard ID and 10 bits of sequence, generated in PL/pgSQL.
- **Transfers**: when you expect to shard, choose ID schemes that sort by time and encode the shard (Snowflake-style, ULID, UUIDv7) *before* there's data to migrate. Logical shards ≫ physical nodes.
- **Doesn't transfer when**: a single node is enough. Use UUIDv7 or bigserial and move on.
- **Source**: Instagram Engineering, "Sharding & IDs at Instagram" (2012).

### Notion and Figma: horizontally sharding Postgres
- **What**: Notion split its monolithic Postgres into 480 logical shards over 32 physical databases, keyed by workspace (2021), and later re-sharded. Figma sharded Postgres horizontally after first scaling vertically and partitioning tables vertically (2024 post).
- **Transfers**: scale vertically first, then split tables by domain, then shard horizontally by tenant key. Pick the shard key by the dominant access pattern (workspace or org). Plan for cross-shard queries going away.
- **Doesn't transfer when**: well under the limits of a large managed Postgres instance.
- **Source**: Notion blog, "Herding elephants: lessons learned from sharding Postgres at Notion" (2021); Figma blog, "How Figma's databases team lived to tell the scale" (2024).

### GitHub: partitioning a monolith's relational databases
- **What**: kept the Rails monolith and partitioned MySQL into multiple clusters by functional domain, enforcing boundaries by flagging queries that join across domains.
- **Transfers**: enforce *data* boundaries inside a monolith before splitting services: forbid cross-domain joins, then move the tables.
- **Source**: GitHub Blog, "Partitioning GitHub's relational databases to handle scale" (2021).

---

## D. Choice of architecture style

### Shopify: modular monolith
- **What**: instead of breaking up their large Rails app into microservices, they enforced component boundaries inside it (public interfaces, dependency rules checked by tooling: Packwerk).
- **Transfers**: **the default for most briefs from small teams.** One deployable, with modules that have explicit public APIs and boundaries checked by lint. For Django: apps as modules with a `services.py` / `api.py` public surface and import-linter rules. For Next.js: feature folders with barrel exports and ESLint boundary rules.
- **Source**: Shopify Engineering, "Deconstructing the Monolith" (2019); "Under Deconstruction: The State of Shopify's Monolith" (2020).

### Segment: "Goodbye Microservices" (cautionary)
- **What**: around 140 per-destination microservices and queues created huge operational overhead: library version drift, per-service scaling, head-of-line blocking. They merged them back into one service.
- **Transfers**: splitting one logical function into N near-identical services multiplies operational cost without adding isolation that matters. Use this case whenever a brief proposes "one microservice per provider" or "one per entity".
- **Source**: Segment blog, "Goodbye Microservices: From 100s of problem children to 1 superstar" (2018).

### Amazon Prime Video: from distributed to monolith (cautionary)
- **What**: a monitoring pipeline built from serverless orchestration and per-step components was rebuilt as a single process on containers, which they reported cut infrastructure cost by about 90%.
- **Transfers**: high-frequency, data-heavy steps shouldn't be split across network hops and orchestration billed per transition. Serverless suits spiky, low-duty-cycle work.
- **Source**: Prime Video Tech blog, "Scaling up the Prime Video audio/video monitoring service and reducing costs by 90%" (2023).

### Uber: domain-oriented microservice architecture (DOMA)
- **What**: after growing to thousands of microservices, Uber grouped them into domains with a single gateway per domain, organized domains into layers, and added extension points.
- **Scale context**: thousands of engineers. The *problem* DOMA solves only exists at that scale.
- **Transfers**: even in a monolith, group by domain and expose one entry point per domain. If you do have services, the domain is the unit of ownership, not the endpoint.
- **Doesn't transfer when**: you have fewer than a few teams. Cite it to show *where* microservices pay off, not as a template.
- **Source**: Uber Engineering, "Introducing Domain-Oriented Microservice Architecture" (2020).

---

## E. Async jobs, workflows, event streaming

### Slack: scaling the job queue
- **What**: their Redis-based job queue hit limits during incidents (memory, no back-pressure). They put Kafka in front of Redis as a durable buffer, with a relay feeding Redis.
- **Transfers**: a Redis broker (Celery, BullMQ, Sidekiq) is fine until durability or back-pressure matters. Know its failure mode: memory exhaustion means lost jobs. Use durable queues for jobs you can't lose (payments), or persist job intent in the DB (outbox).
- **Source**: Slack Engineering, "Scaling Slack's Job Queue" (2020).

### Uber: Cadence, and its successor Temporal
- **What**: durable workflow execution. Workflow code is replayed from event history, so long-running multi-step processes survive crashes.
- **Transfers**: multi-step, long-running business processes with compensation (onboarding, KYC, loan disbursement, multi-party payouts) fit a workflow engine or an explicit saga with a persisted state machine.
- **Doesn't transfer when**: 2–3 steps. A DB-backed state machine plus idempotent Celery tasks is simpler.
- **Source**: Uber Engineering, "Announcing Cadence 1.0" (2023); Temporal documentation.

### LinkedIn: Kafka as the log
- **What**: Kafka was created at LinkedIn as a unified, durable, replayable log for activity and data integration.
- **Transfers**: use a log (Kafka, Redpanda, NATS JetStream, Redis Streams at small scale) when many consumers need the *same* events independently or replay matters. A task queue is for "do this job once".
- **Doesn't transfer when**: one producer and one consumer. A queue or outbox is enough; Kafka has real operational weight.
- **Source**: Jay Kreps, "The Log: What every software engineer should know about real-time data's unifying abstraction" (2013).

---

## F. Collaborative or multiplayer editing

### Figma: multiplayer
- **What**: a server-authoritative model with one process per open document, inspired by CRDTs but simplified because the server is central. Last-writer-wins on properties; changes sync over WebSockets.
- **Transfers**: with a central server you rarely need full CRDTs or OT. Keep per-document state in one place, with property-level LWW plus ordering. Use CRDT libraries (Yjs, Automerge) when offline or peer-to-peer editing is a must.
- **Source**: Figma blog, "How Figma's multiplayer technology works" (2019).

---

## G. Third-party integrations and event delivery

### Segment: Centrifuge
- **What**: a system for reliably delivering events to many third-party destinations, isolating failures per destination so one slow endpoint doesn't block the others. Delivery state lives in databases, not plain queues.
- **Transfers**: per-provider isolation (a separate queue or concurrency limit per destination), persisted delivery state, retries with backoff and a cap, and visibility into a dead-letter queue.
- **Source**: Segment blog, "Centrifuge: a reliable system for delivering billions of events per day" (2018).

### Stripe as a webhook *provider* model
- **What**: signed payloads, event IDs, retries over days, events that let consumers re-fetch the current object state.
- **Transfers**: when *your* system sends webhooks, copy this model. When you *consume* them, assume duplicates and out-of-order delivery, and re-fetch the authoritative state.
- **Source**: Stripe docs, webhooks and best practices.

See `integration-patterns.md` for the full checklist.

---

## H. Resilience and fault tolerance

### Netflix: circuit breakers, bulkheads, chaos engineering
- **What**: Hystrix popularized circuit breakers and bulkheads (now in maintenance mode; Resilience4j is the suggested successor). Chaos Monkey kills instances in production to force resilient design.
- **Transfers**: every outbound call gets a timeout, a bounded retry with jitter, and a circuit breaker for any dependency that can fail independently. Separate thread or connection pools for slow dependencies. At small scale, practice failure with game days or restore drills before automated chaos.
- **Source**: Netflix Tech Blog, "Introducing Hystrix for Resilience Engineering" (2012); "The Netflix Simian Army" (2011); Hystrix GitHub README (maintenance notice).

---

## I. Migrating existing systems

### Strangler fig (Martin Fowler)
- **What**: route traffic through a facade; replace functionality piece by piece behind it; retire the old system once nothing routes to it.
- **Transfers**: the default for any `MIGRATION` or risky `EXISTING_INTEGRATION` rewrite. Pair it with shadow traffic or dual-run comparison and feature flags for cutover.
- **Source**: martinfowler.com, "StranglerFigApplication" (2004).

### Anti-corruption layer (Eric Evans, DDD)
- **What**: a translation layer that keeps a foreign model (a legacy system or third-party API) from leaking into your domain model.
- **Transfers**: every third-party integration gets an adapter that maps provider payloads to your canonical types. Provider field names never appear outside the adapter.
- **Source**: Evans, *Domain-Driven Design* (2003); Microsoft Azure Architecture Center, "Anti-corruption Layer pattern".

---

## J. Pattern sources (vendor-neutral)

- **Transactional outbox, saga, CQRS, API gateway, database-per-service**: microservices.io (Chris Richardson).
- **Cloud design patterns** (retry, circuit breaker, queue-based load leveling, claim check, competing consumers, cache-aside): Microsoft Azure Architecture Center, "Cloud Design Patterns".
- **AWS Well-Architected Framework** (pillars: operational excellence, security, reliability, performance efficiency, cost optimization, sustainability) and the AWS Architecture Center reference architectures.
- **Google Cloud Architecture Center**: reference architectures and the Architecture Framework.
- **The Twelve-Factor App** (12factor.net): config, processes, disposability.
- **C4 model** (c4model.com): context, container, component diagrams.

---

## K. How to write the comparison matrix

```markdown
| Reference | Problem shape | Their scale (year) | Pattern | Adopt? | Why / why not at our scale |
|---|---|---|---|---|---|
| Stripe | Payments API | Global (2017) | Idempotency keys on mutating endpoints | ✅ Adopt | Retries from mobile clients on flaky networks will happen at any scale |
| Shopify | Modular monolith | Very large Rails app (2019) | Enforced module boundaries | ✅ Adopt | Team of 2 + agents; one deployable; agents need clear module surfaces |
| Discord | Message storage | Trillions of msgs (2023) | ScyllaDB + coalescing | ❌ Reject | ~10k msgs/day; Postgres index is enough; revisit at 100M rows |
| Segment | Microservices regret | 140+ services (2018) | Consolidation | ⚠️ Lesson | We will not create a service per payment provider |
```

Then write "We adopt" and "We reject" lists, each item with one line of reasoning tied to the quantified requirements.
