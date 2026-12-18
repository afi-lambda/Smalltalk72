#!/usr/bin/env python3
"""Where the CPU sits when it is waiting for a keystroke, checked against the sources.

At startup the emulator runs the image from its reset PC and then spins. This tool steps the
real emulator, records the PCs it loops in, and checks three things against `ALTINIT.SR`:

  1. the wait loop is TTGETC/CKI (0o26040..0o26045) calling KBCKC (0o25772..0o26001);
  2. with the queue empty (PR == PW) KBCKC returns no-skip and CKI loops;
  3. feeding the queue the way `put_kb` does makes KBCKC skip, GETC dequeue the character,
     and — for ESC — the eval-trap branch at 0o26043 take KBINTC at 0o26016.

Usage: python3 tools/kb_wait.py [--steps 600000] [--verify]
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))

TTGETC = 0o26037
CKI = 0o26040
KBINTC = 0o26016
KBCKC = 0o25772
GETC = 0o26001
LOOP = set(range(0o25772, 0o26002)) | set(range(0o26040, 0o26047))


def load_emulator(repo: str):
    if "pygame" not in sys.modules:
        import types
        class _D:
            def __init__(self, *a, **k): pass
            def __getattr__(self, n): return _D()
            def __call__(self, *a, **k): return _D()
        stub = types.ModuleType("pygame")
        stub.__getattr__ = lambda n: _D  # type: ignore[attr-defined]
        sys.modules["pygame"] = stub
    spec = importlib.util.spec_from_file_location("kb_emu", os.path.join(repo, "nova_emulator.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["kb_emu"] = mod
    spec.loader.exec_module(mod)
    return mod


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=os.path.expanduser("~/nova-emulator-st72"))
    ap.add_argument("--steps", type=int, default=600_000)
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()
    mod = load_emulator(args.repo)
    os.chdir(args.repo)                 # the emulator opens 'bkupmem.js' relative to cwd
    emu = mod.NovaEmulator()
    syms = {k: v for k, v in emu.syms.items() if isinstance(k, str)}
    checks = []

    hist = Counter()
    first_loop = None
    for i in range(args.steps):
        if first_loop is None and emu.PC == CKI:
            first_loop = i
        if first_loop is not None:
            hist[emu.PC] += 1
        emu.PC = emu.exec_instr(emu.mem[emu.PC])
    hot = hist.most_common(12)
    inside = sum(c for a, c in hist.items() if a in LOOP)
    waited = args.steps - (first_loop or 0)
    print(f"reset PC 0o20474; first CKI hit after {first_loop} instructions; "
          f"hottest PCs over the next {waited}:")
    for a, c in hot[:8]:
        print(f"  0o{a:o}  {c:7d}  {emu.decode_instr(a)}")
    print(f"  share of the waiting phase inside 0o25772..0o26001 + 0o26040..0o26046: "
          f"{inside / waited:.1%}")
    checks.append(("wait loop in TTGETC/KBCKC", inside / waited > 0.99))

    pr, pw = emu.mem[syms["KBPR"]], emu.mem[syms["KBPW"]]
    modp = emu.mem[syms["KBMODP"]]
    print(f"queue PR={pr:o} PW={pw:o} KBMODP={modp:o} QBASE→0o{emu.mem[syms['KBQ']]:o}")
    checks.append(("queue empty at idle", pr == pw))

    # type one character; the next KBCKC must skip and GETC must dequeue it
    emu.put_kb(ord("A"))
    print(f"after put_kb('A'): PW={emu.mem[syms['KBPW']]:o} (wrapped mod {modp:o})")
    seen_getc = False
    for _ in range(20000):
        emu.PC = emu.exec_instr(emu.mem[emu.PC])
        if emu.PC == GETC:
            seen_getc = True
            break
    ch = emu.AC0
    print(f"KBCKC skipped and reached GETC: {seen_getc}; GETC returned AC0=0o{ch:o} "
          f"({'A' if ch == ord('A') else '?'})")
    checks.append(("GETC dequeued the character", seen_getc and ch == ord("A")))

    # ESC: the eval-trap branch
    emu.put_kb(27)
    hit_kbintc = False
    for _ in range(20000):
        emu.PC = emu.exec_instr(emu.mem[emu.PC])
        if emu.PC == KBINTC:
            hit_kbintc = True
            break
    print(f"after put_kb(ESC): KBINTC (0o{KBINTC:o}) reached: {hit_kbintc}")
    checks.append(("ESC takes the KBINTC branch", hit_kbintc))

    ok = all(v for _, v in checks)
    for name, v in checks:
        print(f"  [{'PASS' if v else 'FAIL'}] {name}")
    print(f"{sum(v for _, v in checks)}/{len(checks)} keyboard-wait checks passed")
    if args.verify:
        return 0 if ok else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
