#!/usr/bin/env python3
"""Turn a finished ARCHITECTURE.md into an agent handoff pack.

Coding agents reliably read their own instruction files on every turn; they do not
reliably read a 30-page document. This script puts the guardrails where each agent
looks, and splits the implementation plan into small, self-contained task files.

Generates (relative to the repo root):
  docs/architecture/<slug>/AGENT_RULES.md      single source of truth for the rules
  CLAUDE.md                                    managed block importing AGENT_RULES.md (@path)
  AGENTS.md                                    managed block, rules inlined (Codex, Cursor, others)
  .cursor/rules/<slug>.mdc                     Cursor project rule (alwaysApply)
  .github/copilot-instructions.md              managed block, rules inlined
  docs/architecture/<slug>/tasks/T-xx.md       one file per task: prompt, criteria, only its context
  docs/architecture/<slug>/tasks/README.md     index, execution waves, dependency graph
  docs/architecture/<slug>/tasks.json          machine-readable plan (status kept across re-runs)

Managed blocks are delimited by <!-- architecture-blueprint:<slug> start/end --> and are
replaced in place on re-run; nothing outside them is touched.

Usage:
    python scripts/handoff.py docs/architecture/<slug>/ARCHITECTURE.md
        [--root <repo>] [--targets claude,agents,cursor,copilot] [--max-words 1800] [--dry-run]
        [--skip-check] [--min-adrs 5]

Runs check_doc.py first and refuses to hand off a document that fails it.

In task rows, reference context explicitly as §7.1 / §8.3 / ADR-003 so it is pulled in first.
Exit code: 0 ok, 1 plan errors (unknown deps, cycles, no tasks), 2 bad input.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

# Windows: a piped stdout uses the ANSI code page (cp1252), which cannot encode the
# symbols these scripts print (× ≈ → § ✅). Agents read the output as UTF-8.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

sys.dont_write_bytecode = True  # don't litter the skill folder with __pycache__
sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_doc import section_bodies, strip_code  # noqa: E402

ALL_TARGETS = ("claude", "agents", "cursor", "copilot")
RULES_LINE_BUDGET = 60
GENERIC_BASENAMES = {
    "models.py", "views.py", "urls.py", "admin.py", "apps.py", "tests.py", "settings.py", "__init__.py",
    "serializers.py", "tasks.py", "services.py", "index.ts", "index.tsx", "index.js", "route.ts",
    "route.js", "page.tsx", "page.jsx", "layout.tsx", "utils.ts", "utils.py", "types.ts", "config.ts",
    "schema.prisma", "package.json", "docker-compose.yml", "Dockerfile", "README.md", "mix.exs",
}
NONE_VALUES = {"", "-", "–", "—", "none", "n/a", "na"}
AGENT_NOTES = "## Agent notes"


# ---------------------------------------------------------------- parsing helpers

def split_row(line: str) -> list[str]:
    """Split a markdown table row on | while respecting `code spans` and escaped \\|."""
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    cells, buf, in_code = [], [], False
    i = 0
    while i < len(s):
        ch = s[i]
        if ch == "\\" and i + 1 < len(s) and s[i + 1] == "|":
            buf.append("|")
            i += 2
            continue
        if ch == "`":
            in_code = not in_code
        if ch == "|" and not in_code:
            cells.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
        i += 1
    cells.append("".join(buf).strip())
    return cells


def parse_tables(body: str) -> list[tuple[list[str], list[list[str]]]]:
    tables, header, rows = [], None, []
    lines = body.splitlines()
    for idx, line in enumerate(lines):
        st = line.strip()
        if not st.startswith("|"):
            if header:
                tables.append((header, rows))
            header, rows = None, []
            continue
        cells = split_row(st)
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
            continue
        if header is None:
            header = [c.lower() for c in cells]
        else:
            rows.append(cells)
    if header:
        tables.append((header, rows))
    return tables


def col(header: list[str], *names: str) -> int | None:
    for n in names:
        for i, h in enumerate(header):
            if n in h:
                return i
    return None


def split_list(cell: str) -> list[str]:
    cell = re.sub(r"<br\s*/?>", ",", cell)
    items = [re.sub(r"\s*\((create|modify|new|edit|update|delete)[^)]*\)\s*$", "", x.strip(), flags=re.I) for x in re.split(r"[,;\n]", cell)]
    items = [x.strip().strip("`").strip() for x in items]
    return [x for x in items if x and x.lower() not in NONE_VALUES]


def subsections(doc: str) -> dict[str, tuple[str, str]]:
    """Map keys like '7.1', 'ADR-003', '6' to (title, text) using ##/### headings outside code."""
    out: dict[str, tuple[str, str]] = {}
    lines = doc.splitlines()
    in_code = False
    marks = []  # (line_idx, level, key, title)
    for i, line in enumerate(lines):
        if line.strip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        m2 = re.match(r"^## (\d+)\.\s*(.*)", line)
        m3 = re.match(r"^### (?:(\d+\.\d+)\s+|(ADR-\d+)\s*[:\-–]?\s*)(.*)", line)
        if m2:
            marks.append((i, 2, m2.group(1), m2.group(2).strip()))
        elif m3:
            key = m3.group(1) or m3.group(2)
            marks.append((i, 3, key, (m3.group(3) or "").strip()))
        elif line.startswith("## ") or line.startswith("### "):
            marks.append((i, 2 if line.startswith("## ") else 3, None, line.lstrip("# ").strip()))
    for n, (i, level, key, title) in enumerate(marks):
        if key is None:
            continue
        end = len(lines)
        for j, lvl2, _, _ in marks[n + 1:]:
            if lvl2 <= level:
                end = j
                break
        out[key] = (title, "\n".join(lines[i:end]).strip())
    return out


