#!/usr/bin/env python3
"""Extract the Smalltalk-72 CODE dispatch table and cross-map it.

The table lives in `interpreter/COMM.SR` (labels CODE0..CODE0+55, one entry per CODE
number, each entry naming the handler routine). This script reads it, resolves each
handler to the .SR file that defines it, and — when given a Python interpreter repo
with `--python-repo` — resolves the Python primitive whose docstring says it mirrors
that handler ("Mirrors NUM1C in CODE.SR").

Writes docs/CODE_TABLE.md and docs/code_table.json.

Usage:
  python3 tools/code_table.py [--root DIR] [--python-repo ~/smalltalk72-python-nova-interp]
"""
from __future__ import annotations

import argparse
import json
import os
import re
from collections import defaultdict

# "NAME\t;CODE n" — optionally preceded by its own label ("CODE0:\tX1\t;CODE 0")
ENTRY_RE = re.compile(
    r"^\s*(?:[A-Za-z.][A-Za-z0-9._]*:\s*)?([A-Za-z.][A-Za-z0-9._]*)\s*;\s*CODE\s+(\d+)")
LABEL_RE = re.compile(r"^([A-Za-z.][A-Za-z0-9._]*):", re.M)
MIRROR_RE = re.compile(r"Mirrors?\s+([A-Za-z0-9_]+)")
DEF_RE = re.compile(r"^def\s+(\w+)", re.M)


def read(path: str) -> str:
    with open(path, encoding="latin-1") as fh:
        return fh.read()


def label_index(idir: str) -> dict[str, list[str]]:
    idx: dict[str, list[str]] = defaultdict(list)
    for fn in os.listdir(idir):
        if not fn.lower().endswith(".sr"):
            continue
        body = "\n".join(l.split(";")[0] for l in read(os.path.join(idir, fn)).splitlines())
        for m in LABEL_RE.finditer(body):
            idx[m.group(1)].append(fn)
    return idx


def python_mirrors(path: str) -> dict[str, list[str]]:
    """Nova label -> Python functions whose docstring claims to mirror it."""
    out: dict[str, list[str]] = defaultdict(list)
    if not path or not os.path.exists(path):
        return out
    for fn in sorted(os.listdir(path)):
        if not fn.endswith(".py") or fn.startswith("test_"):
            continue
        src = read(os.path.join(path, fn))
        # split into top-level defs, keep the def name with the text that follows it
        spans = [(m.group(1), m.start()) for m in DEF_RE.finditer(src)]
        spans.append(("", len(src)))
        for (name, start), (_, end) in zip(spans, spans[1:]):
            chunk = src[start:end]
            for lab in MIRROR_RE.findall(chunk):
                out[lab].append(f"{fn}:{name}")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument("--python-repo", default=os.path.expanduser("~/smalltalk72-python-nova-interp"))
    args = ap.parse_args()

    idir = os.path.join(args.root, "interpreter")
    docdir = os.path.join(args.root, "docs")
    os.makedirs(docdir, exist_ok=True)

    rows = []
    for line in read(os.path.join(idir, "COMM.SR")).splitlines():
        m = ENTRY_RE.search(line)
        if m:
            handler = m.group(1)
            note = line.split(";CODE", 1)[1]
            note = note.split(None, 1)[1].strip() if len(note.split(None, 1)) > 1 else ""
            rows.append({"code": int(m.group(2)), "handler": handler, "note": note})

    idx = label_index(idir)
    mirrors = python_mirrors(args.python_repo)

    for r in rows:
        owners = idx.get(r["handler"], [])
        r["defined_in"] = sorted(set(owners))
        py = {lab: mirrors.get(lab, []) for lab in [r["handler"], r["handler"] + "C"]}
        r["python"] = sorted({p for v in py.values() for p in v})

    L = ["# Smalltalk-72 CODE dispatch table", "",
         "Source of truth: `interpreter/COMM.SR`, table `CODESC`/`CODE0` — 56 entries,",
         "CODE 0 through CODE 55. Dispatch: `CODESC` steps the PC, reads the CODE number,",
         "bounds-checks against `CMAX`, indexes `CODE0`, and jumps through the entry.",
         "`X1` is the error stub (`INVALID CODE ESCAPE.`).", "",
         "`Defined in` is resolved from the label that the entry names, not from COMM.SR.",
         "`Python` lists functions in `~/smalltalk72-python-nova-interp` whose docstring",
         "states it mirrors that routine (mechanical cross-reference, `--python-repo`).", "",
         "| CODE | Handler | Defined in | Python | Note |",
         "|---:|---|---|---|---|"]
    for r in rows:
        L.append("| {} | `{}` | {} | {} | {} |".format(
            r["code"], r["handler"],
            ", ".join(f"`{x}`" for x in r["defined_in"]) or "—",
            ", ".join(f"`{x}`" for x in r["python"]) or "—",
            r["note"] or ""))
    unmapped = [r["code"] for r in rows if not r["defined_in"]]
    L += ["", f"Handlers without a defining file in this tree: {unmapped or 'none'}"]
    with open(os.path.join(docdir, "CODE_TABLE.md"), "w") as fh:
        fh.write("\n".join(L) + "\n")
    with open(os.path.join(docdir, "code_table.json"), "w") as fh:
        json.dump(rows, fh, indent=1)

    print(f"{len(rows)} CODE entries; "
          f"{sum(1 for r in rows if r['defined_in'])} resolved to a file; "
          f"{sum(1 for r in rows if r['python'])} with a Python mirror")


if __name__ == "__main__":
    main()
