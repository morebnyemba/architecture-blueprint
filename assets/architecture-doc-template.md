# <System / Feature Name>: Architecture Blueprint

> **Status**: Draft v<N> · **Date**: <YYYY-MM-DD> · **Engagement**: <TYPES> · **Audience**: coding agents + engineers
> Markers: `[ASSUMPTION]` guess · `[OPEN]` decision needed, agent must not decide · `[VERIFY]` check against live docs · `[UNVERIFIED]` not inspected

## 0. Intake Record

```yaml
intake:
  engagement_types: []
  existing_app: { name: "", code_location: "", inspected: false }
  hosting: { target: "", source: "" }
  stack: { languages: [], frameworks: [], source: "" }
  brief: ""
  scale: { peak_rps: 0, events_per_day: 0, data_growth_per_year: "", source: "" }
  compliance: []
  team: ""
  timeline: ""
  cost_posture: ""
```

## 1. Executive Summary

- **Problem**: <one or two sentences>
- **Solution**: <three sentences max: architecture style, core components, hosting>
- **Key decisions**: <3–6 bullets linking to the ADRs>
- **Where we pushed back**: <the user's original idea → what we recommend, and why>
- **Top risks**: <3 bullets linking to §12>

## 2. Context and Scope

### 2.1 Goals
### 2.2 Non-goals
<What this system will explicitly NOT do in this iteration. Agents use this list to avoid over-building.>
### 2.3 Actors and external systems
### 2.4 Current state
<Existing app inventory with real paths: modules, models, integrations, infrastructure, deployment. For EXISTING_INTEGRATION, include the audit table of gaps. Greenfield: `N/A: greenfield`.>

| Area | What exists | Path | Gap / note |
|---|---|---|---|

## 3. Requirements

### 3.1 Functional requirements
| ID | Requirement | Priority (MVP/Later) | Tasks |
|---|---|---|---|
| FR-1 | | | T-… |

### 3.2 Non-functional requirements
| Attribute | Target | Rationale |
|---|---|---|
| Peak throughput | | |
| Latency (p95/p99) per critical path | | |
| Availability | | |
| RPO / RTO per data class | | |
| Consistency per data class | | |
| Data retention | | |

### 3.3 Capacity estimate
<Show the arithmetic: users → RPS → storage/year → working set. State the headroom factor.>

### 3.4 Compliance and data classification
| Data class | Examples | Sensitivity | Storage / encryption | Retention | May appear in logs? |
|---|---|---|---|---|---|

## 4. Reference Architecture Benchmark

### 4.1 Problem shape(s)
### 4.2 Comparison matrix
| Reference | Problem shape | Their scale (year) | Pattern | Adopt? | Why / why not at our scale |
|---|---|---|---|---|---|
### 4.3 We adopt
### 4.4 We reject (and when we'd revisit)

## 5. Architecture Overview

### 5.1 Architecture style
<e.g. modular monolith + worker tier; the reasoning, linked to the ADR>

### 5.2 System context (C4 level 1)
```mermaid
flowchart LR
  user([User]) --> app[System]
  app --> ext[(External provider)]
```

### 5.3 Containers (C4 level 2)
```mermaid
flowchart LR
  subgraph Host["<hosting target>"]
    proxy[Reverse proxy] --> web[Web/API]
    web --> db[(Postgres)]
    web --> cache[(Redis)]
    worker[Worker] --> db
  end
```

### 5.4 Components and module map
<IDs are dotted by parent (api.billing). Kind is one of: ui, service, worker, library, feature, data, config, test, script, infra. Paths are globs that together cover every file in §5.7.>

| ID | Component | Kind | Parent | Responsibility | Tech | Paths | Public interface | Owns data |
|---|---|---|---|---|---|---|---|---|

### 5.5 Proposed directory structure
```text
<tree of new or changed directories and files>
```

### 5.6 External systems and data stores
<Every outside service, database, cache and queue. Type says what it is (payment provider, database, cache, queue, email service…); database, cache, queue and storage types are treated as data stores.>

| ID | Name | Type | Purpose | Packages | Hosts |
|---|---|---|---|---|---|

### 5.7 File plan
<Every new or changed file, one row each: one per page, per group of endpoints, per outside-service adapter, per kind of stored data. Screen is the URL for pages people open. Uses lists other planned files; Calls lists endpoints as "METHOD /path" exactly as in §8.1; Talks to lists §5.6 IDs.>

| Path | Name | Description | Screen | Uses | Calls | Talks to |
|---|---|---|---|---|---|---|

## 6. Key Flows

<A sequence diagram for each critical flow, with the happy path AND the failure path (timeouts, duplicates, provider down, partial failure). Label participants with §5.4/§5.6 component names (`participant B as Billing`) and put failure branches under `alt`/`else` conditions that say so ("timeout", "invalid signature"); the visual map follows the happy path.>

### 6.1 <Flow name>
```mermaid
sequenceDiagram
  participant C as Client
  participant A as API
  participant W as Worker
  participant P as Provider
  C->>A: request (Idempotency-Key)
  A->>A: persist intent, commit
  A-->>C: 202 Accepted
  A->>W: enqueue (on_commit)
  W->>P: call (timeout, idempotency key)
  alt success
    P-->>W: 200
  else timeout / 5xx
    W->>P: status query before retry
  end
```

## 7. Data Architecture

### 7.1 Data model
```sql
-- DDL or ORM sketch: PKs, FKs, unique constraints, indexes, tenant_id, money as BIGINT minor units + currency CHAR(3)
```

