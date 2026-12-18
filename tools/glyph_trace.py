#!/usr/bin/env python3
"""How typing "3" reaches the framebuffer, checked on the real emulator.

Steps the emulator to the idle wait loop, snapshots the bitmap, feeds '3', records every
CONVERT (word 0o67000) executed by the display routine at 0o13764 and every glyph copy
(STA 0,0,2 at 0o13754) into the character scratch buffer at 0o5662, then checks:

  1. the cursor CONVERT: block 0o5700 (width 16, xh 14), drawn at bitmap row 528 word 1
     (0o165201), glyph rows copied from 0o72403;
  2. the character CONVERT: block 0o5674 (width 8, hd 1, xh 10), drawn at bitmap row 529
     word 2 (0o165242), glyph rows copied from the font at 0o73123;
  3. the 10 font words equal the 10 bitmap words written at row 529..538 word 2;
  4. the character scratch buffer at 0o5662 holds the font glyph words at the CONVERT.

Usage: python3 tools/glyph_trace.py [--verify]
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import sys
import types

BITMAP = 0o124200
NWORDS = 32                     # 512 px / 16 bits per word
CKI = 0o26040
CONVERT_PC = 0o13764
COPY_STA_PC = 0o13754
SCRATCH = 0o5662
FONT_3 = 0o73123
CURSOR_SRC = 0o72403
GLYPH_3 = [0o17400, 0o37400, 0o3000, 0o6000, 0o16000, 0o6000,
           0o3000, 0o103000, 0o147000, 0o76000]


def load_emu(repo: str):
    if "pygame" not in sys.modules:
        class _D:
            def __init__(self, *a, **k): pass
            def __getattr__(self, n): return _D()
            def __call__(self, *a, **k): return _D()
        stub = types.ModuleType("pygame")
        stub.__getattr__ = lambda name: _D  # type: ignore[attr-defined]
        sys.modules["pygame"] = stub
    spec = importlib.util.spec_from_file_location("gt_emu", os.path.join(repo, "nova_emulator.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["gt_emu"] = mod
    spec.loader.exec_module(mod)
    return mod


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=os.path.expanduser("~/nova-emulator-st72"))
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()
    mod = load_emu(args.repo)
    emu = mod.NovaEmulator(os.path.join(args.repo, "bkupmem.js"))
    checks = []

    step = 0
    while step < 200_000:
        pc = emu.PC
        if pc == CKI:
            break
        emu.PC = emu.exec_instr(emu.mem[pc])
        step += 1

    before = list(emu.mem[BITMAP:BITMAP + 684 * NWORDS])
    emu.put_kb(ord("3"))
    convs, copies = [], []
    for i in range(12_000):
        pc = emu.PC
        w = emu.mem[pc]
        if pc == CONVERT_PC:
            ac0, ac2, ac3 = emu.AC0, emu.AC2, emu.AC3
            cb = (ac3 + emu.mem[ac3]) & 0xFFFF
            disp = w & 255
            disp = disp - 256 if disp >= 128 else disp
            cta = (ac2 + disp) & 0xFFFF
            nwrds, dba = emu.mem[cta], emu.mem[cta + 1]
            hwd, hw1 = emu.mem[cb], emu.mem[cb + 1]
            convs.append({
                "ac0": ac0, "ac2": ac2, "ac3": ac3, "block": cb,
                "width": hwd >> 1, "hd": hw1 >> 8, "xh": hw1 & 255,
                "nwrds": nwrds, "dba": dba,
                "dest": (ac0 + nwrds + nwrds * (hw1 >> 8)) & 0xFFFF,
                "row": None, "word": None,
                "rows_before": [emu.mem[cb - (hw1 & 255) + k] for k in range(hw1 & 255)],
            })
        if pc == COPY_STA_PC:
            copies.append((emu.AC2, emu.AC0, emu.AC3))
        emu.PC = emu.exec_instr(w)
    after = list(emu.mem[BITMAP:BITMAP + 684 * NWORDS])

    for c in convs:
        off = c["dest"] - BITMAP
        c["row"], c["word"] = off // NWORDS, off % NWORDS
        print(f"CONVERT at 0o{CONVERT_PC:o}: block 0o{c['block']:o} width {c['width']} "
              f"hd {c['hd']} xh {c['xh']} table 0o{c['ac2']:o} nwrds {c['nwrds']} dba {c['dba']} "
              f"-> row {c['row']} word {c['word']} (0o{c['dest']:o})")

    # 1. cursor
    cur = [c for c in convs if c["block"] == 0o5700]
    ok1 = (len(cur) == 1 and cur[0]["width"] == 16 and cur[0]["xh"] == 14
           and cur[0]["row"] == 528 and cur[0]["word"] == 1)
    checks.append(("cursor CONVERT: block 0o5700, 16x14, row 528 word 1", ok1))

    # 2. character
    ch = [c for c in convs if c["block"] == 0o5674]
    ok2 = (len(ch) == 1 and ch[0]["width"] == 8 and ch[0]["hd"] == 1 and ch[0]["xh"] == 10
           and ch[0]["row"] == 529 and ch[0]["word"] == 2)
    checks.append(("character CONVERT: block 0o5674, 8x10 hd 1, row 529 word 2", ok2))

    # glyph copies: 10 words into SCRATCH from FONT_3
    gcopies = [(dst, val, src) for dst, val, src in copies if src >= FONT_3 and src < FONT_3 + 10]
    ok3 = (len(gcopies) == 10
           and [v for _, v, _ in gcopies] == GLYPH_3
           and [d for d, _, _ in gcopies] == [SCRATCH + k for k in range(10)])
    print(f"glyph copies: {len(gcopies)} words, source 0o{gcopies[0][2]:o}..0o{gcopies[-1][2]:o} "
          f"-> 0o{gcopies[0][0]:o}..0o{gcopies[-1][0]:o}" if gcopies else "glyph copies: none")
    checks.append(("10 font words at 0o73123 copied into scratch 0o5662", ok3))

    cur_copies = [(dst, val, src) for dst, val, src in copies if src >= CURSOR_SRC and src < CURSOR_SRC + 14]
    print(f"cursor copies: {len(cur_copies)} words from 0o{CURSOR_SRC:o}")
    checks.append(("14 cursor words copied from 0o72403", len(cur_copies) == 14))

    # 3. bitmap rows 529..538 word 2 == font glyph
    got = [after[(529 + k) * NWORDS + 2] for k in range(10)]
    print("bitmap rows 529..538 word 2:", " ".join(f"{w:06o}" for w in got))
    print("font at 0o73123          :", " ".join(f"{w:06o}" for w in GLYPH_3))
    checks.append(("bitmap row 529..538 word 2 equals the font glyph", got == GLYPH_3))

    # 4. scratch buffer at CONVERT #2 holds the glyph
    ok5 = bool(ch) and ch[0]["rows_before"] == GLYPH_3
    checks.append(("scratch 0o5662 holds the glyph words at the character CONVERT", ok5))

    changed = [(i // NWORDS, i % NWORDS) for i in range(684 * NWORDS) if before[i] != after[i]]
    rows_3 = sorted({r for r, w in changed if w == 2})
    print(f"bitmap words changed: {len(changed)}; word-2 rows: {rows_3[0]}..{rows_3[-1]}")
    checks.append(("only rows 529..538 change in word 2", rows_3 == list(range(529, 539))))

    ok = all(v for _, v in checks)
    for n, v in checks:
        print(f"  [{'PASS' if v else 'FAIL'}] {n}")
    print(f"{sum(v for _, v in checks)}/{len(checks)} glyph-trace checks passed")
    return 0 if (ok or not args.verify) else 1


if __name__ == "__main__":
    sys.exit(main())
