#!/usr/bin/env python3
"""Create docs/architecture/<slug>/ with the template, the Intake Record filled in,
and optional ADR stubs, so the model writes only content, never boilerplate.

Usage:
    python scripts/scaffold.py --slug paynow-subscriptions --title "Paynow Subscriptions" \
        --root /path/to/repo --intake intake.json \
        [--adr "Architecture style,Primary datastore,Async processing"] [--force]

--intake  path to a JSON file, or an inline JSON string, holding the intake fields
          (same keys as the Intake Record in references/intake.md, with or without
          the top-level "intake" key).
--adr     comma-separated ADR titles: writes adr/NNNN-<title>.md stubs and links them.
Prints the paths it created. Refuses to overwrite unless --force.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
TEMPLATE = SKILL_DIR / "assets" / "architecture-doc-template.md"


def kebab(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def yaml_scalar(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if v is None:
        return "null"
    if isinstance(v, (int, float)):
        return str(v)
    s = str(v)
    if s == "" or re.search(r"[:#\[\]{},&*!|>'\"%@`]|^\s|\s$", s) or s.lower() in {"yes", "no", "true", "false", "null"}:
        return json.dumps(s, ensure_ascii=False)
    return s


def to_yaml(obj, indent: int = 0) -> str:
    pad = "  " * indent
    lines = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, dict) and v:
                lines.append(f"{pad}{k}:")
                lines.append(to_yaml(v, indent + 1))
            elif isinstance(v, list) and v and any(isinstance(i, (dict, list)) for i in v):
                lines.append(f"{pad}{k}:")
                for item in v:
                    sub = to_yaml(item, indent + 2).lstrip()
                    lines.append(f"{pad}  - {sub}")
            elif isinstance(v, list):
                lines.append(f"{pad}{k}: [{', '.join(yaml_scalar(i) for i in v)}]")
            else:
                lines.append(f"{pad}{k}: {yaml_scalar(v)}")
    else:
        lines.append(f"{pad}{yaml_scalar(obj)}")
    return "\n".join(lines)


def load_intake(value: str) -> dict:
    p = Path(value)
    raw = p.read_text(encoding="utf-8") if p.is_file() else value
    data = json.loads(raw)
    return data.get("intake", data)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--slug", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--root", default=".", help="repo root (default: cwd)")
    ap.add_argument("--intake", help="JSON file path or inline JSON")
    ap.add_argument("--adr", default="", help="comma-separated ADR titles")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    slug = kebab(args.slug)
    out_dir = Path(args.root).resolve() / "docs" / "architecture" / slug
    doc = out_dir / "ARCHITECTURE.md"
    if doc.exists() and not args.force:
        print(f"error: {doc} exists (use --force to overwrite)", file=sys.stderr)
        return 1
    out_dir.mkdir(parents=True, exist_ok=True)

    text = TEMPLATE.read_text(encoding="utf-8")
    intake = load_intake(args.intake) if args.intake else {}
    types = intake.get("engagement_types") or []

    text = text.replace("# <System / Feature Name>: Architecture Blueprint", f"# {args.title}: Architecture Blueprint", 1)
    text = text.replace("**Date**: <YYYY-MM-DD>", f"**Date**: {dt.date.today().isoformat()}", 1)
    text = text.replace("Draft v<N>", "Draft v1", 1)
    if types:
        text = text.replace("**Engagement**: <TYPES>", f"**Engagement**: {' + '.join(types)}", 1)

    if intake:
        yaml_block = "```yaml\n" + to_yaml({"intake": intake}) + "\n```"
        text = re.sub(r"## 0\. Intake Record\n\n```yaml\n.*?\n```", lambda _: "## 0. Intake Record\n\n" + yaml_block,
                      text, count=1, flags=re.S)

    created = [doc]
    titles = [t.strip() for t in args.adr.split(",") if t.strip()]
    if titles:
        adr_dir = out_dir / "adr"
        adr_dir.mkdir(exist_ok=True)
        index = ["| ADR | Title | Status |", "|---|---|---|"]
        for i, title in enumerate(titles, 1):
            f = adr_dir / f"{i:04d}-{kebab(title)}.md"
            if not f.exists() or args.force:
                f.write_text(
                    f"# ADR-{i:03d}: {title}\n\n- **Status**: Proposed\n- **Date**: {dt.date.today().isoformat()}\n"
                    "- **Context**:\n- **Options considered**:\n  1. \n  2. \n  3. \n- **Decision**:\n"
                    "- **Consequences**:\n  - Positive:\n  - Negative:\n  - Follow-ups:\n", encoding="utf-8")
                created.append(f)
            index.append(f"| [ADR-{i:03d}](adr/{f.name}) | {title} | Proposed |")
        text = re.sub(r"(## 11\. Architecture Decision Records\n)", lambda m: m.group(1) + "\n" + "\n".join(index) + "\n", text, count=1)

    doc.write_text(text, encoding="utf-8")
    for f in created:
        print(f)
    return 0


if __name__ == "__main__":
    sys.exit(main())
