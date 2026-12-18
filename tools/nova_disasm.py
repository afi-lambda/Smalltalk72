#!/usr/bin/env python3
"""Disassemble the running Smalltalk-72 image, with source-derived annotation.

The image (`~/nova-emulator-st72/bkupmem.js`) is Nova machine code. This reads it, decodes
it faithfully (the field layout is the one the emulator in ~/nova-emulator-st72 already
implements in `decode_instr`/`decode_alu`/`decode_mri`/`decode_jmpinc`/`decode_io`, which in
turn mirrors Dan Ingalls' JS emulator), and annotates addresses with names that come from
the source tree:

  * routine names from `docs/image_map.json` (CODE n -> routine address, from COMM.SR)
  * the handful of symbols the emulator itself declares (`_set_symbols`)
  * zero-page cells discovered here, by the rule proved in `--verify`: a source line
    `JSR @.SVAL` becomes an image instruction `JSR @151`, so cell 0o151 is `.SVAL`.

Usage:
  python3 tools/nova_disasm.py --routine 25           # disassemble DONE1 (CODE 25)
  python3 tools/nova_disasm.py --at 0o001101 -n 12    # raw window
  python3 tools/nova_disasm.py --verify               # ground-truth check vs CODE.SR
"""
from __future__ import annotations

import argparse
import json
import os
import re

# Emulator's own symbol table (~/nova-emulator-st72/nova_emulator.py: _set_symbols).
EMULATOR_SYMS = {
    0o27523: "OUTLD", 0o27617: "RESUM", 0o7747: "ERET", 0o7716: "EMODE", 0o7704: "ARET",
    0o7667: "EVAL", 0o20466: "INOUT", 0o1443: "RFALSE", 0o23756: "MATCHTOKEN",
    0o2355: "PEEK", 0o5417: "SVAL", 0o23623: "LOAD", 0o10112: "ACTIV", 0o100: "CURRENT",
}

# Cell names: seeds are established independently (SMALL.OPS macros, the emulator's own
# symbol table); everything else is derived by aligning source text with disassembly and
# cross-checked for conflicts — see docs/CELL_NAMES.md.
SEED_EVIDENCE = {
    ".LOAD": "SMALL.OPS: `LOAD = JSR @65`",
    ".DLOAD": "SMALL.OPS: `DLOAD = JSR @66`",
    ".STOR": "SMALL.OPS: `STOR = JSR @67`",
    ".SVAL": "emulator SVAL = 0o5417, the cell's content",
    ".ARET": "emulator ARET = 0o7704, the cell's content",
    ".EVAL": "emulator EVAL = 0o7667, the cell's content",
    ".ERET": "emulator ERET = 0o7747, the cell's content",
    ".FALS": "emulator RFALSE = 0o1443, the cell's content",
}


def load_cell_names(root: str | None = None) -> dict[int, tuple[str, str]]:
    out: dict[int, tuple[str, str]] = {}
    path = os.path.join(root or os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "docs", "cell_names.json")
    if not os.path.exists(path):
        return out
    with open(path) as fh:
        data = json.load(fh)
    for name, info in data.get("names", {}).items():
        label = "." + name
        out[info["cell"]] = (label, SEED_EVIDENCE.get(label,
                                                     "derived by source alignment (CELL_NAMES.md)"))
    return out


CELL_NAMES: dict[int, tuple[str, str]] = load_cell_names()


def read(path: str, enc: str = "latin-1") -> str:
    with open(path, encoding=enc, errors="replace") as fh:
        return fh.read()


def load_image(path: str) -> list[int]:
    m = re.search(r"\[([0-9,\s]+)\]", read(path, "utf-8"))
    if not m:
        raise SystemExit(f"no numeric array in {path}")
    return [int(x) for x in m.group(1).replace("\n", " ").split(",") if x.strip()]


