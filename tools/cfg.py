#!/usr/bin/env python3
"""Recursive-descent control-flow walk over the image: which words are code, which are data.

Why this exists: `derive_cell_names.py` needs each routine's true extent. Bounding a routine
by "the next known entry address" is wrong, because that window also contains other
routines and their data tables — which is why a few alignments drifted past their end.

The walk is skip-aware, which matters on this machine: `SNN 0,0` is a skip, so control can
leave at loc+1 *or* loc+2, and a walk that ignores skips never reaches the second half of a
routine (that is how `NUM1C`'s `TAB1` would be misread as code).

Indirect jumps go through page-zero cells (`JMP @156`), and those cells hold real addresses,
so they are resolved rather than given up on. A cell holding zero is reported, not guessed:
that is exactly how CODE 43 turns out to be unlinked.

Writes docs/CFG.md and docs/code_map.json.

Usage: python3 tools/cfg.py [--image PATH] [--verify]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("nd", os.path.join(HERE, "nova_disasm.py"))
nd = importlib.util.module_from_spec(spec)      # type: ignore[arg-type]
spec.loader.exec_module(nd)                     # type: ignore[union-attr]

CODE_LO, CODE_HI = 0o1000, 0o037000     # where this build's code lives
MAX_ROUTINE = 400                       # words; a guard against wandering into garbage


def successors(mem: list[int], loc: int) -> tuple[list[int], list[int], str]:
    """Return (fall-through successors, call targets, note) for the instruction at loc."""
    w = mem[loc]
    t = w >> 13
    nxt = (loc + 1) & 0xFFFF
    if t == 0:
        op, ind, ix, disp = (w >> 11) & 3, (w >> 10) & 1, (w >> 8) & 3, w & 0xFF
        d = disp - 256 if disp >= 128 else disp
        if ix >= 2:
            # AC-indexed jump: the address is computed at run time (a dispatch table).
            # Recursive descent cannot follow it, so record the hole instead of guessing.
            if op == 1:
                return [nxt], [], f"0{loc:o}: JSR through AC{ix} (computed)"
            return [], [], f"0{loc:o}: JMP through AC{ix} (computed dispatch — walk stops)"
        target = disp if ix == 0 else (loc + d) & 0xFFFF
        if ind:
            if target < 0o400:
                resolved = mem[target]
                if resolved == 0:
                    return [], [], f"indirect through 0{target:o} which is zero"
                target = resolved
            else:
                return [], [], f"indirect through 0{target:o} (not page zero)"
        if op == 1:                                  # JSR: call, continuation follows
            return [nxt], [target], ""
        if op in (2, 3):                             # ISZ / DSZ: increments and may skip
            return [nxt, (nxt + 1) & 0xFFFF], [], ""
        return [target], [], ""                      # JMP
    if t in (1, 2):                                  # LDA / STA
        return [nxt], [], ""
    if t == 3:                                       # I/O, including JSRII
        if (w & 0o177400) == 0o64400:
            return [nxt], [], ""                     # JSRII: treat as opaque call
        return [nxt], [], ""
    sk = w & 7                                      # ALU: skip control moves PC by 2
    return ([nxt, (nxt + 1) & 0xFFFF] if sk else [nxt]), [], ""


def walk(mem: list[int], entry: int, entries: set[int]) -> tuple[set[int], list[str]]:
    """Reachable words from one entry, not following calls out and not following tail calls."""
    seen: set[int] = set()
    notes: list[str] = []
    work = [entry]
    while work and len(seen) < MAX_ROUTINE:
        loc = work.pop()
        if loc in seen or not (CODE_LO <= loc < CODE_HI) or loc >= len(mem):
            continue
        seen.add(loc)
        succ, calls, note = successors(mem, loc)
        if note:
            notes.append(f"0{loc:o}: {note}")
        for c in calls:
            if not (CODE_LO <= c < CODE_HI):
                notes.append(f"0{loc:o}: call target 0{c:o} outside code")
        for s in succ:
            if s in entries and s != entry:      # tail call into another routine
                continue
            if s not in seen:
                work.append(s)
    return seen, notes


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.dirname(HERE))
    ap.add_argument("--image", default=os.path.expanduser("~/nova-emulator-st72/bkupmem.js"))
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()

    mem = nd.load_image(args.image)
    with open(os.path.join(args.root, "docs", "image_map.json")) as fh:
        entries = [e for e in json.load(fh)["entries"] if e["routine"] and not e["is_stub"]]
    names = {e["routine"]: e["name"] for e in entries}
    entry_addrs = set(names) | {mem[c] for c in range(0o400) if CODE_LO <= mem[c] < CODE_HI}

    per_routine, notes_all = {}, []
    all_reach: set[int] = set()
    for addr, name in sorted(names.items()):
        reach, notes = walk(mem, addr, entry_addrs)
        per_routine[name] = sorted(reach)
        all_reach |= reach
        notes_all += notes

    # data islands: unreachable runs inside the code window
    islands, cur = [], None
    for loc in range(CODE_LO, CODE_HI):
        if loc not in all_reach:
            cur = cur or [loc, loc]
            cur[1] = loc
        elif cur:
            islands.append(tuple(cur))
            cur = None
    if cur:
        islands.append(tuple(cur))
    big = [i for i in islands if i[1] - i[0] + 1 >= 16]
    big.sort(key=lambda r: -(r[1] - r[0]))

    # ---- verification: data we can name independently must be classified data ----
    checks = [
        ("the 'enclosing repeat' message is data, not code", 0o1141),
        ("the 'INVALID CODE ESCAPE.' message is data", 0o13510),
        ("TAB1, the operator table after NUM1C, is data", 0o1163),
    ]
    results = [(label, addr not in all_reach) for label, addr in checks]
    entries_ok = all(addr in all_reach for addr in names)

    L = ["# Code map: recursive-descent reachability",
         "", "Generated by `tools/cfg.py`. Regenerate; do not hand-edit.", "",
         f"- words reached by direct descent: **{len(all_reach)}** in the window "
         f"0{CODE_LO:o}–0{CODE_HI:o}",
         f"- every CODE entry is reachable from its own entry: "
         f"**{'yes' if entries_ok else 'NO'}**",
         "", "## Read this before trusting the numbers", "",
         "The complement of the walked set is **not** automatically data. A computed jump —",
         "`JMP @0,2`, the AC-indexed dispatch this system uses for CODE and display escapes —",
         "cannot be followed by recursive descent, so everything behind it is unwalked even",
         "though it is code. What the walk *does* establish is positive: the words it reached",
         "are instructions, and the three checks below are places independently known to be",
         "data, which it correctly leaves out.", "",
         f"- computed jumps that stop a walk: **{sum(1 for n in set(notes_all) if 'computed' in n)}**",
         f"- unwalked runs of 16+ words: **{len(big)}**",
         "", "## Confirmed data inside the unwalked region", "",
         "| words | range | what it is |", "|---:|---|---|"]
    known = {0o1141: "the `enclosing repeat` message", 0o13510: "`INVALID CODE ESCAPE.`",
             0o1163: "`TAB1`, NUM1C's operator table"}
    for lo, hi in big[:12]:
        what = next((v for a, v in known.items() if lo <= a <= hi), "")
        L.append(f"| {hi - lo + 1} | 0{lo:o}–0{hi:o} | {what} |")
    L += ["", "## Unresolved indirects", "",
          "Jumps through a page-zero cell that holds zero — the routine is not linked in this",
          "build. These are the honest holes, not decoding failures:", ""]
    seen_notes = sorted(set(notes_all))
    for n in seen_notes[:25]:
        L.append(f"- {n}")
    with open(os.path.join(args.root, "docs", "CFG.md"), "w") as fh:
        fh.write("\n".join(L) + "\n")
    with open(os.path.join(args.root, "docs", "code_map.json"), "w") as fh:
        json.dump({"per_routine": per_routine, "reachable": sorted(all_reach),
                   "islands": big, "notes": seen_notes}, fh, indent=1)

    print(f"walked {len(all_reach)} words as code; {len(big)} data islands >= 16 words; "
          f"all CODE entries reachable: {entries_ok}")
    for label, ok in results:
        print(f"[{'PASS' if ok else 'FAIL'}] {label}")
    if args.verify and not (all(ok for _, ok in results) and entries_ok):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
