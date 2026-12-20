#!/usr/bin/env python3
"""Compare the Python front-end's screen bitmap with nova_emulator's framebuffer.

Boots the real emulator to the keyboard wait loop, types "3+4" and the do-it key,
and compares its 512x684 framebuffer (nova memory at 0o124200) word for word with
the bitmap the Python CODE-handler model itself composes
(display.compose -> the display framebuffer) for the same key sequence, reached through
tools/st72_pygame.py ModelDisplay.press().

Usage:
    python3 tools/display_parity.py [--repo ~/nova-emulator-st72]
    exit 0 if the two bitmaps are identical word for word, 1 otherwise.
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=os.path.expanduser("~/nova-emulator-st72"))
    args = ap.parse_args()

    # our front-end bitmap for the sequence "3+4" + do-it
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    import st72_pygame as P
    d = P.ModelDisplay(headless=True)
    for ch in "3+4\\":
        d.press(ch)
    ours = d.bitmap.words

    # real emulator framebuffer for the same key sequence (its front end imports pygame;
    # no sys.modules stub: the model side above never imported it)
    if args.repo not in sys.path:
        sys.path.insert(0, args.repo)
    import nova_emulator as ne  # type: ignore[import-not-found]
    emu = ne.NovaEmulator(os.path.join(args.repo, "bkupmem.js"))

    def run_wait(limit: int = 400000) -> bool:
        emu.PC = emu.exec_instr(emu.mem[emu.PC])
        for _ in range(limit):
            pc = emu.PC
            if pc == 0o26040:
                return True
            emu.PC = emu.exec_instr(emu.mem[pc])
        return False

    if not run_wait():
        print("emulator did not reach the keyboard wait loop")
        return 1
    for ch in "3+4":
        emu.put_kb(ord(ch))
        run_wait()
    emu.put_kb(10)
    run_wait()

    RASTER, H = 32, 684
    BIT = 0o124200
    theirs = [emu.mem[(BIT + i) & 0x7FFFF] for i in range(H * RASTER)]
    diff = [(i // RASTER, i % RASTER) for i in range(H * RASTER) if ours[i] != theirs[i]]
    print(f"screen parity after '3+4' + do-it: {len(diff)} differing words "
          f"of {H * RASTER}")
    for y, wx in diff[:10]:
        print(f"  row {y} word {wx}: ours 0o{ours[y * RASTER + wx]:o} "
              f"emulator 0o{theirs[y * RASTER + wx]:o}")
    ok = not diff
    print(f"[{'PASS' if ok else 'FAIL'}] st72_pygame bitmap equals nova_emulator framebuffer")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
