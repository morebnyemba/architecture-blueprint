#!/usr/bin/env python3
"""Render the architecture document as an interactive Floorplan blueprint.

Floorplan (github.com/haydenschmitty/floorplan, MIT) draws a zoomable map of a system:
parts -> modules -> files -> endpoints, with plain-English names, connections, guided flows,
a screen-first view and a design review. Its *blueprint* mode draws systems that aren't built
yet from two files: floorplan/plan.json and floorplan/architecture.json. This script writes
both from the architecture document, so the document stays the single source of truth.

Reads from the document:
  §0  Intake Record          -> stack
  §1  Solution line          -> project summary
  §5.4 Components table      -> parts and modules (ID, Component, Kind, Parent, Responsibility, Paths)
  §5.6 External systems      -> external nodes (ID, Name, Type, Purpose, Packages, Hosts)
  §5.7 File plan             -> planned files (Path, Name, Description, Screen, Uses, Calls, Talks to)
  §6  sequence diagrams      -> guided flows (happy path; alt-else/opt/break branches skipped)
  §8.1 Endpoint inventory    -> endpoints (Method, Path, Handler file, Access, Who / why public, Purpose)
  [ASSUMPTION] / [OPEN] + §17 open questions -> assumptions and design-review questions

Usage:
    python scripts/to_floorplan.py docs/architecture/<slug>/ARCHITECTURE.md
        [--root <repo>] [--audience developers|everyone] [--build] [--floorplan-dir <skills/floorplan>]
        [--force] [--dry-run]

--build  runs floorplan's plan.mjs + build.mjs (Node 18+) if floorplan is installed (auto-detected in
         ~/.claude and ~/.codex, or FLOORPLAN_DIR / --floorplan-dir), producing floorplan/index.html.
Refuses to overwrite a floorplan/ that holds a map of real code (architecture.json without our plan.json)
unless --force.
Exit code: 0 ok, 1 validation errors, 2 bad input.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

# Windows: a piped stdout uses the ANSI code page (cp1252), which cannot encode the
# symbols these scripts print (× ≈ → § ✅). Agents read the output as UTF-8.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_doc import section_bodies  # noqa: E402
from handoff import parse_tables, col, split_list, subsections  # noqa: E402

NODE_KINDS = {"ui", "service", "worker", "library", "feature", "data", "config", "test", "script", "infra", "external"}
KIND_ALIASES = {"frontend": "ui", "web": "ui", "app": "ui", "api": "service", "server": "service", "backend": "service",
                "job": "worker", "jobs": "worker", "queue": "worker", "lib": "library", "module": "feature",
                "db": "data", "model": "data", "models": "data", "ops": "infra", "deploy": "infra", "ci": "infra"}
ACCESS = {"public", "signed-in", "team", "webhook", "internal"}
ACCESS_ALIASES = {"anyone": "public", "open": "public", "auth": "signed-in", "authenticated": "signed-in",
                  "user": "signed-in", "users": "signed-in", "logged-in": "signed-in", "admin": "team", "staff": "signed-in",
                  "service": "internal", "private": "internal", "provider": "webhook", "callback": "webhook"}
METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "CALL", "ANY"}
DATASTORE_TYPES = ("data", "database", "datastore", "db", "cache", "storage", "store", "queue", "broker", "bucket")
ID_RE = re.compile(r"^[A-Za-z0-9_.\-]+$")
# alt/else branch conditions that describe a failure path; those branches are left out of guided flows
def rel(p: str) -> str:
    """Repo-relative path: drop a leading ./ or /, keep dotfiles such as .env.example."""
    return re.sub(r"^(?:\./|/)+", "", p.strip())


FAILURE = re.compile(r"time ?out|fail|error|reject|invalid|duplicate|retry|down|unavailable|expired|denied|declin|4\d\d|5\d\d|exception|mismatch"
                     r"|missing|wrong|bad\b|unauthori[sz]|forbidden|not (?:found|paid|verified|allowed|valid)|cancel|abort|refus|blocked|conflict|stale|unsigned|tamper|exceed|insufficient", re.I)


# ------------------------------------------------------------------ helpers

def table_in(body: str, must: tuple[str, ...]):
    """First table whose header contains every name in `must` (substring match)."""
    for header, rows in parse_tables(body):
        if all(col(header, m) is not None for m in must):
            return header, rows
    return None, []


def cell(row, header, *names):
    i = col(header, *names)
    return row[i].strip() if i is not None and i < len(row) else ""


def clean(s: str) -> str:
    s = re.sub(r"\[(?:ASSUMPTION|OPEN|VERIFY|UNVERIFIED)(?::[^\]]*)?\]", "", s)
    s = s.replace("`", "").replace("**", "")
    return re.sub(r"\s{2,}", " ", s).strip(" -–|")


def none_like(s: str) -> bool:
    return s.strip().lower() in {"", "-", "–", "—", "none", "n/a"}


def glob_to_regex(g: str) -> re.Pattern:
    g = rel(g.strip().strip("`"))
    has_wild = any(c in g for c in "*?{")
    out, i = [], 0
    while i < len(g):
        c = g[i]
        if g.startswith("**/", i):
            out.append("(?:.*/)?"); i += 3; continue
        if g.startswith("**", i):
            out.append(".*"); i += 2; continue
        if c == "*":
            out.append("[^/]*")
        elif c == "?":
            out.append("[^/]")
        elif c == "{":
            j = g.find("}", i)
            if j == -1:
                out.append(re.escape(c))
            else:
                out.append("(?:" + "|".join(re.escape(x) for x in g[i + 1:j].split(",")) + ")"); i = j
        elif c == "[":  # Next.js/SvelteKit folder names in brackets match literally
            j = g.find("]", i)
            if j == -1:
                out.append(re.escape(c))
            else:
                out.append(re.escape(g[i:j + 1])); i = j
        else:
            out.append(re.escape(c))
        i += 1
    rx = "".join(out)
    if not has_wild:
        rx = rx.rstrip("/") + "(?:/.*)?"
    return re.compile("^" + rx + "$")


def literal_prefix(g: str) -> int:
    m = re.match(r"[^*?{\[]*", rel(g))
    return len(m.group(0)) if m else 0


def find_floorplan(explicit: str | None) -> Path | None:
    cands = []
    for v in (explicit, os.environ.get("FLOORPLAN_DIR")):
        if v:
            cands.append(Path(v).expanduser())
    home = Path.home()
    for base in (home / ".claude", home / ".codex"):
        if base.is_dir():
            cands += sorted(base.glob("**/skills/floorplan"), key=lambda p: str(p))[-5:]
    for c in cands:
        if (c / "scripts" / "plan.mjs").is_file() and (c / "scripts" / "build.mjs").is_file():
            return c.resolve()
    return None


# ------------------------------------------------------------------ extraction

def extract(doc: str, doc_rel: str, audience: str):
    errors, warnings = [], []
    bodies = section_bodies(doc)
    subs = subsections(doc)
    sec5 = bodies.get(5, "")
    sec8 = bodies.get(8, "")

    # Title + summary + stack
    m = re.search(r"^# (.+?)(?::\s*Architecture Blueprint)?\s*$", doc, re.M)
    name = m.group(1).strip() if m else "System"
    sm = re.search(r"\*\*Solution\*\*:\s*(.+)", bodies.get(1, ""))
    summary = clean(sm.group(1)) if sm else ""
    stack = []
    intake = re.search(r"```yaml\s*\n(.*?intake:.*?)```", doc, re.S)
    if intake:
        y = intake.group(1)
        for key in ("languages", "frameworks"):
            mm = re.search(rf"{key}:\s*\[([^\]]*)\]", y)
            if mm:
                stack += [x.strip().strip("'\"") for x in mm.group(1).split(",") if x.strip()]
        mm = re.search(r"target:\s*\"?([^\"\n]+)", y)
        if mm:
            stack.append("Hosting: " + mm.group(1).strip().rstrip(","))

    # Components (§5.4)
    comp_body = subs.get("5.4", ("", sec5))[1]
    header, rows = table_in(comp_body, ("id", "kind", "path"))
    if not header:
        errors.append("§5.4 needs a components table with columns ID, Component, Kind, Parent, Responsibility, Paths")
    nodes, node_ids = [], set()
    globs = []  # (node_id, depth, glob, regex)
    for r in rows:
        nid = clean(cell(r, header, "id"))
        if not nid:
            continue
        if not ID_RE.match(nid):
            errors.append(f"§5.4 component id '{nid}' must use only letters, digits, _ . -")
            continue
        kind = clean(cell(r, header, "kind")).lower()
        kind = KIND_ALIASES.get(kind, kind)
        if kind not in NODE_KINDS - {"external"}:
            errors.append(f"§5.4 '{nid}': kind '{kind}' must be one of {', '.join(sorted(NODE_KINDS - {'external'}))}")
            continue
        parent = clean(cell(r, header, "parent"))
        paths = [p for p in split_list(cell(r, header, "path")) if not none_like(p)]
        node = {"id": nid, "label": clean(cell(r, header, "component", "name")) or nid, "kind": kind,
                "summary": clean(cell(r, header, "responsib", "summary", "purpose"))}
        if parent and not none_like(parent):
            node["parent"] = parent
        if paths:
            node["paths"] = paths
        tech = clean(cell(r, header, "tech"))
        if tech and not none_like(tech):
            node["tags"] = [t.strip() for t in re.split(r"[,+/]", tech) if t.strip()][:6]
        nodes.append(node)
        node_ids.add(nid)
    for n in nodes:
        if n.get("parent") and n["parent"] not in node_ids:
            errors.append(f"§5.4 '{n['id']}': parent '{n['parent']}' is not a component id")
    depth = {}
    def d(nid, seen=()):
        if nid in depth:
            return depth[nid]
        n = next((x for x in nodes if x["id"] == nid), None)
        if not n or not n.get("parent") or n["parent"] in seen:
            depth[nid] = 0
        else:
            depth[nid] = d(n["parent"], seen + (nid,)) + 1
        return depth[nid]
    for n in nodes:
        for g in n.get("paths", []):
            globs.append((n["id"], d(n["id"]), g, glob_to_regex(g)))

    # External systems (§5.6)
    ext_body = subs.get("5.6", ("", ""))[1]
    eh, erows = table_in(ext_body, ("id", "name"))
    if not eh:
        warnings.append("§5.6 external systems table not found; outside services and data stores won't appear")
    datastores = set()
    for r in erows:
        eid = clean(cell(r, eh, "id"))
        if not eid:
            continue
        if not ID_RE.match(eid) or eid in node_ids:
            errors.append(f"§5.6 external id '{eid}' is invalid or duplicates a component id")
            continue
        typ = clean(cell(r, eh, "type", "kind")).lower()
        node = {"id": eid, "label": clean(cell(r, eh, "name")) or eid, "kind": "external",
                "summary": clean(cell(r, eh, "purpose", "summary", "responsib"))}
        pk = [p for p in split_list(cell(r, eh, "package")) if not none_like(p)]
        hs = [h for h in split_list(cell(r, eh, "host")) if not none_like(h)]
        if pk:
            node["packages"] = pk
        if hs:
            node["hosts"] = hs
        if typ:
            node["tags"] = [typ]
        nodes.append(node)
        node_ids.add(eid)
        if any(t in typ for t in DATASTORE_TYPES):
            datastores.add(eid)

    # Endpoints (§8.1)
    ep_body = subs.get("8.1", ("", sec8))[1]
    ph, prow = table_in(ep_body, ("method", "path", "access"))
    if not ph:
        warnings.append("§8.1 endpoint inventory (Method, Path, Handler file, Access, Who / why public, Purpose) not found")
    endpoints = []
    for r in prow:
        method = clean(cell(r, ph, "method")).upper()
        path = clean(cell(r, ph, "path"))
        if not method:
            continue
        if method not in METHODS:
            errors.append(f"§8.1 '{method} {path}': method must be one of {', '.join(sorted(METHODS))}")
            continue
        file = clean(cell(r, ph, "handler", "file"))
        access_raw = clean(cell(r, ph, "access")).lower()
        access = ACCESS_ALIASES.get(access_raw, access_raw)
        ep = {"method": method, "path": path, "file": file, "name": clean(cell(r, ph, "name")) or f"{method} {path}",
              "description": clean(cell(r, ph, "purpose", "description"))}
        if access in ACCESS:
            ep["access"] = access
        elif access_raw and not none_like(access_raw):
            errors.append(f"§8.1 '{method} {path}': access '{access_raw}' must be one of {', '.join(sorted(ACCESS))}")
        who = clean(cell(r, ph, "who", "why"))
        if who and not none_like(who):
            ep["publicBecause" if access == "public" else "who"] = who
        if access == "public" and method in {"POST", "PUT", "PATCH", "DELETE"} and "publicBecause" not in ep:
            warnings.append(f"§8.1 '{method} {path}' is public and changes data: say why and what limits abuse")
        endpoints.append(ep)

    # File plan (§5.7)
    fp_body = subs.get("5.7", ("", ""))[1]
    fh, frows = table_in(fp_body, ("path", "description"))
    if not fh:
        errors.append("§5.7 file plan table (Path, Name, Description, Screen, Uses, Calls, Talks to) not found")
    files = []
    for r in frows:
        p = rel(clean(cell(r, fh, "path")))
        if not p:
            continue
        f = {"path": p, "name": clean(cell(r, fh, "name")) or p.rsplit("/", 1)[-1],
             "description": clean(cell(r, fh, "description"))}
        scr = clean(cell(r, fh, "screen"))
        if scr.startswith("/"):
            f["screen"] = scr
        uses = [rel(u) for u in split_list(cell(r, fh, "uses")) if not none_like(u)]
        if uses:
            f["uses"] = uses
        calls = [c for c in split_list(cell(r, fh, "calls")) if not none_like(c)]
        if calls:
            f["calls"] = [re.sub(r"\s+", " ", c.strip()) for c in calls]
        talks = [t for t in split_list(cell(r, fh, "talks", "services", "data")) if not none_like(t)]
        svc = [t for t in talks if t not in datastores]
        dat = [t for t in talks if t in datastores]
        if svc:
            f["services"] = svc
        if dat:
            f["data"] = dat
        files.append(f)

    if header and not any(n["kind"] != "external" for n in nodes):
        errors.append("§5.4 components table has no rows")
    if fh and not files:
        errors.append("§5.7 file plan has no rows (floorplan needs at least one planned file)")

    # Cross-checks (catch what floorplan would reject, with doc-section pointers)
    fpaths = {f["path"] for f in files}
    epkeys = {f"{e['method']} {e['path']}" for e in endpoints}
    for e in endpoints:
        if e["file"] not in fpaths:
            errors.append(f"§8.1 '{e['method']} {e['path']}': handler file '{e['file']}' is not in the §5.7 file plan")
    for f in files:
        for u in f.get("uses", []):
            if u not in fpaths:
                errors.append(f"§5.7 '{f['path']}' uses '{u}', which is not in the file plan")
        for c in f.get("calls", []):
            if c not in epkeys:
                errors.append(f"§5.7 '{f['path']}' calls '{c}', which is not in the §8.1 endpoint inventory")
        for t in f.get("services", []) + f.get("data", []):
            if t not in node_ids:
                errors.append(f"§5.7 '{f['path']}' talks to '{t}', which is not a §5.6 external id")
        owners = [(dep, literal_prefix(g), nid) for nid, dep, g, rx in globs if rx.match(f["path"])]
        if not owners:
            warnings.append(f"§5.7 '{f['path']}' is not covered by any §5.4 Paths glob (it would land in Unassigned)")
    called = {c for f in files for c in f.get("calls", [])}
    for e in endpoints:
        key = f"{e['method']} {e['path']}"
        if key not in called and e.get("access") not in {"webhook", "internal"}:
            warnings.append(f"§8.1 '{key}' is not called by any planned file")

    # Flows from §6 sequence diagrams
    label_to_id = {}
    for n in nodes:
        label_to_id[n["id"].lower()] = n["id"]
        label_to_id[n["label"].lower()] = n["id"]
    flows = []
    sec6 = bodies.get(6, "")
    for fm in re.finditer(r"^### (?:6\.\d+\s+)?(.+?)\n(.*?)(?=^### |\Z)", sec6, re.S | re.M):
        title, body = fm.group(1).strip(), fm.group(2)
        mer = re.search(r"```mermaid\s*\n\s*sequenceDiagram(.*?)```", body, re.S)
        if not mer:
            continue
        alias = {}
        for pm in re.finditer(r"^\s*(?:participant|actor)\s+(\S+)(?:\s+as\s+(.+))?$", mer.group(1), re.M):
            a, lab = pm.group(1), (pm.group(2) or pm.group(1)).strip()
            alias[a] = label_to_id.get(lab.lower()) or label_to_id.get(a.lower())
        steps, stack_ = [], []  # stack_ entries: [keyword, skip_current_branch, alt_branch_taken]
        for line in mer.group(1).splitlines():
            s = line.strip()
            kw = s.split(" ", 1)[0].lower() if s else ""
            cond = s.split(" ", 1)[1] if " " in s else ""
            if kw == "alt":
                bad = bool(FAILURE.search(cond))
                stack_.append([kw, bad, not bad]); continue
            if kw in {"opt", "break"}:
                stack_.append([kw, True, False]); continue
            if kw in {"loop", "par", "critical", "rect"}:
                stack_.append([kw, False, False]); continue
            if kw == "else" and stack_:
                top = stack_[-1]
                if top[0] == "alt":
                    bad = bool(FAILURE.search(cond))
                    top[1] = bad or top[2]
                    top[2] = top[2] or not bad
                continue
            if kw == "end" and stack_:
                stack_.pop(); continue
            if any(skip for _, skip, _ in stack_):
                continue
            mm = re.match(r"^(\w+)\s*-{1,2}[>x)]{1,2}[+-]?\s*(\w+)\s*:\s*(.*)$", s)
            if not mm:
                continue
            a, b, note = mm.groups()
            for who, txt in ((a, None), (b, note)):
                nid = alias.get(who) or label_to_id.get(who.lower())
                if not nid:
                    continue
                if steps and steps[-1]["node"] == nid:
                    if txt:
                        steps[-1]["note"] = (steps[-1]["note"] + "; " + clean(txt)).strip("; ")
                    continue
                steps.append({"node": nid, "note": clean(txt) if txt else ("Starts here" if not steps else "Continues here")})
        unresolved = [a for a, v in alias.items() if not v]
        if unresolved:
            warnings.append(f"§6 '{title}': participants {', '.join(unresolved)} match no component/external label or id")
        if len(steps) >= 2:
            fid = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
            flows.append({"id": fid, "title": clean(title), "steps": steps})
        else:
            warnings.append(f"§6 '{title}': fewer than 2 resolvable steps; flow skipped")

    # Assumptions and questions
    assumptions, questions = [], []

    def prose_lines():
        """Lines outside code, with section 17 (the register, which repeats markers found elsewhere) last."""
        in_code, sec, reg = False, None, []
        for line in doc.splitlines():
            if line.strip().startswith("```"):
                in_code = not in_code; continue
            if in_code or "Markers:" in line:
                continue
            hm = re.match(r"^##\s+(\d+)\b", line)
            if hm:
                sec = int(hm.group(1))
            if sec == 17:
                reg.append(line)
            else:
                yield line
        yield from reg

    def same(a: str, b: str) -> bool:
        a, b = a.lower(), b.lower()
        return a == b or (min(len(a), len(b)) >= 12 and (a in b or b in a))
    for line in prose_lines():
        scan = re.sub(r"`[^`]*`", "", line)
        scan = re.sub(r"^\s*[-*]?\s*(?:L\d+|intake):\s*", "", scan)  # pasted check_doc output
        if "[ASSUMPTION" in scan:
            t = clean(scan)
            if t and not any(same(t, x) for x in assumptions):
                assumptions.append(t[:300])
    oq_body = subs.get("17", ("", bodies.get(17, "")))[1]
    qh, qrows = table_in(oq_body, ("question",))
    seen_q = set()
    def about_for(text):
        refs = [r.rstrip("?.,;:)") for r in re.findall(r"\b(?:GET|POST|PUT|PATCH|DELETE)\s+/\S+", text)]
        refs += [p for p in fpaths if p in text]
        refs += [n for n in node_ids if re.search(rf"(?<![\w/.\-]){re.escape(n)}(?![\w/.\-])", text)]
        return list(dict.fromkeys(refs))
    for r in qrows:
        q = clean(cell(r, qh, "question"))
        if q and q.lower() not in seen_q:
            seen_q.add(q.lower())
            questions.append({"question": q, "about": about_for(" | ".join(r))})
    reg_ids = set(re.findall(r"\bOQ-\d+\b", oq_body))
    for line in prose_lines():
        scan = re.sub(r"`[^`]*`", "", line)
        scan = re.sub(r"^\s*[-*]?\s*(?:L\d+|intake):\s*", "", scan)
        if reg_ids & set(re.findall(r"\bOQ-\d+\b", scan)):
            continue  # a mention of a question already in the section 17 register
        if "[OPEN" in scan:
            q = clean(scan)
            if q and q.lower() not in seen_q and not any(q.lower() in s or s in q.lower() for s in seen_q):
                seen_q.add(q.lower())
                questions.append({"question": q[:300], "about": about_for(line)})

    # Tour: top-level parts in table order, then outside services
    tour = [{"node": n["id"], "title": n["label"], "note": n.get("summary") or n["label"]}
            for n in nodes if not n.get("parent") and n["kind"] != "external"][:6]
    if len(tour) < 3:
        tour += [{"node": n["id"], "title": n["label"], "note": n.get("summary") or n["label"]}
                 for n in nodes if n["kind"] == "external"][: 3 - len(tour)]

    plan = {"$schema": "floorplan/plan@1", "source": doc_rel, "stack": stack, "assumptions": assumptions,
            "questions": questions, "files": files, "endpoints": endpoints}
    arch = {"$schema": "floorplan/architecture@1",
            "project": {"name": name, "summary": summary or f"Blueprint generated from {doc_rel}."},
            "audience": audience, "nodes": nodes, "flows": flows}
    if len(tour) >= 3:
        arch["tour"] = tour
    return plan, arch, errors, warnings


# ------------------------------------------------------------------ main

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("doc")
    ap.add_argument("--root")
    ap.add_argument("--audience", choices=["developers", "everyone"], default="developers")
    ap.add_argument("--build", action="store_true", help="run floorplan's plan.mjs + build.mjs if installed")
    ap.add_argument("--floorplan-dir", help="path to floorplan's skills/floorplan folder")
    ap.add_argument("--force", action="store_true", help="overwrite a floorplan/ that maps real code")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    doc_path = Path(args.doc).resolve()
    if not doc_path.is_file():
        print(f"error: {doc_path} not found", file=sys.stderr)
        return 2
    if args.root:
        root = Path(args.root).resolve()
    elif doc_path.parents[1].name == "architecture" and doc_path.parents[2].name == "docs":
        root = doc_path.parents[3]
    else:
        root = Path.cwd().resolve()
    try:
        doc_rel = doc_path.relative_to(root).as_posix()
    except ValueError:
        print(f"error: the document must live inside the repo root ({root})", file=sys.stderr)
        return 2

    plan, arch, errors, warnings = extract(doc_path.read_text(encoding="utf-8-sig"), doc_rel, args.audience)

    out = root / "floorplan"
    plan_f, arch_f = out / "plan.json", out / "architecture.json"
    if arch_f.exists() and not args.force:
        ours = False
        if plan_f.exists():
            try:
                ours = json.loads(plan_f.read_text(encoding="utf-8-sig")).get("source") == doc_rel
            except json.JSONDecodeError:
                pass
        if not ours:
            errors.append(f"{arch_f.relative_to(root)} already exists and isn't a blueprint of this document "
                          "(probably a map of the real code). Pass --force to replace it, or keep both by mapping the "
                          "blueprint in another checkout")

    print(f"# to_floorplan: {arch['project']['name']}")
    print(f"parts {sum(1 for n in arch['nodes'] if n['kind'] != 'external')} · outside services "
          f"{sum(1 for n in arch['nodes'] if n['kind'] == 'external')} · files {len(plan['files'])} · endpoints "
          f"{len(plan['endpoints'])} · flows {len(arch['flows'])} · questions {len(plan['questions'])} · "
          f"assumptions {len(plan['assumptions'])}")
    if errors:
        print(f"\n## Errors ({len(errors)}): fix the document, then re-run")
        print("\n".join(f"- {e}" for e in errors))
    if warnings:
        print(f"\n## Warnings ({len(warnings)})")
        print("\n".join(f"- {w}" for w in warnings[:40]))
    if errors:
        return 1
    if args.dry_run:
        print("\n(dry run: nothing written)")
        return 0

    out.mkdir(exist_ok=True)
    plan_f.write_text(json.dumps(plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    arch_f.write_text(json.dumps(arch, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\nwrote {plan_f.relative_to(root)} and {arch_f.relative_to(root)}")

    if not args.build:
        print("next: re-run with --build to render floorplan/index.html (needs Floorplan + Node 18+)")
        return 0
    fp = find_floorplan(args.floorplan_dir)
    node = shutil.which("node")
    if not fp or not node:
        print("\nFloorplan render skipped: " + ("Node.js not found. " if not node else "") +
              ("Floorplan not installed. Install it, then re-run with --build:\n"
               "  claude plugin marketplace add haydenschmitty/floorplan\n"
               "  claude plugin install floorplan@floorplan" if not fp else ""))
        return 0
    for script in ("plan.mjs", "build.mjs"):
        r = subprocess.run([node, str(fp / "scripts" / script), str(root)], capture_output=True, text=True, encoding="utf-8", errors="replace")
        tail = (r.stdout + r.stderr).strip().splitlines()
        print(f"\n## floorplan {script} (exit {r.returncode})")
        print("\n".join(tail[-25:]))
        if r.returncode != 0:
            print(f"\nFloorplan rejected the blueprint. Fix the document section named above (or the generated JSON "
                  f"mapping) and re-run.")
            return 1
    html = out / "index.html"
    print(f"\nrendered {html.relative_to(root) if html.exists() else 'floorplan/'}"
          f"  ·  serve with: node {fp / 'scripts' / 'open.mjs'} {root}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
