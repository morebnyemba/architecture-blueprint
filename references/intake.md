# Intake reference

## Contents
1. Question bank (core, then per engagement type)
2. Intake Record format
3. Codebase discovery commands
4. Inference cheatsheet (files → facts)

---

## 1. Question bank

Ask only what you couldn't infer. Batch the questions. Offer a default wherever you can, so the user can answer "yes" or "default".

### Core (all types)
- What are we building? (pick: new app / new integration / change an existing integration / feature in an existing app / migration)
- Which existing app does this touch, and where is its code? (repo path or URL, or "none")
- Where will it be hosted? (VPS + Docker Compose behind Nginx Proxy Manager / control panel: cPanel, Plesk, DirectAdmin, CyberPanel, CloudPanel, and is it **shared (no root) or a VPS with root**? / self-hosted PaaS: Coolify, Dokploy, CapRover, Dokku / AWS / GCP / Azure / Vercel / Cloudflare / Kubernetes / on-prem / recommend)
- Required language and framework? (e.g. Python/Django + DRF, TypeScript/Next.js App Router, Elixir/Phoenix, Go / recommend)
- Expected scale in year one? Default: under 50 RPS at peak, under 100 GB of data.
- Sensitive data or compliance? (PII / card data, PCI DSS / health data / data protection or residency rules / none)

### NEW_APP
- Who are the users and what are the 3 core jobs they hire this app for?
- Is it multi-tenant (B2B organizations) or single-tenant / consumer?
- Real-time needs? (live updates, chat, presence, collaborative editing)
- Web, mobile or both? Do you need a public API for third parties?
- Build vs buy: which parts must be custom (auth, payments, notifications, search)?

### NEW_INTEGRATION
- Which provider or system, and which API product and version? A link to the docs if you have it.
- Direction: we call them / they call us (webhooks) / both / file-based (SFTP, CSV) / message bus?
- What triggers the integration, and what is the source of truth for each shared entity?
- Volume: calls or events per day, and burst patterns.
- What happens to the user when the provider is down? (block / queue and retry / degrade)
- Do we have sandbox credentials? Is there an existing client library we must or must not use?

### EXISTING_INTEGRATION
- What's wrong today, or what's changing? (errors, duplicates, missed events, latency, new endpoints, a provider deprecation)
- Where is the current implementation? (paths, services, cron jobs)
- Evidence: error rates, sample failures, logs, incident history.
- Can we run old and new side by side? Is there a cutover deadline (e.g. the provider sunsetting an API version)?

### EXISTING_APP_FEATURE
- Which module or app owns this feature today, or should own it?
- Which existing models, services or APIs does it read or write?
- Conventions we must follow (patterns already used for services, serializers, state management, tests)?

### MIGRATION
- From what to what, and why now? (cost, scale, team, vendor)
- What can't go down, and for how long?
- Data volume to move, and whether the target schema differs from the source.
- Rollback expectations if cutover fails.

---

## 2. Intake Record format

Put this at the top of the architecture document, filled in. Mark guesses as such.

```yaml
intake:
  engagement_types: [NEW_INTEGRATION, EXISTING_APP_FEATURE]
  existing_app:
    name: "acme-core"
    code_location: "github.com/org/acme-core"   # or "none" / "not provided [UNVERIFIED]"
    inspected: true                             # false → design kept at boundary level
  hosting:
    target: "VPS, Docker Compose, Nginx Proxy Manager"
    source: "user"                              # user | inferred:<file> | assumption
  stack:
    languages: ["Python 3.12"]
    frameworks: ["Django 5.x", "DRF", "Celery", "Redis"]
    source: "inferred:requirements.txt"
  brief: "Accept mobile-money payments for subscriptions and reconcile daily."
  scale:
    peak_rps: 20
    events_per_day: 5000
    data_growth_per_year: "~5 GB"
    source: "assumption (default early-stage)"
  compliance: ["PII", "payments: no card data stored"]
  team: "1–2 engineers + coding agents"
  timeline: "MVP in 4 weeks"
  cost_posture: "lean; self-hosted where safe"
```

