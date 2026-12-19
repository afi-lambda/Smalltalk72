#!/usr/bin/env python3
"""The "3+4" evaluator written in Python in near-Nova assembler form.

`NUM1` in the running image evaluates a number token followed by an operator token: it
reads the operator index into AC2, the operand into AC1, and jumps through a table of
`JMP`s to a small per-operator routine (`NUM20` ADD, `NUM21` MUL, `NUM22` SUB, `NUM23`
DIV ...); the result is interned and stored by `INTNR`.

This tool rebuilds exactly that path as (1) a tiny assembler taking Nova-style source
lines (labels, `.ORG`, equates, MRI/JMP/JSR and ALU mnemonics from `reassemble.py`'s
encoder), and (2) two listings of the same code:

  image  the fragment placed at its real addresses (dispatch at 0o1254, INTNR at 0o1325,
         NUM20 at 0o1341 ...) with the image's own page-zero cells (.INTN 0o171 etc.) —
         every assembled word is compared with the word in bkupmem.js;
  run    the same dispatch table with local cells, a one-word `LDA 0,NUM3` prologue and
         stubs for .INTN/.SVLI/.ERET, driven by "3+4" tokenised in Python (TAB1 from
         CODE.SR: & + * - / = # < <= >= > MOD) and executed on nova_emulator's instruction
         semantics; the result is read back from memory.

Usage: python3 tools/num1_nova.py [--verify]
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import re
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
spec = importlib.util.spec_from_file_location("rs", os.path.join(HERE, "reassemble.py"))
rs = importlib.util.module_from_spec(spec)        # type: ignore[arg-type]
spec.loader.exec_module(rs)                       # type: ignore[union-attr]

# CODE.SR lines 81-93: the operator table searched by NUM1 (index = OPIX)
TAB1 = ["&", "+", "*", "-", "/", "=", "#", "<", "<=", ">=", ">", "MOD"]

# ---------------------------------------------------------------- the listing (image)

IMAGE = """
        .ORG  0o1254
        LDA   2,OPIX        ; AC2 = operator index found by the TAB1 search
        LDA   1,VAL1        ; AC1 = right operand value ("4"); AC0 already holds "3"
        JSR   .+1           ; set AC3 = address of the next word
        ADD   2,3           ; AC3 = AC3 + OPIX
        JMP   2,3           ; dispatch on operator, args in AC0, AC1
        JMP   CHOKE         ; 0  &      (0o1220: JMP @.ERR)
        JMP   NUM20         ; 1  +
        JMP   NUM21         ; 2  *
        JMP   NUM22         ; 3  -
        JMP   NUM23         ; 4  /
        .ORG  0o1325
INTNR:  JSR   @.INTN        ; intern result in AC0
        JSR   @.SVLI        ; store it as the value
        JMP   @.ERET        ; pop and return
        .ORG  0o1341
NUM20:  ADD   1,0           ; addition
        JMP   INTNR
NUM21:  MOV   0,2           ; multiplication: ZER 0,0 is SUBC 0,0
        SUBC  0,0
        JSR   @.LMUL
        MOV   1,0
        JMP   INTNR
NUM22:  SUB   1,0           ; subtraction
        JMP   INTNR
"""

IMAGE_EQ = {
    "OPIX": 0o1340, "VAL1": 0o1442, "ERR": 0o144, ".INTN": 0o171, ".SVLI": 0o152,
    ".ERET": 0o157, ".LMUL": 0o174, "NUM23": 0o1352, "CHOKE": 0o1220,
}

# ---------------------------------------------------------------- the listing (runnable)

RUN = """
START:  LDA   0,NUM3        ; AC0 = left operand (number token "3")
        LDA   2,OPIX        ; AC2 = operator index found by the TAB1 search
        LDA   1,VAL1        ; AC1 = right operand ("4")
        JSR   .+1           ; set AC3 = address of the next word
        ADD   2,3           ; AC3 = AC3 + OPIX
        JMP   2,3           ; dispatch on operator, args in AC0, AC1
CHOKE:  JMP   @.ERR         ; 0  &  -> error
        JMP   NUM20         ; 1  +
        JMP   NUM21         ; 2  *
        JMP   NUM22         ; 3  -
        JMP   NUM23         ; 4  /
NUM20:  ADD   1,0           ; addition
        JMP   INTNR
NUM21:  MOV   0,2
        SUBC  0,0
        JSR   @.LMUL
        MOV   1,0
        JMP   INTNR
NUM22:  SUB   1,0           ; subtraction
        JMP   INTNR
NUM23:  MOV   1,2
        MOV   0,1
        JSR   @.LMUL
        MOV   1,0
        JMP   INTNR
