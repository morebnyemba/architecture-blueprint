#!/usr/bin/env python3
"""Scan a codebase and print a compact architecture inventory.

Replaces dozens of grep/read tool calls with one run. Python stdlib only.

Usage:
    python scripts/discover.py <repo_path> [--json] [--max-files 20000]

Output: markdown summary (default) or JSON. Everything reported is a *signal*
found in files, not a verified fact: confirm anything the design depends on
by opening the file named next to it.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

# Windows: a piped stdout uses the ANSI code page (cp1252), which cannot encode the
# symbols these scripts print (× ≈ → § ✅). Agents read the output as UTF-8.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

SKIP_DIRS = {
    ".git", "node_modules", ".venv", "venv", "env", "__pycache__", ".next", "dist",
    "build", ".turbo", ".cache", "coverage", "staticfiles", "static_root", ".mypy_cache",
    ".pytest_cache", ".tox", "_build", "deps", "target", "vendor", ".idea", ".vscode",
    "site-packages", ".terraform", ".nuxt", "out",
}
CODE_EXT = {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".ex", ".exs", ".erl",
            ".go", ".java", ".kt", ".php", ".rb", ".rs"}
MAX_BYTES = 512_000

# Package name (lowercase) -> label. Matched against dependency manifests.
KEY_PACKAGES = {
    # Python
    "django": "Django", "djangorestframework": "DRF", "celery": "Celery", "redis": "redis-py",
    "channels": "Django Channels", "daphne": "Daphne", "uvicorn": "Uvicorn", "gunicorn": "Gunicorn",
    "fastapi": "FastAPI", "flask": "Flask", "psycopg2": "psycopg2", "psycopg2-binary": "psycopg2",
    "psycopg": "psycopg3", "mysqlclient": "mysqlclient", "pymysql": "PyMySQL",
    "django-q2": "django-q2", "dramatiq": "Dramatiq", "rq": "RQ", "huey": "Huey",
    "django-environ": "django-environ", "python-decouple": "python-decouple",
    "sentry-sdk": "Sentry", "opentelemetry-sdk": "OpenTelemetry", "boto3": "boto3 (AWS)",
    "stripe": "Stripe SDK", "paynow": "Paynow SDK", "twilio": "Twilio", "sendgrid": "SendGrid",
    "africastalking": "Africa's Talking", "firebase-admin": "Firebase Admin",
    "anthropic": "Anthropic SDK", "openai": "OpenAI SDK", "requests": "requests", "httpx": "httpx",
    "aiohttp": "aiohttp", "kafka-python": "Kafka", "confluent-kafka": "Kafka", "pika": "RabbitMQ",
    "pytest": "pytest", "pytest-django": "pytest-django", "ruff": "ruff", "black": "black",
    # JS/TS
    "next": "Next.js", "react": "React", "express": "Express", "@nestjs/core": "NestJS",
    "fastify": "Fastify", "prisma": "Prisma", "@prisma/client": "Prisma", "drizzle-orm": "Drizzle",
    "typeorm": "TypeORM", "mongoose": "Mongoose", "bullmq": "BullMQ", "ioredis": "ioredis",
    "socket.io": "Socket.IO", "@tanstack/react-query": "TanStack Query", "zustand": "Zustand",
    "redux": "Redux", "@reduxjs/toolkit": "Redux Toolkit", "zod": "zod", "next-auth": "NextAuth",
    "@auth/core": "Auth.js", "@clerk/nextjs": "Clerk", "@supabase/supabase-js": "Supabase",
    "axios": "axios", "jest": "Jest", "vitest": "Vitest", "@playwright/test": "Playwright",
    "eslint": "ESLint", "@biomejs/biome": "Biome", "tailwindcss": "Tailwind",
    # Elixir / Erlang
    "phoenix": "Phoenix", "phoenix_live_view": "LiveView", "ecto_sql": "Ecto", "oban": "Oban",
    "cowboy": "Cowboy", "libcluster": "libcluster", "horde": "Horde",
}

HOSTING_FILES = {
    "Dockerfile": "Docker image", "docker-compose.yml": "Docker Compose",
    "docker-compose.yaml": "Docker Compose", "compose.yml": "Docker Compose",
    "compose.yaml": "Docker Compose", "vercel.json": "Vercel", "netlify.toml": "Netlify",
    "wrangler.toml": "Cloudflare Workers", "wrangler.json": "Cloudflare Workers",
    "fly.toml": "Fly.io", "render.yaml": "Render", "app.yaml": "Google App Engine (or other)",
    "Procfile": "Procfile (Heroku/Dokku-style)", "captain-definition": "CapRover",
    "nixpacks.toml": "Nixpacks (Coolify/Railway)", "railway.json": "Railway",
    ".cpanel.yml": "cPanel Git deploy", "passenger_wsgi.py": "Phusion Passenger (cPanel/Plesk-style)",
    ".htaccess": "Apache .htaccess (shared/panel hosting?)", "Chart.yaml": "Helm chart",
    "skaffold.yaml": "Skaffold (Kubernetes)", "serverless.yml": "Serverless Framework",
    "template.yaml": "AWS SAM (maybe)", "cdk.json": "AWS CDK", "Pulumi.yaml": "Pulumi",
    "ecosystem.config.js": "PM2", "supervisord.conf": "supervisord",
}
COMPOSE_IMAGE_HINTS = {
    "nginx-proxy-manager": "Nginx Proxy Manager", "traefik": "Traefik", "caddy": "Caddy",
    "nginx": "nginx", "postgres": "PostgreSQL", "postgis": "PostGIS", "mysql": "MySQL",
    "mariadb": "MariaDB", "redis": "Redis", "valkey": "Valkey", "rabbitmq": "RabbitMQ",
    "kafka": "Kafka", "redpanda": "Redpanda", "nats": "NATS", "minio": "MinIO",
    "elasticsearch": "Elasticsearch", "opensearch": "OpenSearch", "mongo": "MongoDB",
    "clickhouse": "ClickHouse", "grafana": "Grafana", "prometheus": "Prometheus", "loki": "Loki",
    "uptime-kuma": "Uptime Kuma", "pgbouncer": "PgBouncer", "flower": "Celery Flower",
}

ENV_PATTERNS = [
    re.compile(r"os\.environ(?:\.get)?\(\s*['\"]([A-Z][A-Z0-9_]+)"),
    re.compile(r"os\.environ\[\s*['\"]([A-Z][A-Z0-9_]+)"),
    re.compile(r"os\.getenv\(\s*['\"]([A-Z][A-Z0-9_]+)"),
    re.compile(r"\benv(?:\.\w+)?\(\s*['\"]([A-Z][A-Z0-9_]+)"),
    re.compile(r"\bconfig\(\s*['\"]([A-Z][A-Z0-9_]+)"),
    re.compile(r"process\.env\.([A-Z][A-Z0-9_]+)"),
    re.compile(r"process\.env\[\s*['\"]([A-Z][A-Z0-9_]+)"),
    re.compile(r"System\.get_env\(\s*\"([A-Z][A-Z0-9_]+)"),
]
HTTP_CLIENT = re.compile(
    r"\brequests\.(get|post|put|patch|delete|request)\(|\bhttpx\.|\baiohttp\.|\baxios[.(]|"
    r"\bfetch\(\s*[`'\"]https?://|\bHTTPoison\.|\bReq\.|\bFinch\.|\bTesla\.")
TIMEOUT = re.compile(r"timeout\s*[=:]", re.I)
WEBHOOK = re.compile(r"webhook|callback_url|notify_url|resulturl|ipn", re.I)
SIGNATURE = re.compile(r"hmac|signature|constructEvent|compare_digest|timingSafeEqual", re.I)
IDEMPOTENCY = re.compile(r"idempoten", re.I)
MONEY_FLOAT = re.compile(
    r"(amount|price|balance|total|fee|cost)\w*\s*[:=]\s*(models\.FloatField|FloatField|Float\b|float\b|"
    r"DOUBLE|REAL\b|Number\b)", re.I)
CELERY_TASK = re.compile(r"@(shared_task|app\.task|celery_app\.task|task)\b")
USE_SERVER = re.compile(r"^\s*['\"]use server['\"]", re.M)
ON_COMMIT = re.compile(r"on_commit\(")
SELECT_FOR_UPDATE = re.compile(r"select_for_update\(")
DJ_MODEL = re.compile(r"^class\s+(\w+)\((?:[\w.]*Model|models\.Model)[^)]*\):", re.M)
DJ_ENGINE = re.compile(r"ENGINE['\"]?\s*[:=]\s*['\"]django\.db\.backends\.(\w+)")
PRISMA_PROVIDER = re.compile(r"datasource\s+\w+\s*\{[^}]*provider\s*=\s*\"(\w+)\"", re.S)
PRISMA_MODEL = re.compile(r"^model\s+(\w+)\s*\{", re.M)


def walk(root: Path, max_files: int):
    count = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".") or d in {".github"}]
        for f in filenames:
            yield Path(dirpath) / f
            count += 1
            if count >= max_files:
                return


def read(p: Path) -> str:
    try:
        if p.stat().st_size > MAX_BYTES:
            return ""
        return p.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def parse_requirements(text: str) -> dict[str, str]:
    out = {}
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        m = re.match(r"([A-Za-z0-9_.\-\[\]]+)\s*([=<>!~]=?\s*[\w.*]+)?", line)
        if m:
            name = re.sub(r"\[.*\]", "", m.group(1)).lower()
            out[name] = (m.group(2) or "").replace(" ", "")
    return out


def parse_pyproject(text: str) -> dict[str, str]:
    out = {}
    # PEP 621 dependencies = ["x>=1", ...]
    for block in re.findall(r"dependencies\s*=\s*\[(.*?)\]", text, re.S):
        for dep in re.findall(r"['\"]([^'\"]+)['\"]", block):
            out.update(parse_requirements(dep))
    # Poetry [tool.poetry.dependencies]
    m = re.search(r"\[tool\.poetry\.(?:group\.\w+\.)?dependencies\](.*?)(?:\n\[|\Z)", text, re.S)
    if m:
        for name, ver in re.findall(r"^([A-Za-z0-9_.\-]+)\s*=\s*['\"{]?([^'\"\n}]*)", m.group(1), re.M):
            out[name.lower()] = ver.strip()
    return out


def parse_package_json(text: str) -> dict[str, str]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return {}
    out = {}
    for key in ("dependencies", "devDependencies", "peerDependencies"):
        for k, v in (data.get(key) or {}).items():
            out[k.lower()] = str(v)
    return out


def parse_mix(text: str) -> dict[str, str]:
    return {n.lower(): v for n, v in re.findall(r"\{:(\w+),\s*\"([^\"]+)\"", text)}


def compose_services(text: str) -> list[dict]:
    """Very small YAML-ish parse: service names under `services:` and their image lines."""
    services, current, in_services, svc_indent = [], None, False, None
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip())
        line = raw.strip()
        if indent == 0:
            in_services = line.startswith("services:")
            current = None
            continue
        if not in_services:
            continue
        if svc_indent is None:
            svc_indent = indent
        if indent == svc_indent and line.endswith(":"):
            current = {"name": line[:-1], "image": "", "build": False, "ports": []}
            services.append(current)
        elif current is not None:
            if line.startswith("image:"):
                current["image"] = line.split(":", 1)[1].strip().strip("'\"")
            elif line.startswith("build:"):
                current["build"] = True
            elif re.match(r"-\s*['\"]?\d+:\d+", line):
                current["ports"].append(line.lstrip("- ").strip("'\""))
    return services


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repo")
    ap.add_argument("--json", action="store_true", help="emit JSON instead of markdown")
    ap.add_argument("--max-files", type=int, default=20000)
    args = ap.parse_args()

    root = Path(args.repo).resolve()
    if not root.is_dir():
        print(f"error: {root} is not a directory", file=sys.stderr)
        return 2

    deps: dict[str, dict[str, str]] = {}
    hosting = defaultdict(list)
    compose = {}
    k8s = []
    ci = []
    env_vars = defaultdict(set)
    integ = defaultdict(lambda: Counter())
    smells = defaultdict(list)
    django = {"settings": [], "apps": [], "models": {}, "engines": set(), "celery_tasks": 0,
              "on_commit": 0, "select_for_update": 0}
    nextjs = {"app_dirs": set(), "route_handlers": [], "server_action_files": 0, "pages_dir": False}
    prisma = {"provider": "", "models": []}
    tests = {"dirs": set(), "configs": []}
    lint = []
    lang = Counter()
    total = 0

    for p in walk(root, args.max_files):
        total += 1
        rel = p.relative_to(root).as_posix()
        name = p.name
        ext = p.suffix.lower()
        if ext in CODE_EXT:
            lang[ext] += 1

        # Manifests
        if re.fullmatch(r"requirements.*\.txt", name) or name == "requirements.in":
            deps[rel] = parse_requirements(read(p))
        elif name == "pyproject.toml":
            d = parse_pyproject(read(p))
            if d:
                deps[rel] = d
            if "[tool.ruff" in read(p):
                lint.append(rel + " (ruff)")
        elif name == "Pipfile":
            deps[rel] = {n.lower(): v for n, v in re.findall(r"^([A-Za-z0-9_.\-]+)\s*=\s*\"?([^\"\n]*)", read(p), re.M)}
        elif name == "package.json":
            deps[rel] = parse_package_json(read(p))
        elif name == "mix.exs":
            deps[rel] = parse_mix(read(p))
        elif name in {"go.mod", "Cargo.toml", "composer.json", "Gemfile", "pom.xml", "build.gradle", "rebar.config"}:
            deps[rel] = {"(manifest)": name}

        # Hosting / deploy
        if name in HOSTING_FILES:
            hosting[HOSTING_FILES[name]].append(rel)
            if "ompose" in name:
                compose[rel] = compose_services(read(p))
        elif re.fullmatch(r"(docker-)?compose[.\-].*\.ya?ml", name):
            hosting["Docker Compose"].append(rel)
            compose[rel] = compose_services(read(p))
        elif name.startswith("Dockerfile"):
            hosting["Docker image"].append(rel)
        elif ext == ".tf":
            hosting["Terraform"].append(rel)
        if rel.startswith("public_html/") and "public_html/" not in hosting["cPanel public_html dir"]:
            hosting["cPanel public_html dir"].append("public_html/")
        if rel.startswith(".github/workflows/"):
            txt = read(p)
            ci.append({"file": rel, "deploy": bool(re.search(r"deploy|ssh|rsync|scp|kubectl|helm|vercel|wrangler|flyctl|docker push", txt, re.I))})
        elif name in {".gitlab-ci.yml", "bitbucket-pipelines.yml", "Jenkinsfile", ".drone.yml"}:
            ci.append({"file": rel, "deploy": None})
        if ext in {".yml", ".yaml"} and "compose" not in name:
            txt = read(p)
            if re.search(r"^apiVersion:", txt, re.M) and re.search(r"^kind:\s*(Deployment|StatefulSet|Service|Ingress|CronJob)", txt, re.M):
                k8s.append(rel)

        # Tests / lint
        if p.parent.name in {"tests", "test", "__tests__", "e2e"}:
            tests["dirs"].add(p.parent.relative_to(root).as_posix())
        if name in {"pytest.ini", "conftest.py", "jest.config.js", "jest.config.ts", "vitest.config.ts",
                    "vitest.config.js", "playwright.config.ts", "tox.ini"}:
            tests["configs"].append(rel)
        if name in {".pre-commit-config.yaml", "ruff.toml", ".flake8", "biome.json", ".eslintrc.json",
                    ".eslintrc.js", "eslint.config.js", "eslint.config.mjs", ".prettierrc", "setup.cfg",
                    ".importlinter", "mypy.ini", ".credo.exs"}:
            lint.append(rel)

        if name == "schema.prisma":
            txt = read(p)
            m = PRISMA_PROVIDER.search(txt)
            prisma["provider"] = m.group(1) if m else ""
            prisma["models"] = PRISMA_MODEL.findall(txt)

        if ext not in CODE_EXT:
            continue
        txt = read(p)
        if not txt:
            continue

        for pat in ENV_PATTERNS:
            for v in pat.findall(txt):
                env_vars[v].add(rel)

        if HTTP_CLIENT.search(txt):
            integ[rel]["http_calls"] += len(HTTP_CLIENT.findall(txt))
            integ[rel]["timeouts"] += len(TIMEOUT.findall(txt))
        if WEBHOOK.search(txt):
            integ[rel]["webhook_mentions"] += len(WEBHOOK.findall(txt))
            integ[rel]["signature_checks"] += len(SIGNATURE.findall(txt))
        if IDEMPOTENCY.search(txt):
            integ[rel]["idempotency_mentions"] += len(IDEMPOTENCY.findall(txt))

        for m in MONEY_FLOAT.finditer(txt):
            line_no = txt.count("\n", 0, m.start()) + 1
            smells["money_as_float"].append(f"{rel}:{line_no}")

        if ext == ".py":
            if re.search(r"INSTALLED_APPS\s*=", txt):
                django["settings"].append(rel)
                block = re.search(r"INSTALLED_APPS\s*=\s*[\[(](.*?)[\])]", txt, re.S)
                if block:
                    apps = re.findall(r"['\"]([\w.]+)['\"]", block.group(1))
                    django["apps"] = sorted(set(django["apps"]) | {a for a in apps if not a.startswith("django.")})
            django["engines"].update(DJ_ENGINE.findall(txt))
            if name == "models.py" or "/models/" in rel:
                models = DJ_MODEL.findall(txt)
                if models:
                    django["models"][rel] = models
            django["celery_tasks"] += len(CELERY_TASK.findall(txt))
            django["on_commit"] += len(ON_COMMIT.findall(txt))
            django["select_for_update"] += len(SELECT_FOR_UPDATE.findall(txt))
            if name == "passenger_wsgi.py":
                hosting["Phusion Passenger (cPanel/Plesk-style)"].append(rel)

        if ext in {".ts", ".tsx", ".js", ".jsx"}:
            parts = rel.split("/")
            if "app" in parts:
                nextjs["app_dirs"].add("/".join(parts[: parts.index("app") + 1]))
                if name.startswith("route."):
                    nextjs["route_handlers"].append(rel)
            if "pages" in parts:
                nextjs["pages_dir"] = True
            if USE_SERVER.search(txt):
                nextjs["server_action_files"] += 1

    # Aggregate key packages
    found_pkgs = {}
    for manifest, d in deps.items():
        for pkg, ver in d.items():
            if pkg in KEY_PACKAGES:
                found_pkgs.setdefault(KEY_PACKAGES[pkg], f"{ver or '*'} ({manifest})")

    compose_summary = {}
    for f, svcs in compose.items():
        rows = []
        for s in svcs:
            hint = next((v for k, v in COMPOSE_IMAGE_HINTS.items() if k in s["image"].lower()), "")
            rows.append({"service": s["name"], "image": s["image"] or ("(build)" if s["build"] else ""),
                         "role": hint, "ports": s["ports"]})
        compose_summary[f] = rows

    # Heuristic hosting verdict
    verdict = []
    if any("Nginx Proxy Manager" == r["role"] for rows in compose_summary.values() for r in rows):
        verdict.append("VPS + Docker Compose + Nginx Proxy Manager")
    elif compose_summary:
        verdict.append("Docker Compose host")
    for label in ("Vercel", "Cloudflare Workers", "Fly.io", "Render", "Railway", "CapRover", "Helm chart",
                  "Terraform", "AWS CDK", "Serverless Framework", "Netlify"):
        if label in hosting:
            verdict.append(label)
    if k8s:
        verdict.append("Kubernetes manifests")
    if any(k in hosting for k in ("cPanel Git deploy", "Phusion Passenger (cPanel/Plesk-style)", "cPanel public_html dir")):
        verdict.append("Control-panel hosting (cPanel/Plesk-style), confirm shared vs root")

    integ_rows = sorted(
        ({"file": f, **c} for f, c in integ.items()),
        key=lambda r: -(r.get("http_calls", 0) + r.get("webhook_mentions", 0)))[:25]
    integ_gaps = []
    for r in integ_rows:
        if r.get("http_calls") and not r.get("timeouts"):
            integ_gaps.append(f"{r['file']}: HTTP calls with no visible timeout")
        if r.get("webhook_mentions") and not r.get("signature_checks"):
            integ_gaps.append(f"{r['file']}: webhook/callback handling with no visible signature check")

    report = {
        "root": str(root),
        "files_scanned": total,
        "languages": dict(lang.most_common()),
        "key_packages": found_pkgs,
        "manifests": sorted(deps),
        "hosting_signals": {k: sorted(set(v))[:10] for k, v in hosting.items()},
        "hosting_verdict": verdict or ["no hosting signals found"],
        "compose_services": compose_summary,
        "kubernetes_manifests": k8s[:20],
        "ci": ci,
        "django": {**django, "engines": sorted(django["engines"]),
                   "models": {k: v for k, v in sorted(django["models"].items())},
                   "model_count": sum(len(v) for v in django["models"].values())} if django["settings"] else None,
        "nextjs": {"app_dirs": sorted(nextjs["app_dirs"]), "route_handlers": nextjs["route_handlers"][:40],
                   "server_action_files": nextjs["server_action_files"], "pages_dir": nextjs["pages_dir"]}
                  if ("Next.js" in found_pkgs) else None,
        "prisma": prisma if prisma["provider"] or prisma["models"] else None,
        "env_vars": {k: sorted(v)[:3] for k, v in sorted(env_vars.items())},
        "integration_files": integ_rows,
        "integration_gaps": integ_gaps,
        "smells": {k: v[:20] for k, v in smells.items()},
        "tests": {"dirs": sorted(tests["dirs"])[:20], "configs": tests["configs"]},
        "lint_config": lint,
    }

    if args.json:
        print(json.dumps(report, indent=2, default=list))
        return 0

    out = [f"# Codebase inventory: `{root.name}`", "",
           f"Scanned {total} files. Signals only: open the cited file before relying on a fact.", ""]
    out.append("## Stack")
    out.append("- Languages (files): " + (", ".join(f"{k}:{v}" for k, v in lang.most_common(8)) or "none"))
    for label, ver in found_pkgs.items():
        out.append(f"- {label} {ver}")
    out += ["", "## Hosting / deploy", "- Verdict: " + "; ".join(report["hosting_verdict"])]
    for label, files in report["hosting_signals"].items():
        out.append(f"- {label}: {', '.join(files[:4])}")
    for f, rows in compose_summary.items():
        out.append(f"- `{f}` services: " + ", ".join(
            f"{r['service']}[{r['role'] or r['image'] or '?'}]" + (f" ports {','.join(r['ports'])}" if r["ports"] else "")
            for r in rows))
    if k8s:
        out.append(f"- Kubernetes manifests: {', '.join(k8s[:6])}")
    for c in ci:
        out.append(f"- CI: {c['file']}" + (" (deploys)" if c["deploy"] else ""))
    if report["django"]:
        d = report["django"]
        out += ["", "## Django",
                f"- Settings: {', '.join(d['settings'])}",
                f"- DB engines: {', '.join(d['engines']) or 'not found (maybe DATABASE_URL)'}",
                f"- Local apps: {', '.join(d['apps']) or 'none parsed'}",
                f"- Models ({d['model_count']}): " + "; ".join(f"{k} → {', '.join(v[:8])}{'…' if len(v) > 8 else ''}" for k, v in list(d['models'].items())[:15]),
                f"- Celery task decorators: {d['celery_tasks']} · on_commit uses: {d['on_commit']} · select_for_update uses: {d['select_for_update']}"]
    if report["nextjs"]:
        n = report["nextjs"]
        out += ["", "## Next.js",
                f"- App Router dirs: {', '.join(n['app_dirs']) or 'none'} · pages/ dir: {n['pages_dir']}",
                f"- Route handlers ({len(n['route_handlers'])}): {', '.join(n['route_handlers'][:12])}",
                f"- Files with 'use server': {n['server_action_files']}"]
    if report["prisma"]:
        out += ["", "## Prisma", f"- Provider: {prisma['provider']} · Models: {', '.join(prisma['models'][:20])}"]
    out += ["", "## Integrations (top files by HTTP/webhook activity)"]
    if integ_rows:
        out.append("| File | HTTP calls | timeouts | webhook refs | signature refs | idempotency refs |")
        out.append("|---|---|---|---|---|---|")
        for r in integ_rows[:15]:
            out.append(f"| {r['file']} | {r.get('http_calls', 0)} | {r.get('timeouts', 0)} | {r.get('webhook_mentions', 0)} | {r.get('signature_checks', 0)} | {r.get('idempotency_mentions', 0)} |")
    else:
        out.append("- none detected")
    if integ_gaps:
        out += ["", "### Possible gaps (verify)"] + [f"- {g}" for g in integ_gaps]
    if smells:
        out += ["", "## Smells (verify)"]
        for k, v in smells.items():
            out.append(f"- {k}: {', '.join(v[:10])}")
    out += ["", f"## Env vars referenced ({len(env_vars)})",
            ", ".join(sorted(env_vars)) or "none"]
    out += ["", "## Tests and conventions",
            f"- Test dirs: {', '.join(report['tests']['dirs']) or 'none'}",
            f"- Test configs: {', '.join(tests['configs']) or 'none'}",
            f"- Lint/format: {', '.join(lint) or 'none'}"]
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
