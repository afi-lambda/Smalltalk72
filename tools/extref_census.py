#!/usr/bin/env python3
"""Census of external-reference sites in the display-editor sources.

The denominator the review asked for: every place one of the 22 display files asks for a value
it does not define itself, counted after macro expansion, so the include's sufficiency can be
stated as verified sites over all sites instead of as a count of recovered names.

Counting rules (from the round-3 advice):

  * one site per external-symbol occurrence in a value-requiring expression: an instruction
    operand, a data initializer, or an assembly-time expression;
  * an expanded macro use counts at each invocation; a comment, an unused macro body and a
    bare declaration do not;
  * a reference inside an equate counts once, at its defining expression;
  * unresolved names and files whose walks were rejected stay in the denominator;
  * a file's own labels are not external references.

Writes docs/EXTERNAL_SITES.md and docs/external_sites.json.

Usage: python3 tools/extref_census.py [--write]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("als", os.path.join(HERE, "align_source.py"))
als = importlib.util.module_from_spec(spec)      # type: ignore[arg-type]
spec.loader.exec_module(als)                     # type: ignore[union-attr]

REG = re.compile(r"^(AC)?[0-3]$")
SKIPWORDS = {"SKP", "SZC", "SNC", "SZR", "SNR", "SEZ", "SBN"}


def external_tokens(mnem: str, ops: str, macros: dict[str, str]) -> list[tuple[str, str]]:
    """Symbols an instruction line asks a value for. Returns (name, operand-text)."""
    out: list[tuple[str, str]] = []
    if mnem in macros:                      # the macro's expansion is fixed; its argument is not
        for tok in re.split(r"[\s,]+", ops.strip()):
            if tok and not tok.isdigit() and tok.upper() not in SKIPWORDS:
                out.append((tok, ops.strip()))
        return out
    if not ops.strip():
        return out
    parts = [p.strip() for p in ops.split(",") if p.strip()]
    # ALU lines: registers only — a non-register token here would be a skip name
    if als.ALU_RE.match(mnem):
        return []
    for i, p in enumerate(parts):
        if mnem in als.MRI and i == 0:
            continue                       # the AC field
        if REG.match(p):
            continue
        toks = re.findall(r"[.@]?[A-Za-z][A-Za-z0-9_.]*", p)
        for t in toks:
            out.append((t.lstrip("@"), p))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.dirname(HERE))
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    root = args.root
    idir = os.path.join(root, "interpreter")
    inv = json.load(open(os.path.join(root, "docs", "sources_inventory.json")))
    bindings_doc = json.load(open(os.path.join(root, "docs", "bindings.json")))
    bound = {r["symbol"].lstrip(".").upper(): r for r in bindings_doc["bindings"]}
    files_meta = bindings_doc["files"]          # per-file dict, keyed by file name
    small_ops = open(os.path.join(idir, "SMALL.OPS"), encoding="latin-1").read()

    disp_files = sorted(f["file"] for f in inv["files"] if f["group"] == "display-editor")
    sites = []
    for fn in disp_files:
        path = os.path.join(idir, fn)
        if not os.path.exists(path):
            continue
        text = open(path, encoding="latin-1").read()
        macros = als.parse_macros(small_ops, text)
        items = als.parse_source(text, macros)
        local = {it["label"] for it in items if it.get("label")}
        local_u = {l.lstrip(".").upper() for l in local}
        for it in items:
            if it["kind"] not in ("instr", "data"):
                continue
            found: list[tuple[str, str]] = []
            if it["kind"] == "instr":
                found = external_tokens(it["mnem"], it["ops"], macros)
            else:
                val = (it.get("value") or "").strip()
                for t in re.findall(r"[.@]?[A-Za-z][A-Za-z0-9_.]*", val):
                    found.append((t.lstrip("@"), val))
            for name, ctx in found:
                u = name.lstrip(".").upper()
                if u in local_u or not u or u in SKIPWORDS:
                    continue
                sites.append({"file": fn, "line": it["line"], "name": name,
                              "name_u": u, "context": ctx,
                              "bound": u in bound,
                              "value": bound[u]["value"] if u in bound else None,
                              "cross": bound[u]["cross"] if u in bound else None,
                              "walk": files_meta.get(fn, {}).get("aligned", None)})

    by_name: dict[str, list[dict]] = {}
    for s in sites:
        by_name.setdefault(s["name_u"], []).append(s)
    total = len(sites)
    verified = sum(1 for s in sites if s["bound"])
    print(f"{len(disp_files)} display-editor files, {total} external-reference sites, "
          f"{verified} with a recovered binding, {len(by_name)} distinct names")

    if args.write:
        L = ["# External-reference sites in the display-editor sources",
             "", "Generated by `tools/extref_census.py`. Regenerate; do not hand-edit.", "",
             "One site per external-symbol occurrence in a value-requiring expression, after",
             "macro expansion; comments, unused macro bodies and bare declarations excluded.",
             "Files whose alignment walk was rejected stay in the denominator.",
             "", f"- files: **{len(disp_files)}**",
             f"- external-reference sites: **{total}**",
             f"- sites whose symbol has a recovered binding: **{verified}**",
             f"- distinct external names: **{len(by_name)}**",
             "", "## By name", "",
             "| name | sites | files | binding | value |", "|---|---:|---|---|---|"]
        for u in sorted(by_name):
            rows = by_name[u]
            fam = sorted({r["file"] for r in rows})
            b = bound.get(u)
            L.append(f"| `{u}` | {len(rows)} | {', '.join(fam)} | "
                     + (f"bound {'cross' if b['cross'] else 'single'}" if b else "**not bound**")
                     + " | " + (f"0o{b['value']:o}" if b else "—") + " |")
        L += ["", "## Sites, by name then file", "",
              "| name | file | line | context | bound |", "|---|---|---:|---|---|"]
        for s in sorted(sites, key=lambda s: (s["name_u"], s["file"], s["line"])):
            L.append(f"| `{s['name']}` | {s['file']} | {s['line']} | `{s['context'][:48]}` | "
                     f"{'yes' if s['bound'] else 'no'} |")
        with open(os.path.join(root, "docs", "EXTERNAL_SITES.md"), "w") as fh:
            fh.write("\n".join(L) + "\n")
        with open(os.path.join(root, "docs", "external_sites.json"), "w") as fh:
            json.dump({"sites": sites, "by_name": {k: len(v) for k, v in sorted(by_name.items())},
                       "total": total}, fh, indent=1)
        print("wrote docs/EXTERNAL_SITES.md, docs/external_sites.json")


if __name__ == "__main__":
    main()