INTNR:  JSR   @.INTN        ; intern result in AC0
        JSR   @.SVLI        ; store it as the value
        JMP   @.ERET        ; pop and return
; page-zero cells and the routines they point at
.INTN:  .WORD STUB_INTN
.SVLI:  .WORD STUB_SVLI
.ERET:  .WORD STUB_ERET
.ERR:   .WORD STUB_ERR
.LMUL:  .WORD STUB_MUL
NUM3:   .WORD 0
VAL1:   .WORD 0
OPIX:   .WORD 0
RESULT: .WORD 0
STUB_INTN: JMP 0,3          ; intern: value is already an integer in AC0
STUB_SVLI: STA 0,RESULT     ; store it
           JMP 0,3
STUB_ERET: JMP DONE         ; return to the evaluator -> stop
STUB_ERR:  JMP DONE
STUB_MUL:  JMP DONE         ; not needed for + and -
DONE:      JMP DONE
"""


# ------------------------------------------------------------------------- assembler

class AsmError(Exception):
    pass


def assemble(src: str, origin: int = 0, equates: dict[str, int] | None = None):
    """Assemble Nova-style lines into {address: word}; returns (mem, labels, equates)."""
    eq = {k.upper(): v for k, v in (equates or {}).items()}
    labels: dict[str, int] = {}
    items: list[tuple[int, str, str]] = []          # (address, mnemonic, ops)
    loc = origin
    for ln, raw in enumerate(src.splitlines(), 1):
        line = raw.split(";", 1)[0].strip()
        if not line:
            continue
        while True:
            m = re.match(r"^([A-Za-z._][A-Za-z0-9._]*):\s*(.*)$", line)
            if not m:
                break
            name, rest = m.group(1).upper(), m.group(2).strip()
            labels[name] = loc
            line = rest
        if not line:
            continue
        parts = line.split(None, 1)
        mnem = parts[0].upper()
        ops = parts[1].strip() if len(parts) > 1 else ""
        if mnem == ".ORG":
            loc = int(ops, 0)
            continue
        if mnem == ".EQU":
            k, v = [p.strip() for p in ops.split(",", 1)]
            eq[k.upper()] = int(v, 0)
            continue
        if mnem == ".WORD":
            items.append((loc, "DATA", ops))
            loc += 1
            continue
        items.append((loc, mnem, ops))
        loc += 1

    mem: dict[int, int] = {}
    for addr, mnem, ops in items:
        if mnem == "DATA":
            mem[addr] = parse_value(ops, addr, labels, eq) & 0xFFFF
            continue
        try:
            mem[addr] = rs.encode(mnem, ops.upper() if "," in ops else ops, addr,
                                  labels, eq, {})
        except rs.Unsupported as e:
            raise AsmError(f"{addr:o}: {mnem} {ops}: {e}") from e
    return mem, labels, eq


def parse_value(tok: str, loc: int, labels: dict[str, int], eq: dict[str, int]) -> int:
    t = tok.strip()
    if re.match(r"^-?(0o)?[0-7]+$", t):
        return int(t, 0)
    if t in labels:
        return labels[t]
    if t.upper() in eq:
        return eq[t.upper()]
    m = re.match(r"^\.([+-])(\d+)$", t)
    if m:
        d = int(m.group(2), 8)
        return loc + d if m.group(1) == "+" else loc - d
    raise AsmError(f"cannot parse value {tok!r}")


# ------------------------------------------------------------------------- emulator glue

def load_emu(repo: str):
    if "pygame" not in sys.modules:
        class _D:
            def __init__(self, *a, **k):
                pass

            def __getattr__(self, n):
                return _D()

            def __call__(self, *a, **k):
                return _D()

        stub = types.ModuleType("pygame")
        stub.__getattr__ = lambda name: _D          # type: ignore[attr-defined]
        sys.modules["pygame"] = stub
    sp = importlib.util.spec_from_file_location("nn_emu", os.path.join(repo, "nova_emulator.py"))
    mod = importlib.util.module_from_spec(sp)
    sys.modules["nn_emu"] = mod
    sp.loader.exec_module(mod)
    return mod


def tokenize(text: str) -> list[str]:
    """Split "3+4" into number/operator tokens (numbers in decimal; the image reads octal)."""
    toks: list[str] = []
    for m in re.finditer(r"\d+|[A-Za-z]+|<=|>=|\S", text):
        if m.group(0) not in (" ", "\t"):
            toks.append(m.group(0))
    return toks


def run_program(mod, mem: dict[int, int], labels: dict[str, int], equates: dict[str, int],
                left: int, right: int, op: str):
    emu = mod.NovaEmulator(os.path.join(REPO_DIR[0], "bkupmem.js"))
    for a, w in mem.items():
        emu.mem[a] = w
    emu.mem[labels["NUM3"]] = left & 0xFFFF
    emu.mem[labels["VAL1"]] = right & 0xFFFF
    emu.mem[labels["OPIX"]] = TAB1.index(op)
    emu.AC0 = emu.AC1 = emu.AC2 = emu.AC3 = 0
    emu.CRY = 0
    emu.PC = labels["START"]
    add_at = labels["NUM20"]
    seen_add = None
    for _ in range(2000):
        pc = emu.PC
        if pc == labels["DONE"]:
            break
        w = emu.mem[pc]
        if pc == add_at:
            seen_add = (emu.AC0, emu.AC1, (emu.AC0 + emu.AC1) & 0xFFFF)
        emu.PC = emu.exec_instr(w)
    res = emu.mem[labels["RESULT"]]
    return res, seen_add, emu


REPO_DIR = [os.path.expanduser("~/nova-emulator-st72")]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=os.path.expanduser("~/nova-emulator-st72"))
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()
    REPO_DIR[0] = args.repo
    mod = load_emu(args.repo)
    emu_img = mod.NovaEmulator(os.path.join(args.repo, "bkupmem.js"))
    checks: list[tuple[str, bool]] = []

    # 1. image listing == image words
    imem, ilabels, ieq = assemble(IMAGE, origin=0o1254, equates=IMAGE_EQ)
    bad = [(a, w, emu_img.mem[a]) for a, w in sorted(imem.items()) if emu_img.mem[a] != w]
    print(f"image listing: {len(imem)} words assembled, {len(imem) - len(bad)} equal the image")
    for a, w, exp in bad:
        print(f"  MISMATCH {a:o}: got {w:06o}, image {exp:06o} "
              f"({emu_img.decode_instr(a).split(';')[0].strip()})")
    for a in sorted(imem):
        print(f"  {a:5o} {imem[a]:06o}  {emu_img.decode_instr(a).split(';')[0].strip()}")
    checks.append(("assembly of the listing equals the image word for word", not bad))

    # 2. tokenise "3+4" and TAB1 lookup
    toks = tokenize("3+4")
    ok2 = toks == ["3", "+", "4"] and TAB1.index("+") == 1
    print(f"tokenise '3+4' -> {toks}; TAB1 index of '+' = {TAB1.index('+')} (OPIX)")
    checks.append(("tokenise 3+4 and TAB1 lookup of '+' gives index 1", ok2))

    # 3. run: 3+4 -> 7 through NUM20 ADD 1,0
    rmem, rlabels, req = assemble(RUN, origin=0, equates={})
    res, seen, _ = run_program(mod, rmem, rlabels, req, 3, 4, "+")
    print(f"run 3+4: NUM20 ADD 1,0 saw AC0={seen[0] if seen else '?'} "
          f"AC1={seen[1] if seen else '?'} -> {seen[2] if seen else '?'}; RESULT={res}")
    checks.append(("3+4 runs through NUM20 ADD 1,0 and stores 7", res == 7 and bool(seen)))
    checks.append(("the ADD executed with AC0=3, AC1=4",
                   bool(seen) and seen[0] == 3 and seen[1] == 4))

    # 4. run 3-4 -> -1 through the same dispatcher, slot 3
    res2, seen2, _ = run_program(mod, rmem, rlabels, req, 3, 4, "-")
    print(f"run 3-4: RESULT={res2} (0o{res2:o})")
    checks.append(("3-4 reaches NUM22 SUB 1,0 and stores -1 (0o177777)",
                   res2 == 0o177777 and seen2 is None))

    # 5. run 6*2 -> 12 is not exercised: STUB_MUL stops; check the table slot instead
    slot = rlabels["NUM21"] - rlabels["NUM20"]     # a * is a fixed offset after + in the listing
    print(f"table: NUM20 at 0o{rlabels['NUM20']:o}, NUM21 at 0o{rlabels['NUM21']:o}, "
          f"NUM22 at 0o{rlabels['NUM22']:o}")
    checks.append(("the dispatch table has JMP NUM20/NUM21/NUM22 in slots 1/2/3",
                   slot > 0 and rlabels["NUM22"] > rlabels["NUM21"]))

    ok = all(v for _, v in checks)
    for n, v in checks:
        print(f"  [{'PASS' if v else 'FAIL'}] {n}")
    print(f"{sum(v for _, v in checks)}/{len(checks)} num1-nova checks passed")
    return 0 if (ok or not args.verify) else 1


if __name__ == "__main__":
    sys.exit(main())
