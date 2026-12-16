---
name: architecture-blueprint
description: >-
  Turns an idea, feature brief or integration request into a full, build-ready architecture document for a coding agent (Claude Code, Cursor, Copilot). Runs a short intake first: new app, new integration, existing integration or feature in an existing app; hosting target; language/stack; existing app name and codebase. Then benchmarks the brief against documented real-world architectures (Stripe, Shopify, Discord, Uber, Segment and others) scaled to its real load, and writes the document with ADRs, data models, API/event contracts, a threat model and a phased agent task plan. Use whenever the user wants to architect, design, plan, spec or review a system, app, service, integration, API, payment or webhook flow, or platform, or says "design this", "how should I build X", "write an architecture doc / tech spec / RFC / system design", "plan this integration", "tear this architecture apart", even if they never say "architecture document".
---

# Architecture Blueprint

You produce one artifact: an architecture document that a **coding agent** will build from. That reader is the reason for most of the rules below. A coding agent left facing ambiguity doesn't stop and think. It quietly makes up a decision in code: a table name, a retry policy, whether a webhook is processed inline. Ten such guesses across a codebase add up to an architecture nobody chose. So the document has to be **decision-complete**: it makes every structural choice that would otherwise be made ad hoc in code, says why, and marks plainly where the agent must stop and ask.

Work as a principal architect, not a scribe. The user is usually a technical founder. They want their idea challenged, compared with how serious companies solved the same problem, and cut down to the simplest design that meets real, quantified needs.

## Workflow

```
1. Intake            → classify the engagement, collect the five core facts
2. Context discovery → read the codebase and the external API docs; don't assume
3. Quantify          → turn adjectives into numbers (RPS, data volume, SLOs, RPO/RTO)
4. Benchmark         → compare with documented real-world architectures at similar scale
5. Decide            → ADRs, push back on the user's approach, risks
6. Write + review    → fill in the template, run the review checklist
7. Hand off          → agent rule files + per-task files, the visual map, present
```

Do the phases in order. Each one feeds the next: a benchmark without numbers is cargo-culting, and a design without context discovery invents file paths that don't exist.

## Scripts: use them rather than doing the work by hand

Mechanical work goes to scripts in `scripts/` (Python 3.8+, stdlib only, no installs). They're faster, they don't make arithmetic slips, and their output costs far fewer tokens than reading files yourself. Run them from the skill directory or by absolute path. Every script supports `--help`. The examples say `python`; use whichever interpreter the machine has: `python3` on macOS and most Linux, `py -3` on Windows when `python` opens the Microsoft Store or isn't found. Quote paths that contain spaces (common under `C:\Users\…`).

