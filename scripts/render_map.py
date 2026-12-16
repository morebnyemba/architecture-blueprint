#!/usr/bin/env python3
"""Render the architecture document as an interactive map: one self-contained HTML file.

The map is built from the same document tables as the rest of the pipeline (§5.4 components,
§5.6 external systems, §5.7 file plan, §6 flows, §8.1 endpoints, §13 tasks, §17 questions):

  - Boards by level: parts -> sub-parts and files -> endpoints. Double-click to go in.
  - Links between files are lifted to whatever is visible on the current board and merged
    (thicker = more connections). Things outside the board appear as "Used by" / "Uses" cards.
  - Flows (§6 happy paths) play step by step; Screens show everything behind a page.
  - Plan: tasks and waves on the cards they touch, with the agent prompt to copy.
  - Review: who may call what, open questions, loose ends, unverified facts.

No network, no dependencies, strict Content-Security-Policy, document text rendered as text.

Usage:
    python scripts/render_map.py docs/architecture/<slug>/ARCHITECTURE.md [--out map.html] [--json]
Writes docs/architecture/<slug>/map.html by default (next to the document).
Exit code: 0 ok, 1 the document's map tables have errors, 2 bad input.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

# Windows: a piped stdout uses the ANSI code page (cp1252), which cannot encode the
# symbols these scripts print (× ≈ → § ✅). Agents read the output as UTF-8.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_doc import section_bodies  # noqa: E402
from handoff import extract_tasks, task_prompt, waves  # noqa: E402
from to_floorplan import extract, glob_to_regex, literal_prefix, rel  # noqa: E402

VIEWER = HERE.parent / "assets" / "map-viewer.html"
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE", "CALL"}


def build(doc: str, doc_rel: str, doc_path: Path):
    plan, arch, errors, warnings = extract(doc, doc_rel, "developers")
    items, order, links = {}, [], []

    def add(item):
        items[item["id"]] = item
        order.append(item["id"])

    # parts and outside services
    depth = {}
    nodes = arch["nodes"]
    by_id = {n["id"]: n for n in nodes}

    def dep(nid, seen=()):
        n = by_id.get(nid)
        if not n or not n.get("parent") or n["parent"] in seen or n["parent"] not in by_id:
            return 0
        return dep(n["parent"], seen + (nid,)) + 1

    for n in nodes:
        depth[n["id"]] = dep(n["id"])
        add({"id": "n:" + n["id"], "type": "node", "kind": n["kind"], "label": n["label"], "summary": n.get("summary", ""),
             "parent": ("n:" + n["parent"]) if n.get("parent") in by_id else "root",
             "paths": n.get("paths", []), "tags": n.get("tags", []), "hosts": n.get("hosts", [])})

    # change status from task rows: `path` (create) / (modify)
    change = {}
    for m in re.finditer(r"`?([\w./\[\]@-]+\.[\w]+)`?\s*\((create|new|modify|edit|update|change)[^)]*\)",
                         section_bodies(doc).get(13, ""), re.I):
        change[rel(m.group(1))] = "new" if m.group(2).lower() in {"create", "new"} else "changed"

    # files: owner is the deepest component whose Paths glob matches (longer literal prefix breaks ties)
    globs = [(n["id"], depth[n["id"]], g, glob_to_regex(g)) for n in nodes for g in n.get("paths", [])]
    unassigned = []
    for f in plan["files"]:
        hits = [(d, literal_prefix(g), nid) for nid, d, g, rx in globs if rx.match(f["path"])]
        owner = "n:" + max(hits)[2] if hits else "n:unassigned"
        if not hits:
            unassigned.append(f["path"])
        add({"id": "f:" + f["path"], "type": "file", "kind": "file", "label": f.get("name") or f["path"],
             "summary": f.get("description", ""), "parent": owner, "path": f["path"],
             "screen": f.get("screen", ""), "change": change.get(f["path"], "new")})
    if unassigned:
        add({"id": "n:unassigned", "type": "node", "kind": "feature", "label": "Unassigned",
             "summary": "Planned files no component's Paths claim. Add them to a component in §5.4.", "parent": "root"})

    # endpoints
    for e in plan["endpoints"]:
        rid = f"r:{e['method']} {e['path']}"
        add({"id": rid, "type": "route", "kind": "route", "label": e.get("name") or f"{e['method']} {e['path']}",
             "summary": e.get("description", ""), "parent": "f:" + e["file"], "method": e["method"],
             "path": e["path"], "access": e.get("access", ""), "who": e.get("who", ""),
             "publicBecause": e.get("publicBecause", "")})

    # links
    for f in plan["files"]:
        a = "f:" + f["path"]
        for u in f.get("uses", []):
            if "f:" + u in items:
                links.append({"a": a, "b": "f:" + u, "k": "uses"})
        for c in f.get("calls", []):
            if "r:" + c in items:
                links.append({"a": a, "b": "r:" + c, "k": "http", "label": c})
        for s in f.get("services", []):
            if "n:" + s in items:
                links.append({"a": a, "b": "n:" + s, "k": "service"})
        for d in f.get("data", []):
            if "n:" + d in items:
                links.append({"a": a, "b": "n:" + d, "k": "data"})

    def ref(x):
        if x in by_id:
            return "n:" + x
        if "f:" + x in items:
            return "f:" + x
        if "r:" + x in items:
            return "r:" + x
        return None

    flows = []
    for fl in arch.get("flows", []):
        steps = [{"item": ref(s["node"]), "note": s.get("note", "")} for s in fl["steps"]]
        steps = [s for s in steps if s["item"]]
        if len(steps) >= 2:
            flows.append({"id": fl["id"], "title": fl["title"], "steps": steps})

    screens = [{"item": i["id"], "url": i["screen"]} for i in items.values() if i.get("screen")]

    # tasks (+ status from tasks.json when handoff has run)
    tasks, terr = extract_tasks(doc)
    wave_list, _ = waves(tasks) if tasks and not terr else ([], [])
    wave_of = {t: i + 1 for i, w in enumerate(wave_list) for t in w}
    status = {}
    tj = doc_path.parent / "tasks.json"
    if tj.is_file():
        try:
            status = {t["id"]: t.get("status", "todo") for t in json.loads(tj.read_text(encoding="utf-8-sig")).get("tasks", [])}
        except (json.JSONDecodeError, AttributeError):
            pass
    task_out = []
    for t in tasks:
        its = [("f:" + p) for p in t["files"] if "f:" + p in items]
        task_out.append({"id": t["id"], "title": t["title"], "files": t["files"], "items": its,
                         "deps": t["depends_on"], "wave": wave_of.get(t["id"], 0), "status": status.get(t["id"], "todo"),
                         "acceptance": t["acceptance"], "verify": t["verify"].strip("`"), "frs": t["frs"],
                         "prompt": task_prompt(t)})

    questions = [{"text": q["question"], "items": list(dict.fromkeys(r for r in map(ref, q.get("about", [])) if r))}
                 for q in plan.get("questions", [])]

    # review
    review = []
    called = {l["b"] for l in links if l["k"] == "http"}
    linked = {l["a"] for l in links} | {l["b"] for l in links}
    routes = [i for i in items.values() if i["type"] == "route"]
    open_writes = [r for r in routes if r["access"] == "public" and r["method"] in WRITE_METHODS and not r["publicBecause"]]
    if open_writes:
        review.append({"severity": "high", "title": f"{len(open_writes)} public endpoint(s) change data with no stated reason",
                       "detail": "Anyone could call these. Say in §8.1 why each must be open and what limits abuse, or require sign-in.",
                       "items": [r["id"] for r in open_writes]})
    no_access = [r for r in routes if not r["access"]]
    if no_access:
        review.append({"severity": "high", "title": f"{len(no_access)} endpoint(s) with no access decided",
                       "detail": "Choose public, signed-in, team, webhook or internal in §8.1.", "items": [r["id"] for r in no_access]})
    for q in questions:
        review.append({"severity": "medium", "title": "Open question", "detail": q["text"], "items": q["items"]})
    ops_path = re.compile(r"/(?:admin|ops|internal|health\w*|ready\w*|live\w*|metrics|status)\b", re.I)
    uncalled = [r for r in routes if r["id"] not in called and r["access"] not in {"webhook", "internal"}
                and not ops_path.search(r["path"])]
    if uncalled:
        review.append({"severity": "medium", "title": f"{len(uncalled)} endpoint(s) nothing calls",
                       "detail": "A screen or service that needs them is missing from §5.7, or they aren't needed.",
                       "items": [r["id"] for r in uncalled]})
    loose = [i for i in items.values() if i["type"] == "file" and i["id"] not in linked and not i.get("screen")
             and not any(r["parent"] == i["id"] for r in routes)]
    if loose:
        review.append({"severity": "medium", "title": f"{len(loose)} planned file(s) connected to nothing",
                       "detail": "Add Uses / Calls / Talks to in §5.7, or remove them.", "items": [i["id"] for i in loose]})
    unused_ext = [i for i in items.values() if i.get("kind") == "external" and i["id"] not in linked]
    if unused_ext:
        review.append({"severity": "medium", "title": f"{len(unused_ext)} outside system(s) no file talks to",
                       "detail": "Add the adapter file in §5.7 (Talks to), or drop the system from §5.6.",
                       "items": [i["id"] for i in unused_ext]})
    if unassigned:
        review.append({"severity": "medium", "title": f"{len(unassigned)} file(s) no component claims",
                       "detail": "Extend a component's Paths in §5.4.", "items": ["f:" + p for p in unassigned]})
    verify = [ln.strip() for ln in doc.splitlines() if "[VERIFY" in ln and "Markers:" not in ln]
    if verify:
        review.append({"severity": "info", "title": f"{len(verify)} fact(s) to verify against live docs",
                       "detail": " · ".join(re.sub(r"\s+", " ", v)[:140] for v in verify[:6]), "items": []})
    for w in warnings:
        if "flow skipped" in w or "match no component" in w:
            review.append({"severity": "info", "title": "Flow not drawn", "detail": w, "items": []})

    eng = re.search(r"engagement_types:\s*\[([^\]]*)\]", doc)
    data = {
        "meta": {"title": arch["project"]["name"], "summary": arch["project"]["summary"], "source": doc_rel,
                 "generated": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "stack": plan.get("stack", []),
                 "engagement": [x.strip() for x in eng.group(1).split(",")] if eng else []},
        "items": items, "order": order, "links": links, "flows": flows, "screens": screens, "tasks": task_out,
        "questions": questions, "assumptions": plan.get("assumptions", []), "review": review,
    }
    return data, errors, warnings


def embed(data: dict) -> str:
    s = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    # safe inside <script type="application/json">: no "</script>", no HTML comment openers, no JS line separators
    return (s.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
             .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("doc")
    ap.add_argument("--out", help="output HTML path (default: map.html next to the document)")
    ap.add_argument("--json", action="store_true", help="print the map data instead of writing HTML")
    args = ap.parse_args()

    doc_path = Path(args.doc).resolve()
    if not doc_path.is_file():
        print(f"error: {doc_path} not found", file=sys.stderr)
        return 2
    doc = doc_path.read_text(encoding="utf-8-sig")
    try:
        root = doc_path.parents[3] if doc_path.parents[1].name == "architecture" else doc_path.parent
        doc_rel = doc_path.relative_to(root).as_posix()
    except (IndexError, ValueError):
        doc_rel = doc_path.name

    data, errors, warnings = build(doc, doc_rel, doc_path)
    if errors:
        print("Map tables have errors (fix the document, then re-run):", file=sys.stderr)
        for e in errors:
            print(f"- {e}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return 0

    html = VIEWER.read_text(encoding="utf-8-sig")
    marker = "/*__MAP_DATA__*/"
    if marker not in html:
        print(f"error: viewer template missing {marker}", file=sys.stderr)
        return 2
    title = re.sub(r"[<>&\"']", "", data["meta"]["title"])
    html = html.replace(marker, embed(data), 1).replace("__MAP_TITLE__", title, 1)
    out = Path(args.out).resolve() if args.out else doc_path.parent / "map.html"
    out.write_text(html, encoding="utf-8")

    n = data["items"]
    count = lambda t: sum(1 for i in n.values() if i["type"] == t)
    print(f"# render_map: {data['meta']['title']}")
    print(f"parts {sum(1 for i in n.values() if i['type'] == 'node' and i['kind'] != 'external')} · outside "
          f"{sum(1 for i in n.values() if i.get('kind') == 'external')} · files {count('file')} · endpoints {count('route')} · "
          f"links {len(data['links'])} · flows {len(data['flows'])} · screens {len(data['screens'])} · tasks {len(data['tasks'])} · "
          f"review items {len(data['review'])}")
    for w in warnings[:15]:
        print(f"- warning: {w}")
    print(f"wrote {out}  ({out.stat().st_size // 1024} KB, open it in any browser; works offline)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