def clean_title(s: str) -> str:
    """Drop reference tokens (§7.1, ADR-003, FR-2) from a task title; they are kept as metadata."""
    s = re.sub(r"§\s?\d+(?:\.\d+)?|\bADR-\d+\b|\bFR-\d+\b", "", s)
    s = re.sub(r"\(\s*(?:[,;/&]|and\b|\s)*\)", "", s)
    return re.sub(r"\s{2,}", " ", s).strip(" ,;-–")


def words(s: str) -> int:
    return len(s.split())


# ---------------------------------------------------------------- extraction

def extract_tasks(doc: str) -> tuple[list[dict], list[str]]:
    bodies = section_bodies(doc)
    plan = bodies.get(13, "")
    errors = []
    tasks = []
    for header, rows in parse_tables(plan):
        i_id = col(header, "id")
        if i_id is None or not any(re.match(r"T-\d+", r[i_id]) for r in rows if len(r) > i_id):
            continue
        i_task = col(header, "task", "title")
        i_files = col(header, "file")
        i_dep = col(header, "depend")
        i_acc = col(header, "accept", "criteria", "done")
        i_ver = col(header, "verif", "command", "test")
        for r in rows:
            if len(r) <= i_id or not re.match(r"T-\d+", r[i_id]):
                continue
            get = lambda i: r[i] if i is not None and i < len(r) else ""
            row_text = " | ".join(r)
            tasks.append({
                "id": re.match(r"T-\d+", r[i_id]).group(0),
                "title": clean_title(get(i_task)),
                "files": split_list(get(i_files)),
                "depends_on": re.findall(r"T-\d+", get(i_dep)),
                "acceptance": get(i_acc),
                "verify": get(i_ver).strip(),
                "frs": sorted(set(re.findall(r"\bFR-\d+\b", row_text)), key=lambda x: int(x[3:])),
                "refs": list(dict.fromkeys(re.findall(r"§\s?(\d+(?:\.\d+)?)", row_text))),
                "adrs": list(dict.fromkeys(re.findall(r"\bADR-\d+\b", row_text))),
            })
    if not tasks:
        errors.append("no task table with T-nn rows found in section 13")
    ids = [t["id"] for t in tasks]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        errors.append(f"duplicate task IDs: {', '.join(sorted(dupes))}")
    known = set(ids)
    for t in tasks:
        for d in t["depends_on"]:
            if d not in known:
                errors.append(f"{t['id']} depends on unknown task {d}")
            if d == t["id"]:
                errors.append(f"{t['id']} depends on itself")
    return tasks, errors


def fr_rows(doc: str) -> dict[str, str]:
    req = section_bodies(doc).get(3, "")
    out = {}
    for header, rows in parse_tables(req):
        i_id = col(header, "id")
        i_req = col(header, "requirement", "description")
        if i_id is None:
            continue
        for r in rows:
            if len(r) > i_id and re.match(r"FR-\d+", r[i_id]):
                out[re.match(r"FR-\d+", r[i_id]).group(0)] = r[i_req] if i_req is not None and i_req < len(r) else ""
    return out


def waves(tasks: list[dict]) -> tuple[list[list[str]], list[str]]:
    deps = {t["id"]: set(d for d in t["depends_on"] if d != t["id"]) for t in tasks}
    done, result = set(), []
    remaining = set(deps)
    while remaining:
        ready = sorted((t for t in remaining if deps[t] <= done), key=lambda x: int(x[2:]))
        if not ready:
            return result, [f"dependency cycle among: {', '.join(sorted(remaining))}"]
        result.append(ready)
        done |= set(ready)
        remaining -= set(ready)
    return result, []


