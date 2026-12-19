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
    """Working state of the kernel while a handler runs: the four ACs, the value cell, the
    text being read (message stream), the keyboard queue (KBPW/KBPR/KBQ, 0o26133/0o26134/
    0o26136) and the output."""

    __slots__ = ("a0", "a1", "a2", "a3", "value", "src", "pos", "out", "trace",
                 "kbq", "kbpr", "kbpw", "buf", "waiting")

    def __init__(self, src: str = "") -> None:
        self.a0 = self.a1 = self.a2 = self.a3 = 0
        self.value: int | None = None
        self.src = src
        self.pos = 0
        self.out: list[str] = []
        self.trace: list[str] = []
        self.kbq: dict[int, int] = {}
        self.kbpr = self.kbpw = 0o60          # both pointers start at 0o60
        self.buf = ""                         # the typed line
        self.waiting = False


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


# ----------------------------------------------------------- keyboard (ALTINIT.SR)
def put_kb(m: Interp, ch) -> None:
    """Emulator put_kb (nova_emulator.py:375): write the character at KBPW and bump KBPW.
    KBQ holds 0o100 bytes, so PW wraps modulo 0o100 (KBMODP = 0o100)."""
    m.kbq[m.kbpw] = ord(ch) if isinstance(ch, str) else ch
    m.kbpw = (m.kbpw + 1) % 0o100


def KBCKC(m: Interp) -> int | None:
    """ALTINIT.SR `KBCKC` (0o25772) — look in the keyboard queue:
       0o25772 LDA 0,.+141 (PR 0o26133) ; LDA 1,.+141 (PW 0o26134)
       0o25774 SUB 0,1,SNR ; 0o25775 JMP 0,3        (equal -> return)
       0o25776 LDA 2,@.+140 (KBQ 0o26136) ; ADD 0,2 ; LDA 0,0,2 ; JMP 1,3
    Returns the character at PR and advances PR, or None when the queue is empty."""
    if m.kbpr == m.kbpw:
        return None
    ch = m.kbq.get(m.kbpr, 0)
    m.kbpr = (m.kbpr + 1) % 0o100
    return ch


def TTGETC(m: Interp) -> int | None:
    """ALTINIT.SR `TTGETC` (0o26037) — the keyboard wait loop:
       0o26040 LDA 0,@156 (.EVAL) ; LDA 1,.+7 (0o26050 .TRAP)
       0o26042 SUBN 0,1,SNR ; 0o26043 JMP .-25 (interrupt -> KBINTC)
       0o26044 JSR .-52 (KBCKC) ; 0o26045 JMP .-5   (loop until a character arrives)
    In the model an empty queue means the CPU is idling in this loop: return None."""
    return KBCKC(m)


def FALS(m: Interp):
    """JMP @.FALS (cell 0o170 -> 0o1443 RFALSE): the false value."""
    m.trace.append("FALS")
    m.value = -1                               # the model's false marker
    return ERET(m)


def INRET(m: Interp) -> int:
    """CODE2.SR `INRET`: JSR @.INTN ; JMP @.ERET — intern the character and return it."""
    m.value = INTN(m.a0)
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


def KYBD(m: Interp):
    """CODE 20, entry 0o2743 — CODE2.SR `KYBDC`: the keyboard message.

       peek for the `%_` message (wait for input); VALUE=0 waits (JSR @.TGET = TTGETC),
       VALUE=1 tests whether a key is ready (JSRII .KBCK = KBCKC); a character is interned
       by INRET (JSR @.INTN) and returned; in test mode no character gives FALSE.
    """
    m.trace.append("KYBD")
    if m.value == 1:                            # KBACT: JSRII .KBCK
        ch = KBCKC(m)
        if ch is None:
            return FALS(m)
    else:                                       # VALUE=0: JSR @.TGET
        ch = TTGETC(m)
        if ch is None:
            m.waiting = True                    # queue empty: CPU idles in TTGETC
            return None
    m.a0 = ch
    return INRET(m)


def DSPCH(m: Interp):
    """CODE 51, entry 0o15532 — DSPCH.SR: the display message.

       0o15532 LDA 0,101 (VALUE) ; JSR @.IVAL ; LDA 2,@.+4 (table 0o7106) ; ADDZ 0,2 ;
       0o15536 LDA 2,0,2 ; JMP @0,2 ; entry 0o7110 -> 0o15542 draws the character.
       A digit is turned into its character by the same '+' branch: the image runs
       ADD 1,0 at 0o1341 with AC0=48 ('0') and AC1=7 -> 55 = '7' (TYPING_3PLUS4.md).
    """
    m.trace.append("DSPCH")
    v = m.a0
    if 0 <= v <= 9:
        sub = Interp(f"48+{v}")                 # 48 + digit -> character code
        v = NUM1(sub)
        m.trace += [f"display:{t}" for t in sub.trace]
        m.out.append(chr(v))
    elif 32 <= v < 127:
        m.out.append(chr(v))                    # an echo character (ASCII code)
    else:
        m.out.append(str(v))                    # model fallback for multi-digit results
    return m.value


