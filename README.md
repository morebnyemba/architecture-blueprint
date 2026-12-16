# architecture-blueprint

A Claude skill that turns an idea, feature brief or integration request into a build-ready architecture document for a coding agent (Claude Code, Cursor, Copilot), then hands it off with agent rule files, per-task prompts and an interactive map.

## What it does

1. **Intake.** Classifies the work as `NEW_APP`, `NEW_INTEGRATION`, `EXISTING_INTEGRATION`, `EXISTING_APP_FEATURE` or `MIGRATION`, and pins down hosting, language/stack and the existing app.
2. **Context discovery.** Scans an existing repo for stack, hosting signals (Docker, Nginx Proxy Manager, cPanel and other panels, PaaS, clouds), integration gaps and money-as-float smells.
3. **Quantify.** Turns user counts into RPS, storage and a scale tier, so the design matches the real load.
4. **Benchmark.** Compares the brief with documented real-world architectures (Stripe, Shopify, Discord, Segment, Prime Video, Uber and others), including the cautionary ones.
5. **Decide and challenge.** Pushes back on over-engineering and records ADRs with the alternatives considered.
6. **Write and review.** Fills a sectioned template (data model, API and event contracts, threat model, guardrails, task plan) and lints it.
7. **Hand off.** Writes managed blocks into `CLAUDE.md`, `AGENTS.md`, Cursor and Copilot rule files, one task file per task with execution waves, and an interactive `map.html`.

## Install

Download `architecture-blueprint.skill` from a release, or copy this folder into your skills directory:

```bash
git clone https://github.com/morebnyemba/architecture-blueprint ~/.claude/skills/architecture-blueprint
```

Then ask Claude something like "design this", "plan this integration" or "tear this architecture apart".

## Scripts

All are Python 3.8+ standard library only, and are run by the model instead of spending tokens on mechanical work.

| Script | Purpose |
|---|---|
| `scripts/discover.py` | Scan a repo: stack, versions, hosting signals, env vars, integration gaps |
| `scripts/capacity.py` | Load and storage arithmetic with a scale-tier hint |
| `scripts/refs.py` | Print only the relevant reference architectures and hosting profiles |
| `scripts/scaffold.py` | Create the document from the template with the intake filled in |
| `scripts/check_doc.py` | Lint the document: empty sections, placeholders, traceability, markers |
| `scripts/handoff.py` | Agent rule files, per-task files and `tasks.json` with waves |
| `scripts/render_map.py` | Self-contained interactive architecture map (`map.html`) |
| `scripts/to_floorplan.py` | Optional export to [Floorplan](https://github.com/haydenschmitty/floorplan)'s blueprint format |

## The map

`render_map.py` builds one offline HTML file from the document's tables: boards by level (parts, files, endpoints), links lifted to whatever is visible, "Used by" and "Uses" cards at the board's edges, flows played step by step, screens with everything behind them, tasks with copyable agent prompts, and a design review of endpoint access and loose ends. It has no dependencies and a strict Content-Security-Policy.

The board, projection and connector ideas are inspired by Floorplan (MIT licence); the viewer and its layout engine are an independent implementation.

## Evals

`evals/` holds test cases in the format `claude plugin eval` reads. From this folder:

```bash
claude plugin eval . --allow-tools Write,Edit,Bash
```
