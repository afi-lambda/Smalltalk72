#!/usr/bin/env python3
"""Recovery closure for the display include's last unresolved external names.

`tools/make_draft_symms.py` left 7 of the 25 display-editor externals unresolved.
This tool closes them with evidence read from the running image (`bkupmem.js`) and
the surviving sources: 5 get a value with provenance, 2 get an explicit negative
disposition (no anchor exists in this image).

What each value is and why it is believed:

  CLEAR    = 0o6747  ALTINIT.SR defines `.CLR: CLEAR`; the ZREL cell `.CLR` is the
                     word at 0o25713 (found from the disassembly of JUNTAC: the
                     `JSRII .CLR` at 0o25621 targets 0o14124 through it).  It holds
                     0o6747, and mem[0o6747] = 0o14124 = CLEARC, the first routine
                     of CLEAR.SR (source: `CLEAR: CLEARC`, disasm 0o14124 `STA 3,..`).
  MUL      = 0o174   ALTINIT.SR `.MUL: DOMUL`; cell 0o174 holds 0o26317, which is
                     `MUL ; JMP 0,3` (words 0o61020, 0o1400 = DOMUL), and the aligned
                     `JSR @.MUL` in CLEAR.SR INDEXC (0o14420) encodes operand 0o174.
  SMF      = 0o4520  SSCAN.SR line 433 `smf:` (exported as `.SMF: SMF`); the aligned
                     SSCAN.SR walk binds local label smf = 0o4520, whose first word
                     0o4520 = `STA 3,.+2` matches `smf: sta 3,smfra`.
  SCLAS    = 0o5470  PAGE0.SR declares `SCLAS: 5470`; page-zero cell 0o115 holds
                     0o5470; DSPCH.SR line 155 passes SCLAS inline after
                     `JSR @.ISIT`, and the aligned site at 0o15547 is the word 0o115.
  MEMBITS  = 0o30342 cell 0o70 holds 0o30342; VMEM access is mem[MEMBITS + v]
                     (tools/extract_font.py proves it: V(0o41224) = 0o400 starts the
                     glyph offset table that reproduces the image's glyph rows).

Still unresolved (closed as negative dispositions, not values):

  FONT     - declared in the lost FONT.SR / PAGE0.SR; no word in the image equals the
             font-table base 0o41224, so the pointer cell cannot be anchored here.
             The font DATA is recovered separately (VMEM 0o41224 -> tools/st72_font.py).
  DWIDE    - display-configuration constant declared in surviving PAGE0.SR
             (`.DWIDE: DWIDE+1000`); no instruction operand in the image anchors it.

Usage:
    python3 tools/recovery_closure.py --write    # write docs/review/RECOVERY_CLOSURE.md
    python3 tools/recovery_closure.py --verify   # re-check evidence + doc is in sync
"""
from __future__ import annotations

import argparse
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_IMAGE = os.path.expanduser("~/nova-emulator-st72/bkupmem.js")

# name -> (value, provenance text used in RECOVERY_CLOSURE.md and the draft include)
CLOSURE = {
    "CLEAR": (0o6747, "ALTINIT.SR .CLR cell 0o25713 -> 0o6747 -> mem = 0o14124 = CLEARC"),
    "MEMBITS": (0o30342, "cell 0o70 = 0o30342; VMEM access mem[MEMBITS+v] (extract_font)"),
    "MUL": (0o174, "cell 0o174 = 0o26317 = DOMUL (MUL; JMP 0,3); JSR @.MUL at 0o14420"),
    "SCLAS": (0o5470, "PAGE0.SR declares 5470; page-zero cell 0o115 = 0o5470; DSPCH 0o15547"),
    "SMF": (0o4520, "SSCAN.SR `smf:` aligned at 0o4520 (STA 3,.+2); .SMF: SMF"),
}

UNRESOLVED = {
    "FONT": "no word in the image equals the font table base 0o41224; the pointer cell "
            "is not anchored (font DATA recovered at VMEM 0o41224 by tools/extract_font.py)",
    "DWIDE": "display-configuration constant declared in surviving PAGE0.SR "
             "(`.DWIDE: DWIDE+1000`); no image operand anchors it",
}


def load_mem(path: str) -> list[int]:
    with open(path) as fh:
        txt = fh.read()
    i = txt.index("[")
    j = txt.rindex("]") + 1
    return json.loads(txt[i:j])


def _read(root: str, rel: str) -> str:
    with open(os.path.join(root, rel)) as fh:
        return fh.read()


