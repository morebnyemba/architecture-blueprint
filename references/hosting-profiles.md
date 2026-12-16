# Hosting and stack profiles

Hosting decides which architectures are realistic. For each profile: what it's good for, the constraints the design **must** respect, and the default building blocks. Platform limits (timeouts, payload sizes, connection caps) change often. Mark any specific limit you cite `[VERIFY]` and check it against the current vendor docs.

## Contents
1. VPS / bare metal + Docker Compose + reverse proxy (Nginx Proxy Manager, Nginx, Traefik, Caddy)
2. AWS
3. GCP
4. Azure
5. Vercel (Next.js)
6. Cloudflare (Workers, Pages, Durable Objects)
7. Kubernetes (any cloud or self-managed)
8. On-prem or data-residency constrained
9. Control panels (cPanel, Plesk, DirectAdmin, CyberPanel, HestiaCP, CloudPanel, aaPanel) and self-hosted PaaS (Coolify, Dokploy, CapRover, Dokku)
10. Stack profiles (Django, Next.js, Erlang/Elixir, Go, Node)
11. Hybrid patterns

---

## 1. VPS + Docker Compose + reverse proxy

**Good for**: early-stage products, cost-sensitive teams, full control, predictable load.
**The design must handle**:
- **A single host is a single point of failure.** State the availability you can honestly offer (often around 99.5%) or add a second host plus a managed database.
- **Backups**: automated off-host database backups (e.g. `pg_dump` or WAL archiving to object storage), with retention, and a **restore drill** documented and done on a schedule.
- **TLS and routing**: Nginx Proxy Manager or Traefik terminates TLS; keep the proxy's admin UI off the public internet (VPN or IP allowlist); only 80/443 open publicly.
- **Resource limits**: compose `deploy.resources` or `mem_limit`/`cpus` per service, so a runaway worker can't starve the database.
- **Healthchecks** on every service; `restart: unless-stopped`; zero-downtime deploys need two app replicas behind the proxy, or blue/green containers.
- **Data volumes**: named volumes, never container filesystems; know which volumes hold state.
- **Logs**: a json-file driver with rotation, or ship them to Loki or a hosted service; otherwise disks fill up.
- **Security**: SSH keys only, a firewall (ufw/nftables), unattended security updates, non-root containers, secrets in `.env` with 600 permissions or Docker secrets, never committed.
**Default building blocks**: `proxy` (NPM/Traefik) → `web` (gunicorn/uvicorn or a Node server) ×2 → `worker` (Celery/BullMQ) → `beat`/scheduler ×1 → `redis` → `postgres` (or managed Postgres). Monitoring: Uptime Kuma or a hosted uptime check, plus Prometheus/Grafana or a hosted APM.
**Evolution path**: move Postgres to a managed service first (it's the hardest thing to run well), then add hosts behind a load balancer, then think about orchestration.

## 2. AWS

**Good for**: compliance needs, managed everything, scale.
**Default blocks**: ECS Fargate or App Runner for containers; Lambda for spiky, event-driven, short jobs; RDS/Aurora Postgres; ElastiCache Redis; SQS (+ SNS or EventBridge for fan-out); S3; CloudFront; Secrets Manager or Parameter Store; CloudWatch + X-Ray or OpenTelemetry.
**The design must handle**: VPC layout (private subnets for data, NAT cost), IAM least privilege per service, multi-AZ for production databases, cost of NAT gateways and data transfer, Lambda concurrency and timeout limits `[VERIFY]`, RDS connection limits when using Lambda (RDS Proxy).
**Reference**: AWS Well-Architected Framework, AWS Architecture Center.

## 3. GCP

**Default blocks**: Cloud Run (containers, scale to zero), Cloud SQL Postgres, Memorystore, Pub/Sub, Cloud Tasks (HTTP-target task queues), Cloud Storage, Secret Manager, Cloud Logging and Trace.
**The design must handle**: Cloud Run request timeouts and concurrency settings `[VERIFY]`, cold starts (min instances for latency-sensitive services), Cloud SQL connections (connector, pooling), and that background work after the response needs the right CPU-allocation setting or Cloud Tasks.

## 4. Azure

**Default blocks**: Container Apps or App Service, Azure Database for PostgreSQL Flexible Server, Azure Cache for Redis, Service Bus (queues and topics), Blob Storage, Key Vault, Application Insights.
**Reference**: Azure Architecture Center, the Cloud Design Patterns catalog.

## 5. Vercel (Next.js)

**Good for**: Next.js frontends, edge rendering, preview deployments.
**The design must handle**:
- Serverless functions have **execution time limits** and are not long-lived processes `[VERIFY current limits by plan]`. No background workers, no in-process cron loops, no persistent WebSocket servers.
- Long or background work → a separate backend (Django or another service on a VPS or cloud), or a queue service, or Vercel Cron for short scheduled triggers.
- Database connections from serverless → a pooler (PgBouncer, a provider pooler, or an HTTP-based driver).
- Keep secrets server-side: only `NEXT_PUBLIC_*` reaches the browser; Server Actions and route handlers are the trust boundary, so validate input there.
**Typical split**: Next.js App Router on Vercel (UI, BFF route handlers) ↔ Django/DRF API elsewhere (domain, jobs, integrations, webhooks).

## 6. Cloudflare

**Default blocks**: Workers (edge compute), Pages, D1 (SQLite), KV (eventually consistent), R2 (S3-compatible, no egress fees), Queues, Durable Objects (strongly consistent per-object state, a good fit for rooms, collaboration and rate limiters).
**The design must handle**: CPU-time limits per request `[VERIFY]`, a runtime that isn't full Node (API compatibility), KV's eventual consistency (never use it for money or locks), and data residency options.

## 7. Kubernetes

**Use only if** the team already operates it, or the requirements truly need it (many services, multi-tenant isolation, a platform team). Otherwise it's operational cost without payoff. Say this explicitly in an ADR if the user proposes it for a small team.
**The design must handle**: ingress and TLS (cert-manager), HPA based on real metrics, PodDisruptionBudgets, resource requests and limits, secrets (External Secrets or sealed-secrets), stateful workloads (prefer managed databases outside the cluster), GitOps (Argo CD or Flux), and the upgrade cadence.

## 8. On-prem or data residency

**The design must handle**: where each class of data may live (data protection laws, sector regulators, central-bank rules for fintech `[VERIFY]` per jurisdiction), encryption at rest and in transit, key custody, audit logging, air-gapped dependency mirrors, and a hardware failure plan.

---

## 9. Control panels and self-hosted PaaS

Panels are a real and common hosting target, especially with regional hosts and for clients who already pay for a reseller or VPS plan. The first question is always: **shared panel hosting (no root) or a panel on a VPS you control (root)?** The answer changes almost everything. Detect panel signals with `scripts/discover.py`: `.cpanel.yml`, `passenger_wsgi.py`, `.htaccess`, `public_html/`, `captain-definition`.

### 9.1 cPanel shared hosting (no root)
**Good for**: brochure sites, PHP apps, low-traffic Django/Flask/Node apps with no background work, client-owned hosting you can't change.
**Typical runtime model** `[VERIFY with the specific host]`:
- Python and Node apps run through **Phusion Passenger** ("Setup Python App" / "Setup Node.js App", usually CloudLinux selectors). Entry point is `passenger_wsgi.py` for Python. Processes are spawned on demand and **reaped when idle**.
- **No Docker, no systemd, no supervisor.** Long-running daemons (Celery workers, beat, BEAM nodes, WebSocket servers) are killed or forbidden by host policy.
- **Cron** is the only scheduler. The minimum interval and the concurrency limits depend on the host.
- Database is usually **MySQL/MariaDB**; PostgreSQL only on some hosts; Redis rare or not offered.
- **CloudLinux LVE limits**: CPU, RAM, entry processes (concurrent requests), I/O, inodes. Entry-process limits cap concurrency hard, often at a few dozen.
- Deploys: cPanel Git Version Control + `.cpanel.yml` deploy tasks, or FTP/SFTP. TLS through AutoSSL.
- WebSockets and SSE through Apache + Passenger on shared plans: usually **not supported or unreliable**.

**The design must handle**:
- **No worker tier.** Replace Celery with a **DB-backed job table** drained by a cron-invoked management command (`SELECT … FOR UPDATE SKIP LOCKED` on Postgres or MySQL 8+). Jobs must be idempotent and short, with a lock so overlapping cron runs don't double-process.
- **Webhooks must stay fast**: verify → persist → 200 inside the request; the cron drainer processes them later. The latency between receiving and processing is the cron interval. Say so in the NFRs.
- **No real-time in-process.** Use a managed pub/sub (Pusher, Ably or similar) or polling, or host the real-time tier elsewhere.
- **Cache**: database or file cache instead of Redis. Rate limits enforced with DB counters or at the edge (Cloudflare in front).
- **Backups**: cPanel/JetBackup snapshots are the host's, not yours. Add your own off-site `mysqldump`/`pg_dump` to object storage via cron.
- **Secrets**: the env var support in the panel's app setup screen, or a file outside `public_html` with 600 permissions. Never in the web root.

**Push back when**: the brief involves money movement, heavy webhook volume, real-time features, or a strict uptime SLA. Shared hosting gives no isolation guarantees, no control over the worker tier and noisy neighbours. Record the risk in an ADR and propose the cheapest step up: a small VPS with Coolify or plain Docker Compose usually costs about the same as a premium shared plan.

### 9.2 cPanel/WHM on a VPS or dedicated server (root)
- You have root, but **cPanel owns the web stack** (EasyApache, Apache/LiteSpeed/nginx config, ports 80/443, the mail stack). Put reverse proxies and Docker containers on the same ports alongside it and they will conflict. Running Docker next to cPanel is possible but not a first-class setup `[VERIFY current cPanel guidance]`.
- Pattern that works: cPanel serves the sites; app services (Django + Celery + Redis) run as systemd services or containers on **internal ports**, exposed through cPanel-managed proxy rules or a dedicated subdomain. Expect to fight the panel on upgrades.
- Licensing is priced per account `[VERIFY]`. If the panel is only there out of habit, a VPS without a panel (or with Coolify) is simpler for app workloads.

### 9.3 Plesk, DirectAdmin, CyberPanel, HestiaCP, CloudPanel, aaPanel
- **Plesk**: nginx + Apache; Git deploys; a Docker extension and Node.js support. Check what Python support the edition has `[VERIFY]`. A better fit for containers than cPanel.
- **DirectAdmin**: a lighter cPanel alternative. The constraints are similar to cPanel's on shared plans.
- **CyberPanel**: OpenLiteSpeed/LiteSpeed. Python apps through LSAPI/WSGI; check worker support `[VERIFY]`.
- **HestiaCP / aaPanel / CloudPanel**: free or open-core panels for VPSes. CloudPanel is nginx-based and proxies Python and Node apps to local ports, which works well with gunicorn/uvicorn under systemd.
- Common rules: the panel owns the nginx/Apache config, so put app-specific proxy rules where the panel won't overwrite them; run workers under systemd or supervisor; back up off-host yourself.

### 9.4 Self-hosted PaaS: Coolify, Dokploy, CapRover, Dokku
**Good for**: the "next level up" from raw Docker Compose + Nginx Proxy Manager. You get a git-push deploy, automatic TLS, one-click databases and preview environments, and you still own the VPS.
- **Coolify**: Docker + Traefik, deploys from git (Dockerfile, compose, Nixpacks), managed Postgres/Redis containers, scheduled backups to S3-compatible storage, multi-server.
- **Dokploy**: Docker Swarm + Traefik, compose support, a similar feature set.
- **CapRover**: Docker Swarm + nginx; `captain-definition` file; one-click apps.
- **Dokku**: Heroku-style buildpacks/Dockerfile on a single host; `Procfile` process types (`web`, `worker`) scale on their own.
**The design must handle**: it's still usually **one host = one point of failure** unless you add servers. Databases run as containers on that host, so the off-host backup and restore drill still apply, and a managed database remains the recommended first upgrade. Pin the PaaS version and know its upgrade path, because the panel itself becomes infrastructure you run.
**Mapping**: Django `web` + `worker` + `beat` become separate apps or services on the same project network; Redis/Postgres are one-click services; webhook endpoints sit behind the PaaS proxy (check that request body size and timeouts are right for webhooks).

---

## 10. Stack profiles

### Python / Django + DRF
- Strengths: fast delivery, the admin, the ORM, a mature ecosystem; Instagram ran Django at very large scale.
- Design rules: put business logic in a service layer (`services.py`), not in views or serializers; `select_related`/`prefetch_related` to avoid N+1 queries; `transaction.atomic` + `select_for_update` for money and inventory; `transaction.on_commit` to enqueue tasks (avoids the task running before commit); Celery tasks idempotent with explicit `acks_late` and retry policy for critical work; WSGI (gunicorn) for sync work, ASGI (uvicorn/daphne + Channels) only where you need WebSockets or async I/O.
- Watch: the GIL for CPU-bound work → push it to workers; connection counts with many workers → PgBouncer.

### TypeScript / Next.js (App Router)
- Design rules: Server Components by default; Client Components only for interactivity; colocate data fetching on the server; Server Actions and route handlers validate with a schema (zod); be explicit about caching and revalidation (`revalidatePath`/`revalidateTag`); keep React Context for UI state that is truly global; server state goes through a server-state library (TanStack Query) or RSC, not a hand-built context store.
- Watch: secrets leaking into client bundles, accidentally rendering dynamic pages as static (or the reverse), the hosting limits in section 5.

### Erlang / Elixir (BEAM)
- Strengths: massive concurrency, soft real-time, fault isolation (WhatsApp, Discord).
- Design rules: one process per connection or session; supervision trees with clear restart strategies; Phoenix Channels/PubSub or a custom gateway; keep durable state in a database, not only in process memory; plan the cluster topology (libcluster) and how processes are distributed (Horde/`:pg`).
- Integration with Django or Next.js: the BEAM service owns real-time connections; the main app publishes through Redis or NATS, or calls an internal API; authenticate sockets with short-lived tokens issued by the main app.

### Go
- Strengths: simple concurrency, small static binaries, predictable performance; good for gateways, high-throughput workers, CLIs.
- Design rules: `context` propagation with deadlines everywhere; bounded worker pools; explicit error wrapping.

### Node.js (non-Next services)
- Strengths: I/O-heavy APIs, a shared language with the frontend.
- Watch: CPU-bound work blocks the event loop → worker threads or another service; BullMQ on Redis for jobs.

---

## 11. Hybrid patterns

- **Next.js on Vercel + Django on a VPS**: CORS or a BFF proxy; auth via HTTP-only cookies on a shared parent domain, or token exchange; webhooks always land on Django (long-lived workers, raw-body access).
- **Django + an Erlang/Elixir real-time engine**: Django is the source of truth; publish domain events after commit (outbox → Redis/NATS) → the BEAM engine fans out to sockets; never let the real-time tier write to the money tables directly.
- **Self-hosted app + managed database**: often the best cost/risk balance for small fintech teams. The database is the hardest component to run well.