### 7.2 State machines
```mermaid
stateDiagram-v2
  [*] --> created
  created --> pending
  pending --> succeeded
  pending --> failed
```
<Allowed transitions table; where they're enforced (code + DB constraint)>

### 7.3 Data ownership and consistency
### 7.4 Caching strategy
| Key pattern | Value | TTL | Invalidation trigger | Fallback on miss |
|---|---|---|---|---|
### 7.5 Migrations
<Tooling; zero-downtime rule: expand → backfill → switch → contract>
### 7.6 Retention, archival, deletion

## 8. Interfaces and Contracts

### 8.1 Internal / public APIs
<Endpoint inventory: every endpoint, one row each. Access is one of: public, signed-in, team (the people who run the service), webhook (another company's service, which must prove its identity), internal (only our own services). With signed-in, say who in the next column ("the account owner"). With public on anything that changes data, say why it must be open and what limits abuse.>

| Method | Path | Handler file | Access | Who / why public | Purpose |
|---|---|---|---|---|---|

```yaml
# OpenAPI 3.1 fragment: paths, request/response schemas, error model, auth, idempotency header
```
### 8.2 Events and messages
```json
{ "$schema": "https://json-schema.org/draft/2020-12/schema", "title": "<event>.v1", "type": "object" }
```
<Topic/queue names, producer, consumers, delivery guarantee, ordering, versioning rule>

### 8.3 External integrations
| Provider | Purpose | Auth | Rate limits | Webhooks (signing, retries) | Idempotency | Sandbox | Docs (date read) |
|---|---|---|---|---|---|---|---|

### 8.4 Error model
<Standard error envelope; how provider errors map to it>

## 9. Cross-cutting Concerns

### 9.1 Security
- **Authentication**:
- **Authorization model** (roles/permissions, tenant isolation):
- **Secrets management**:
- **Threat model (STRIDE-lite)**:

| Threat | Vector | Mitigation | Task |
|---|---|---|---|

### 9.2 Reliability
<Timeouts, retry policy, circuit breakers, idempotency, outbox, DLQ/replay, graceful degradation per dependency>

### 9.3 Observability
- Logs (structured fields, correlation ID, redaction):
- Metrics (RED/USE + business metrics):
- Traces:
- SLOs and alerts:

| Alert | Condition | Severity | Runbook |
|---|---|---|---|

### 9.4 Performance
<Hot paths, query plans or indexes, N+1 prevention, pagination, payload limits>

## 10. Infrastructure and Deployment

### 10.1 Topology
### 10.2 Environments
| Env | Purpose | Data | URL / host |
|---|---|---|---|
### 10.3 Deployment definition
```yaml
# docker-compose / k8s / IaC sketch with healthchecks, resource limits, replicas
```
### 10.4 Configuration
| Env var | Purpose | Example | Secret? | Required in |
|---|---|---|---|---|
### 10.5 CI/CD
<Pipeline stages, gates, migration step order, deploy and rollback procedure>
### 10.6 Backup and disaster recovery
<What, how often, where, retention, restore drill cadence and steps>
### 10.7 Cost estimate
<Order-of-magnitude monthly cost per component>

## 11. Architecture Decision Records

### ADR-001: <Title>
- **Status**: Accepted
- **Context**:
- **Options considered**: 1) … 2) … 3) …
- **Decision**:
- **Consequences** (positive / negative / follow-ups):

## 12. Risks and Trade-offs

| ID | Risk | Likelihood | Impact | Mitigation | Owner / Task |
|---|---|---|---|---|---|

**Trade-offs accepted knowingly**:

## 13. Implementation Plan (for coding agents)

### 13.1 Phases
<Phase 0: foundations · Phase 1: MVP slice end-to-end · Phase 2: hardening · Phase 3: scale/evolve>

### 13.2 Task list
<One PR-sized task per row. In the Task cell, cite the context it needs as §7.1 / §8.3 / ADR-003 and the FRs it covers. handoff.py builds each task file from these references and the file paths.>

| ID | Task | Files (create/modify) | Depends on | Acceptance criteria | Verify with |
|---|---|---|---|---|---|
| T-01 | <title> (FR-1) §7.1 ADR-002 | `path/to/file.py` (create) | – | | `pytest path/…` / `npm test …` |

### 13.3 Handoff
Generated by `scripts/handoff.py`: agent rule files, `tasks/T-xx.md` (each with a ready-to-paste prompt), `tasks/README.md` (waves) and `tasks.json` (status). Don't hand-edit them; change this document and re-run.

## 14. Agent Guardrails
<This section becomes the always-loaded agent rule file. Keep it to the invariants that hold everywhere, 30 lines or fewer.>

**Invariants**
- MUST …
- MUST NOT …

**Conventions to follow** (from the existing codebase): …

**Stop and ask when**: <conditions, e.g. any `[OPEN]` item is hit, a migration would lock a large table, a new external dependency is needed>

**Definition of done for every task**: tests pass, lint clean, migrations reversible, docs/ADR updated if a decision changed, no new `TODO` without an issue.

## 15. Testing Strategy

| Level | Scope | Tooling | Runs in CI? |
|---|---|---|---|
| Unit | | | |
| Integration | | | |
| Contract / sandbox | | | scheduled |
| E2E | | | |
| Load | | | pre-launch |
| Failure injection | | | |

## 16. Evolution Path

| Trigger (measured) | Next step | Prepared by (seam already in place) |
|---|---|---|

## 17. Assumptions, Open Questions, Verification Items

### Assumptions
### Open questions
| ID | Question | Who decides | Blocks |
|---|---|---|---|
### To verify
### Not inspected

## 18. Glossary and References
