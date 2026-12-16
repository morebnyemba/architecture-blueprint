---
tags: [skill-creator]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

Our Next.js 14 app router shop on Vercel handles Stripe webhooks in app/api/stripe/route.ts - it verifies the signature then creates the order in Postgres (Prisma) right there in the handler. We're seeing duplicate orders and sometimes missing ones after deploys. Plan the fix as an architecture doc for Claude Code.