def rules_text(doc: str, slug: str, title: str, doc_rel: str, tasks_rel: str) -> str:
    bodies = section_bodies(doc)
    g = bodies.get(14, "").strip()
    g = re.sub(r"^#+ .*\n?", "", g, flags=re.M).strip()
    lines = [
        f"# Architecture rules: {title}",
        "",
        f"Source of truth: `{doc_rel}`. Task plan: `{tasks_rel}/README.md`.",
        "",
        "## How to work",
        f"- Work one task at a time from `{tasks_rel}/`. Read the task file; it contains the context you need. "
        "Open the full architecture document only for sections the task file cites.",
        "- Do not start a task whose dependencies are not `done` in `tasks.json`; when you finish one, "
        "run its verify command and set its status to `done`.",
        "- Anything marked `[OPEN]` is not yours to decide: stop and ask. `[VERIFY]` means check the live docs before coding against it.",
        "- If the code must deviate from the architecture document, stop and propose an ADR change instead of silently diverging.",
        "",
        "## Guardrails",
        g or "(section 14 of the architecture document is empty)",
    ]
    return "\n".join(lines).rstrip() + "\n"


def build_context(task: dict, subs: dict, max_words: int) -> tuple[str, list[str]]:
    chosen: list[tuple[str, str]] = []
    seen = set()

    def add(key):
        if key in subs and key not in seen:
            # skip a subsection if its parent section was already included, and vice versa
            parent = key.split(".")[0]
            if parent in seen:
                return
            seen.add(key)
            chosen.append((key, subs[key][1]))

    for r in task["refs"]:
        add(r)
    for a in task["adrs"]:
        add(a)
    needles = []
    for f in task["files"]:
        needles.append(f)
        base = f.rstrip("/").split("/")[-1]
        if base and base not in GENERIC_BASENAMES and base != f and len(base) > 5:
            needles.append(base)
    if needles:
        for key, (title, text) in subs.items():
            if key in seen or not re.fullmatch(r"(?:[5-9]|10)\.\d+|ADR-\d+", key):
                continue
            if any(n in text for n in needles):
                add(key)

    out, used, skipped = [], 0, []
    for key, text in chosen:
        w = words(text)
        if used + w > max_words and out:
            skipped.append(key)
            continue
        out.append(text)
        used += w
    return "\n\n".join(out), skipped


def task_prompt(task: dict) -> str:
    return (f"Implement {task['id']} ({task['title']}) exactly as specified below. Follow the architecture rules in "
            f"your instruction files. Touch only the listed files unless the task requires otherwise; explain any "
            f"addition. Do not start other tasks. When done, run `{task['verify'].strip('`') or 'the verify command'}`, "
            f"make it pass, and set this task's status to `done` in tasks.json.")


def task_markdown(task: dict, frs: dict, context: str, skipped: list[str], doc_rel: str, wave: int,
                  notes: str) -> str:
    deps = ", ".join(task["depends_on"]) or "none"
    files = "\n".join(f"- `{f}`" for f in task["files"]) or "- (not specified: ask before creating new modules)"
    fr_lines = "\n".join(f"- **{fr}**: {frs.get(fr, '')}" for fr in task["frs"]) or "- (none linked)"
    more = (f"\n\n> Not included for length; read in `{doc_rel}` if needed: "
            + ", ".join(("§" + k) if not k.startswith("ADR") else k for k in skipped)) if skipped else ""
    prompt = task_prompt(task)
    return f"""# {task['id']}: {task['title']}

> Generated by architecture-blueprint `handoff.py` from `{doc_rel}`; regenerate rather than edit.
> The "Agent notes" section at the end is preserved across regenerations.

**Wave**: {wave} · **Depends on**: {deps}

## Prompt
```text
{prompt}
```

## Requirements covered
{fr_lines}

## Files
{files}

## Acceptance criteria
{task['acceptance'] or '(missing: ask before starting)'}

## Verify
```bash
{task['verify'].strip('`') or '# missing verify command: ask before starting'}
```

## Context from the architecture document
{context or f'(no sections matched; consult `{doc_rel}`)'}{more}

{AGENT_NOTES}
{notes}""".rstrip() + "\n"


# ---------------------------------------------------------------- writing

