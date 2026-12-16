---
tags: [skill-creator]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

Here's what I'm thinking: a savings-group (rotating contributions, like a stokvel) app for ~2k users at launch. I want 8 microservices (users, groups, contributions, payouts, notifications, ledger, kyc, reporting) on Kubernetes, Next.js frontend, Django services, Kafka between everything. Tear it apart and give me the architecture doc the coding agent will follow.