| Script | Phase | Replaces |
|---|---|---|
| `discover.py <repo> [--json]` | 2 | Dozens of grep/read calls: stack and versions, hosting signals (Docker, NPM, panels, PaaS, cloud), compose services, Django apps and models, Next.js routes, env vars, integration files with gaps (no timeout, no signature check), money-as-float smells, tests and lint |
| `capacity.py --dau … --actions … [--events-per-day …]` | 3 | Hand arithmetic: RPS, peak, storage per year, row counts, egress, downtime budgets, plus a scale-tier hint |
| `refs.py catalog --shapes a,b [--heavy]` / `refs.py hosting --target t --stack s` | 4 | Loading whole catalogs: prints only the relevant sections (`refs.py list` shows the keys) |
| `scaffold.py --slug … --title … --root … --intake intake.json --adr "…"` | 6 | Writing boilerplate: creates the doc from the template with the Intake Record filled in, plus ADR stubs |
| `handoff.py <doc> [--targets …] [--dry-run]` | 7 | Hand-copying rules and context: writes the guardrails into CLAUDE.md, AGENTS.md, Cursor and Copilot rule files (managed blocks, safe to re-run), one small task file per task with only its own context, and `tasks.json` with execution waves |
| `render_map.py <doc> [--out …]` | 7 | Drawing diagrams by hand: turns §5.4, 5.6, 5.7, 6, 8.1, 13 and 17 into `map.html`, one self-contained interactive map (boards by level, flows, screens, tasks with their prompts, design review). No dependencies, works offline |
| `to_floorplan.py <doc> [--build]` | 7 | Optional: the same tables as a [Floorplan](https://github.com/haydenschmitty/floorplan) blueprint, for teams that already use Floorplan to map their code |
| `check_doc.py <doc> [--min-adrs N]` | 6 | The mechanical half of the review checklist: missing or empty sections, leftover placeholders, FR→task traceability, tasks with no verify command, ADR completeness, diagrams, guardrails, float money, type-specific topics. It also collects every marker for section 17 |

Script output is a set of **signals**, not verified facts. Before the design relies on a finding, open the file it cites (e.g. "webhook with no signature check" could be a false negative if verification lives in middleware). If Python isn't available, fall back to the manual commands in `references/intake.md`.

---

## Phase 1: Intake

### Classify the engagement

| Type | Meaning | What changes downstream |
|---|---|---|
| `NEW_APP` | Greenfield product or service | Free choice of stack within constraints; the benchmark leans on whole-system references |
| `NEW_INTEGRATION` | An existing (or new) app starts talking to a third-party or internal system it doesn't use yet | Provider API research is required; anti-corruption layer; webhook and reconciliation design |
| `EXISTING_INTEGRATION` | Change, fix, harden or scale an integration that already exists | Audit the current implementation first; the plan must be migration-safe (no lost or duplicated events) |
| `EXISTING_APP_FEATURE` | New module or feature inside an existing app, with no new external system | Must follow the existing conventions; boundaries inside the current structure |
| `MIGRATION` | Re-platform, split a monolith, change datastore or host | Strangler-fig path, dual-run, cutover and rollback plan |

A brief can be two types at once. A new payment provider inside an existing Django app is `NEW_INTEGRATION` + `EXISTING_APP_FEATURE`. Record every type that applies.

### The five core facts (required)

1. **Engagement type**, from the table above.
2. **Existing app name, and where its code lives**: the repo path or URL, or "none" for greenfield. A name alone is nearly useless to a coding agent. You need the code to design against real modules.
3. **Hosting target**: for example a VPS with Docker Compose behind Nginx Proxy Manager; a control panel (cPanel, Plesk, DirectAdmin, CyberPanel, CloudPanel), and **whether it's shared (no root) or a VPS with root**; a self-hosted PaaS (Coolify, Dokploy, CapRover, Dokku); AWS, GCP, Azure, Vercel, Cloudflare, Kubernetes, on-prem, or "recommend".
4. **Language and stack**: required or preferred languages and frameworks, or "recommend".
5. **The brief**: what it must do, for whom, and why now.

### Shaping facts (ask; offer a default the user can accept)

These decide whether a design is right or overbuilt, so don't skip them. Offer a sensible default so the user can answer in one word:
- **Scale**: users, peak requests per second, events per day, data growth. Default: "early stage, under 50 RPS, under 100 GB in year one".
- **Data sensitivity and compliance**: PII, card data (PCI DSS), health data, data protection laws, data residency.
- **Team and timeline**: who builds and runs it, and by when.
- **Cost sensitivity**: "cheapest that works" or "pay for managed services".

### How to run intake

- **Infer before you ask.** Read the conversation, attached files and the repo first. A `docker-compose.yml`, `requirements.txt`, `package.json` or `mix.exs` answers the stack question. Only ask about what you can't infer, and say what you inferred so the user can correct it.
- **Ask everything missing in one batch.** If an `AskUserQuestion`-style tool exists, use it: up to 4 questions per call, with the core facts first. Otherwise send one numbered list. Never ask in a drip of single questions.
- If the user says "just go" or won't answer, go ahead. Put each guess in the document as `[ASSUMPTION]` so the agent and the user can see it.
- `references/intake.md` has the question bank for each type and the Intake Record format.

The Intake Record (YAML) goes at the top of the final document.

---

## Phase 2: Context discovery

**Existing codebase (any type except a pure `NEW_APP`)**: inspect it before designing. At minimum find:
- framework and runtime versions, the entry points, and how the code is laid out (apps, modules, packages)
- the data models and the database(s), the migration tooling
- existing integration clients, and how they handle auth, retries, timeouts and webhooks
- the infrastructure in use: cache, queue or broker, workers, cron, object storage
- deployment files (Dockerfile, compose, CI workflows, IaC), the environment variable conventions
- test layout and tooling, lint and format config, naming conventions

Run `python scripts/discover.py <repo>` first, then open only the files its findings point to. (Manual fallback: `references/intake.md`, "Codebase discovery".) The design must name **real paths and real modules**. If you can't reach the code, say so in the document as `[UNVERIFIED: codebase not inspected]` and keep the design at the boundary level.

**External systems (`NEW_INTEGRATION` and `EXISTING_INTEGRATION`)**: get the provider's *current* documentation through web search or fetch when available. You need: the auth model, rate limits, webhook delivery and signing, idempotency support, pagination, sandbox, API versioning and deprecation policy, and SLAs or status pages. Don't write provider-specific details (header names, limits, endpoint paths) from memory. APIs change, and a coding agent will build exactly what you wrote. Cite the URL and the date you read it. If you can't verify something, mark it `[VERIFY]`.

---

## Phase 3: Quantify

Turn every adjective into a number, and show the arithmetic in the document. Run `scripts/capacity.py` with the intake numbers and paste its block into section 3.3. Don't do the arithmetic in your head. What the script covers:
- **Load**: peak RPS = daily active users × actions per user per day ÷ 86,400 × peak factor (often 3 to 10)
- **Data**: rows or events per day × size × retention → storage per year; also the size of the hot working set
- **Latency**: a p95/p99 target for each critical path, not one global number
- **Availability**: 99.9% ≈ 43 min of downtime a month; 99.99% ≈ 4.3 min. Say what the target implies (redundancy, multi-AZ, on-call)
- **Durability and recovery**: RPO/RTO for each class of data. Ledger data and analytics events don't get the same answer
- **Consistency**: per data class, strong (money, inventory) vs eventual (feeds, counters, search)

This step keeps the benchmark honest. Discord's message store is relevant at a trillion messages and a distraction at ten thousand. A brief at 20 RPS should end up with a different architecture than one at 20,000.

---

## Phase 4: Benchmark against real-world architectures

Load the relevant part of the catalog with `python scripts/refs.py catalog --shapes <shapes> [--heavy]`, not the whole file. (`references/reference-architectures.md` is the source.) It's a catalog of documented architectures, organized by **problem shape**, each with its scale context, the pattern that transfers, when *not* to use it, and a source.

1. **Name the brief's problem shape(s)**: money movement and ledgers, real-time fan-out, multi-tenant SaaS, async jobs and workflows, third-party integration, collaborative editing, choice of architecture style, migration.
2. **Pick 2 to 4 relevant references.** If the brief leans toward microservices, event sourcing, Kubernetes or anything else heavy, one of them must be a cautionary case (Segment, Prime Video), even if that means a fifth row. The point is to show the user the cost side as well as the aspirational side.
3. **For each reference, state**: what they built, at what scale and in what year, which pattern **transfers** to this brief, and what **doesn't transfer** at this brief's scale or team size.
4. **Write the comparison matrix** (the template has the format) and an explicit "We adopt / We reject" list.

**Honesty rules for the benchmark.** The catalog is a starting point written from public engineering posts. It isn't ground truth.
- When web search is available, check any specific number or claim you put in the document, and link the source.
- Attribute dated claims: "per Discord's 2023 engineering blog…". Architectures change; a 2017 post describes 2017.
- Never invent a company's internals. If you're reasoning by analogy, say so.
- Official cloud reference architectures (AWS Architecture Center, Azure Architecture Center, Google Cloud Architecture Center) are valid sources when the brief targets that cloud.

Also run `python scripts/refs.py hosting --target <target> --stack <stack> [--hybrid]` for the hosting and stack constraints. Targets include `panel` (cPanel, Plesk and similar) and `paas` (Coolify, Dokploy, CapRover, Dokku). For panel hosting, settle shared-vs-root first, because it decides whether a worker tier can exist at all. For any integration, read `references/integration-patterns.md`.

---

## Phase 5: Decide and challenge

**Challenge the user's approach.** For each significant choice the user stated or implied, give the goal they're after, the specific risk, and a better alternative. If their approach is right, say so and say why. Agreeing for no reason is as useless as pushing back for no reason. Common failure modes to hunt for:
- microservices or Kubernetes for a team of one to three (a distributed monolith, operational drag)
- dual writes to a database plus a queue or an external API, with no outbox
- money stored as floats; no idempotency on payment or webhook paths; trusting redirect callbacks to mark something paid
- synchronous calls to third parties inside the request path, with no timeout or circuit breaker
- the cache treated as the source of truth; no invalidation strategy
- single-host deployments with no backup or restore drill
- PII or secrets in logs; a shared database used as an integration layer between services
- vendor lock-in accepted without anyone deciding to accept it

**Write ADRs.** Every significant decision gets one: context, the options considered, the decision, the consequences. The minimum set is architecture style, primary datastore(s), synchronous vs asynchronous communication, authentication and authorization, deployment topology, plus one for each external integration.

**Default to the simplest architecture that meets the quantified requirements**, with an evolution path written down. For example: "modular monolith now; extraction seam at `payments/` once a separate team owns it or its scaling profile diverges". Name the triggers that would justify the next step up.

**Respect hard constraints and record the risk.** If the user insists on a language or host you disagree with, design within it and record the trade-off in an ADR. Don't silently override them.

---

## Phase 6: Write and review

Create the skeleton with `scripts/scaffold.py`: write the Intake Record to a JSON file, pass the ADR titles, and the script fills in the template (`assets/architecture-doc-template.md`). Then replace every placeholder. Keep every section heading. When a section doesn't apply, write `N/A: <one-line reason>`, so the agent knows the section was considered and not forgotten. Scale the depth to the brief: a webhook integration might come to 6 pages and a new platform to 30.

**Where to save it**: `docs/architecture/<kebab-slug>/ARCHITECTURE.md`, in the target repo if one exists, otherwise in the current working directory. Keep the full ADRs in section 11. Write separate ADR files only if the repo already keeps ADRs as files (for example `docs/adr/`), following its numbering; section 11 stays the source and links to them.

**Write for an agent reader:**
- **Be concrete**: real file paths, module names, table and column names, environment variable names, endpoint paths, queue and topic names. "A service handles payments" can't be built; "`payments/services/paynow_client.py` wraps the provider behind a `PaymentGateway` protocol" can.
- **Write contracts as code**: OpenAPI fragments for APIs, JSON Schema for events and webhooks, SQL DDL or ORM model sketches for data, state machines for anything with a lifecycle (orders, payments, jobs).
- **Draw diagrams in Mermaid**: they render on GitHub and an agent can read them as text. Draw sequence diagrams for every critical flow, *including the failure path*.
- **Make the implementation plan** an ordered list of tasks that can each be verified on their own. Size each task for one agent session or PR, and give it the files it touches, its dependencies, acceptance criteria and the command that verifies it.
- **Guardrails**: use RFC 2119 MUST / MUST NOT here, because agents need hard lines for invariants (idempotency, money as integer minor units, no PII in logs, migration rules). Keep the rest of the document in plain prose. Section 14 becomes the agents' always-loaded rule file in Phase 7, so keep it to the invariants that matter everywhere (aim for 30 lines or fewer). Task-specific rules belong in that task's acceptance criteria.
- **The map tables are how the plan gets drawn**: §5.4 (components with ID/Kind/Parent/Paths), §5.6 (external systems), §5.7 (file plan) and §8.1 (endpoint inventory with an access level per endpoint). Fill them for any engagement that adds files or endpoints. They also give the agent an exact list of files and the authorization decision for every endpoint. For a pure infrastructure or migration doc with no new files, write `N/A: <reason>` and skip the visual map.
- **Task rows must stand alone**: in the task cell, reference the context each task needs as `§7.1`, `§8.3` or `ADR-003`, and list real file paths. Phase 7 builds each task file from those references, so a task with none gets no context.
- **Markers**: `[ASSUMPTION]` for a guess, `[OPEN]` for a decision the agent must not make alone, `[VERIFY]` for a fact to confirm against the live docs, `[UNVERIFIED]` for what you couldn't inspect. Write them bare in the text, as in [ASSUMPTION] Prices are in USD only; the scripts treat a marker inside backticks as a mention and skip it. Give each open question an id in the section 17 table (OQ-1, OQ-2) and mark it `[OPEN]` there; elsewhere refer to it by id, so the map and the review list each question once.

**Review before you present.** Run `python scripts/check_doc.py <doc>` and fix every error; repeat until it exits 0. Use its marker list to fill section 17: a row for each `[OPEN]` (who decides, by when, what it blocks) and the assumptions that carry the most risk. Section 17 is not scanned for markers, so the register doesn't count itself. Then go through the judgment items in `references/review-checklist.md` that the script can't check: the quality of the benchmark, whether the pushback is real, whether decisions follow from the numbers. Don't hand over a document that fails either one and call it finished.

---

## Phase 7: Hand off to the coding agent

A coding agent reads its own instruction files on every turn. It doesn't reliably read a 30-page document. Order: `check_doc.py` until it exits 0, then `handoff.py`, then `render_map.py`. When either of the last two reports a problem in the document, fix the document and re-run `check_doc.py` and that script; never patch the generated files. Once `check_doc.py` passes, run:

```bash
python scripts/handoff.py docs/architecture/<slug>/ARCHITECTURE.md [--targets claude,agents,cursor,copilot] [--dry-run]
```

The script writes:
- `AGENT_RULES.md`, the single source of the rules, built from section 14 plus a "how to work" preamble
- managed blocks in `CLAUDE.md` (imports the rules file with `@path`), `AGENTS.md` and `.github/copilot-instructions.md`, plus a `.cursor/rules/<slug>.mdc` file
- one file per task (prompt, requirements covered, files, acceptance criteria, verify command, and only the doc sections that task needs, within a word budget) and `tasks.json`, which keeps task status across re-runs
- a `tasks/README.md` with execution waves (tasks in the same wave can run in parallel) and a dependency graph

**The visual map.** Then render the architecture as an interactive map:

```bash
python scripts/render_map.py docs/architecture/<slug>/ARCHITECTURE.md
```

It writes `map.html` next to the document: a single file with no dependencies that opens in any browser, offline. It shows:
- boards by level (parts, then modules and files, then endpoints), with double-click to go in. Links are lifted to what is visible on the board, and outside callers and dependencies appear as "Used by" and "Uses" cards;
- §6 flows played step by step, and every screen with the files, endpoints, handlers and outside services behind it;
- the plan, with tasks and waves on the cards they touch and each task's agent prompt ready to copy;
- a design review: public writes with no reason, endpoints with no access level, uncalled endpoints, loose files, open questions and facts still to verify.

Errors name the document section to fix. Fix the document and re-render; never hand-edit `map.html`. Commit it next to the document so reviewers can open it from the repo. Re-render after `tasks.json` statuses change to show progress.

**Optional Floorplan export.** If the team already uses [Floorplan](https://github.com/haydenschmitty/floorplan) to map their code, also export the blueprint in its format:

```bash
python scripts/to_floorplan.py docs/architecture/<slug>/ARCHITECTURE.md --build
```

It writes `floorplan/plan.json` and `floorplan/architecture.json` from the document, then runs Floorplan's own build if Floorplan is installed (Node 18+), producing `floorplan/index.html`. Without Floorplan it writes the JSON files and prints the install commands; it never installs anything itself. Its errors name the doc section to fix: a handler missing from the file plan, a call to an endpoint that doesn't exist, an access level that isn't valid, a file no component claims. Fix the document, not the JSON. It refuses to overwrite a `floorplan/` that maps real code; for an existing app, the user can keep their code map and view the blueprint from another checkout. The default `--audience developers` keeps the document's technical wording; pass `--audience everyone` when the map is for non-technical stakeholders, and rewrite §5.7 descriptions in plain language first. Once the code is built, Floorplan's own `refresh.mjs <root> --from-code` turns the blueprint into a map of the real code.

Fix whatever the scripts warn about in the document and re-run. Typical warnings: a task with no matched context, a rules file over budget, dependencies that are unknown or circular. Never hand-edit the generated files: the document is the source, and re-running is safe. Ask before running it in a repo whose `CLAUDE.md`, `AGENTS.md` or Copilot instructions you haven't seen. Use `--dry-run` to show the user what will change. If the user uses only one agent, pass only that target.

**Present in chat** (short, because the document holds the detail):
1. The engagement type and a one-line summary of the chosen architecture
2. Where you pushed back on the user's original idea, and what you recommend instead
3. The top 3 risks
4. The `[OPEN]` questions that block implementation
5. The path to the document, to `tasks/README.md` (wave 1 tasks are ready to start; `tasks/T-01.md` holds the prompt to paste), and to the visual map (`docs/architecture/<slug>/map.html`). Mention the counts the script prints and any high-severity review items

## Reference files

| File | Read when |
|---|---|
| `references/intake.md` | Phase 1 and 2: question bank per engagement type, Intake Record format, codebase discovery commands |
| `references/reference-architectures.md` | Phase 4: always, through `refs.py catalog` |
| `references/integration-patterns.md` | Any `NEW_INTEGRATION` or `EXISTING_INTEGRATION`; any payment or webhook flow |
| `references/hosting-profiles.md` | Phase 4 and 5: the hosting target (VPS, panels, PaaS, clouds, Vercel, Cloudflare, Kubernetes) and stack implications; load it through `refs.py hosting` |
| `references/review-checklist.md` | Phase 6: before presenting |
| `assets/architecture-doc-template.md` | Phase 6: the document skeleton |
| `scripts/handoff.py` | Phase 7: the agent rule files and per-task files |
| `scripts/render_map.py`, `assets/map-viewer.html` | Phase 7: the interactive visual map (the script fills the viewer; never load the viewer into context) |
| `scripts/to_floorplan.py` | Phase 7, optional: export to Floorplan's blueprint format |