def extract_notes(existing: str) -> str:
    """Return the body of the LAST '## Agent notes' heading line (outside code), or ''."""
    if not existing:
        return ""
    lines, in_code, idx = existing.splitlines(), False, None
    for i, line in enumerate(lines):
        if line.strip().startswith("```"):
            in_code = not in_code
        elif not in_code and line.strip() == AGENT_NOTES:
            idx = i
    if idx is None:
        return ""
    return "\n".join(lines[idx + 1:]).strip("\n") + ("\n" if idx + 1 < len(lines) else "")


def managed_block(slug: str, content: str) -> str:
    return (f"<!-- architecture-blueprint:{slug} start (generated; edit the architecture doc and re-run handoff.py) -->\n"
            f"{content.rstrip()}\n<!-- architecture-blueprint:{slug} end -->\n")


def upsert_block(existing: str, slug: str, content: str) -> str:
    block = managed_block(slug, content)
    pat = re.compile(rf"<!-- architecture-blueprint:{re.escape(slug)} start.*?<!-- architecture-blueprint:{re.escape(slug)} end -->\n?", re.S)
    if pat.search(existing):
        return pat.sub(lambda _: block, existing, count=1)
    sep = "" if not existing or existing.endswith("\n\n") else ("\n" if existing.endswith("\n") else "\n\n")
    return existing + sep + block


