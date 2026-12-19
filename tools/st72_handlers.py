#!/usr/bin/env python3
"""Smalltalk-72 CODE handlers as Python functions — one function per Nova routine.

The CODE table (docs/code_table.json, 56 entries, dispatch `JMP @0,3` at 0o13415) is the
kernel's built-in message handler table. This module gives every slot a Python function
with the handler's own name (`NUM1`, `STRVE`, `MAT1`, ...), so the dispatch can be read as
Python and the routines implemented so far can run.

Each implemented function is a transliteration of its Nova routine: same name, same
registers (AC0..AC3 via `Interp.a0..a3`), same helpers (`.INTN`, `.SVLI`, `.ERET`),
docstring citing code number, entry address, source file and the Nova lines it follows.

Status: the numeric path reached by "3+4" is implemented and exercised —
  NUM1 (number class, operator table TAB1 and the jump table), NUM20 ADD, NUM21 MUL
  (MUL instruction), NUM22 SUB, NUM23 DIV (signed), INTNR (.INTN / .SVLI / .ERET),
  RSELFC (return self) and CHOKE (slot 0).
The other entries are registered as functions that raise NotImplementedError, keeping the
table complete and each name inspectable.

Usage:
    python3 tools/st72_handlers.py              # table of the 56 slots
    python3 tools/st72_handlers.py --verify     # 6 checks; exit 1 on failure
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from types import FunctionType
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# CODE.SR lines 81-93: the operator table searched by NUM1 (index = OPIX)
TAB1 = ["&", "+", "*", "-", "/", "=", "#", "<", "<=", ">=", ">", "MOD"]


class ST72Error(Exception):
    """Kernel error (the image's .ERR path)."""


class Interp:
    """Working state of the kernel while a handler runs: the four ACs, the value cell and
    the text being read (the message stream in the real machine)."""

    __slots__ = ("a0", "a1", "a2", "a3", "value", "src", "pos", "out", "trace")

    def __init__(self, src: str = "") -> None:
        self.a0 = self.a1 = self.a2 = self.a3 = 0
        self.value: int | None = None
        self.src = src
        self.pos = 0
        self.out: list[str] = []
        self.trace: list[str] = []


# --------------------------------------------------------------------- read helpers
def _next_token(m: Interp) -> str:
    """JSR @.AMPC — pick up the next token from the message text."""
    while m.pos < len(m.src) and m.src[m.pos].isspace():
        m.pos += 1
    if m.pos >= len(m.src):
        return ""
    mm = re.match(r"\d+|[A-Za-z]+|<=|>=|\S", m.src[m.pos:])
    assert mm is not None
    tok = mm.group(0)
    m.pos += len(tok)
    return tok


def _peek_token(m: Interp) -> str:
    """LDA 0,.QPER ; JSR @.PEEK — look at the next token without consuming it."""
    save = m.pos
    t = _next_token(m)
    m.pos = save
    return t


def _s16(v: int) -> int:
    v &= 0xFFFF
    return v - 0x10000 if v & 0x8000 else v


# ------------------------------------------------------- primitive stubs (the . cells)
def INTN(v: int) -> int:
    """JSR @.INTN (cell 0o171 -> 0o5565): intern the integer in AC0."""
    return v & 0xFFFF


def SVLI(m: Interp) -> None:
    """JSR @.SVLI (cell 0o152 -> 0o5432): store AC0 as the value."""
    m.value = m.a0


def ERET(m: Interp):
    """JMP @.ERET (cell 0o157 -> 0o7747): pop and return to the evaluator."""
    m.trace.append("ERET")
    return m.value


# --------------------------------------------------------------------- handlers
def NUM1(m: Interp):
    """CODE 4, entry 0o1154 — CODE.SR `NUM1C`: the NUMBER class.

    Nova (CODE.SR 71-180): read the number token, peek the token after it, look that
    token up in TAB1 (`JSR @.INDX`); if it is not an operator return self (`RSELFC`,
    i.e. the number is the value); else store the index in OPIX (AC2), fetch the operand
    into VAL1 (AC1) and dispatch through the jump table:
        JSR .+1 / ADD 2,3 / JMP 2,3   ->   OPS[OPIX]
    """
    m.trace.append("NUM1")
    tok = _next_token(m)
    if not tok.isdigit():
        raise ST72Error(f"NUM1: not a number token: {tok!r}")
    m.a0 = int(tok)                     # the number token -> integer object
    op = _peek_token(m)                 # LDA 0,.QPER ; JSR @.PEEK
    if op not in TAB1:                  # JSR @.INDX
        return RSELFC(m)                # not an operator: return the number
    m.a2 = TAB1.index(op)               # STA 2,OPIX
    _next_token(m)                      # consume the operator
    operand = _next_token(m)
    if not operand.isdigit():
        raise ST72Error(f"NUM1: operand is not a number: {operand!r}")
    m.a1 = int(operand)                 # VAL1 -> AC1
    return OPS[m.a2](m)                 # LDA 1,VAL1 ; JSR .+1 ; ADD 2,3 ; JMP 2,3


def CHOKE(m: Interp):
    """CODE.SR `CHOKE` (0o1220) — `JMP @.ERR`: slot 0 of the operator jump table."""
    raise ST72Error("CHOKE: jump to .ERR")


def NUM20(m: Interp):
    """CODE.SR `NUM20` (0o1341) — ADDITION: `ADD 1,0 ; JMP INTNR`."""
    m.trace.append("NUM20")
    m.a0 = (m.a0 + m.a1) & 0xFFFF
    return INTNR(m)


def NUM21(m: Interp):
    """CODE.SR `NUM21` (0o1343) — MULTIPLICATION:
       MOV 0,2 ; ZER 0,0 (SUBC 0,0) ; JSR @.MUL ; MOV 1,0 ; JMP INTNR
       MUL leaves the low product in AC1, so MOV 1,0 returns it."""
    m.trace.append("NUM21")
    m.a2 = m.a0
    m.a0 = 0
    m.a1 = (m.a1 * m.a2) & 0xFFFF
    m.a0 = m.a1
    return INTNR(m)


def NUM22(m: Interp):
    """CODE.SR `NUM22` (0o1350) — SUBTRACTION: `SUB 1,0 ; JMP INTNR`."""
    m.trace.append("NUM22")
    m.a0 = (m.a0 - m.a1) & 0xFFFF
    return INTNR(m)


def NUM23(m: Interp):
    """CODE.SR `NUM23` (0o1352) — DIVISION: sign in SIGN, magnitude division `JSR @.DIV`,
       then `LDA 1,SIGN ; SN 1,1 ; NEG 0,0 ; JMP INTNR` (quotient with sign of result)."""
    m.trace.append("NUM23")
    a, b = _s16(m.a0), _s16(m.a1)
    if b == 0:
        raise ST72Error("NUM23: divide by zero")
    q = abs(a) // abs(b)
    if (a < 0) != (b < 0):
        q = -q
    m.a0 = q & 0xFFFF
    return INTNR(m)


def INTNR(m: Interp):
    """CODE.SR `INTNR` (0o1325) — `JSR @.INTN ; JSR @.SVLI ; JMP @.ERET`."""
    m.trace.append("INTNR")
    m.a0 = INTN(m.a0)
    SVLI(m)
    return ERET(m)


def RSELFC(m: Interp):
    """CODE.SR `RSELFC` (0o1335) — `LDAF INST ; JSR @.SVAL ; JMP @.ERET`: return self."""
    m.trace.append("RSELFC")
    m.value = m.a0
    return ERET(m)


def _not_yet(name: str, note: str) -> FunctionType:
    def handler(m: Interp):
        raise NotImplementedError(f"{name}: not transliterated yet ({note})")
    handler.__name__ = name
    handler.__qualname__ = name
    handler.__doc__ = f"CODE.SR/CODE2.SR `{name}` — not transliterated yet ({note})."
    return handler


# the operator jump table: slot 0..11 = TAB1 index (image 0o1261 + i)
OPS = [
    CHOKE,
    NUM20,                                   # 1 +
    NUM21,                                   # 2 *
    NUM22,                                   # 3 -
    NUM23,                                   # 4 /
    _not_yet("NUM25", "= comparison"),
    _not_yet("NUM25A", "# comparison"),
    _not_yet("NUM24", "< comparison"),
    _not_yet("NUM24A", "<= comparison"),
    _not_yet("NUM26A", ">= comparison"),
    _not_yet("NUM26", "> comparison"),
    _not_yet("NUM27", "MOD"),
]


# ------------------------------------------------------- registry of the 56 slots
def _load_table() -> list[dict]:
    with open(os.path.join(ROOT, "docs", "code_table.json")) as f:
        return json.load(f)


def build_registry() -> dict[int, FunctionType]:
    """code -> function, one per CODE slot, named after the handler."""
    implemented = {"NUM1": NUM1}
    reg: dict[int, FunctionType] = {}
    for e in _load_table():
        code, name = e["code"], e["handler"]
        if name in implemented:
            reg[code] = implemented[name]
        else:
            src = ", ".join(e.get("defined_in") or []) or "?"
            reg[code] = _not_yet(name, src)
    return reg


HANDLERS = build_registry()


def dispatch(code: int, m: Interp) -> Any:
    """The `JMP @0,3` of the image: run the handler registered for CODE `code`."""
    fn = HANDLERS.get(code)
    if fn is None:
        raise ST72Error(f"invalid CODE escape {code}")
    return fn(m)


def eval_number(text: str):
    """NUM1 path for a numeric expression: returns (value, Interp)."""
    m = Interp(text)
    val = NUM1(m)
    return val, m


# --------------------------------------------------------------------- CLI
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()

    checks: list[tuple[str, bool]] = []

    # 1. registry: 56 slots, names equal to the CODE table
    table = _load_table()
    ok1 = (len(HANDLERS) == 56 and len(table) == 56
           and all(HANDLERS[e["code"]].__name__ == e["handler"] for e in table))
    print(f"registry: {len(HANDLERS)} slots; names match code_table.json: {ok1}")
    checks.append(("56 handlers registered, named after the CODE table", ok1))

    # 2. every slot is a callable and the numeric family is implemented
    implemented = {n for n, f in ((f.__name__, f) for f in HANDLERS.values())
                   if "not transliterated" not in (f.__doc__ or "")}
    ok2 = all(callable(f) for f in HANDLERS.values()) and {"NUM1"} <= implemented
    print(f"implemented: {', '.join(sorted(implemented))}")
    checks.append(("each slot is a callable function; NUM1 implemented", ok2))

    # 3. 3+4 -> 7 through NUM1 -> NUM20 -> INTNR -> ERET
    v, m = eval_number("3+4")
    print(f"3+4 -> {v}  trace {' -> '.join(m.trace)}")
    ok3 = v == 7 and m.trace == ["NUM1", "NUM20", "INTNR", "ERET"]
    checks.append(("3+4 = 7 via NUM1 -> NUM20 -> INTNR -> ERET", ok3))

    # 4. 3-4 -> -1 (0o177777) through NUM22
    v4, m4 = eval_number("3-4")
    ok4 = v4 == 0o177777 and "NUM22" in m4.trace
    print(f"3-4 -> {v4:o}  trace {' -> '.join(m4.trace)}")
    checks.append(("3-4 = -1 (0o177777) via NUM22", ok4))

    # 5. 6*7 -> 42 via NUM21 and 9/2 -> 4 via NUM23
    v5, m5 = eval_number("6*7")
    v6, m6 = eval_number("9/2")
    print(f"6*7 -> {v5}; 9/2 -> {v6}")
    checks.append(("6*7 = 42 via NUM21 and 9/2 = 4 via NUM23",
                   v5 == 42 and "NUM21" in m5.trace and v6 == 4 and "NUM23" in m6.trace))

    # 6. a plain number returns self (RSELFC)
    v7, m7 = eval_number("42")
    print(f"42 -> {v7}  trace {' -> '.join(m7.trace)}")
    checks.append(("a bare number returns self via RSELFC", v7 == 42 and "RSELFC" in m7.trace))

    ok = all(v for _, v in checks)
    for n, v in checks:
        print(f"  [{'PASS' if v else 'FAIL'}] {n}")
    print(f"{sum(v for _, v in checks)}/{len(checks)} st72-handlers checks passed")
    return 0 if (ok or not args.verify) else 1


if __name__ == "__main__":
    sys.exit(main())