def doit(m: Interp, line: str):
    """The do-it character (ASCII 10 — what the emulator UI sends for a backslash):
    evaluate the typed line through NUM1 (number class -> operator table -> INTNR) and
    display the result with DSPCH; the line buffer is cleared."""
    m.src = line
    m.pos = 0
    m.a0 = 0
    m.value = 0
    NUM1(m)                                     # m.value <- result
    m.a0 = m.value if isinstance(m.value, int) else 0
    DSPCH(m)
    return m.value


def keyboard_loop(m: Interp) -> Interp:
    """The kernel's idle loop: KYBD (code 20, TTGETC/KBCKC) -> echo the character into the
    typed line with DSPCH -> on the do-it character (10) evaluate the line with doit() ->
    back to KYBD. Returns when the queue is empty: m.waiting is True, i.e. the CPU sits in
    the TTGETC wait loop (ALTINIT.SR 0o26040-0o26045)."""
    while True:
        m.value = 0                             # VALUE=0: wait for input (KYBDC)
        r = KYBD(m)
        if r is None:                           # queue empty: idle in the wait loop
            return m
        if r == 10:                             # do-it
            doit(m, m.buf)
            m.buf = ""
        else:
            m.buf += chr(r)
            m.a0 = r
            DSPCH(m)
    # unreachable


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
    implemented = {"NUM1": NUM1, "KYBD": KYBD, "DSPCH": DSPCH}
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

    # 7. keyboard queue: pointers at 0o60, modulo 0o100, KBCKC pops in order
    mq = Interp()
    ok7 = mq.kbpr == 0o60 and mq.kbpw == 0o60 and KBCKC(mq) is None
    put_kb(mq, "3")
    put_kb(mq, "+")
    got = [KBCKC(mq), KBCKC(mq), KBCKC(mq)]
    ok7 = ok7 and got == [ord("3"), ord("+"), None] and mq.kbpr == mq.kbpw == 0o62
    mq2 = Interp()
    for i in range(0o100 - 0o60 + 2):
        put_kb(mq2, 65)
    ok7 = ok7 and mq2.kbpw == 0o2                 # wrapped past 0o100 (64-byte queue)
    print(f"keyboard queue: start PR=PW=0o60; pop -> {got}; "
          f"after {0o100 - 0o60 + 2} puts PW=0o{mq2.kbpw:o}")
    checks.append(("KBCKC pops from the 0o100-byte queue and PW wraps at 0o100", ok7))

    # 8. keyboard wait loop + do-it of "3+4": echo, evaluate, display 7, back to waiting
    mk = Interp()
    for ch in "3+4\n":
        put_kb(mk, ch)
    keyboard_loop(mk)
    plain = [t for t in mk.trace if not t.startswith("display:")]
    want = ["KYBD", "DSPCH"] * 3 + ["KYBD", "NUM1", "NUM20", "INTNR", "ERET", "DSPCH", "KYBD"]
    print(f"keyboard loop: out={mk.out!r} waiting={mk.waiting} trace={' -> '.join(plain)}")
    checks.append(("wait loop echoes 3 + 4, do-it computes 7 and displays it, back to waiting",
                   mk.out == ["3", "+", "4", "7"] and mk.waiting and mk.buf == ""))

    # 9. the dispatch trace of the loop is the expected KYBD/DSPCH/NUM1/NUM20/INTNR sequence
    checks.append(("loop trace is (KYBD,DSPCH)x3, KYBD, NUM1,NUM20,INTNR,ERET, DSPCH, KYBD",
                   plain == want))

    # 10. the display of a digit runs the same 48+digit '+' branch (48+7 = 55 = '7')
    md = Interp()
    md.a0 = 7
    DSPCH(md)
    ok10 = (md.out == ["7"] and [t for t in md.trace if not t.startswith("display:")] ==
            ["DSPCH"] and "display:NUM20" in md.trace)
    print(f"DSPCH(7): out={md.out}, trace={' -> '.join(md.trace)}")
    checks.append(("displaying a digit uses the 48+digit '+' branch (48+7 -> '7')", ok10))

    ok = all(v for _, v in checks)
    for n, v in checks:
        print(f"  [{'PASS' if v else 'FAIL'}] {n}")
    print(f"{sum(v for _, v in checks)}/{len(checks)} st72-handlers checks passed")
    return 0 if (ok or not args.verify) else 1


if __name__ == "__main__":
    sys.exit(main())
