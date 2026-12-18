#!/usr/bin/env python3
"""Derive zero-page cell names by aligning source text with disassembled code.

A source line `JSR @.PEEK` becomes an image instruction `JSR @143`: the cell number in the
image is the address that the source calls `.PEEK`. So for every routine whose entry
address is known (the 46 the CODE table names) and whose source we have (CODE.SR,
CODE2.SR), the ordered list of `@.NAME` references in the source can be aligned with the
ordered list of zero-page cells in the disassembly. Each aligned pair is one name → cell.

The result is only trustworthy if it is cross-checked, so:

  * a seed table (SMALL.OPS and the emulator's own symbols) fixes the names that are
    established independently;
  * a routine whose alignment contradicts a seed is rejected whole — that is the check
    that catches a routine whose extent ran past its end into a data table;
  * names voted by several routines must agree; disagreement is reported as ambiguous and
    left unnamed rather than guessed.

Writes docs/CELL_NAMES.md and docs/cell_names.json.

Usage: python3 tools/derive_cell_names.py
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("nd", os.path.join(HERE, "nova_disasm.py"))
nd = importlib.util.module_from_spec(spec)      # type: ignore[arg-type]
spec.loader.exec_module(nd)                     # type: ignore[union-attr]

# Independently established: SMALL.OPS macros, and the emulator's symbol table.
SEEDS = {
    "LOAD": (0o65, "SMALL.OPS: `LOAD = JSR @65`; cell holds 0o23623, the emulator's LOAD"),
    "DLOAD": (0o66, "SMALL.OPS: `DLOAD = JSR @66`"),
    "STOR": (0o67, "SMALL.OPS: `STOR = JSR @67`"),
    "SVAL": (0o151, "emulator SVAL = 0o5417 = cell 0o151's content; DONE1C matched"),
    "ARET": (0o155, "emulator ARET = 0o7704 = cell 0o155's content"),
    "EVAL": (0o156, "emulator EVAL = 0o7667 = cell 0o156's content"),
    "ERET": (0o157, "emulator ERET = 0o7747 = cell 0o157's content"),
    "FALS": (0o170, "emulator RFALSE = 0o1443 = cell 0o170's content"),
    "QERR": (0o145, "COMM.SR: `X1C: JSR @.QERR`; image 0o13507 is `JSR @145`, "
                    "cell holds 0o5443"),
}
SRC_FILES = ("CODE.SR", "CODE2.SR")
LDAF = range(0o50, 0o60)


def load_labels(idir: str) -> dict[str, str]:
    labels: dict[str, str] = {}
    for fn in SRC_FILES:
        src = nd.read(os.path.join(idir, fn))
        body = "\n".join(line.split(";")[0] for line in src.splitlines())
        parts = re.split(r"^([A-Z][A-Za-z0-9]*):", body, flags=re.M)
        for i in range(1, len(parts), 2):
            labels.setdefault(parts[i], parts[i + 1])
    return labels


def src_refs(labels: dict[str, str], label: str) -> list[str]:
    return [m.group(1) for m in
            re.finditer(r"@\s*\.([A-Za-z][A-Za-z0-9]*)", labels.get(label, ""))]


def img_refs(nv, mem: list[int], locs) -> list[int]:
    """Page-zero cells referenced indirectly at the given instruction addresses.

    Addresses come from the control-flow walk (`tools/cfg.py`), not from a range guess:
    a range includes other routines and their data tables, which is what made a few
    alignments drift past the end of the routine.
    """
    out = []
    for loc in locs:
        ins = nv.decode(loc).split(";")[0].strip()
        m = re.search(r"@([0-7]+)$", ins)
        if m:
            cell = int(m.group(1), 8)
            if cell < 0o400 and cell not in LDAF:
                out.append(cell)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.dirname(HERE))
    ap.add_argument("--image", default=os.path.expanduser("~/nova-emulator-st72/bkupmem.js"))
    args = ap.parse_args()

    idir = os.path.join(args.root, "interpreter")
    mem = nd.load_image(args.image)
    nv = nd.Nova(mem)
    with open(os.path.join(args.root, "docs", "image_map.json")) as fh:
        entries = [e for e in json.load(fh)["entries"]
                   if e["routine"] and not e["is_stub"]]
    routes = {e["name"] + "C": e["routine"] for e in entries}
    addrs = sorted(routes.values())
    labels = load_labels(idir)

    def extent(a: int) -> int:
        nxt = [x for x in addrs if x > a]
        return nxt[0] if nxt else a + 120

    code_map_path = os.path.join(args.root, "docs", "code_map.json")
    walked: dict[str, list[int]] = {}
    if os.path.exists(code_map_path):
        with open(code_map_path) as fh:
            walked = json.load(fh)["per_routine"]

    # Extent policy. A plain address range includes neighbours; the walked set alone is too
    # small (a computed jump ends the walk mid-routine). So: take the range, but drop the
    # words that demonstrably belong to another routine's walk.
    others: dict[str, set[int]] = {k: set(v) for k, v in walked.items()}
    accepted, rejected = {}, {}
    for label, addr in sorted(routes.items()):
        s = src_refs(labels, label)
        if not s:
            continue
        mine = others.get(label[:-1], set())
        foreign = set().union(*others.values()) - mine if others else set()
        locs = [a for a in range(addr, extent(addr)) if a not in foreign or a in mine]
        img = img_refs(nv, mem, locs)
        if len(s) == len(img):
            pairs = list(zip(s, img))
        elif len(s) < len(img):
            pairs, j = [], 0
            for name in s:                      # order-preserving 1:1 match
                pairs.append((name, img[j]))
                j += 1
        else:
            rejected[label] = f"{len(s)} source refs but only {len(img)} cells in range"
            continue
        clash = [(n, c) for n, c in pairs if n in SEEDS and SEEDS[n][0] != c]
        if clash:
            rejected[label] = "contradicts seed: " + ", ".join(
                f".{n} would be 0o{c:o}, seeded 0o{SEEDS[n][0]:o}" for n, c in clash)
            continue
        accepted[label] = pairs

    votes: dict[str, dict[int, list[str]]] = defaultdict(lambda: defaultdict(list))
    for label, pairs in accepted.items():
        for name, cell in pairs:
            votes[name][cell].append(label)
    for name, (cell, _) in SEEDS.items():
        votes.setdefault(name, {}).setdefault(cell, []).append("(seed)")

    names, ambiguous = {}, {}
    for name, cells in sorted(votes.items()):
        if len(cells) == 1:
            cell, voters = next(iter(cells.items()))
            names[name] = {"cell": cell, "target": mem[cell] if cell < len(mem) else None,
                           "voters": sorted(set(voters))}
        else:
            ambiguous[name] = {c: sorted(v) for c, v in cells.items()}

    L = [
        "# Zero-page cell names derived from the sources",
        "",
        "Generated by `tools/derive_cell_names.py`. Regenerate; do not hand-edit.",
        "",
        "Method: for each routine whose entry address the CODE table fixes (from `COMM.SR`),",
        "the ordered `@.NAME` references in its source text are aligned with the ordered",
        "page-zero cells in its disassembly. A pairing survives only if it does not",
        "contradict an independently established seed (`SMALL.OPS` macros and the emulator's",
        "symbol table), and a name survives only if every routine that votes for it agrees.",
        "",
        f"- routines aligned: **{len(accepted)}** of {len(routes)}",
        f"- names established: **{len(names)}**",
        f"- names left ambiguous (conflicting votes, not published as names): {len(ambiguous)}",
        "",
        "## Names",
        "",
        "| name | cell | points at | voted by |",
        "|---|---|---|---|",
    ]
    for name, info in sorted(names.items(), key=lambda kv: kv[1]["cell"]):
        tgt = f"0o{info['target']:o}" if info["target"] else "—"
        L.append(f"| `.{name}` | 0o{info['cell']:o} | {tgt} | "
                 + ", ".join(f"`{v}`" for v in info["voters"]) + " |")
    L += ["", "## Rejected alignments", "",
          "A routine is rejected whole when its alignment would rename a seeded cell — the",
          "usual cause is a routine whose extent ran past its end into a data table", ""]
    for label, why in sorted(rejected.items()):
        L.append(f"- `{label}`: {why}")
    if ambiguous:
        L += ["", "## Ambiguous names (not published)", ""]
        for name, cells in sorted(ambiguous.items()):
            L.append(f"- `.{name}`: " + ", ".join(f"0o{c:o} ({', '.join(v)})"
                                                 for c, v in cells.items()))
    with open(os.path.join(args.root, "docs", "CELL_NAMES.md"), "w") as fh:
        fh.write("\n".join(L) + "\n")
    with open(os.path.join(args.root, "docs", "cell_names.json"), "w") as fh:
        json.dump({"names": {n: {"cell": i["cell"], "target": i["target"],
                                 "voters": i["voters"]} for n, i in names.items()},
                   "rejected": rejected, "ambiguous": ambiguous}, fh, indent=1)

    print(f"aligned {len(accepted)}/{len(routes)} routines, "
          f"{len(names)} names established, {len(ambiguous)} ambiguous, "
          f"{len(rejected)} routines rejected")


if __name__ == "__main__":
    main()
