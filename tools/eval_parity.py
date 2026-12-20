#!/usr/bin/env python3
"""Differential check of the model's EVAL/typed-line path against nova_emulator.

For each typed line, boot the real image in nova_emulator, type the characters at
the keyboard queue and the do-it key, capture its 512x684 framebuffer; run the same
keys through the Python model (tools/st72_handlers.py press: put_kb + keyboard_loop
+ compose_screen) and compare the two bitmaps word for word.

Lines probed are the ones the image's keyboard loop accepts as a smalltalk message.
Constructs that cannot be reached from typed keyboard input are NOT claimed as
parity; they stay source-transcribed (listed in docs/EVAL_PARITY.md).

Usage:
    python3 tools/eval_parity.py [--repo ~/nova-emulator-st72] [--verify]
    exit 0 if every probed line matches word for word, 1 otherwise.
"""
from __future__ import annotations

import argparse
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

# PARITY: typed lines whose full screen bitmap matches the emulator word for word.
PARITY = ["3+4", "2*3"]
# DIVERGENT: measured, understood differences (see docs/EVAL_PARITY.md).  These do
# not fail --verify; the tool reports their current diff counts so drift is visible.
DIVERGENT = {
    "7 # 3": "image keyboard path yields 3 for '7 # 3' (the '#' operator is not "
             "reached by typed '#'; model follows CODE.SR TAB1 NUM25A)",
    "4 = 5": "image shows the false object as EMPTY (11 raster rows); model shows "
             "EMPTY with the normal 10-row glyph (DSPCH FalsVal)",
    "0 - 1": "negative result: image lays the '-' sign out differently; value matches",
    "x _ 5": "image treats typed names as a message (binds x = 5) and scrolls its "
             "screen; model binds through EVAL but composes lines statically",
    "x": "same typed-name screen layout difference as 'x _ 5'",
}

RASTER, H = 32, 684
BIT = 0o124200


def model_screen(line: str) -> list[int]:
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    import st72_handlers as Hh
    m = Hh.Interp()
    for ch in line + "\\":
        Hh.press(m, ch)
    return list(m.screen)


def emu_screen(line: str, repo: str) -> list[int]:
    sys.modules.setdefault("pygame", types.ModuleType("pygame"))
    if repo not in sys.path:
        sys.path.insert(0, repo)
    import nova_emulator as ne  # type: ignore[import-not-found]
    emu = ne.NovaEmulator(os.path.join(repo, "bkupmem.js"))

    def run_wait(limit: int = 3000000) -> bool:
        for _ in range(limit):
            emu.PC = emu.exec_instr(emu.mem[emu.PC])
            if emu.PC == 0o26040:
                return True
        return False

    if not run_wait():
        raise RuntimeError("emulator did not reach the keyboard wait loop")
    for ch in line:
        emu.put_kb(ord(ch))
        if not run_wait():
            raise RuntimeError(f"emulator did not return to wait after {ch!r}")
    emu.put_kb(10)
    if not run_wait():
        raise RuntimeError("emulator did not return to wait after do-it")
    return [emu.mem[(BIT + i) & 0x7FFFF] for i in range(H * RASTER)]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=os.path.expanduser("~/nova-emulator-st72"))
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--lines", nargs="*", default=None)
    args = ap.parse_args()

    def compare(line: str) -> int:
        theirs = emu_screen(line, args.repo)
        ours = model_screen(line)
        diff = [(i // RASTER, i % RASTER) for i in range(H * RASTER)
                if ours[i] != theirs[i]]
        print(f"  {line!r}: {len(diff)} differing words"
              + (f" (first row {diff[0][0]} word {diff[0][1]}: "
                 f"model 0o{ours[diff[0][0]*RASTER+diff[0][1]]:o} "
                 f"emu 0o{theirs[diff[0][0]*RASTER+diff[0][1]]:o})" if diff else ""))
        return len(diff)

    if args.lines is not None:
        bad = sum(1 for line in args.lines if compare(line))
        return 0 if bad == 0 else 1
    print("PARITY lines (must match word for word):")
    bad = 0
    for line in PARITY:
        ok = compare(line) == 0
        print(f"  [{'PASS' if ok else 'FAIL'}] {line!r}")
        bad += 0 if ok else 1
    print("DIVERGENT lines (measured differences, documented in docs/EVAL_PARITY.md):")
    for line, why in DIVERGENT.items():
        n = compare(line)
        print(f"  [{'known' if n else 'now matches'}] {line!r}: {n} words — {why}")
    print(f"eval-parity: {len(PARITY) - bad}/{len(PARITY)} parity lines match word for word")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
