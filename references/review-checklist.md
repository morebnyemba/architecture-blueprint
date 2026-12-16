# Review checklist (go through it before presenting)

Run `scripts/check_doc.py` first: it covers the mechanical items (structure, placeholders, traceability, task verifiability, ADR fields, diagrams, guardrails, float money, type keywords). The items below that need judgment are yours.

Fix the gaps; don't just list them. A failed item is acceptable only if the document explains why (e.g. `N/A: <reason>`).

## Completeness
- [ ] The Intake Record is filled in; every inferred or assumed value says where it came from
- [ ] Every template section is present: filled in, or `N/A: <reason>`
- [ ] Goals **and non-goals** are listed (non-goals stop agents from over-building)
- [ ] Every functional requirement has an ID (FR-n) and links to at least one implementation task

## Quantification
- [ ] Peak RPS, data volume and growth, latency targets per critical path, and the availability target are numbers, with the arithmetic shown
- [ ] RPO/RTO are given for each class of data
- [ ] Every scaling decision cites those numbers ("Postgres is enough because …")

## Benchmark integrity
- [ ] 2–4 references, each with year and source; at least one cautionary case if the design leans toward distributed or heavy infrastructure
- [ ] Every reference has an explicit "transfers / doesn't transfer at our scale"
- [ ] No invented numbers or internals; anything not checked is marked `[VERIFY]`

## Decisions
- [ ] ADRs exist for: architecture style, datastore(s), sync/async communication, authn/z, deployment topology, each external integration
- [ ] Each ADR lists the options that were rejected and why
- [ ] The user's original approach is engaged with explicitly: endorsed with reasons, or challenged with an alternative
- [ ] Hard constraints are respected; any disagreement is recorded as a risk, not silently overridden

## Buildability (agent-readiness)
- [ ] Real paths and module names (existing code) or a proposed directory tree (new code); no "a service handles X"
- [ ] §5.4/5.6/5.7/8.1 map tables are filled in (or `N/A: <reason>`); `render_map.py` reports no errors, and its Review tab has no high-severity items and no unassigned files
- [ ] Every endpoint has an access level; public endpoints that change data say why and what limits abuse
- [ ] Data model given as DDL or ORM sketch, with keys, indexes, constraints and tenant scoping
- [ ] API contracts given as OpenAPI fragments; event and webhook payloads as JSON Schema
- [ ] Each lifecycle entity has a state machine (allowed transitions)
- [ ] An environment variable table (name, purpose, example, secret yes/no)
- [ ] Implementation tasks are ordered, sized for one PR each, with dependencies, acceptance criteria and a verify command
- [ ] Guardrails use MUST / MUST NOT for invariants
- [ ] Every `[OPEN]` says who decides it and what's blocked until then
- [ ] Every task cites its context (§n.m / ADR-n) or names file paths the doc discusses; `handoff.py` reports no "no context matched" warnings
- [ ] Section 14 holds only cross-cutting invariants (30 lines or fewer); task-specific rules sit in acceptance criteria

## Production-readiness
- [ ] A failure path is drawn for each critical flow (timeouts, retries, duplicates, provider down)
- [ ] Idempotency is defined for every mutating endpoint, task and webhook handler
- [ ] There are no dual writes without an outbox, or a reasoned exception
- [ ] Security: threat table (STRIDE-lite), authz model, secret handling, PII classification and log redaction
- [ ] Observability: logs, metrics, traces, SLOs, the alerts that page someone
- [ ] Backups + a restore procedure; a deploy + rollback procedure; a migration strategy (zero-downtime: expand → migrate → contract)
- [ ] Cost estimate (order of magnitude) for the chosen hosting
- [ ] Panel hosting: shared vs root settled; if shared, the design has no daemon/worker dependency (cron-drained job table) or an ADR explains the step up

## Type-specific
- [ ] `NEW_INTEGRATION`: provider docs cited with the date read; ACL adapter; webhook pipeline; reconciliation job; sandbox test plan
- [ ] `EXISTING_INTEGRATION`: audit table of current gaps with paths; migration-safe rollout (flag, dual-run, rollback)
- [ ] `EXISTING_APP_FEATURE`: follows the conventions found in the codebase; lists the files touched
- [ ] `MIGRATION`: strangler path, data migration plan, cutover runbook, rollback criteria
- [ ] `NEW_APP`: evolution path with explicit triggers for the next architectural step
