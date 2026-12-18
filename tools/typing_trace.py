#!/usr/bin/env python3
"""What the CPU runs when "3+4" is typed, measured on the real emulator.

Types the three characters at the keyboard queue, then the do-it character (ASCII 10, what the
emulator UI sends for a backslash), logs every computed CODE dispatch at the dispatch site
(0o13415, `JMP @0,3`, table base 0o13416), and checks against the sources:

  1. each typed character runs the same short echo cycle
     (EMPT1 -> STRVE -> NUM1 -> NUM1 -> DSPCH -> ATOM1 -> STRVE -> NUM1 -> KYBD);
  2. the do-it character runs one long burst of CODE handlers (counted below) before KYBD
     returns to waiting;
  3. the burst ends, the CPU is back in the TTGETC wait loop;
  4. the result line drawn for "3+4" is bit-identical to the result line drawn for "7",
     while the echoed input line differs.

Usage: python3 tools/typing_trace.py [--verify]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import types
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DISPATCH_PC = 0o13415
CODE_BASE = 0o13416
BITMAP = 0o124200
WAIT = set(range(0o25772, 0o26002)) | set(range(0o26040, 0o26047))
ECHO_CYCLE = ["EMPT1", "STRVE", "NUM1", "NUM1", "DSPCH", "ATOM1", "STRVE", "NUM1", "KYBD"]
SPACING = 120_000


def load_emu(repo: str):
    if "pygame" not in sys.modules:
        class _D:
            def __init__(self, *a, **k): pass
            def __getattr__(self, n): return _D()
            def __call__(self, *a, **k): return _D()
        stub = types.ModuleType("pygame")
        stub.__getattr__ = lambda name: _D  # type: ignore[attr-defined]
        sys.modules["pygame"] = stub
    spec = importlib.util.spec_from_file_location("tt_emu", os.path.join(repo, "nova_emulator.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["tt_emu"] = mod
    spec.loader.exec_module(mod)
    return mod


def run(mod, names: dict[int, str], feed: str, log: bool = False, repo: str = ""):
    emu = mod.NovaEmulator(os.path.join(repo, "bkupmem.js"))
    cell2code = {}
    for i in range(56):
        c = emu.mem[CODE_BASE + i]
        if c:
            cell2code.setdefault(c, i)
    events = []
    fi, nf = 0, SPACING
    for step in range(SPACING * (len(feed) + 1) + 200_000):
        if fi < len(feed) and step >= nf:
            if log:
                events.append((step, "FEED", feed[fi]))
            emu.put_kb(ord(feed[fi]))
            fi += 1
            nf += SPACING
        pc = emu.PC
        w = emu.mem[pc]
        if log and pc == DISPATCH_PC and w == 0o3400:
            code = cell2code.get(emu.get_reg(3), -1)
            events.append((step, "CODE", names.get(code, "?")))
        emu.PC = emu.exec_instr(w)
    return emu, events


def rows(emu):
    return [tuple(emu.mem[BITMAP + y * 32:BITMAP + y * 32 + 32]) for y in range(684)]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=os.path.expanduser("~/nova-emulator-st72"))
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()
    ct = json.load(open(os.path.join(ROOT, "docs", "code_table.json")))
    names = {e["code"]: e["handler"] for e in ct}

    emu, ev = run(load_emu(args.repo), names, "3+4\n", log=True, repo=args.repo)
    checks = []

    # 1. echo cycles
    cycles = []
    for i, (step, kind, ch) in enumerate(ev):
        if kind != "FEED" or ch == "\n":
            continue
        nxt = [e[2] for e in ev[i + 1:i + 30] if e[1] == "CODE"]
        cycles.append(nxt[:len(ECHO_CYCLE)])
    ok1 = bool(cycles) and all(c == ECHO_CYCLE for c in cycles)
    print(f"echo cycle per typed char: {'same for all ' + str(len(cycles)) if ok1 else cycles}")
    print("  " + " -> ".join(ECHO_CYCLE))
    checks.append(("each typed char runs the same echo cycle", ok1))

    # 2. do-it burst
    feeds = [(i, e) for i, e in enumerate(ev) if e[1] == "FEED"]
    i_doit = feeds[-1][0]
    burst, end = [], None
    for e in ev[i_doit + 1:]:
        if e[1] != "CODE":
            continue
        burst.append(e)
        if e[2] == "KYBD":
            end = e[0]
            break
    cnt = Counter(e[2] for e in burst)
    print(f"do-it burst: {len(burst)} CODE dispatches in {end - feeds[-1][1][0]} instructions, "
          f"{len(cnt)} distinct handlers")
    print("  " + ", ".join(f"{k} {v}" for k, v in cnt.most_common()))
    ok2 = (len(set(cnt) & {"NUM1", "STRVE", "ATOM1", "MAT1", "SEQNC", "FPCOD", "DSPCH",
                           "DONE1", "APRET", "RPT1", "RDSCAN", "FOR1", "FET1", "ISNEW",
                           "EMPT1", "NULL"}) >= 12 and cnt["DSPCH"] >= 3)
    checks.append(("do-it runs one long interpretative burst of CODE handlers", ok2))

    # 3. back in the wait loop
    ok3 = emu.PC in WAIT
    print(f"after the burst the CPU is back in the TTGETC wait loop: {ok3} (PC 0o{emu.PC:o})")
    checks.append(("returns to the TTGETC wait loop", ok3))

    # 4. result line equals the result line for "7", echo line differs
    emu7, _ = run(load_emu(args.repo), names, "7\n", log=False, repo=args.repo)
    a, b = rows(emu), rows(emu7)
    diff = [y for y in range(684) if a[y] != b[y]]
    ok4 = bool(diff) and all(520 <= y <= 600 for y in diff) and a[620:] == b[620:]
    print(f"screen diff rows vs typing '7': {min(diff) if diff else None}..{max(diff) if diff else None}"
          f" ({len(diff)} rows); result band (rows 620-683) identical: {a[620:] == b[620:]}")
    checks.append(("result line for 3+4 is identical to the result line for 7", ok4))

    ok = all(v for _, v in checks)
    for name, v in checks:
        print(f"  [{'PASS' if v else 'FAIL'}] {name}")
    print(f"{sum(v for _, v in checks)}/{len(checks)} typing-trace checks passed")
    return 0 if (ok or not args.verify) else 1


if __name__ == "__main__":
    sys.exit(main())