class Writer:
    def __init__(self, root: Path, dry: bool):
        self.root, self.dry, self.log = root, dry, []

    def write(self, rel: str, text: str):
        p = self.root / rel
        old = p.read_text(encoding="utf-8-sig") if p.exists() else None
        if old == text:
            self.log.append(f"unchanged  {rel}")
            return
        self.log.append(f"{'would ' if self.dry else ''}{'update' if old is not None else 'create'}  {rel}")
        if not self.dry:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")

    def read(self, rel: str) -> str:
        p = self.root / rel
        return p.read_text(encoding="utf-8-sig") if p.exists() else ""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("doc")
    ap.add_argument("--root", help="repo root (default: inferred from docs/architecture/<slug>/, else cwd)")
    ap.add_argument("--targets", default=",".join(ALL_TARGETS))
    ap.add_argument("--max-words", type=int, default=1800, help="context budget per task file")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--skip-check", action="store_true", help="hand off even if check_doc.py reports errors")
    ap.add_argument("--min-adrs", type=int, default=5, help="passed through to check_doc.py")
    args = ap.parse_args()

    doc_path = Path(args.doc).resolve()
    if not doc_path.is_file():
        print(f"error: {doc_path} not found", file=sys.stderr)
        return 2
    if args.root:
        root = Path(args.root).resolve()
    elif len(doc_path.parents) >= 4 and doc_path.parents[1].name == "architecture" and doc_path.parents[2].name == "docs":
        root = doc_path.parents[3]
    else:
        root = Path.cwd().resolve()
    targets = [t.strip() for t in args.targets.split(",") if t.strip()]
    bad = [t for t in targets if t not in ALL_TARGETS]
    if bad:
        print(f"error: unknown target(s) {bad}; valid: {', '.join(ALL_TARGETS)}", file=sys.stderr)
        return 2

    if not args.skip_check:
        chk = subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("check_doc.py")), str(doc_path),
                              "--min-adrs", str(args.min_adrs)], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if chk.returncode != 0:
            print("Refusing to hand off: check_doc.py reports errors. Agents would inherit them.\n"
                  "Fix the document (or pass --skip-check deliberately).\n", file=sys.stderr)
            print(chk.stdout.split("## Warnings")[0].strip(), file=sys.stderr)
            return 1

    doc = doc_path.read_text(encoding="utf-8-sig")
    m = re.search(r"^# (.+?)(?::\s*Architecture Blueprint)?\s*$", doc, re.M)
    title = m.group(1).strip() if m else doc_path.parent.name
    slug = doc_path.parent.name if doc_path.parent.name != "architecture" else re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    try:
        doc_rel = doc_path.relative_to(root).as_posix()
    except ValueError:
        print(f"error: the document must live inside the repo root ({root}); "
              "move it to <root>/docs/architecture/<slug>/ or pass the right --root", file=sys.stderr)
        return 2
    base_rel = str(Path(doc_rel).parent.as_posix())
    tasks_rel = f"{base_rel}/tasks"

    tasks, errors = extract_tasks(doc)
    wave_list, cyc = waves(tasks) if not errors else ([], [])
    errors += cyc
    if errors:
        print("Plan errors (fix section 13, then re-run):", file=sys.stderr)
        for e in errors:
            print(f"- {e}", file=sys.stderr)
        return 1
    wave_of = {tid: i + 1 for i, w in enumerate(wave_list) for tid in w}
    frs = fr_rows(doc)
    subs = subsections(doc)
    w = Writer(root, args.dry_run)
    warnings = []

    # Rules
    rules = rules_text(doc, slug, title, doc_rel, tasks_rel)
    rules_rel = f"{base_rel}/AGENT_RULES.md"
    w.write(rules_rel, rules)
    n_lines = rules.count("\n")
    if n_lines > RULES_LINE_BUDGET:
        warnings.append(f"AGENT_RULES.md is {n_lines} lines; it loads on every agent turn, so trim section 14 toward ≤{RULES_LINE_BUDGET}")
    if "MUST" not in rules:
        warnings.append("no MUST/MUST NOT guardrails found in section 14")

    if "claude" in targets:
        pointer = f"## Architecture: {title}\n\n@{rules_rel}\n"
        w.write("CLAUDE.md", upsert_block(w.read("CLAUDE.md"), slug, pointer))
    if "agents" in targets:
        w.write("AGENTS.md", upsert_block(w.read("AGENTS.md"), slug, rules))
    if "copilot" in targets:
        rel = ".github/copilot-instructions.md"
        w.write(rel, upsert_block(w.read(rel), slug, rules))
    if "cursor" in targets:
        mdc = (f"---\ndescription: Architecture rules for {title} (generated by architecture-blueprint)\n"
               f"globs:\nalwaysApply: true\n---\n\n{rules}")
        w.write(f".cursor/rules/{slug}.mdc", mdc)

    # Tasks
    old_json = w.read(f"{base_rel}/tasks.json")
    old_status = {}
    if old_json:
        try:
            old_status = {t["id"]: t.get("status", "todo") for t in json.loads(old_json).get("tasks", [])}
        except (json.JSONDecodeError, AttributeError):
            warnings.append("existing tasks.json unreadable; statuses reset to todo")

    task_entries = []
    for t in tasks:
        rel = f"{tasks_rel}/{t['id']}.md"
        existing = w.read(rel)
        notes = extract_notes(existing)
        context, skipped = build_context(t, subs, args.max_words)
        if not context:
            warnings.append(f"{t['id']}: no context matched; add §refs or file paths that appear in the doc")
        if not t["verify"]:
            warnings.append(f"{t['id']}: no verify command")
        w.write(rel, task_markdown(t, frs, context, skipped, doc_rel, wave_of[t["id"]], notes))
        task_entries.append({**{k: t[k] for k in ("id", "title", "files", "depends_on", "acceptance", "verify", "frs")},
                             "wave": wave_of[t["id"]], "file": rel, "status": old_status.get(t["id"], "todo")})
    removed = sorted(set(old_status) - {t["id"] for t in tasks})
    if removed:
        warnings.append(f"tasks removed from the plan since last run: {', '.join(removed)} (their task files were left in place)")

    plan = {"generated_by": "architecture-blueprint/handoff.py", "document": doc_rel, "slug": slug,
            "statuses": ["todo", "in_progress", "blocked", "done"],
            "waves": wave_list, "tasks": task_entries}
    w.write(f"{base_rel}/tasks.json", json.dumps(plan, indent=2) + "\n")

    graph = ["```mermaid", "flowchart LR"]
    for t in tasks:
        label = t["title"].replace('"', "'")[:40]
        graph.append(f'  {t["id"].replace("-", "")}["{t["id"]}: {label}"]')
        for d in t["depends_on"]:
            graph.append(f'  {d.replace("-", "")} --> {t["id"].replace("-", "")}')
    graph.append("```")
    idx = [f"# Task plan: {title}", "", f"Generated from `{doc_rel}`. Status lives in `tasks.json`.",
           "Tasks in the same wave have no dependencies on each other and can run in parallel (separate branches/agents).", "",
           "| Wave | Task | Title | Depends on | Verify |", "|---|---|---|---|---|"]
    for t in sorted(tasks, key=lambda x: (wave_of[x["id"]], int(x["id"][2:]))):
        idx.append(f"| {wave_of[t['id']]} | [{t['id']}]({t['id']}.md) | {t['title']} | {', '.join(t['depends_on']) or '–'} | "
                   f"{t['verify'] or '–'} |")
    idx += ["", "## Dependency graph", ""] + graph
    w.write(f"{tasks_rel}/README.md", "\n".join(idx) + "\n")

    print(f"# handoff: {title} ({len(tasks)} tasks, {len(wave_list)} waves) → {root}")
    print("\n".join(w.log))
    if warnings:
        print("\n## Warnings")
        print("\n".join(f"- {x}" for x in warnings))
    return 0


if __name__ == "__main__":
    sys.exit(main())
