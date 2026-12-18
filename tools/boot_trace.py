#!/usr/bin/env python3
"""What runs between reset and the keyboard wait loop, measured on the real emulator.

Steps the emulator from the reset PC to the first fetch of CKI (0o26040, the TTGETC wait loop)
and checks:

  1. the reset stub at 0o20474 ends in JMP @.EVAL (through page-zero cell 0o156 -> 0o7667);
  2. the first keyboard-wait fetch happens at instruction 51,813;
  3. the boot window contains exactly the 20 CODE dispatches recorded in docs/BOOT.md, in order;
  4. the symbol-table routines hit in that window: LOAD 1954, EVAL 75, EMODE 75, MATCHTOKEN 33,
     ERET 20, SVAL 20, ACTIV 27, ARET 2 — and 0o23623 holds MEM.SR's LOADE instruction pattern;
  5. the last CODE dispatch before the wait loop is KYBD (0o2743).

Usage: python3 tools/boot_trace.py [--verify]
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
RESET_PC = 0o20474
CKI = 0o26040
KYBD = 0o2743
DISPATCH_PC = 0o13415
CODE_BASE = 0o13416

BOOT_CODES = ["NUM1", "DSPCH", "NUM1", "DSPCH", "ATOM1", "EMPT1", "ATOM1", "STRVE",
              "NUM1", "NULL", "NUM1", "RPT1", "STRVE", "NUM1", "NUM1", "DSPCH",
              "ATOM1", "STRVE", "NUM1", "KYBD"]
BOOT_SYM_HITS = {"LOAD": 1954, "EVAL": 75, "EMODE": 75, "MATCHTOKEN": 33,
                 "ERET": 20, "SVAL": 20, "ACTIV": 27, "ARET": 2}
LOADE_WORDS = [0o054420, 0o034070, 0o137000, 0o021400, 0o002414]  # STA 3,.+20; LDA 3,70; ADD 1,3; LDA 0,0,3; JMP @.+14


def load_emu(repo: str):
    if "pygame" not in sys.modules:
        class _D:
            def __init__(self, *a, **k): pass
            def __getattr__(self, n): return _D()
            def __call__(self, *a, **k): return _D()
        stub = types.ModuleType("pygame")
        stub.__getattr__ = lambda name: _D  # type: ignore[attr-defined]
        sys.modules["pygame"] = stub
    spec = importlib.util.spec_from_file_location("bt_emu", os.path.join(repo, "nova_emulator.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["bt_emu"] = mod
    spec.loader.exec_module(mod)
    return mod


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=os.path.expanduser("~/nova-emulator-st72"))
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()
    mod = load_emu(args.repo)
    emu = mod.NovaEmulator(os.path.join(args.repo, "bkupmem.js"))
    names = {e["code"]: e["handler"]
             for e in json.load(open(os.path.join(ROOT, "docs", "code_table.json")))}
    syms = {k: v for k, v in emu.syms.items() if isinstance(k, int)}
    c2c = {}
    for i in range(56):
        c = emu.mem[CODE_BASE + i]
        if c:
            c2c.setdefault(c, i)
    checks = []

    # 1. reset stub
    ev = emu.mem[0o156]      # page-zero cell 0o156 holds the address of .EVAL
    jmp_eval = emu.mem[RESET_PC + 6] == 0o002156
    print(f"reset PC 0o{RESET_PC:o}: " + " / ".join(emu.decode_instr(RESET_PC + i).split(";")[0].strip()
                                                     for i in range(7)))
    print(f"cell 0o156 (.EVAL) -> 0o{ev:o}; instruction at reset+6 is JMP @156: {jmp_eval}")
    checks.append(("reset stub ends in JMP @.EVAL (cell 0o156 -> 0o7667)",
                   jmp_eval and ev == 0o7667))

    # 2-5. run to CKI
    codes, hits, step, last_pc = [], Counter(), 0, None
    while step < 200_000:
        pc = emu.PC
        w = emu.mem[pc]
        if pc == DISPATCH_PC and w == 0o3400:
            code = c2c.get(emu.get_reg(3), -1)
            codes.append((step, names.get(code, "?")))
        if pc in syms:
            hits[syms[pc]] += 1
        if pc == CKI:
            break
        emu.PC = emu.exec_instr(w)
        step += 1
    print(f"first CKI fetch at instruction {step}")
    checks.append(("first keyboard-wait fetch at 51,813", step == 51813))

    got = [n for _, n in codes]
    print(f"boot CODE dispatches: {len(codes)}: " + " ".join(got))
    checks.append(("20 boot CODE dispatches in the documented order", got == BOOT_CODES))

    bad = {k: (hits.get(k, 0), v) for k, v in BOOT_SYM_HITS.items() if hits.get(k, 0) != v}
    print("symbol hits: " + ", ".join(f"{k} {hits.get(k, 0)}" for k in BOOT_SYM_HITS))
    checks.append(("symbol-table hit counts match", not bad))

    pat = [emu.mem[0o23623 + i] for i in range(5)]
    print(f"0o23623 words: {' '.join(f'{w:06o}' for w in pat)} "
          f"(MEM.SR LOADE pattern: {' '.join(f'{w:06o}' for w in LOADE_WORDS)})")
    checks.append(("0o23623 holds MEM.SR LOADE", pat == LOADE_WORDS))

    checks.append(("last CODE dispatch before the wait loop is KYBD",
                   bool(codes) and codes[-1][1] == "KYBD" and codes[-1][0] == 51775))

    ok = all(v for _, v in checks)
    for n, v in checks:
        print(f"  [{'PASS' if v else 'FAIL'}] {n}")
    print(f"{sum(v for _, v in checks)}/{len(checks)} boot-trace checks passed")
    return 0 if (ok or not args.verify) else 1


if __name__ == "__main__":
    sys.exit(main())