def checks(mem: list[int], root: str) -> list[tuple[str, bool, str]]:
    """(label, passed, detail): one evidence check per claim."""
    out: list[tuple[str, bool, str]] = []
    # CLEAR
    clear_ok = (mem[0o25713] == 0o6747 and mem[0o6747] == 0o14124
                and (mem[0o14124] >> 13) == 2 and ((mem[0o14124] >> 11) & 3) == 3
                and ".CLR:\tCLEAR" in _read(root, "interpreter/ALTINIT.SR")
                and "CLEAR:\tCLEARC" in _read(root, "interpreter/CLEAR.SR"))
    out.append(("CLEAR = 0o6747 (ALTINIT .CLR cell -> vector word -> CLEARC, a STA 3)",
                clear_ok, f"cell 0o25713={oct(mem[0o25713])}, "
                f"mem[0o6747]={oct(mem[0o6747])}, mem[0o14124]={oct(mem[0o14124])}"))
    # MUL
    mul_ok = (mem[0o174] == 0o26317 and mem[0o26317] == 0o61020
              and mem[0o26320] == 0o1400 and mem[0o14420] == 0o006174
              and ".MUL:\tDOMUL" in _read(root, "interpreter/ALTINIT.SR")
              and "JSR @.MUL" in _read(root, "interpreter/CLEAR.SR"))
    out.append(("MUL = 0o174 (cell -> DOMUL MUL/JMP 0,3; CLEAR.SR JSR @.MUL operand)",
                mul_ok, f"mem[0o174]={oct(mem[0o174])}, mem[0o26317]={oct(mem[0o26317])}, "
                f"mem[0o26320]={oct(mem[0o26320])}, mem[0o14420]={oct(mem[0o14420])}"))
    # SMF
    smf_ok = (mem[0o4520] == 0o054402 and ((mem[0o4521] >> 13) == 0)
              and "smf:" in _read(root, "interpreter/SSCAN.SR")
              and "sta 3,smfra" in _read(root, "interpreter/SSCAN.SR")
              and ".SMF:\tSMF" in _read(root, "interpreter/SSCAN.SR"))
    out.append(("SMF = 0o4520 (SSCAN smf: starts STA 3,.+2; .SMF: SMF export)",
                smf_ok, f"mem[0o4520]={oct(mem[0o4520])}, mem[0o4521]={oct(mem[0o4521])}"))
    # SCLAS
    sclas_ok = (mem[0o115] == 0o5470 and mem[0o15547] == 0o115
                and mem[0o15546] == 0o006153
                and "SCLAS:\t5470" in _read(root, "interpreter/PAGE0.SR")
                and "SCLAS" in _read(root, "interpreter/DSPCH.SR"))
    out.append(("SCLAS = 0o5470 (PAGE0 declaration, cell 0o115, DSPCH inline 0o15547)",
                sclas_ok, f"mem[0o115]={oct(mem[0o115])}, mem[0o15547]={oct(mem[0o15547])}"))
    # MEMBITS
    mb = mem[0o70]
    membits_ok = (mb == 0o30342 and mem[(mb + 0o41224) & 0xFFFF] == 0o400)
    out.append(("MEMBITS = 0o30342 (cell 0o70; VMEM[v] = mem[MEMBITS+v], font offset table)",
                membits_ok, f"mem[0o70]={oct(mb)}, V(0o41224)="
                f"{oct(mem[(mb + 0o41224) & 0xFFFF])}"))
    # negatives
    font_none = not any(w == 0o41224 for w in mem)
    out.append(("FONT: no word equals 0o41224 (pointer cannot be anchored)", font_none,
                "search over all 65536 words"))
    dwide_src = ".DWIDE:\tDWIDE+1000" in _read(root, "interpreter/PAGE0.SR")
    out.append(("DWIDE: declared only in PAGE0.SR (.DWIDE: DWIDE+1000)", dwide_src,
                "surviving source declaration present"))
    return out


def render(mem: list[int], root: str) -> str:
    cs = checks(mem, root)
    lines = [
        "# Recovery closure: the display include's last 7 external names",
        "",
        "Generated by `tools/recovery_closure.py`. Regenerate; do not hand-edit.",
        "",
        "`docs/review/DISPOSITION.md` left 7 of the 25 display-editor externals without a",
        "value. This closes them: 5 recovered with provenance, 2 closed as negative",
        "dispositions. Values are for this image build.",
        "",
        "| name | outcome | value | evidence |",
        "|---|---|---|---|",
    ]
    for name in sorted(CLOSURE):
        val, prov = CLOSURE[name]
        lines.append(f"| `{name}` | recovered (closure evidence) | 0o{val:o} | {prov} |")
    for name in sorted(UNRESOLVED):
        lines.append(f"| `{name}` | not recovered (closed) | — | {UNRESOLVED[name]} |")
    lines += ["", "## Evidence checks", ""]
    for label, ok, detail in cs:
        lines.append(f"- [{'x' if ok else ' '}] {label} — {detail}")
    n_ok = sum(1 for _, ok, _ in cs if ok)
    lines += ["", f"- checks passing: **{n_ok}** of {len(cs)}",
              "", "## Reproduce", "",
              "```bash",
              "python3 tools/recovery_closure.py --verify",
              "python3 tools/make_draft_symms.py      # draft + ledger now carry the 5 values",
              "```", ""]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=ROOT)
    ap.add_argument("--image", default=DEFAULT_IMAGE)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()
    mem = load_mem(args.image)
    cs = checks(mem, args.root)
    doc = render(mem, args.root)
    out = os.path.join(args.root, "docs", "review", "RECOVERY_CLOSURE.md")
    if args.write:
        with open(out, "w") as fh:
            fh.write(doc)
        print(f"wrote {out}")
    ok = all(v for _, v, _ in cs)
    if args.verify:
        if not ok:
            for label, v, detail in cs:
                if not v:
                    print(f"FAIL: {label} — {detail}")
        if os.path.exists(out):
            with open(out) as fh:
                if fh.read() != doc:
                    print("FAIL: docs/review/RECOVERY_CLOSURE.md is stale; run --write")
                    ok = False
        else:
            print("FAIL: docs/review/RECOVERY_CLOSURE.md missing; run --write")
            ok = False
        print(f"recovery-closure checks: {sum(1 for _, v, _ in cs if v)}/{len(cs)}; "
              f"{'PASS' if ok else 'FAIL'}")
        return 0 if ok else 1
    if not args.write:
        print(doc)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