---

## 3. Codebase discovery commands

**Prefer `python scripts/discover.py <repo>`**: it runs all of this in one call and prints a compact inventory. The commands below are the fallback when Python isn't available, or for digging into one finding.

Use what the environment allows (Glob/Grep/Read tools or the shell). The goal is to collect facts, not to read every file.

```bash
# Layout and stack
ls -la; git log --oneline -15
find . -maxdepth 3 -name "*.toml" -o -maxdepth 3 -name "requirements*.txt" -o -maxdepth 3 -name "package.json" \
  -o -maxdepth 3 -name "mix.exs" -o -maxdepth 3 -name "go.mod" -o -maxdepth 3 -name "pom.xml" | grep -v node_modules

# Runtime / deployment
find . -maxdepth 3 \( -name "Dockerfile*" -o -name "docker-compose*.yml" -o -name "compose*.yaml" \
  -o -name "*.tf" -o -name "Procfile" -o -name "vercel.json" -o -name "wrangler.toml" \) | grep -v node_modules
ls .github/workflows 2>/dev/null

# Django specifics
grep -rn "INSTALLED_APPS" --include=settings*.py . | head
find . -name "models.py" -not -path "*/node_modules/*" | head -40
grep -rn "CELERY\|celery_app\|@shared_task" --include=*.py . | head
grep -rn "CACHES\|REDIS" --include=*.py . | head

# Next.js specifics
ls app src/app 2>/dev/null; grep -n "\"next\"" package.json
grep -rln "createContext" --include=*.tsx --include=*.ts . | grep -v node_modules | head

# Existing integrations: HTTP clients, webhooks, secrets
grep -rniE "requests\.(get|post)|httpx|aiohttp|axios|fetch\(" --include=*.py --include=*.ts . | grep -v node_modules | head -40
grep -rniE "webhook|signature|hmac|idempotenc" . --include=*.py --include=*.ts | grep -v node_modules | head -40
grep -rhoE "os\.environ(\.get)?\(['\"][A-Z_]+|process\.env\.[A-Z_]+" . --include=*.py --include=*.ts \
  | grep -v node_modules | sort -u | head -60

# Tests and conventions
find . -maxdepth 4 -type d -name "tests" -not -path "*/node_modules/*" | head
ls .pre-commit-config.yaml ruff.toml .flake8 .eslintrc* biome.json pyproject.toml 2>/dev/null
```

Record findings as a short "Current State" inventory with paths. When you find something the user didn't mention that changes the design (e.g. Celery already exists, or there's no queue at all), note it.

---

## 4. Inference cheatsheet

| Evidence | Infer |
|---|---|
| `manage.py`, `settings.py`, `djangorestframework` in deps | Django + DRF |
| `celery` in deps, `@shared_task` | Async jobs exist; broker is probably Redis or RabbitMQ (check settings) |
| `next` in package.json + `app/` directory | Next.js App Router; check for Server Actions and route handlers |
| `mix.exs` with `phoenix`, or a `rebar.config` | BEAM stack, strong real-time fit |
| compose file with `jc21/nginx-proxy-manager` or an `npm` service | VPS + Docker + NPM hosting profile |
| `vercel.json` / `wrangler.toml` / `*.tf` / Helm charts | Vercel / Cloudflare / IaC cloud / Kubernetes |
| `.cpanel.yml`, `passenger_wsgi.py`, `.htaccess`, `public_html/` | cPanel/Passenger-style panel hosting; confirm shared or root |
| `captain-definition` / `Procfile` + `app.json` / Nixpacks config | CapRover / Dokku / Coolify-style PaaS |
| `.github/workflows/*deploy*` | CI/CD exists; read it for environments and secrets handling |