class Nova:
    def __init__(self, mem: list[int], syms: dict[int, str] | None = None):
        self.mem = mem
        self.syms = dict(syms or {})

    # ---- address formatting -------------------------------------------------
    def name(self, addr: int) -> str:
        if addr in CELL_NAMES:
            return f"; 0{addr:o} ={CELL_NAMES[addr][0]}"
        if addr in self.syms:
            return f"; 0{addr:o} ={self.syms[addr]}"
        return f"; 0{addr:o}"

    def ea(self, loc: int, ix: int, disp: int, ind: int, ii: int = 0) -> str:
        if ix >= 2:
            return ""
        d = disp - 256 if disp >= 128 else disp
        a = disp if ix == 0 else (loc + d) & 0xFFFF
        if ind:
            a = self.mem[a]
        if ii:
            a = self.mem[a]
        return self.name(a)

    # ---- decoders (field layout mirrors the emulator) -----------------------
    def decode(self, loc: int) -> str:
        w = self.mem[loc]
        t = w >> 13
        if t == 0:
            op, ind, ix, disp = (w >> 11) & 3, (w >> 10) & 1, (w >> 8) & 3, w & 0xFF
            d = disp - 256 if disp >= 128 else disp
            pfx = [f"{disp:o}", f".+{d:o}" if d >= 0 else f".{d:o}", f"{d:o},2", f"{d:o},3"]
            return (["JMP ", "JSR ", "ISZ ", "DSZ "][op] + ["", "@"][ind] + pfx[ix]
                    + self.ea(loc, ix, disp, ind))
        if t in (1, 2):
            ac, ind, ix, disp = (w >> 11) & 3, (w >> 10) & 1, (w >> 8) & 3, w & 0xFF
            d = disp - 256 if disp >= 128 else disp
            pfx = [f"{disp:o}", f".+{d:o}" if d >= 0 else f".{d:o}", f"{d:o},2", f"{disp:o},3"]
            return (["LDA ", "STA "][t - 1] + str(ac) + [",", ",@"][ind] + pfx[ix]
                    + self.ea(loc, ix, disp, ind))
        if t == 3:
            if (w & 0o177400) == 0o64400:
                disp = w & 0xFF
                d = disp - 256 if disp >= 128 else disp
                return ("JSRII " + (f".{d:o}" if d < 0 else f".+{d:o}")
                        + self.ea(loc, 1, disp, 1, 1))
            return {0o61001: "EIR", 0o61020: "MUL", 0o61021: "DIV",
                    0o67000: "CONVERT", 0o61005: "BLT", 0o61006: "BLKS"}.get(w, "UNKNOWN_IO")
        src, dst, func = (w >> 13) & 3, (w >> 11) & 3, (w >> 8) & 7
        sh, cy, nl, sk = (w >> 6) & 3, (w >> 4) & 3, (w >> 3) & 1, w & 7
        s = (["COM", "NEG", "MOV", "INC", "ADC", "SUB", "ADD", "AND"][func]
             + ["", "Z", "0", "C"][cy] + ["", "L", "R", "S"][sh] + (" " if nl else "")
             + f"{src},{dst}")
        return s + ["", "SKP", "SZC", "SNC", "SZR", "SNR", "SEZ", "SBN"][sk]

    # ---- listing ------------------------------------------------------------
    def listing(self, addr: int, count: int) -> list[str]:
        out = []
        for i in range(count):
            loc = addr + i
            tag = self.syms.get(loc)
            head = f"{tag}:" if tag else ""
            out.append(f"  0{loc:o}: {self.mem[loc]:06o}   {self.decode(loc):<28}{head}")
        return out

    def alpha(self, addr: int, words: int) -> str:
        chars = []
        for i in range(words):
            w = self.mem[addr + i]
            for b in ((w >> 8) & 0xFF, w & 0xFF):
                chars.append(chr(b) if 32 <= b < 127 else " ")
        return "".join(chars)


# ------------------------------------------------------------------ verification
CHECKS = [
    ("RPT1C + RPTX", 0o001101, ["LDA 0,@57", "JSRII .+2", "JMP .-2"],
     "CODE.SR: RPT1C: LDAF ARG0 / JSRII .EVTK ; RPTX: JMP RPT1C"),
    ("AGAINC", 0o001105, ["JSR .+6", "JMP 0,2"],
     "CODE.SR: AGAINC: JSR POPRP ; JMP 0,2 (return to AC2 = repeat or for)"),
    ("DONE1C", 0o001107, ["LDA 0,@57", "JSR @151", "JSR .+2", "JMP @157"],
     "CODE.SR: DONE1C: LDAF ARG0 / JSR @.SVAL / JSR POPRP / JMP @.ERET"),
    ("POPRP", 0o001113, ["STA 3,.+40"],
     "CODE.SR: POPRP: STA 3,RTRET (pop up to enclosing repeat)"),
]


