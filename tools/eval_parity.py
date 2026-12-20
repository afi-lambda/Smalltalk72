#!/usr/bin/env python3
"""Differential check of the model's EVAL/typed-line path against nova_emulator.

For each typed line, boot the real image in nova_emulator, type the characters at
the keyboard queue and the do-it key, capture its 512x684 framebuffer; run the same
keys through the Python model (st72.session.press: put_kb + keyboard_loop
+ display composition) and compare the two bitmaps word for word.

The model side is headless and imports no pygame: `model_screen` reads the display's
framebuffer through its observation accessor.  `nova_emulator` itself imports pygame
for its own window class; that dependency is explicit here and no `sys.modules` stub
is installed, so an accidental UI import in the model would be visible.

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

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

# PARITY: typed lines whose full screen bitmap matches the emulator word for word.
PARITY = ["3+4", "2*3", "7*7", "4 = 4", "4 = 5", "0 - 1", "0 - 12", "7 # 3",
          ':"x _ 5', "4 < 5", "7 mod 3", "1 / 0", "9 mod 0", "x _ 5", "x",
          "1.5", "1.5 + 2", "4.0", "0.5 * 4", "1.5 < 2.5", "10.0 / 4",
          "1.0 / 3", "0.1 + 0.2", "1.5 < 1.4", "1.5 + 2 + 3", "2.5 * 2",
          "2.75 fpart", "2.75 ipart", "1.5 ipart + 1"]
# PARITY_SESSIONS: several typed lines in one boot (line advance and the 12-slot
# scroll window: banner is slot 0, rows 514..681 in 14-row slots).
PARITY_SESSIONS = [
    ["3+4", "2*3"],
    ["3+4", "2*3", "7*7", "4 = 4", "0 - 1", "5+5"],          # 6 entries: scroll 2 lines
    ["3+4", "2*3", "7*7", "4 = 4", "0 - 1", "5+5", "1+2", "6*7"],  # 8 entries: scroll 6
    ["x _ 5", "4+5"],                                        # error frame continues
    ["x", "6*7"],                                            # error frame + result
    ["x _ 5", "4+5", "2*3"],                                 # two lines inside the frame
]
# DIVERGENT: measured, understood differences (see docs/EVAL_PARITY.md).  These do
# not fail --verify; the tool reports their current diff counts so drift is visible.
DIVERGENT: dict[str, str] = {}   # all measured single-line divergences are now closed

RASTER, H = 32, 684
BIT = 0o124200


def model_screen(line: str | list[str]) -> list[int]:
    import st72_handlers as Hh
    lines = [line] if isinstance(line, str) else list(line)
    m = Hh.Interp()
    for ln in lines:
        for ch in ln + "\\":
            Hh.press(m, ch)
    return list(m.display.framebuffer())


def emu_screen(line: str | list[str], repo: str) -> list[int]:
    # The emulator's own front end imports pygame; do that explicitly.  The model side
    # above never does, and this runs in the same fresh process on purpose.
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    if repo not in sys.path:
        sys.path.insert(0, repo)
    import nova_emulator as ne  # type: ignore[import-not-found]
    emu = ne.NovaEmulator(os.path.join(repo, "bkupmem.js"))
    lines = [line] if isinstance(line, str) else list(line)

    def run_wait(limit: int = 3000000) -> bool:
        for _ in range(limit):
            emu.PC = emu.exec_instr(emu.mem[emu.PC])
            if emu.PC == 0o26040:
                return True
        return False

    if not run_wait():
        raise RuntimeError("emulator did not reach the keyboard wait loop")
    for ln in lines:
        for ch in ln:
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

    def compare(line) -> int:
        theirs = emu_screen(line, args.repo)
        ours = model_screen(line)
        diff = [(i // RASTER, i % RASTER) for i in range(H * RASTER)
                if ours[i] != theirs[i]]
        label = repr(line) if isinstance(line, str) else f"session {line!r}"
        print(f"  {label}: {len(diff)} differing words"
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
    print("PARITY sessions (several lines in one boot, must match word for word):")
    for sess in PARITY_SESSIONS:
        ok = compare(sess) == 0
        print(f"  [{'PASS' if ok else 'FAIL'}] session {sess!r}")
        bad += 0 if ok else 1
    print("DIVERGENT lines (measured differences, documented in docs/EVAL_PARITY.md):")
    for line, why in DIVERGENT.items():
        n = compare(line)
        print(f"  [{'known' if n else 'now matches'}] {line!r}: {n} words — {why}")
    total = len(PARITY) + len(PARITY_SESSIONS)
    print(f"eval-parity: {total - bad}/{total} parity cases match word for word "
          f"({len(PARITY)} lines + {len(PARITY_SESSIONS)} sessions)")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
