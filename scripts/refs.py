#!/usr/bin/env python3
"""Print only the reference sections relevant to this brief, so the full catalogs never
have to be loaded into context.

Usage:
    python scripts/refs.py list
    python scripts/refs.py catalog --shapes payments,integrations [--heavy]
    python scripts/refs.py hosting --target vps,panel --stack django,nextjs [--hybrid]

Shapes:  payments, realtime, tenancy, style, async, collab, integrations, resilience,
         migration, sources        (the matrix format, section K, is always printed)
Targets: vps, aws, gcp, azure, vercel, cloudflare, k8s, onprem, panel, paas
Stacks:  django, nextjs, beam, go, node
--heavy  adds the cautionary cases (Segment, Prime Video) even if 'style' wasn't requested.
         Use it whenever the brief proposes microservices, Kubernetes, Kafka or event sourcing.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# Windows: a piped stdout uses the ANSI code page (cp1252), which cannot encode the
# symbols these scripts print (× ≈ → § ✅). Agents read the output as UTF-8.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

REF_DIR = Path(__file__).resolve().parent.parent / "references"

CATALOG_SHAPES = {
    "payments": "A.", "realtime": "B.", "tenancy": "C.", "style": "D.", "async": "E.",
    "collab": "F.", "integrations": "G.", "resilience": "H.", "migration": "I.", "sources": "J.",
}
HOSTING_TARGETS = {
    "vps": "1.", "aws": "2.", "gcp": "3.", "azure": "4.", "vercel": "5.", "cloudflare": "6.",
    "k8s": "7.", "kubernetes": "7.", "onprem": "8.", "panel": "9.", "cpanel": "9.", "paas": "9.",
    "coolify": "9.",
}
STACKS = {"django": "Python / Django", "nextjs": "TypeScript / Next.js", "beam": "Erlang / Elixir",
          "elixir": "Erlang / Elixir", "erlang": "Erlang / Elixir", "go": "Go", "node": "Node.js"}


def sections(text: str, level: int = 2) -> list[tuple[str, str]]:
    marker = "#" * level + " "
    parts, title, buf = [], None, []
    for line in text.splitlines():
        if line.startswith(marker) and not line.startswith(marker + "#"):
            if title is not None:
                parts.append((title, "\n".join(buf).strip()))
            title, buf = line[len(marker):].strip(), [line]
        elif title is not None:
            buf.append(line)
    if title is not None:
        parts.append((title, "\n".join(buf).strip()))
    return parts


def pick(parts, prefix):
    return [body for title, body in parts if title.startswith(prefix)]


def split_csv(v):
    return [x.strip().lower() for x in (v or "").split(",") if x.strip()]


def cmd_catalog(args) -> int:
    text = (REF_DIR / "reference-architectures.md").read_text(encoding="utf-8-sig")
    parts = sections(text, 2)
    shapes = split_csv(args.shapes)
    bad = [s for s in shapes if s not in CATALOG_SHAPES]
    if bad:
        print(f"unknown shape(s): {', '.join(bad)}. Valid: {', '.join(CATALOG_SHAPES)}", file=sys.stderr)
        return 2
    out = ["> Catalog excerpts. Verify numbers before citing; attribute the year.\n"]
    for s in shapes:
        out += pick(parts, CATALOG_SHAPES[s])
    if args.heavy and "style" not in shapes:
        d = pick(parts, "D.")
        if d:
            for title, body in sections(d[0], 3):
                if title.startswith(("Segment", "Amazon Prime Video")):
                    out.append(body)
    out += pick(parts, "K.")
    print("\n\n".join(out))
    return 0


def cmd_hosting(args) -> int:
    text = (REF_DIR / "hosting-profiles.md").read_text(encoding="utf-8-sig")
    parts = sections(text, 2)
    out = ["> Platform limits change; anything marked [VERIFY] must be checked against current vendor docs.\n"]
    seen = set()
    for t in split_csv(args.target):
        prefix = HOSTING_TARGETS.get(t)
        if not prefix:
            print(f"unknown target: {t}. Valid: {', '.join(sorted(set(HOSTING_TARGETS)))}", file=sys.stderr)
            return 2
        if prefix not in seen:
            out += pick(parts, prefix)
            seen.add(prefix)
    stacks = split_csv(args.stack)
    if stacks:
        stack_sec = next((b for t, b in parts if "Stack profiles" in t), "")
        subs = sections(stack_sec, 3)
        for s in stacks:
            label = STACKS.get(s)
            if not label:
                print(f"unknown stack: {s}. Valid: {', '.join(STACKS)}", file=sys.stderr)
                return 2
            out += [b for t, b in subs if t.startswith(label)]
    if args.hybrid:
        out += [b for t, b in parts if "Hybrid" in t]
    print("\n\n".join(out))
    return 0


def cmd_list(_args) -> int:
    for fname in ("reference-architectures.md", "hosting-profiles.md"):
        text = (REF_DIR / fname).read_text(encoding="utf-8-sig")
        print(f"## {fname}")
        for title, body in sections(text, 2):
            subs = [t for t, _ in sections(body, 3)]
            print(f"- {title}" + (f"  [{'; '.join(subs)}]" if subs else ""))
        print()
    print("Shapes:", ", ".join(CATALOG_SHAPES))
    print("Targets:", ", ".join(sorted(set(HOSTING_TARGETS))))
    print("Stacks:", ", ".join(STACKS))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    c = sub.add_parser("catalog")
    c.add_argument("--shapes", required=True)
    c.add_argument("--heavy", action="store_true")
    h = sub.add_parser("hosting")
    h.add_argument("--target", required=True)
    h.add_argument("--stack", default="")
    h.add_argument("--hybrid", action="store_true")
    args = ap.parse_args()
    return {"list": cmd_list, "catalog": cmd_catalog, "hosting": cmd_hosting}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