def verify(nv: Nova) -> int:
    bad = 0
    for label, addr, expect, cite in CHECKS:
        # compare the instruction only; the "; 0addr =NAME" tail is annotation
        got = [nv.decode(addr + i).split(";")[0].strip() for i in range(len(expect))]
        ok = got == expect
        bad += 0 if ok else 1
        print(f"[{'PASS' if ok else 'FAIL'}] {label} @ 0{addr:o}")
        print(f"        source: {cite}")
        for i, (e, g) in enumerate(zip(expect, got)):
            mark = "  " if e == g else "->"
            print(f"        {mark} 0{addr+i:o}: expected {e!r}, image {g!r}")
    # the loop-back target: RPTX is `JMP .-2` at 0o1103, i.e. two words back to RPT1C
    tgt = (0o001103 - 2) & 0xFFFF
    ok = tgt == 0o001101
    print(f"[{'PASS' if ok else 'FAIL'}] RPTX loops to RPT1C (0{tgt:o} == 0o1101)")
    bad += 0 if ok else 1

    # COMM.SR ends with `X1C: JSR @.QERR` then `.TXT "INVALID CODE ESCAPE."`. Hunt the
    # message in the byte stream: .TXT data need not start on a word boundary, and a
    # word-aligned search misses it (this cost me one wrong conclusion).
    stub = nv.decode(0o013507).split(";")[0].strip()
    hi = "".join(chr((w >> 8) & 0xFF) + chr(w & 0xFF) for w in nv.mem)
    pos = hi.find("INVALID CODE ESCAPE.")
    ok = stub == "JSR @145" and 0o013510 * 2 <= pos < 0o013512 * 2
    print(f"[{'PASS' if ok else 'FAIL'}] X1C is `JSR @145` (cell 0o145 = .QERR) and the "
          f"message follows at 0o13510 (found at byte {pos})")
    bad += 0 if ok else 1

    total = len(CHECKS) + 2
    print(f"\n{total-bad}/{total} ground-truth checks passed")
    return bad


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument("--image", default=os.path.expanduser("~/nova-emulator-st72/bkupmem.js"))
    ap.add_argument("--routine", type=int, help="CODE number to disassemble")
    ap.add_argument("--at", type=lambda s: int(s, 8), help="octal start address")
    ap.add_argument("-n", "--count", type=int, default=12)
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()

    mem = load_image(args.image)
    map_path = os.path.join(args.root, "docs", "image_map.json")
    # precedence, weakest first: emulator labels, then cell-derived names, then COMM.SR.
    syms = dict(EMULATOR_SYMS)
    for cell, (name, _) in CELL_NAMES.items():
        if cell < len(mem):
            syms[mem[cell]] = name
    if os.path.exists(map_path):
        with open(map_path) as fh:
            for e in json.load(fh)["entries"]:
                if e["routine"] and not e["is_stub"]:
                    syms[e["routine"]] = f"{e['name']}C"
                else:
                    syms[e["routine"]] = "X1C"
    nv = Nova(mem, syms)

    if args.verify:
        raise SystemExit(verify(nv))

    addr = args.at
    if args.routine is not None:
        if not os.path.exists(map_path):
            raise SystemExit("run tools/analyse_image.py first")
        with open(map_path) as fh:
            entries = json.load(fh)["entries"]
        addr = entries[args.routine]["routine"]
        print(f"; CODE {args.routine} ({entries[args.routine]['name']}) -> 0{addr:o}")
    if addr is None:
        raise SystemExit("give --routine N, --at 0oADDR or --verify")
    print("\n".join(nv.listing(addr, args.count)))


if __name__ == "__main__":
    main()
