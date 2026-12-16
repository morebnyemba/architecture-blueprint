#!/usr/bin/env python3
"""Lint an architecture document for the mechanical parts of the review checklist.

It checks structure, leftover placeholders, traceability (FR → task), task
verifiability, ADR completeness, diagrams, guardrails, money-as-float smells,
type-specific must-haves, and collects every [ASSUMPTION]/[OPEN]/[VERIFY]/[UNVERIFIED]
marker so section 17 can be filled in from the output.

It does NOT judge design quality; the review checklist's judgment items are
still the model's job.

Usage:
    python scripts/check_doc.py docs/architecture/<slug>/ARCHITECTURE.md [--json] [--min-adrs 5]
Exit code: 0 = no errors, 1 = errors found (warnings never fail).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# Windows: a piped stdout uses the ANSI code page (cp1252), which cannot encode the
# symbols these scripts print (× ≈ → § ✅). Agents read the output as UTF-8.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

REQUIRED_SECTIONS = [
    (0, "Intake Record"), (1, "Executive Summary"), (2, "Context and Scope"), (3, "Requirements"),
    (4, "Reference Architecture Benchmark"), (5, "Architecture Overview"), (6, "Key Flows"),
    (7, "Data Architecture"), (8, "Interfaces and Contracts"), (9, "Cross-cutting Concerns"),
    (10, "Infrastructure and Deployment"), (11, "Architecture Decision Records"), (12, "Risks and Trade-offs"),
    (13, "Implementation Plan"), (14, "Agent Guardrails"), (15, "Testing Strategy"), (16, "Evolution Path"),
    (17, "Assumptions"), (18, "Glossary"),
]
MARKERS = ["ASSUMPTION", "OPEN", "VERIFY", "UNVERIFIED"]
TYPE_KEYWORDS = {
    "NEW_INTEGRATION": ["signature", "idempoten", "reconcil", "timeout", "sandbox"],
    "EXISTING_INTEGRATION": ["rollback", "flag", "idempoten", "reconcil"],
    "MIGRATION": ["cutover", "rollback", "strangler"],
    "NEW_APP": ["evolution", "trigger"],
    "EXISTING_APP_FEATURE": ["convention"],
}
PLACEHOLDER = re.compile(r"<(?!!--)(?!/?(?:br|details|summary|sub|sup|kbd|b|i|code)\b)[A-Za-z][^<>\n]{2,80}>")
MONEY_FLOAT = re.compile(r"\b(amount|price|balance|total|fee|cost)\w*\b[^\n]{0,40}\b(FLOAT|DOUBLE|REAL|FloatField|float)\b(?![- ](?:entry|spend|charg|pay|count|book|submi))", re.I)


def strip_code(text: str) -> tuple[str, list[str]]:
    """Return text with fenced code replaced by blank lines (to keep line numbers), plus the blocks."""
    blocks, out, in_code, buf, fence = [], [], False, [], ""
    for line in text.splitlines():
        s = line.strip()
        if not in_code and s.startswith("```"):
            in_code, fence, buf = True, s[3:].strip(), []
            out.append("")
            continue
        if in_code and s.startswith("```"):
            blocks.append((fence, "\n".join(buf)))
            in_code = False
            out.append("")
            continue
        if in_code:
            buf.append(line)
            out.append("")
        else:
            out.append(line)
    return "\n".join(out), blocks


def section_bodies(text: str) -> dict[int, str]:
    bodies, current, buf = {}, None, []
    for line in text.splitlines():
        m = re.match(r"^## (\d+)\.", line)
        if m:
            if current is not None:
                bodies[current] = "\n".join(buf)
            current, buf = int(m.group(1)), []
        elif current is not None:
            buf.append(line)
    if current is not None:
        bodies[current] = "\n".join(buf)
    return bodies


def table_rows(body: str, first_col_pattern: str) -> list[list[str]]:
    rows = []
    for line in body.splitlines():
        if line.strip().startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if cells and re.match(first_col_pattern, cells[0]):
                rows.append(cells)
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("doc")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--min-adrs", type=int, default=5)
    args = ap.parse_args()

    path = Path(args.doc)
    raw = path.read_text(encoding="utf-8-sig")
    prose, code_blocks = strip_code(raw)
    errors, warnings = [], []
    # Sections live in prose; code blocks contain the intake YAML, mermaid, etc.
    bodies = section_bodies(raw)
    prose_bodies = section_bodies(prose)

    # 1. Required sections
    for num, name in REQUIRED_SECTIONS:
        if num not in bodies:
            errors.append(f"missing section '## {num}. {name}'")
        else:
            content = re.sub(r"^#+ .*$", "", bodies[num], flags=re.M).strip()
            if len(content) < 15:
                errors.append(f"section {num} ({name}) is empty; fill it or write 'N/A: <reason>'")

    # 2. Leftover template placeholders (outside code)
    ph = []
    for i, line in enumerate(prose.splitlines(), 1):
        for m in PLACEHOLDER.finditer(re.sub(r"`[^`]*`", lambda c: " " * len(c.group(0)), line)):
            before = line[m.start() - 1] if m.start() else " "
            if before.isalnum() or before == "_" or "@" in m.group(0) or "://" in m.group(0):
                continue  # Promise<void>, <ops@example.com>, <https://…> are not template slots
            ph.append(f"L{i}: {m.group(0)}")
    if ph:
        errors.append(f"{len(ph)} unfilled template placeholder(s): " + "; ".join(ph[:12]) + (" …" if len(ph) > 12 else ""))
    for fence, block in code_blocks:
        if re.search(r"<(DDL|tree of|Self-contained prompt|hosting target)", block):
            errors.append(f"template placeholder left inside a ```{fence or 'code'} block")

    # 3. Intake record
    intake = next((b for f, b in code_blocks if f.startswith("yaml") and "intake:" in b), "")
    if not intake:
        errors.append("no Intake Record YAML block (```yaml with 'intake:')")
    else:
        m = re.search(r"engagement_types:\s*\[([^\]]*)\]", intake)
        types = [t.strip().strip("'\"") for t in (m.group(1).split(",") if m else []) if t.strip()]
        if not types:
            m2 = re.findall(r"^\s*-\s*([A-Z_]+)\s*$", intake.split("engagement_types:", 1)[-1], re.M)
            types = m2[:3] if "engagement_types:" in intake else []
        if not types:
            errors.append("Intake Record has no engagement_types")
    types = locals().get("types", []) or []

    # 4. Markers
    found = {k: [] for k in MARKERS}
    sec, reg_rows = None, []
    for i, line in enumerate(prose.splitlines(), 1):
        hm = re.match(r"^##\s+(\d+)\b", line)
        if hm:
            sec = int(hm.group(1))
        scan = re.sub(r"`[^`]*`", "", line)  # markers quoted in inline code are mentions, not markers
        if sec == 17:
            # Section 17 is the register: a row that repeats a marker found elsewhere is not a new one.
            # Rows that exist only here (questions raised in the register itself) still count.
            reg_rows.append((i, line, scan)); continue
        for k in MARKERS:
            for m in re.finditer(r"\[" + k + r"(?::[^\]]*)?\]", scan):
                # skip the legend line in the header
                if "Markers:" in line:
                    continue
                snippet = line.strip()
                found[k].append(f"L{i}: {snippet[:140]}")

    def core(t: str) -> str:
        t = re.sub(r"`[^`]*`?", " ", re.sub(r"^\s*[-*|]?\s*(?:L\d+|intake):\s*", "", t))
        t = re.sub(r"\[(?:" + "|".join(MARKERS) + r")(?::[^\]]*)?\]|[*_|`]", " ", t)
        return re.sub(r"\s+", " ", t).strip().lower()
    seen = [core(x.split(": ", 1)[-1]) for k in MARKERS for x in found[k]]
    for i, line, scan in reg_rows:
        c = core(scan)
        if not c or any(len(min(c, s, key=len)) >= 12 and (c in s or s in c) for s in seen):
            continue
        for k in MARKERS:
            if re.search(r"\[" + k + r"(?::[^\]]*)?\]", scan) and "Markers:" not in line:
                found[k].append(f"L{i}: {line.strip()[:140]}")
        seen.append(c)

    for fence, block in code_blocks:
        if fence.startswith("yaml") and "intake:" in block:
            for line in block.splitlines():
                for k in MARKERS:
                    if re.search(r"\[" + k + r"(?::[^\]]*)?\]", line):
                        found[k].append(f"intake: {line.strip()[:140]}")

    # 5. Traceability FR -> tasks
    req = prose_bodies.get(3, "")
    frs = sorted(set(re.findall(r"\bFR-\d+\b", req)), key=lambda x: int(x[3:]))
    plan = prose_bodies.get(13, "")
    task_rows = table_rows(plan, r"T-\d+")
    if not frs:
        errors.append("no functional requirements with IDs (FR-n) in section 3")
    if not task_rows:
        errors.append("no task rows (T-nn) in section 13 task table")
    else:
        plan_text = plan + "\n" + req
        untraced = [fr for fr in frs if not re.search(rf"\b{fr}\b[^\n]*\bT-\d+|\bT-\d+[^\n]*\b{fr}\b", plan_text)]
        if untraced:
            warnings.append(f"FRs not linked to any task: {', '.join(untraced)}")
        for row in task_rows:
            if len(row) < 6:
                warnings.append(f"{row[0]}: task row has fewer than 6 columns (ID, task, files, deps, acceptance, verify)")
                continue
            if not row[-1] or row[-1] in {"-", "–", "TBD"}:
                errors.append(f"{row[0]}: no verify command")
            if not row[4] or row[4] in {"-", "–", "TBD"}:
                errors.append(f"{row[0]}: no acceptance criteria")
            if not row[2] or row[2] in {"-", "–"}:
                warnings.append(f"{row[0]}: no files listed")
        if len(task_rows) > 40:
            warnings.append(f"{len(task_rows)} tasks; consider grouping into phases or splitting the doc")

    # 6. ADRs
    adr_sec = bodies.get(11, "")
    adr_heads = re.findall(r"^### ADR-\d+", adr_sec, re.M)
    adr_links = re.findall(r"\(adr/\d{4}-[^)]+\.md\)", adr_sec)
    adr_count = max(len(adr_heads), len(adr_links))
    if adr_count < args.min_adrs:
        errors.append(f"only {adr_count} ADR(s); expected ≥ {args.min_adrs} (style, datastore, sync/async, auth, deployment, each integration)")
    for block in re.split(r"(?=^### ADR-\d+)", adr_sec, flags=re.M):
        if block.startswith("### ADR-"):
            title = block.splitlines()[0]
            for field in ("Options considered", "Decision", "Consequences"):
                if field not in block:
                    errors.append(f"{title}: missing '{field}'")
            if re.search(r"Options considered\*\*:\s*1\)\s*…", block):
                errors.append(f"{title}: options not filled in")
    adr_dir = path.parent / "adr"
    if adr_dir.is_dir():
        for f in sorted(adr_dir.glob("*.md")):
            t = f.read_text(encoding="utf-8-sig")
            if re.search(r"\*\*Decision\*\*:\s*\n", t) or re.search(r"^\s*1\.\s*$", t, re.M):
                errors.append(f"adr/{f.name}: stub not filled in")

    # 7. Diagrams
    mermaid = [b for f, b in code_blocks if f.startswith("mermaid")]
    if len(mermaid) < 2:
        errors.append(f"{len(mermaid)} mermaid diagram(s); expected at least context + one sequence")
    if not any("sequenceDiagram" in b for b in mermaid):
        errors.append("no sequenceDiagram for critical flows")
    elif not any(re.search(r"\balt\b|\bopt\b|\bbreak\b", b) for b in mermaid if "sequenceDiagram" in b):
        warnings.append("sequence diagrams show no failure path (alt/opt/break)")

    # 8. Contracts as code
    fences = [f for f, _ in code_blocks]
    if not any(f.startswith(("sql", "python", "prisma", "elixir", "ts", "typescript")) for f in fences):
        warnings.append("no data model code block (sql/python/prisma/…) found")
    if not any("openapi" in b.lower() or "paths:" in b for _, b in code_blocks) and "N/A" not in bodies.get(8, "")[:400]:
        warnings.append("no OpenAPI fragment found in contracts")

    # 9. Guardrails
    g = prose_bodies.get(14, "")
    if "MUST NOT" not in g:
        errors.append("guardrails (section 14) have no 'MUST NOT' invariants")
    if not re.search(r"\bMUST\b(?! NOT)", g):
        errors.append("guardrails (section 14) have no 'MUST' invariants")

    # 10. Money smell
    for i, line in enumerate(raw.splitlines(), 1):
        if MONEY_FLOAT.search(line) and not re.search(r"no float|never|MUST NOT|not float|avoid", line, re.I):
            warnings.append(f"L{i}: money field near a float type: {line.strip()[:100]}")

    # 11. Type-specific keywords
    low = raw.lower()
    for t in types:
        missing = [k for k in TYPE_KEYWORDS.get(t, []) if k not in low]
        if missing:
            errors.append(f"{t}: expected topics not found: {', '.join(missing)}")

    # 12. Open questions must have owners
    oq = prose_bodies.get(17, "")
    if found["OPEN"] and "Who decides" not in oq and "who decides" not in oq.lower():
        warnings.append("[OPEN] markers exist but section 17 has no 'Who decides' table")

    result = {
        "doc": str(path), "errors": errors, "warnings": warnings,
        "stats": {"sections": len(bodies), "frs": len(frs), "tasks": len(task_rows), "adrs": adr_count,
                  "mermaid": len(mermaid), **{k.lower(): len(v) for k, v in found.items()}},
        "markers": found,
    }
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        s = result["stats"]
        print(f"# check_doc: {path}")
        print(f"sections {s['sections']}/19 · FRs {s['frs']} · tasks {s['tasks']} · ADRs {s['adrs']} · diagrams {s['mermaid']}"
              f" · markers A{s['assumption']} O{s['open']} V{s['verify']} U{s['unverified']}")
        print(f"\n## Errors ({len(errors)})")
        print("\n".join(f"- {e}" for e in errors) or "- none")
        print(f"\n## Warnings ({len(warnings)})")
        print("\n".join(f"- {w}" for w in warnings) or "- none")
        print("\n## Markers (fill section 17's register from these: each [OPEN] gets a row with who decides; repeats of them there are not counted)")
        for k in MARKERS:
            if found[k]:
                print(f"### {k}")
                print("\n".join(f"- {x}" for x in found[k][:50]))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
