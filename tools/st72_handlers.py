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
import math
import re
import st72_font                                     # image glyph bitmaps (generated)
import sys
from types import FunctionType
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# CODE.SR lines 81-93: the operator table searched by NUM1 (index = OPIX)
# CODE.SR TAB1 (lines 81-93): the operator table NUM1 searches.  Index = OPIX.
# Entry 0 is the "&" prefix; the four 2-char logical forms are looked up in X8 after it.
TAB1 = ["&", "+", "*", "-", "/", "=", "#", "<", "<=", ">=", ">", "mod"]
X8 = ["/", "+", "*", "-"]                   # CODE.SR X8: &/ shift, &+ or, &* and, &- xor


class ST72Error(Exception):
    """Kernel error (the image's .ERR path)."""


class FalsVal(int):
    """The image's false value: the EMPTY object (RFALSE cell 0o170).  The model's
    marker compares equal to -1 (as before) but DSPCH shows the image's word
    "false" for it (measured in nova_emulator: typing `4 = 5` prints `false`)."""

    __slots__ = ()

    def __new__(cls):
        return int.__new__(cls, -1)

    def __repr__(self) -> str:
        return "false"


NATMS = 4000                    # SMALL.PARMS NATMS: atom table size (power of two)


class Atom(str):
    """An interned atom (READ.SR MKATC): the value is the atom's print name (PNAME).
    Equal names give the identical object (string equality is the hash lookup)."""

    __slots__ = ()


def _intern_atom(m: Interp, name: str) -> Atom:
    """READ.SR MKATC: return the interned atom for a print name (NATMS table)."""
    a = m.atoms.get(name)
    if a is None:
        if len(m.atoms) >= NATMS:
            raise ST72Error("atom table full")
        a = Atom(name)
        m.atoms[name] = a
    return a


class Template:
    """A class template in the model: name, instance size, instance slot, and an
    optional `do` body — the token list of the class's @DO vector, run by EVAL's
    TORI/ACTIV as a message stream when the template is applied."""

    __slots__ = ("name", "size", "instance", "do")

    def __init__(self, name: str, size: int = 0, do: list | None = None) -> None:
        self.name = name
        self.size = size
        self.instance = None
        self.do = do


class Instance:
    """ALLOC.SR MKINSC: a class instance in the model's VMEM.  Word 0 is the class
    field (`LDA 0,CLASS ; STOR`), words 1..SIZE-1 are nil-filled (`NIL 0,0` loop).
    SIZE is total words including the class pointer (ISNEWC does INC 0,0 on the
    class's `size` before calling MKINSC).  The image keeps a 3-bit reference count
    in pointer bits/word header (ALLOC.SR REFCT/REFCC); the model stores `refs`
    separately and does not run the image's overflow table."""

    __slots__ = ("words", "refs")

    def __init__(self, cls: Any, size: int) -> None:
        if size < 1:
            raise ST72Error("MKINSC: instance size must be at least 1")
        self.words: list[Any] = [cls] + [None] * (size - 1)
        self.refs = 1

    @property
    def class_ptr(self) -> Any:
        return self.words[0]

    @property
    def fields(self) -> list[Any]:
        return self.words[1:]

    def field(self, i: int) -> Any:
        return self.words[i + 1]

    def set_field(self, i: int, v: Any) -> None:
        self.words[i + 1] = v

    def __repr__(self) -> str:
        name = getattr(self.words[0], "name", self.words[0])
        return f"Instance({name!r}, words={self.words!r})"


class DspFrame:
    """DSPCH.SR frame buffer state (the model's stand-in for BUF/BFLN/LAST and the
    frame/window parameter cells).  `buf` is the frame text buffer, `last` the byte
    pointer to the last good character, `frame`/`window` are (x0, y0, width,
    height) rectangles on the 512x684 screen.  Modes 1..8 operate on these cells
    as described in DSPCH.SR's header comment."""

    __slots__ = ("buf", "last", "frame", "window", "mood")

    def __init__(self) -> None:
        self.buf = ""
        self.last = 0
        self.frame: tuple[int, int, int, int] | None = None
        self.window: tuple[int, int, int, int] | None = None
        self.mood = 0

    @staticmethod
    def _rect_inter(a, b):
        if a is None or b is None:
            return None
        ax, ay, aw, ah = a
        bx, by, bw, bh = b
        x0, y0 = max(ax, bx), max(ay, by)
        x1, y1 = min(ax + aw, bx + bw), min(ay + ah, by + bh)
        if x0 >= x1 or y0 >= y1:
            return None
        return (x0, y0, x1 - x0, y1 - y0)

    def __repr__(self) -> str:
        return (f"DspFrame(buf={self.buf!r}, last={self.last}, frame={self.frame}, "
                f"window={self.window}, mood={self.mood})")


class Msg:
    """EVAL.SR MESS: a message stream — the mutable token list the evaluator consumes
    (PC = pos).  EVAL builds one from the text; handlers read it through
    _peek_token/_next_token.  CONDS splices a new tail into the stream (splice) and
    MACH moves the position while searching ?-clauses."""

    __slots__ = ("toks", "pos", "text", "starts")

    def __init__(self, toks=(), text: str | None = None,
                 starts: list[int] | None = None) -> None:
        self.toks = list(toks)
        self.pos = 0
        self.text = text                      # the raw text the tokens came from
        self.starts = list(starts) if starts is not None else None   # char offset/token

    def find(self, tok: str, start: int = 0) -> int | None:
        for i in range(start, len(self.toks)):
            if self.toks[i] == tok:
                return i
        return None

    def splice(self, toks) -> None:
        """CONDS: STOR the list into MESSX.PC — the list's tokens are inserted at the
        current position (the position stays on the first list token; what followed
        the '?' in the stream stays after the list)."""
        self.toks[self.pos:self.pos] = list(toks)


class Frame:
    """One activation record (AREC): MODE and the ARG0.. cells.

    MODE is "eval" (C2, EVAL.SR EMODE), "apply" (C3, AMODE) or the repeat marks
    "repeat" (RPTMK) / "for" (FORMK) that POPRP unwinds to."""

    __slots__ = ("mode", "args")

    def __init__(self, mode: str = "eval", args=()) -> None:
        self.mode = mode
        self.args: list[Any] = list(args)


class _Again(Exception):
    """AGAINC: return to the enclosing repeat/for loop (`JMP 0,3`)."""


class _Done(Exception):
    """DONE1C: leave the repeat with a value."""

    def __init__(self, value):
        super().__init__(value)
        self.value = value


class Interp:
    """Working state of the kernel while a handler runs: the four ACs, the value cell, the
    text being read (message stream), the keyboard queue (KBPW/KBPR/KBQ, 0o26133/0o26134/
    0o26136) and the output."""

    __slots__ = ("a0", "a1", "a2", "a3", "value", "src", "pos", "out", "trace",
                 "kbq", "kbpr", "kbpw", "buf", "waiting", "cry", "skip",
                 "frames", "glob", "self_val", "inst", "seqpos", "last_result", "mem",
                 "halted", "tget", "file_in", "screen", "scr_x", "scr_y",
                 "lines", "cur", "dhite", "mouse_x", "mouse_y", "mouse_btn", "files",
                 "pc", "xeq_next", "msg", "mouse_tab", "atoms", "err_frame", "dsp")

    def __init__(self, src: str = "") -> None:
        self.a0: Any = 0
        self.a1: Any = 0
        self.a2: Any = 0
        self.a3: Any = 0
        self.value: Any = None
        self.src = src
        self.pos = 0
        self.out: list[str] = []
        self.trace: list[str] = []
        self.kbq: dict[int, int] = {}
        self.kbpr = self.kbpw = 0o60          # both pointers start at 0o60
        self.buf = ""                         # the typed line
        self.waiting = False
        self.frames: list[Frame] = [Frame("eval")]   # AREC stack; [0] = top level
        self.glob: dict = {}                  # GLOB: name -> value
        self.self_val = None                  # SELF
        self.inst = None                      # INST
        self.seqpos = 0                       # sequence stream pointer (SEQ)*
        self.last_result = None               # value of the last do-it (display)*
        self.mem: dict[int, int] = {}          # core words for MEM1 (address -> 16-bit word)
        self.cry = 0                           # Nova carry (XEQ / _nova_exec_alu)
        self.skip = False                      # skip result of the last XEQ ALU op
        self.halted = False                    # STOP (CRUTCH.SR STOPC) returned to the host
        self.tget = "TTGET"                    # CRUTCH get-char pointer: TTGET or FGET
        self.file_in: str | None = None        # text of the file opened by FILIN
        self.screen: list[int] = [0] * (684 * 32)  # display bitmap words (512x684)
        self.scr_x = 16                        # glyph cursor: result line x=16, top row 543
        self.scr_y = 543
        self.lines: list[tuple[str, str, bool]] = []   # completed lines (kind, text, bar)
        self.cur = ""                          # text of the input line being typed
        self.dhite = 684                       # .DHITE (cell 0o122): display height in rows
        self.mouse_x = 0                       # Alto mouse X (emulator MOUSE_X_ADDR 0o424)
        self.mouse_y = 0                       # Alto mouse Y (emulator MOUSE_Y_ADDR 0o425)
        self.mouse_btn = 0o177777              # button word 0o177030, active low (no button)
        self.mouse_tab = 0o1040                # DCB tab word: image DCB 0o72 word 1 = 0o1040
        self.files: dict[str, dict] = {}       # FCODE model file store: name -> file
        self.pc = 0                            # XEQ: address of the instruction word
        self.xeq_next = None                   # XEQ: next PC returned by the word
        self.msg: Any = None                   # EVAL: the Msg stream being consumed (None = m.src)
        self.atoms: dict[str, Atom] = {}       # MKATOM intern table (name -> Atom), NATMS entries
        self.err_frame: dict | None = None     # error display frame (measured from the image)
        self.dsp = DspFrame()                  # DSPCH frame buffer state


# --------------------------------------------------------------------- read helpers
TOKEN_RE = re.compile(r"@[A-Za-z]+|\d+\.\d+|[A-Za-z]+|<=|>=|\d+|\S")


def _tokenize(text: str) -> list[str]:
    """Split message text into the model's tokens (same pattern as _next_token)."""
    return TOKEN_RE.findall(text)


def _msg_from_text(text: str) -> Msg:
    """Build a Msg with token offsets into the raw text (used by RDSCAN)."""
    toks: list[str] = []
    starts: list[int] = []
    for mm in TOKEN_RE.finditer(text):
        toks.append(mm.group(0))
        starts.append(mm.start())
    return Msg(toks, text, starts)


def _next_token(m: Interp) -> str:
    """JSR @.AMPC — pick up the next token from the message text (or from the Msg
    stream m.msg when EVAL is running)."""
    if m.msg is not None:
        msg: Msg = m.msg
        if msg.pos >= len(msg.toks):
            return ""
        t = msg.toks[msg.pos]
        msg.pos += 1
        return t
    while m.pos < len(m.src) and m.src[m.pos].isspace():
        m.pos += 1
    if m.pos >= len(m.src):
        return ""
    mm = TOKEN_RE.match(m.src[m.pos:])
    assert mm is not None
    tok = mm.group(0)
    m.pos += len(tok)
    return tok


def _peek_token(m: Interp) -> str:
    """LDA 0,.QPER ; JSR @.PEEK — look at the next token without consuming it."""
    if m.msg is not None:
        msg: Msg = m.msg
        return msg.toks[msg.pos] if msg.pos < len(msg.toks) else ""
    save = m.pos
    t = _next_token(m)
    m.pos = save
    return t


def _s16(v: int) -> int:
    v &= 0xFFFF
    return v - 0x10000 if v & 0x8000 else v


def cur(m: "Interp") -> Frame:
    """The current activation record (the top of the AREC stack)."""
    return m.frames[-1]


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


def _argv_addr(m: Interp) -> int:
    """CODE.SR `ARGV` (0o1642) — the integer value of the current frame's ARG0:
       LDAF ARG0 ; JMP @.IVAL.  In the model ARG0 is the frame's first argument, an
    integer address (or a string of digits)."""
    if not m.frames or not cur(m).args:
        raise ST72Error("MEM1: frame has no ARG0 address")
    a = cur(m).args[0]
    if isinstance(a, str) and a.lstrip("-").isdigit():
        return int(a) & 0xFFFF
    if isinstance(a, int):
        return a & 0xFFFF
    raise ST72Error(f"MEM1: ARG0 is not an address: {a!r}")


def MEM1(m: Interp):
    """CODE 26, entry 0o1666 — CODE.SR `MEM1C` (MEM - CORE VALUE).

       MEM1C: LDA 0,.QLARO ; JSR @.PEEK ; JMP MEM1A   ; next token "_" → store form
              JSR ARGV                                  ; AC0 = integer value of ARG0
              MOV 0,2 ; LDA 0,0,2                       ; AC0 = core[address]
              JSR @.INTN ; JSR @.SVLI ; JMP @.ERET
       MEM1A: JSR @.FECH                                ; fetch the next token → VALUE
              JSR ARGV ; STA 0,EXPT
              LDA 0,VALUE ; JSR @.ISIT ; NCLAS ; SKIP ; JMP STO
              LDA 1,@.MEMBI ; ADD 0,1                   ; core address of that value
       STO:   LDA 2,EXPT ; STA 1,0,2                    ; core[EXPT] = value
              JSR @.ERET
    Model: core words live in m.mem (address -> 16-bit word, absent = 0); ARG0 in the
    model's frame is the address operand (an integer); FECH is modelled by reading the
    next token as a number or a GLOB name.  The image stores the object address
    (small-integer pointer, or MEMBITS+value for a computed number); the model stores
    the plain number."""
    m.trace.append("MEM1")
    if _peek_token(m) == "_":
        _next_token(m)                                  # JSR @.PEEK consumed "_"
        tok = _next_token(m)                            # JSR @.FECH
        if tok.isdigit():
            m.value = int(tok) & 0xFFFF
        elif tok in m.glob:
            m.value = m.glob[tok] & 0xFFFF
        else:
            raise ST72Error(f"MEM1: cannot fetch value token {tok!r}")
        addr = _argv_addr(m)
        m.mem[addr] = m.value & 0xFFFF                  # STO: STA 1,0,2
        return ERET(m)
    addr = _argv_addr(m)
    m.a0 = m.mem.get(addr, 0)                           # LDA 0,0,2
    m.value = INTN(m.a0)                                # JSR @.INTN
    SVLI(m)                                             # JSR @.SVLI
    return ERET(m)


def FALS(m: Interp):
    """JMP @.FALS (cell 0o170 -> 0o1443 RFALSE): the false value."""
    m.trace.append("FALS")
    m.value = FalsVal()                        # the model's false marker (== -1)
    return ERET(m)


def INRET(m: Interp) -> int:
    """CODE2.SR `INRET`: JSR @.INTN ; JMP @.ERET — intern the character and return it."""
    m.value = INTN(m.a0)
    return m.value


def RFALSE(m: Interp):
    """CODE.SR `RFALSE` (0o1443) — ACTIVE RETURN OF FALSE (the .FALS cell 0o170 → 0o1443):

       LDA 0,.QUEST ; JSR @.PEEK ; JMP REM1   ; peek "?": if present skip the ?-clause
       LDA 0,EMPTY ; JMP ARET                 ; no "?": EMPTY, applied to the next token
       REM1: JSR @.AMPC ; LDA 0,EMPTY ; JSR @.SVAL ; JMP @.ERET
    Model: EMPTY is the FALS marker (-1); a "?" is consumed and the value returned ERET
    (the rest of the ?-clause is left to the evaluator)."""
    m.trace.append("RFALSE")
    if _peek_token(m) == "?":
        _next_token(m)
    return FALS(m)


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
    return _num_apply(m, int(tok))      # the number token -> integer object


def _num_apply(m: Interp, num: int):
    """NUM1 after the number is in AC0: apply the operator table to the rest of the
    message (no operator -> RSELFC, the number is the value).  Also used by EVAL's
    BIND/TORI when a bound value is a number with an operator following it."""
    m.a0 = num
    op = _peek_token(m)                 # LDA 0,.QPER ; JSR @.PEEK
    if op == "#":                       # image INDX misses the '#' atom vs QNEQ:
        return RSELFC(m)                # `7 # 3` -> EVAL skips '#' and gives 3
    if op not in TAB1:                  # JSR @.INDX
        return RSELFC(m)                # not an operator: return the number
    m.a2 = TAB1.index(op)               # STA 2,OPIX
    _next_token(m)                      # consume the operator
    if m.a2 == 0:                       # "&": X5 looks the second token up in X8
        m.trace.append("NUM1:&")
        op2 = _next_token(m)            # JSR @.AMPC
        if op2 not in X8:
            raise ST72Error(f"NUM1: & not followed by / + * -: {op2!r}")   # JMP CHOKE
        m.a2 = 12 + X8.index(op2)       # OPIX = TAB1 + index (slots 12..15)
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
        # Nova DIV overflow path (AC0 >= AC2, e.g. divisor 0) skips without changing
        # AC1, which holds the numerator magnitude: the image shows 1 / 0 -> 1,
        # 2 / 0 -> 2 (measured in nova_emulator).
        m.a0 = a & 0xFFFF
        return INTNR(m)
    q = abs(a) // abs(b)
    if (a < 0) != (b < 0):
        q = -q
    m.a0 = q & 0xFFFF
    return INTNR(m)


def NUM25(m: Interp):
    """CODE.SR `NUM25` (0o1421) — EQUAL: `SEQ 0,1 ; JMP @.FALS ; JMP RSELFC`
       (image: SUBN 0,1,SZR ; JMP @170 ; JMP 0o1335).  Equal -> return self (left
       value); not equal -> FALS."""
    m.trace.append("NUM25")
    if (m.a0 & 0xFFFF) == (m.a1 & 0xFFFF):
        return RSELFC(m)
    return FALS(m)


def NUM25A(m: Interp):
    """CODE.SR `NUM25A` (0o1416) — NOT EQUAL: `SNE 0,1 ; JMP @.FALS ; JMP RSELFC`
       (image: SUBN 0,1,SNR ; JMP @170 ; JMP 0o1335).  Not equal -> self; equal -> FALS."""
    m.trace.append("NUM25A")
    if (m.a0 & 0xFFFF) != (m.a1 & 0xFFFF):
        return RSELFC(m)
    return FALS(m)


def NUM24(m: Interp):
    """CODE.SR `NUM24` (0o1426) — LESS THAN: `MOV 0,2 ; MOV 1,0 ; MOV 2,1 ; JMP NUM26`
       — swap the two operands and run the greater-than test on them.  The image's
       true return (RSELFC) gives the instance (= left operand, e.g. `3 < 4` -> 3), so
       the model tests AC1 > AC0 without clobbering AC0."""
    m.trace.append("NUM24")
    if _s16(m.a1) > _s16(m.a0):
        return RSELFC(m)
    return RFALSE(m)


def NUM24A(m: Interp):
    """CODE.SR `NUM24A` (0o1424) — LESS/EQUAL: `SNE 0,1 ; JMP RSELFC` — if the operands
       differ fall through to NUM24 (less-than); if equal return self."""
    m.trace.append("NUM24A")
    if (m.a0 & 0xFFFF) == (m.a1 & 0xFFFF):
        return RSELFC(m)
    return NUM24(m)


def NUM26A(m: Interp):
    """CODE.SR `NUM26A` (0o1432) — GREATER/EQUAL: `SNE 0,1 ; JMP RSELFC` — if the operands
       differ fall through to NUM26 (greater-than); if equal return self."""
    m.trace.append("NUM26A")
    if (m.a0 & 0xFFFF) == (m.a1 & 0xFFFF):
        return RSELFC(m)
    return NUM26(m)


def NUM26(m: Interp):
    """CODE.SR `NUM26` (0o1434) — GREATER THAN:
       `SUBZR 2,2 ; AND 1,2 ; ADDL 0,2 ; ADC# 1,0,SNC ; JMP RFALSE ; JMP RSELFC`
       — the signed-compare sequence (works for -30000 < 30000).  True -> self; else
       RFALSE (the false return, with the "?"-clause check)."""
    m.trace.append("NUM26")
    if _s16(m.a0) > _s16(m.a1):
        return RSELFC(m)
    return RFALSE(m)


def NUM27(m: Interp):
    """CODE.SR `NUM27` (0o1372) — MOD: `MOV 1,2 ; MOV 0,1 ; JSR MODC ; JMP INTNR`.
       MODC (0o1376): remember the sign of AC1 (dividend); take magnitudes; DIV;
       residual 0 or dividend positive -> residual; dividend negative -> modulus minus
       residual (i.e. the non-negative remainder modulo |modulus|)."""
    m.trace.append("NUM27")
    a, b = _s16(m.a0), _s16(m.a1)
    if b == 0:
        m.a0 = 0                                   # image shows 9 mod 0 -> 0 (DIV skips,
        return INTNR(m)                            # residual stays 0)
    m.a0 = (a % abs(b)) & 0xFFFF
    return INTNR(m)


def NUM30(m: Interp):
    """CODE.SR `NUM30` (0o1454) — &/ SHIFT:
       `ONE 2,2 ; ... LOOP: SN 1,1 ; MOVZL 0,0,SKP ; MOVZR 0,0,SKP ; SUB 2,1,SKP ;
        INC 1,1,SNR ; TST: SZE 1,1 ; JMP LOOP` — AC1 >= 0: shift AC0 left AC1 times;
       AC1 < 0: shift AC0 right -AC1 times (16-bit, zero fill)."""
    m.trace.append("NUM30")
    n = _s16(m.a1)
    v = m.a0 & 0xFFFF
    if n >= 0:
        v = (v << n) & 0xFFFF if n < 16 else 0
    else:
        n = -n
        v = (v >> n) & 0xFFFF if n < 16 else 0
    m.a0 = v
    return INTNR(m)


def NUM31(m: Interp):
    """CODE.SR `NUM31` (0o1466) — &+ OR: `COM 1,1 ; AND 1,0 ; ADC 1,0 ; JMP INTNR`."""
    m.trace.append("NUM31")
    m.a0 = (m.a0 | m.a1) & 0xFFFF
    return INTNR(m)


def NUM32(m: Interp):
    """CODE.SR `NUM32` (0o1472) — &* AND: `AND 1,0 ; JMP INTNR`."""
    m.trace.append("NUM32")
    m.a0 = (m.a0 & m.a1) & 0xFFFF
    return INTNR(m)


def NUM33(m: Interp):
    """CODE.SR `NUM33` (0o1474) — &- XOR: `COM 0,2 ; COM 1,3 ; AND 2,1 ; AND 3,0 ;
       ADD 1,0 ; JMP INTNR` — (~A & B) + (A & ~B) = A xor B."""
    m.trace.append("NUM33")
    m.a0 = (m.a0 ^ m.a1) & 0xFFFF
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


def RSELF(m: Interp):
    """CODE.SR `RSELF` (-> RSELFC 0o1335) — `LDAF INST ; JSR @.SVAL ; JMP @.ERET`."""
    m.trace.append("RSELF")
    m.a0 = m.inst
    SVAL(m)
    return ERET(m)


def SVAL(m: Interp) -> None:
    """JSR @.SVAL (cell 0o151 -> 0o5417): store AC0 as the value (`SVLI` with REFI/REFD
    reference counting; the model has no ref counts, so it is SVLI)."""
    m.value = m.a0


def POPRP(m: Interp) -> None:
    """CODE.SR `POPRP` (0o...): return up to the enclosing repeat/for mark —
    pop activations until the current MODE is RPTMK ('repeat') or FORMK ('for');
    hitting the top level is the error "I couldn't find an enclosing repeat"."""
    while m.frames and m.frames[-1].mode not in ("repeat", "for"):
        m.frames.pop()
    if not m.frames:
        raise ST72Error("I couldn't find an enclosing repeat")


def RPT1(m: Interp):
    """CODE 1, entry 0o1101 — CODE.SR `RPT1C`: REPEAT.

       RPT1C: LDAF ARG0 ; JSRII .EVTK (EVTKS: evaluate ARG0) ; RPTX: JMP RPT1C
       The body (ARG0) is evaluated over and over; AGAIN returns to this loop, DONE1 leaves
       it with a value. Here ARG0 is a Python callable standing in for the message-stream
       body that the real EVTKS evaluates; the repeat frame is marked MODE 'repeat' so
       POPRP (DONE1/AGAIN) can find it."""
    m.trace.append("RPT1")
    args = cur(m).args
    body = args[0] if args else None
    if not callable(body):
        raise ST72Error("RPT1: ARG0 is not a body")
    m.frames.append(Frame("repeat", args))
    try:
        while True:
            try:
                body(m)
                return ERET(m)                # body fell through: return its value
            except _Again:
                continue                      # AGAINC -> JMP 0,3 (round again)
    except _Done as d:
        m.a0 = d.value
        m.value = d.value
        return ERET(m)


def AGAIN(m: Interp):
    """CODE 6 — CODE.SR `AGAINC`: AGAIN — `JSR POPRP ; JMP 0,3`: unwind to the repeat/for
    mark and go back to its loop."""
    m.trace.append("AGAIN")
    POPRP(m)
    raise _Again()


def DONE1(m: Interp):
    """CODE 25, entry 0o1107 — CODE.SR `DONE1C`: DONE — `LDAF ARG0 ; JSR @.SVAL ;
    JSR POPRP ; JMP @.ERET`: store ARG0 as the value, unwind to the enclosing repeat and
    return it."""
    m.trace.append("DONE1")
    args = cur(m).args
    v = args[0] if args else None
    m.a0 = v
    SVAL(m)
    POPRP(m)
    m.frames.pop()                            # JMP @.ERET returns the repeat activation too
    raise _Done(v)


def NULL(m: Interp):
    """CODE 37, entry 0o2246 — CODE.SR `NULLC`: NULL — test whether a local variable is
    undefined: `LDAF ARG0 ; SNL 0,0 ; JMP @.FALS ; JMP @.ERET` (nil -> FALSE, else ARG0)."""
    m.trace.append("NULL")
    args = cur(m).args
    v = args[0] if args else None
    if v is None:
        return FALS(m)
    m.a0 = v
    SVAL(m)
    return ERET(m)


X4 = ["?", "or", "and", ">", "=", "<"]         # CODE.SR EMPT1C operator table


def EMPT1(m: Interp):
    """CODE 11, entry 0o1610 — CODE.SR `EMPT1C`: EMPTY CLASS OPS.

       EMPT1C: if INST is nil set INST to EMPTY (REFI); LMPC: peek the next token;
       void message (nil or '.') -> JMP @.RSELF; else INDX in X4 (? or and > = <);
       not found -> JMP @.EVAL (fall out to the evaluator); found -> AMPC the operator,
       FECH the next input: "?" (EMPT2) skips its clause and returns INST (RSELF), the
       others return the argument's value (the DSZ EXPT "'or'" branch)."""
    m.trace.append("EMPT1")
    if m.inst is None:
        m.inst = "EMPTY"
    tok = _peek_token(m)
    if tok in ("", "."):                       # void message
        return RSELF(m)
    if tok not in X4:
        return ERET(m)                         # JMP @.EVAL: out to Smalltalk
    # X4 found (INDX): AMPC consumes the operator, FECH evaluates the next input;
    # "?" (EMPT2) skips its clause and returns INST (RSELF); "or" (DSZ EXPT) returns
    # with the argument's value; the other comparisons return the argument value too.
    _next_token(m)
    if tok == "?":                             # EMPT2: AMPC; AMPC; JSRII .RSELF
        _next_token(m)                        # skip the clause token (or (? ...) token)
        return RSELF(m)
    v = FECH(m)
    m.a0 = v
    SVAL(m)
    return ERET(m)


# ----------------------------------------------------------- evaluator helpers (EVAL.SR)
def FECH(m: Interp):
    """JSR @.FECH (EVAL.SR `FETCH`): evaluate the next message token and return its value.

       FETCH: MOV 3,0 ; STAF MODE ; JSR @.AMPC ; STA 0,TOKEN ; JMP EVTK1 -> EFIND
       Model: a number token goes through NUM1 (number class, including a following
       operator + operand); an atom looks up its binding in GLOB."""
    tok = _peek_token(m)
    if tok == "":
        raise ST72Error("FECH: end of message")
    if re.match(r"^\d+\.\d+$", tok):
        _next_token(m)
        m.value = float(tok)
        return m.value
    if tok.isdigit():
        NUM1(m)
        return m.value
    _next_token(m)
    if tok == ".":
        return None
    if tok in m.glob:
        m.value = m.glob[tok]
        return m.value
    raise ST72Error(f"symbol has no value: {tok!r}")


def ARET(m: Interp):
    """JMP @.ARET (EVAL.SR `ARET`, 0o7704): after a value is in VALUE, peek the next token —
    '.' or nil -> ERET (passive); otherwise MODE <- apply (C3) and back to EVAL."""
    tok = _peek_token(m)
    if tok in ("", "."):
        return ERET(m)
    cur(m).mode = "apply"
    return ERET(m)


# ------------------------------------------------------- handlers: atoms, fetch, strings
def ATOM1(m: Interp):
    """CODE 29, entry 0o1506 — CODE.SR `ATOM1C`: ATOM PROCESS.

       ATOM1C: if INST is nil -> NEWAT (FECH the string, MKATOM, return it).
       Else peek the next token:
         "_"     -> ATM2: FECH the value, PUT it under this atom in GLOB, ERET
         "chars" -> ATM3: LOAD the atom's print name (PNAME) and ARET
         "eval"  -> ATM4: FIND the atom in GLOB and return its binding (ARET)
         "="     -> ATM5: FECH, compare with INST: equal -> ERET else FALS
         else    -> RS1: end of message -> RSELFC (the atom itself)
    """
    m.trace.append("ATOM1")
    if m.inst is None:                                 # NEWAT: FECH the string, MKATOM
        name = _next_token(m)
        if not re.match(r"[A-Za-z_]", name or ""):
            raise ST72Error(f"ATOM1: NEWAT needs a name, got {name!r}")
        m.inst = _intern_atom(m, name)
        m.a0 = m.inst
        SVAL(m)
        return ARET(m)
    tok = _peek_token(m)
    if tok == "_":                                     # ATM2: assignment
        _next_token(m)
        val = FECH(m)                                  # JSR @.FECH
        m.glob[m.inst] = val                           # JSR @.PUT GLOB,INST,VAL
        m.a0 = val                                     # ATM2 jumps @.ERET without SVAL:
        m.value = None                                 # the image shows no result line
        return ERET(m)
    if tok == "chars":                                 # ATM3: LOAD the PNAME, ARET
        _next_token(m)
        m.a0 = str(m.inst) if isinstance(m.inst, Atom) else m.inst
        SVAL(m)
        return ARET(m)
    if tok == "eval":                                  # ATM4: binding lookup
        _next_token(m)
        if m.inst not in m.glob:
            raise ST72Error(f"symbol has no value: {m.inst!r}")
        m.a0 = m.glob[m.inst]
        SVAL(m)
        return ARET(m)
    if tok == "=":                                     # ATM5: compare
        _next_token(m)
        v = FECH(m)
        if v == m.inst:
            m.a0 = v
            SVAL(m)
            return ERET(m)
        return FALS(m)
    if tok in ("", "."):                               # RS1: end of message
        m.a0 = m.inst
        SVAL(m)
        return RSELFC(m)
    raise ST72Error(f"ATOM1: unexpected message token {tok!r}")


def MAT1(m: Interp):
    """CODE 17, entry 0o2014 — CODE.SR `MAT1C`: MATCH.

       MAT1C: JSR @.AMPC (token name -> TGLOB); set self to the global environment
       (SSLF); LDA 0,TGLOB ; JSR @.PEEK — peek at GLOB.MESS.PC.1: match -> MAT2
       (restore self, ERET); no match -> restore self, JMP @.FALS."""
    m.trace.append("MAT1")
    name = _next_token(m)
    if name == "":
        raise ST72Error("MAT1: no token name")
    if _peek_token(m) == name:
        m.a0 = name
        SVAL(m)
        return ERET(m)
    return FALS(m)


def FET1(m: Interp):
    """CODE 18, entry 0o1732 — CODE.SR `FET1C`: NESTED FETCHES.

       FET1C: JSR @.AMPC (token name -> TOKEN); save MESS/GLOB into MESSX/GLOBX (SSLF);
       peek the next token: `:"` (QUOTE) -> FETQ; `:#` (QNOEV) -> FETNE (look up in
       GLOBX without evaluating); else JSRII .EFIND (look up and apply the token in the
       saved global environment). Model: a trailing '#' is the no-eval marker; the name
       is looked up in GLOB."""
    m.trace.append("FET1")
    name = _next_token(m)
    if not re.match(r"[A-Za-z_]", name or ""):
        raise ST72Error(f"FET1: not a name: {name!r}")
    if _peek_token(m) == "#":                          # FETNE: :# no-eval fetch
        _next_token(m)
    if name in m.glob:
        m.a0 = m.glob[name]
        SVAL(m)
        return ERET(m)
    raise ST72Error(f"symbol has no value: {name!r}")


def QUOT1(m: Interp):
    """CODE 9, entry 0o1503 — CODE.SR `QUOT1C`: the quote operator.

       QUOT1C: JSR @.AMPC (pick up the next token) ; ARET: JSR @.SVAL ; JMP @.ARET.
    Model: the next message token becomes the value as a string; ARET applies it if the
    message continues (the quoted object is returned otherwise)."""
    m.trace.append("QUOT1")
    tok = _next_token(m)
    if tok == "":
        raise ST72Error("QUOT1: no token to quote")
    m.a0 = tok
    SVAL(m)
    return ARET(m)


def PUT1(m: Interp):
    """CODE 12, entry 0o1574 — CODE.SR `PUT1C`: PUT.

       PUT1C: ONE 1,1 ; JSR @.LARG ; STA 0,VAL1        ; name  = ARG1
              LDA 1,C2 ; JSR @.LARG ; STA 0,VAL0       ; value = ARG2
              LDAF ARG0 ; MOV 0,2                      ; table = ARG0
              LDA 1,VAL1 ; LDA 0,VAL0 ; JSR @.SPUT     ; store value under name
              JMP @.ERET
    Model: the frame's args[0] is the table (a dict, as GLOB is); SPUT's probe is the
    dict assignment."""
    m.trace.append("PUT1")
    args = cur(m).args
    if len(args) < 3:
        raise ST72Error("PUT1: frame args must be (table, name, value)")
    table, name, value = args[0], args[1], args[2]
    if not isinstance(table, dict):
        raise ST72Error(f"PUT1: not a table: {table!r}")
    table[name] = value
    m.a0 = value
    SVAL(m)
    return ERET(m)


def GET1(m: Interp):
    """CODE 28, entry 0o1715 — CODE.SR `GET1C`: GET.

       GET1C: LDAF ARG0 ; JSR @.ISIT ; MASTER ; JMP RNIL     ; ARG0 must be a table
              STA 0,EXPT ; ONE 1,1 ; JSR @.LARG ; MOV 0,1    ; name = ARG1
              LDA 2,EXPT ; JSR @.SGET
       RNIL:  NIL 0,0 ; JSR @.SVAL ; JMP @.ERET
    Model: ARG0 a dict → its entry for ARG1 (SGET); missing name or non-table → NIL
    (None), stored as the value and returned."""
    m.trace.append("GET1")
    args = cur(m).args
    if len(args) < 2:
        raise ST72Error("GET1: frame args must be (table, name)")
    table, name = args[0], args[1]
    value = table.get(name) if isinstance(table, dict) else None   # RNIL when absent
    m.a0 = value
    SVAL(m)
    return ERET(m)


def QFET(m: Interp):
    """CODE 36, entry 0o2342 — CODE.SR `QFETC`: QUOTED FETCH.

       QFETC: JSR LGMPC1 (read GLOB.MESS.PC.1: the next token, with the pointer cell);
       nil token → ZZZ; else save it, write the stepped pointer back (STOR), reload it;
       ZZZ: JSR @.SVAL ; JMP @.ARET.
    Model: peek the next token; if present consume it (the pointer step) and return it
    as the value; empty message → NIL (None)."""
    m.trace.append("QFET")
    tok = _peek_token(m)
    if tok == "":
        m.a0 = None
        SVAL(m)
        return ARET(m)
    _next_token(m)                                     # STOR of the stepped pointer
    m.a0 = tok
    SVAL(m)
    return ARET(m)


def PEEKR(m: Interp):
    """CODE 39, entry 0o2355 — CODE.SR `PEEKC`: PEEK AT NEXT TOKEN.

       PEEKC: JSR LGMPC1 (read GLOB.MESS.PC.1) ; JMP ZZZ (SVAL ; JMP @.ARET).
    Model: the next message token as a string, left unconsumed (the message pointer is
    not written back); empty → NIL (None)."""
    m.trace.append("PEEKR")
    tok = _peek_token(m)
    m.a0 = tok if tok != "" else None
    SVAL(m)
    return ARET(m)


def APLY1(m: Interp):
    """CODE 10, entry 0o2765 — CODE2.SR `APLY1C`: APPLY — ARG WILL RUN WITH GLOBAL'S
    MESSAGE.

       APLY1C: ONE 1,1 ; JSR @.LARG              ; AC0 = ARG1
               SNL 0,0 ; JMP APTO                 ; NIL (ARG1 == -1) → apply to list
               LDAF GLOB ; LDA 1,.MES ; ADD 0,1 ; LOAD   ; MESS ← GLOB.MESS
       APLY2:  STAF MESS ; LDAF ARG0 ; JSR @.SVAL ; JMP @.ARET
       APTO:   INC 0,0 ; STAF PC ; LDA 0,C3 ; STAF MODE ; LDA 0,SELF ; JMP APLY2
    Model: ARG1 is the new message stream (a text string); when ARG1 is NIL (None or
    -1) the list form applies: MODE ← apply and MESS ← SELF (model: m.inst = self_val).
    The receiver ARG0 is stored as the value (SVAL); ARET then continues the message if
    one follows or returns (ERET)."""
    m.trace.append("APLY1")
    fr = cur(m)
    args = fr.args
    arg0 = args[0] if args else None
    arg1 = args[1] if len(args) > 1 else None
    if arg1 is None or arg1 == -1:
        fr.mode = "apply"                            # APTO: MODE ← 3 (C3)
        m.inst = m.self_val                          # MESS ← SELF
    else:
        m.src = arg1 if isinstance(arg1, str) else str(arg1)   # MESS ← GLOB.MESS
        m.pos = 0
        m.msg = None
    m.a0 = arg0                                      # LDAF ARG0
    SVAL(m)                                          # JSR @.SVAL
    return ARET(m)


def LEECH(m: Interp):
    """CODE 27, entry 0o3010 — CODE2.SR `LEECHC`: LEECH — GENERAL OBJECT MUNGER, the
    subscript operator `[` (and `] _ value` store).

       LEECHC: LDA 0,LBRAK ; JSR @.PEEK ; SKIP ; JMP @.EVAL   ; not '[' → plain eval
               JSR @.FECH ; JSR @.REFI ; ZER 1,1 ; JSR @.SARG ; obj → ARG0
               LDA 0,RBRAK ; JSR @.PEEK ; SKIP ; JSRII .ER1     ; "Missing right bracket."
               LDA 0,MPERS ('&') ; JSR @.PEEK ; ONE 0,0,SKP ; ZER 0,0
               JSR @.REFI ; ONE 1,1 ; JSR @.SARG             ; bits flag → ARG1
               LDA 0,.QLARO ; JSR @.PEEK ; JMP LCH1          ; '_' → store form
               JSR LCHIN ; JMP RDBITS ...                     ; read: bits → INTN/SVLI,
                                                              ; else SVAL; ARET
       LCH1:   JSR @.FECH ; STA 0,NEW ; JSR LCHIN ; JMP LDBITS ; store: STREF (pointer)
               ... ; STOR (bits) ; ARET
       LCHIN:  FIELD = IVAL(ARG0) ; BITS = ARG1 ; AC1 = PTR + FIELD from INST
    Model: ARG0 is the container, ARG1 the index.  Containers are Python lists / dicts
    (pointer mode, no '&') or a 16-bit word (bit mode, `&`): the read form returns
    container[index] (or bit index), the store form is `[ index ] _ value` (value is the
    next token, a number or GLOB name).  INST is not memory: the model works on the
    Python objects directly."""
    m.trace.append("LEECH")
    if _peek_token(m) != "[":
        raise ST72Error("LEECH: expected '[' (image jumps to EVAL)")
    _next_token(m)
    args = cur(m).args
    obj = args[0] if args else None
    itok = _next_token(m)
    key: Any
    if isinstance(obj, (list, tuple)):
        if not itok.isdigit():
            raise ST72Error(f"LEECH: list index must be digits: {itok!r}")
        key = int(itok)
    elif isinstance(obj, dict):
        key = itok
    elif isinstance(obj, int):
        if not itok.isdigit():
            raise ST72Error(f"LEECH: bit index must be digits: {itok!r}")
        key = int(itok)
    else:
        raise ST72Error(f"LEECH: not a container: {obj!r}")
    if _peek_token(m) != "]":
        raise ST72Error("LEECH: Missing right bracket.")       # JSRII .ER1 (ERR1S)
    _next_token(m)
    bits = False
    if _peek_token(m) == "&":                                   # MPERS: bits, not pointer
        _next_token(m)
        bits = True
    if _peek_token(m) == "_":                                   # LCH1: store form
        _next_token(m)
        vt = _next_token(m)                                     # JSR @.FECH
        if vt.isdigit():
            new = int(vt) & 0xFFFF
        elif vt in m.glob:
            new = m.glob[vt]
        else:
            raise ST72Error(f"LEECH: cannot fetch value token {vt!r}")
        if isinstance(obj, list):
            if not 0 <= key < len(obj):
                raise ST72Error(f"LEECH: index {key} out of range")
            obj[key] = new
        elif isinstance(obj, dict):
            obj[key] = new
        else:                                                   # bit word: set/clear bit
            if new & 1:
                obj = obj | (1 << key)
            else:
                obj = obj & ~(1 << key)
            if args:
                args[0] = obj & 0xFFFF
            cur(m).args[0] = obj & 0xFFFF
        return ARET(m)
    if isinstance(obj, (list, tuple)):
        if not 0 <= key < len(obj):
            raise ST72Error(f"LEECH: index {key} out of range")
        val = obj[key]
    elif isinstance(obj, dict):
        val = obj.get(key)
    else:                                                       # bit word
        val = (obj >> key) & 1
    if bits:
        m.a0 = val & 0xFFFF
        m.value = INTN(m.a0)
        SVLI(m)
        return ARET(m)
    m.a0 = val
    SVAL(m)
    return ARET(m)


def _nova_exec_alu(m: Interp, word: int) -> None:
    """One Nova ALU instruction on the model's ACs (a0..a3, carry m.cry), with the same
    semantics as nova_emulator.py exec_alu: word fields src(14-13) dst(12-11) func(10-8)
    shift(7-6) carry(5-4) noload(3) skip(2-0).  AC3 is not stored back (XEQ loads/saves
    AC0..AC2 only).  The skip result is left in m.skip (the model has no PC)."""
    regs = [m.a0 & 0xFFFF, m.a1 & 0xFFFF, m.a2 & 0xFFFF, m.a3 & 0xFFFF]
    src = (word >> 13) & 3
    dst = (word >> 11) & 3
    func = (word >> 8) & 7
    shift = (word >> 6) & 3
    carry_ctl = (word >> 4) & 3
    noload = (word >> 3) & 1
    skip_ctl = word & 7
    source, dest = regs[src], regs[dst]
    carry = [m.cry, 0, 1, m.cry ^ 1][carry_ctl]
    if func == 0:                                   # COM
        alu = source ^ 0xFFFF
    elif func == 1:                                 # NEG
        alu = (source ^ 0xFFFF) + 1
        if source == 0:
            carry ^= 1
    elif func == 2:                                 # MOV
        alu = source
    elif func == 3:                                 # INC
        alu = source + 1
        if source == 0xFFFF:
            carry ^= 1
    elif func == 4:                                 # ADC
        alu = dest + (source ^ 0xFFFF)
        if source < dest:
            carry ^= 1
    elif func == 5:                                 # SUB
        alu = dest + ((-source) & 0xFFFF)
        if source <= dest:
            carry ^= 1
    elif func == 6:                                 # ADD
        alu = dest + source
        if alu > 0xFFFF:
            carry ^= 1
    else:                                           # AND
        alu = dest & source
    alu &= 0xFFFF
    if shift == 1:                                  # left
        nc = alu >> 15
        alu = ((alu << 1) + carry) & 0xFFFF
        carry = nc
    elif shift == 2:                                # right
        nc = alu & 1
        alu = (alu >> 1) | (carry << 15)
        carry = nc
    elif shift == 3:                                # swap bytes
        alu = ((alu & 0xFF00) >> 8) | ((alu & 0x00FF) << 8)
    if not noload:
        regs[dst] = alu
        m.cry = carry
    m.a0, m.a1, m.a2, m.a3 = regs
    m.skip = [False, True, carry == 0, carry == 1, alu == 0, alu != 0,
              carry == 0 or alu == 0, carry != 0 and alu != 0][skip_ctl]


def _nova_eff_addr(m: Interp, disp: int, ix: int, ind: int, pc: int) -> int:
    """Nova effective address (nova_emulator.py eff_addr): disp sign-extended 8-bit,
    ix 0 page zero / 1 PC-relative / 2 AC2+disp / 3 AC3+disp, @ indirect."""
    s = disp - 256 if disp >= 128 else disp
    if ix == 0:
        addr = disp
    elif ix == 1:
        addr = (pc + s) & 0xFFFF
    elif ix == 2:
        addr = (m.a2 + s) & 0xFFFF
    else:
        addr = (m.a3 + s) & 0xFFFF
    if ind:
        addr = m.mem.get(addr, 0) & 0xFFFF
    return addr


def _nova_exec(m: Interp, word: int) -> None:
    """One Nova instruction on the model (mirrors nova_emulator.py exec_instr):
    t = word >> 13: 0 JMP/JSR/ISZ/DSZ, 1/2 LDA/STA, 3 I/O + specials (JSRII, MUL,
    DIV, BLT, BLKS, CYCLE, CONVERT, EIR), 4..7 ALU.  PC is m.pc (the address of the
    instruction word, as in the emulator); the next PC is stored in m.xeq_next and
    the skip result in m.skip.  Other I/O instructions raise ST72Error."""
    pc = m.pc & 0xFFFF
    t = word >> 13
    regs = [m.a0 & 0xFFFF, m.a1 & 0xFFFF, m.a2 & 0xFFFF, m.a3 & 0xFFFF]

    def store_regs() -> None:
        m.a0, m.a1, m.a2, m.a3 = regs

    if t >= 4:
        _nova_exec_alu(m, word)
        return
    if t in (1, 2):
        ac = (word >> 11) & 3
        ind = (word >> 10) & 1
        ix = (word >> 8) & 3
        addr = _nova_eff_addr(m, word & 255, ix, ind, pc)
        if t == 1:                                   # LDA
            regs[ac] = m.mem.get(addr, 0) & 0xFFFF
        else:                                        # STA
            m.mem[addr] = regs[ac] & 0xFFFF
        store_regs()
        m.xeq_next = (pc + 1) & 0xFFFF
        m.skip = False
        return
    if t == 0:
        op = (word >> 11) & 3
        ind = (word >> 10) & 1
        ix = (word >> 8) & 3
        addr = _nova_eff_addr(m, word & 255, ix, ind, pc)
        if op == 0:                                  # JMP
            m.xeq_next = addr
            m.skip = False
        elif op == 1:                                # JSR
            regs[3] = (pc + 1) & 0xFFFF
            m.xeq_next = addr
            m.skip = False
        elif op == 2:                                # ISZ
            x = (m.mem.get(addr, 0) + 1) & 0xFFFF
            m.mem[addr] = x
            m.skip = x == 0
            m.xeq_next = (pc + (2 if x == 0 else 1)) & 0xFFFF
        else:                                        # DSZ
            x = (m.mem.get(addr, 0) - 1) & 0xFFFF
            m.mem[addr] = x
            m.skip = x == 0
            m.xeq_next = (pc + (2 if x == 0 else 1)) & 0xFFFF
        store_regs()
        return
    # t == 3: I/O and special instructions
    if (word & 0o177400) == 0o64400:                 # JSRII (double indirect PC-rel)
        addr = _nova_eff_addr(m, word & 255, 1, 1, pc)
        addr = m.mem.get(addr, 0) & 0xFFFF
        regs[3] = (pc + 1) & 0xFFFF
        store_regs()
        m.xeq_next = addr
        m.skip = False
        return
    if word == 0o61020:                              # MUL
        result = regs[1] * regs[2] + regs[0]
        regs[1] = result & 0xFFFF
        regs[0] = (result >> 16) & 0xFFFF
        store_regs()
        m.xeq_next = (pc + 1) & 0xFFFF
        m.skip = False
        return
    if word == 0o61021:                              # DIV
        if regs[0] >= regs[2]:
            m.xeq_next = (pc + 1) & 0xFFFF          # overflow, no skip
            m.skip = False
            return
        dbl = (regs[0] << 16) + regs[1]
        quot = dbl // regs[2]
        rem = dbl - quot * regs[2]
        regs[1] = quot & 0xFFFF
        regs[0] = rem & 0xFFFF
        store_regs()
        m.xeq_next = (pc + 2) & 0xFFFF
        m.skip = True
        return
    if word == 0o61005:                              # BLT
        s_addr = regs[0] + 1
        neg_cnt = regs[3] - 65536 if regs[3] >= 32768 else regs[3]
        addr = regs[1] + neg_cnt + 1
        for _ in range(neg_cnt, 0):
            m.mem[addr & 0xFFFF] = m.mem.get(s_addr & 0xFFFF, 0) & 0xFFFF
            addr += 1
            s_addr += 1
        regs[0] = s_addr & 0xFFFF
        store_regs()
        m.xeq_next = (pc + 1) & 0xFFFF
        m.skip = False
        return
    if word == 0o61006:                              # BLKS
        neg_cnt = regs[3] - 65536 if regs[3] >= 32768 else regs[3]
        addr = regs[1] + neg_cnt + 1
        for _ in range(neg_cnt, 0):
            m.mem[addr & 0xFFFF] = regs[0] & 0xFFFF
            addr += 1
        m.xeq_next = (pc + 1) & 0xFFFF
        m.skip = False
        return
    if (word & 0o177400) == 0o60000:                 # CYCLE: barrel rotate AC0
        shift_count = word & 0xF
        if shift_count == 0:
            shift_count = regs[1] & 0xF
        v = regs[0]
        regs[0] = 0xFFFF & ((v << shift_count) | (v >> (16 - shift_count)))
        store_regs()
        m.xeq_next = (pc + 1) & 0xFFFF
        m.skip = False
        return
    if (word & 0o177400) == 0o67000:                 # CONVERT: character bitmap blitter
        char_block_addr = regs[3] + (m.mem.get(regs[3], 0) & 0xFFFF)
        disp = word & 255
        disp = disp - 256 if disp >= 128 else disp
        c_table_addr = regs[2] + disp
        nwrds = m.mem.get(c_table_addr, 0) & 0xFFFF
        dba = m.mem.get(c_table_addr + 1, 0) & 0xFFFF
        dest_word_addr = regs[0] + nwrds
        char_width = (m.mem.get(char_block_addr, 0) & 0xFFFF) >> 1
        desc = m.mem.get(char_block_addr + 1, 0) & 0xFFFF
        hd = desc >> 8
        xh = desc & 255
        dest_word_addr += nwrds * hd
        char_block_addr -= xh
        for _ in range(xh):
            src_word = m.mem.get(char_block_addr, 0) & 0xFFFF
            dw0 = m.mem.get(dest_word_addr, 0) & 0xFFFF
            dw1 = m.mem.get(dest_word_addr + 1, 0) & 0xFFFF
            m.mem[dest_word_addr] = (dw0 | (src_word >> (15 - dba))) & 0xFFFF
            m.mem[dest_word_addr + 1] = (dw1 | ((src_word << (dba + 1)) & 0xFFFF)) & 0xFFFF
            dest_word_addr += nwrds
            char_block_addr += 1
        regs[1] = dba & 15
        regs[3] = char_width
        store_regs()
        m.xeq_next = (pc + 2) & 0xFFFF
        m.skip = True
        return
    if word == 0o61001:                              # EIR (ignored, as in the emulator)
        m.xeq_next = (pc + 1) & 0xFFFF
        m.skip = False
        return
    raise ST72Error(f"XEQ: I/O instruction 0o{word:o} not modelled")


def XEQ(m: Interp):
    """CODE 30, entry 0o3233 — CODE2.SR `XEQC`: execute a Nova instruction.

       XEQC: JSR @.FECH ; JSR @.IVAL ; STA 0,TOEX    ; the instruction word
             LDAF INST ; ZER 1,1 ; JSR @.LSI (AC0X,1,3)  ; load AC0..AC2 from INST
             LDA 0,AC0X ; LDA 1,AC1X ; LDA 2,AC2X
       TOEX: <the instruction>
             STA 0,AC0X ; STA 1,AC1X ; STA 2,AC2X
             JSR @.INTN ; JSR @.SVLI                 ; value = resulting AC0
             LDAF INST ; ONE 1,1 ; JSR @.LSI (AC0X,1,3)  ; store AC0..AC2 back
             JMP @.ARET
    Model: the INST core AC state (AC0X..AC2X) is the frame's args[0..3] (AC0..AC3);
    the word executes through _nova_exec (ALU, LDA/STA, JMP/JSR/ISZ/DSZ, and the I/O
    specials JSRII/MUL/DIV/BLT/BLKS/CYCLE/CONVERT/EIR) with carry m.cry, PC = m.pc
    and the skip result in m.skip / next PC in m.xeq_next; the ACs are written back
    to the args, and AC0 is returned interned as the value.  Other I/O instructions
    raise ST72Error."""
    m.trace.append("XEQ")
    args: list[Any] = cur(m).args
    word = FECH(m)
    if not isinstance(word, int):
        raise ST72Error(f"XEQ: instruction word must be a number: {word!r}")
    word &= 0xFFFF
    if len(args) >= 3:                                # LSI: load AC0..AC2 from INST
        m.a0, m.a1, m.a2 = int(args[0]) & 0xFFFF, int(args[1]) & 0xFFFF, int(args[2]) & 0xFFFF
        if len(args) >= 4:
            m.a3 = int(args[3]) & 0xFFFF
    _nova_exec(m, word)
    if len(args) >= 3:                                # LSI: store AC0..AC2 back
        args[0], args[1], args[2] = m.a0, m.a1, m.a2
    m.value = INTN(m.a0)
    SVLI(m)
    return ARET(m)


def TO1(m: Interp):
    """CODE 19, entry 0o2033 — CODE.SR `TO1C`: TO — define a class table (template).

       TO1C: JSR @.AMPC ; STA 0,TONAM ; STAF ARG0     ; the class name
             JSR @.LMPC ; STA 0,TOPT                   ; remember the message pointer
             TO2: count atomic tokens (LOAD <= MXATM) -> TOCT
             TO3: table mask/size 2^(2N)+4 ; LAL4 ; fill with NIL
             TO4: table[0] = MASTER ; table[1] = TMASK
             TO5: loop over declared atoms; ':' (QCOLN) ends a section (stores ARSIZ =
                  TOCT, zeroes it); otherwise TABLE[SPUT atom] = base + BOFFS offset
                  (activation: ARG0+ ; instance: 0+ ; class: NIL)
             PUTCD: ARSIZ = last count ; SPUT "@DO" ; "@SIZE" = INSIZ ;
                    TABLE+2 = ARSIZ+BOFFS ; TABLE+3 = DOLOC ; "@TITL" = name ;
                    PUT GLOB[TONAM] = TABLE ; REFD ; JMP @.EVAL
    Model: the template is a dict bound in GLOB under its name:
       {"@TITL": name, "@DO": "", "@SIZE": n_inst, "act": [...], "ins": [...],
        "cls": [...], "table": {atom: offset-or-None}}
    Atoms are the identifier tokens; ':' starts the next section (act → ins → cls);
    the first non-identifier token ends the declaration (PUTCD)."""
    m.trace.append("TO1")
    name = _next_token(m)
    if name.endswith(":"):
        name = name[:-1]
    if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name or ""):
        raise ST72Error(f"TO1: class name expected, got {name!r}")
    order = ["act", "ins", "cls"]
    sections: dict[str, list] = {"act": [], "ins": [], "cls": []}
    cursec = 0
    while True:
        tok = _peek_token(m)
        if tok == ":":
            _next_token(m)
            if cursec < 2:
                cursec += 1
            continue
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", tok or "") and tok not in TAB1:
            _next_token(m)
            sections[order[cursec]].append(tok)
            continue
        break
    table: dict = {}
    for i, a in enumerate(sections["act"]):
        table[a] = f"ARG{i}"                       # activation: ARG0 + offset
    for i, a in enumerate(sections["ins"]):
        table[a] = i                               # instance offset
    for a in sections["cls"]:
        table[a] = None                            # class value = NIL
    tpl = {"@TITL": name, "@DO": "", "@SIZE": len(sections["ins"]),
           "act": sections["act"], "ins": sections["ins"], "cls": sections["cls"],
           "table": table, "__class__": "template"}
    m.glob[name] = tpl                             # PUT GLOB, VALUE, TABLE ; REFD
    m.a0 = name
    SVAL(m)
    return ARET(m)


def EQ1(m: Interp):
    """CODE 15, entry 0o2233 — CODE.SR `EQ1C`: EQ — POINTER COMPARE.

       EQ1C: JSR @.FECH ; JSR @.REFI ; STAF ARG0      ; first operand → ARG0
             JSR @.FECH ; STA 0,EQX                    ; second operand → EQX
             LDAF ARG0 ; LDA 1,EQX ; SEQ 0,1           ; equal?
             JMP @.FALS                                ; no → false
             JMP @.ERET                                ; yes → return (VALUE = 2nd op)
    Model: the two FECH values are compared with == (objects are Python values; the
    image compares pointers)."""
    m.trace.append("EQ1")
    v1 = FECH(m)                                     # JSR @.FECH ; STAF ARG0
    v2 = FECH(m)                                     # JSR @.FECH ; STA 0,EQX
    if v1 == v2:
        return ERET(m)
    return FALS(m)


# ------------------------------------------------------------ screen composition
# Layout constants observed on the booted image screen (see st72_pygame.py,
# display_parity.py): banner rows 512..527, box border, 14-row lines from 528.
BOX_LEFT, BOX_RIGHT = 14, 496
BOX_TOP, BOX_BOTTOM = 512, 682
LINE_Y0, LINE_H, N_LINES = 528, 14, 11
WINDOW_Y0, WINDOW_SLOTS = 514, 12     # scrollable text window: 12 slots of 14 rows (banner is slot 0)
TEXT_X, PROMPT_X, OUT_X = 32, 16, 16
PROMPT_BOX = [0o7740, 0o17760, 0o14060, 0o14060, 0o14060, 0o14060, 0o14060,
              0o14060, 0o34070, 0o57764, 0o107742, 0o172536, 0o25250, 0o17760]
# error frame (measured from nova_emulator for `x _ 5` and `x`): rectangle x=62..481,
# y=top..top+143, 2-px border; error text at (64, input row), title "vector:" at
# (64, input row + 14), 16x9 cursor arrow at x=118 rows +2..+10, message content at
# x=134, prompt box at (64, input row + 28).
FRAME_LEFT, FRAME_RIGHT, FRAME_H = 62, 481, 144
ERR_CURSOR = [0xF030, 0xFC38, 0x7FFC, 0x3FFE, 0x3FFF, 0x3FFE, 0x7FFC, 0xFC38, 0xF030]


def _set_pixel(m: Interp, x: int, y: int, on: bool = True) -> None:
    if not (0 <= x < SCREEN_W and 0 <= y < SCREEN_H):
        return
    i = y * RASTER + x // 16
    bit = 15 - (x % 16)
    if on:
        m.screen[i] |= 1 << bit
    else:
        m.screen[i] &= ~(1 << bit) & 0xFFFF


def _draw_glyph_at(m: Interp, code: int, x: int, ybase: int) -> int:
    """Draw one image glyph at (x, ybase + hd) via CONVERT; return the next x."""
    ent = st72_font.FONT.get(code) or st72_font.FONT[32]
    hd, xh, width, rows = ent
    if xh > 0:
        CONVERT(m, code, x, ybase + hd)
    return x + width


def _draw_out_text(m: Interp, text: str, x: int, ybase: int) -> int:
    """Draw an output line's text.  A negative number has the image's own layout
    (measured from nova_emulator for `0 - 1` and `0 - 12`): a 7-pixel bar at
    x+2..x+8, rows y+2 and y+3, then the digits from x+10 (the digits' glyphs are
    the normal font; a positive multi-digit result already matches the image)."""
    if re.match(r"^-\d+$", text):
        for r in (2, 3):
            for dx in range(2, 9):
                _set_pixel(m, x + dx, ybase + r)
        x += 10
        for ch in text[1:]:
            x = _draw_glyph_at(m, ord(ch), x, ybase)
        return x
    for ch in text:
        x = _draw_glyph_at(m, ord(ch), x, ybase)
    return x


def compose_screen(m: Interp) -> list[int]:
    """Compose the whole 512x684 bitmap in m.screen from the model's lines:

      rows 512..513   top border (stays fixed when the text scrolls)
      rows 512..683   box border: left cols 14-15, right cols 496-497, bottom 682-683
      rows 514..681   the scrollable text window: 12 slots of 14 rows, WINDOW_SLOTS.
                      Slot 0 starts as the banner (st72_font.BANNER at rows 512..527,
                      which includes the top border); the rest are the model's lines
                      plus the current input line.  When the logical list [banner] +
                      lines + input is longer than 12 slots, the oldest entries scroll
                      off the top (measured in nova_emulator: after six 2-line entries
                      the window shows out1, in2, out2, ..., out6, prompt, with out1 at
                      y=514).
                      input lines draw the prompt box glyph at x=16, chars from x=32
                      (image glyphs via CONVERT) and the do-it bar after the last char;
                      output lines start at x=16 (negative numbers use _draw_out_text)."""
    m.screen = [0] * (SCREEN_H * RASTER)
    for y in range(BOX_TOP, BOX_BOTTOM + 2):
        _set_pixel(m, BOX_LEFT, y)
        _set_pixel(m, BOX_LEFT + 1, y)
        _set_pixel(m, BOX_RIGHT, y)
        _set_pixel(m, BOX_RIGHT + 1, y)
    for x in range(BOX_LEFT, BOX_RIGHT + 2):
        _set_pixel(m, x, BOX_TOP)
        _set_pixel(m, x, BOX_TOP + 1)
        _set_pixel(m, x, BOX_BOTTOM)
        _set_pixel(m, x, BOX_BOTTOM + 1)
    if m.err_frame is not None:
        items: list[Any] = [None] + list(m.lines)        # new prompt is inside the frame
    else:
        items = [None] + list(m.lines) + [("in", m.cur, False)]
    visible = items[-WINDOW_SLOTS:]
    for slot, item in enumerate(visible):
        if item is None:                             # banner still at the top
            for i, row in enumerate(st72_font.BANNER):
                base = (BOX_TOP + i) * RASTER
                m.screen[base:base + RASTER] = row
            continue
        kind, text, bar = item
        y = WINDOW_Y0 + slot * LINE_H
        if kind == "in":
            for r, w in enumerate(PROMPT_BOX):
                if r >= LINE_H:
                    break
                for bit in range(16):
                    if (w >> (15 - bit)) & 1:
                        _set_pixel(m, PROMPT_X + bit, y + r)
            x = TEXT_X
            for ch in text:
                x = _draw_glyph_at(m, ord(ch), x, y)
            if bar:                                  # do-it echo bar (as on the image)
                for r in list(range(1, 9)) + [10, 11, 12]:
                    for dx in (2, 3, 4):
                        _set_pixel(m, x + dx, y + r)
        else:
            _draw_out_text(m, text, OUT_X, y)
    if m.err_frame is not None and m.lines:
        # the frame is anchored at the input line's row (the last line entry)
        slot = len(visible) - 1
        _draw_error_frame(m, WINDOW_Y0 + slot * LINE_H)
    return m.screen


def _draw_error_frame(m: Interp, y_input: int) -> None:
    """Draw the image's error frame (geometry measured from nova_emulator): clears a
    144-row rectangle x=62..481 starting two rows above the input row, draws its 2-px
    border, the error text at (64, y_input), then the vector line at y_input+14:
    "vector:" at x=64, the 16x9 cursor arrow at x=118 (rows +2..+10), the message
    content at x=134; and the prompt box at (64, y_input+28) with any typed text at
    x=80."""
    top = y_input - 2
    bottom = top + FRAME_H - 1
    for y in range(top, bottom + 1):
        for x in range(FRAME_LEFT, FRAME_RIGHT + 1):
            _set_pixel(m, x, y, False)
    for x in range(FRAME_LEFT, FRAME_RIGHT + 1):
        _set_pixel(m, x, top)
        _set_pixel(m, x, top + 1)
        _set_pixel(m, x, bottom - 1)
        _set_pixel(m, x, bottom)
    for y in range(top, bottom + 1):
        _set_pixel(m, FRAME_LEFT, y)
        _set_pixel(m, FRAME_LEFT + 1, y)
        _set_pixel(m, FRAME_RIGHT - 1, y)
        _set_pixel(m, FRAME_RIGHT, y)
    ef = m.err_frame
    assert ef is not None
    x = 64
    for ch in ef.get("err", ""):
        x = _draw_glyph_at(m, ord(ch), x, y_input)
    y_title = y_input + LINE_H
    x = 64
    for ch in "vector:":
        x = _draw_glyph_at(m, ord(ch), x, y_title)
    for r, bits in enumerate(ERR_CURSOR):
        for k in range(16):
            if (bits >> (15 - k)) & 1:
                _set_pixel(m, 118 + k, y_title + 2 + r)
    x = 134
    for ch in ef.get("content", ""):
        if ch == " ":
            x += 4
        else:
            x = _draw_glyph_at(m, ord(ch), x, y_title)
    y_prompt = y_input + 2 * LINE_H
    # frame body lines: start at y_input+28 (slot 0), 8 slots to the bottom border
    f_lines = list(ef.get("lines", [])) + [("in", m.cur, False)]
    for i, (kind, text, bar) in enumerate(f_lines[-8:]):
        y = y_prompt + i * LINE_H
        if kind == "in":
            for r, wd in enumerate(PROMPT_BOX):
                if r >= LINE_H:
                    break
                for bit in range(16):
                    if (wd >> (15 - bit)) & 1:
                        _set_pixel(m, 64 + bit, y + r)
            x = 80
            for ch in text:
                x = _draw_glyph_at(m, ord(ch), x, y)
            if bar:
                for r in list(range(1, 9)) + [10, 11, 12]:
                    for dx in (2, 3, 4):
                        _set_pixel(m, x + dx, y + r)
        else:
            _draw_out_text(m, text, 64, y)


def press(m: Interp, ch: str) -> Interp:
    """One key through the model: put_kb + keyboard_loop; the typed line and its
    result (or an error line) become m.lines entries on do-it, and the screen bitmap
    m.screen is recomposed.  On ST72Error the line shows "error: ..." and the
    evaluator state is reset to idle (like a fresh Interp)."""
    code = 10 if ch in ("\\", "\n") else ord(ch)
    before = len(m.out)
    err: Exception | None = None
    put_kb(m, code)
    try:
        keyboard_loop(m)
    except ST72Error as e:
        err = e
    new = "".join(m.out[before:])
    if code == 10:                                   # do-it: echo line, result line, new line
        typed = m.cur
        if m.err_frame is not None:
            # inside the open error frame: lines continue at y=input+28 (slot 0)
            if err is not None:
                m.err_frame["lines"].append(("in", typed, True))
                m.err_frame["lines"].append(("out", str(err), False))
            else:
                m.err_frame["lines"].append(("in", typed, True))
                m.err_frame["lines"].append(("out", new, False))
            m.buf = ""
            m.cur = ""
            m.out = []
            m.msg = None
            compose_screen(m)
            return m
        m.lines.append(("in", typed, True))
        if err is not None:
            # the image prints the error at x=64 on the input row and opens the
            # "vector:" frame with the message content (no separate error line)
            m.err_frame = {"err": str(err), "content": " ".join(_tokenize(typed)),
                           "lines": []}
            m.buf = ""
            m.cur = ""
            m.value = None
            m.last_result = None
            m.frames = [Frame("eval")]
            m.pos = 0
            m.src = ""
            m.waiting = False
            m.out = []
            m.msg = None
        else:
            m.err_frame = None
            m.lines.append(("out", new, False))
        m.cur = ""
        if len(m.lines) > 200:                       # keep the history bounded; the
            del m.lines[:-200]                       # window shows the last 12 slots
    else:
        m.cur += new or ch
    compose_screen(m)
    return m


def _read_list(m: Interp) -> list:
    """The typed line from the keyboard queue up to the do-it code 10 (or an empty
    queue), split into tokens; nested "(" ")" become nested Python lists, digit tokens
    become ints.  Shared by READ1 and USERL (both call CRUTCH.SR READC in the image)."""
    chars = []
    while True:
        c = KBCKC(m)
        if c is None or c == 10:
            break
        chars.append(chr(c))
    toks = re.findall(r"\(|\)|[^\s()]+", "".join(chars))
    stack: list[list] = [[]]
    for t in toks:
        if t == "(":
            new: list = []
            stack[-1].append(new)
            stack.append(new)
        elif t == ")":
            if len(stack) > 1:
                stack.pop()
        else:
            stack[-1].append(int(t) if t.isdigit() else t)
    return stack[0]


# ------------------------------------------------------------ display bitmap ops
SCREEN_W, SCREEN_H, RASTER = 512, 684, 32        # Alto display, same as nova_emulator.py


def _arg_int(v: Any) -> int:
    if isinstance(v, int):
        return v
    if isinstance(v, str) and v.lstrip("-").isdigit():
        return int(v)
    raise ST72Error(f"display op: not an integer argument: {v!r}")


def _rect_apply(m: Interp, x: int, w: int, y: int, h: int, value: int = 0,
                complement: bool = False) -> bool:
    """Set / clear / complement the pixels of a rectangle in m.screen (word rows of 32
    16-bit words, bit 15 = leftmost pixel), clipped to the display.  Returns False when
    the rectangle does not intersect the display."""
    x0, x1 = max(0, x), min(SCREEN_W, x + w)
    y0, y1 = max(0, y), min(SCREEN_H, y + h)
    if x0 >= x1 or y0 >= y1:
        return False
    for yy in range(y0, y1):
        base = yy * RASTER
        for wx in range(x0 // 16, (x1 - 1) // 16 + 1):
            pa, pb = max(x0, wx * 16), min(x1, wx * 16 + 16)
            mask = 0
            for px in range(pa, pb):
                mask |= 1 << (15 - (px - wx * 16))
            idx = base + wx
            if complement:
                m.screen[idx] ^= mask
            elif value & 1:
                m.screen[idx] |= mask
            else:
                m.screen[idx] &= ~mask & 0xFFFF
    return True


def _rect_move(m: Interp, sx: int, w: int, sy: int, dx: int, dy: int, h: int,
               mode: int, clear_source: bool) -> None:
    """STBLT / STBCL: move a w×h rectangle from (sx,sy) to (dx,dy).  mode 0 clears the
    destination rectangle before OR-ing the source (overwrite); mode 1 overlays.  With
    clear_source the source pixels outside the destination intersection are cleared."""
    snap = list(m.screen)                        # read source from a snapshot (overlap)
    rows = []
    for r in range(h):
        yy = sy + r
        row = []
        for c in range(w):
            xx = sx + c
            if 0 <= xx < SCREEN_W and 0 <= yy < SCREEN_H:
                row.append((snap[yy * RASTER + xx // 16] >> (15 - xx % 16)) & 1)
            else:
                row.append(0)
        rows.append(row)
    if mode == 0:
        _rect_apply(m, dx, w, dy, h, value=0)
    for r in range(h):
        yy = dy + r
        if not 0 <= yy < SCREEN_H:
            continue
        for c in range(w):
            xx = dx + c
            if 0 <= xx < SCREEN_W and rows[r][c]:
                m.screen[yy * RASTER + xx // 16] |= 1 << (15 - xx % 16)
    if clear_source:
        ix0, ix1 = max(sx, dx), min(sx + w, dx + w)
        iy0, iy1 = max(sy, dy), min(sy + h, dy + h)
        for r in range(h):
            yy = sy + r
            if not 0 <= yy < SCREEN_H:
                continue
            for c in range(w):
                xx = sx + c
                if not 0 <= xx < SCREEN_W:
                    continue
                if ix0 <= xx < ix1 and iy0 <= yy < iy1:
                    continue
                m.screen[yy * RASTER + xx // 16] &= ~(1 << (15 - xx % 16)) & 0xFFFF


# ------------------------------------------------------------ turtle + mouse + ether
def _turtle_setpix(m: Interp, x: int, y: int, color: int,
                   frame: tuple | list | None = None) -> None:
    """TURTL.SR G1: the frame FRM (XMIN, XMAX, YMIN, YMAX) is intersected with the
    screen; the model takes the turtle state's "FRM" as (xmin, xmax, ymin, ymax)
    inclusive bounds (None = no frame)."""
    if frame is not None and len(frame) == 4:
        xmin, xmax, ymin, ymax = frame
        if not (xmin <= x <= xmax and ymin <= y <= ymax):
            return
    if not (0 <= x < SCREEN_W and 0 <= y < SCREEN_H):
        return
    i = y * RASTER + x // 16
    bit = 1 << (15 - x % 16)
    if color == 1:                               # 1 = black ink
        m.screen[i] |= bit
    elif color == 0:                             # 0 = white (erase)
        m.screen[i] &= ~bit & 0xFFFF
    else:                                        # 2 = xor
        m.screen[i] ^= bit


def _turtle_line(m: Interp, x0: float, y0: float, x1: float, y1: float,
                 color: int, width: int, frame: tuple | list | None = None) -> None:
    """Rasterise a turtle vector into m.screen (Bresenham; width 1..8 thickened by a
    square of half-size (w-1)//2 around each point), clipped to the FRM frame."""
    x0i, y0i, x1i, y1i = int(round(x0)), int(round(y0)), int(round(x1)), int(round(y1))
    w = max(1, min(8, int(width or 1)))
    dx, dy = abs(x1i - x0i), abs(y1i - y0i)
    sx = 1 if x0i < x1i else -1
    sy = 1 if y0i < y1i else -1
    err = dx - dy
    off = (w - 1) // 2
    while True:
        for ox in range(-off, off + 1):
            for oy in range(-off, off + 1):
                _turtle_setpix(m, x0i + ox, y0i + oy, color, frame)
        if x0i == x1i and y0i == y1i:
            break
        e2 = 2 * err
        if e2 > -dy:
            err -= dy
            x0i += sx
        if e2 < dx:
            err += dx
            y0i += sy


def FCODE(m: Interp):
    """CODE 50 — SMFCODE.SR `FCODEC`: CODE escape from Smalltalk, the file functions.

       FCODEC: LDA 0,VALUE ; JSR @.IVAL ; STA 0,FAC0     ; command number
               LDAF INST ; MOV 0,2 ; SNN 2,2 ; JSR @.ERR  ; needs a file instance
               JSR .+1 ; ADD 0,3 ; JMP 1,3                ; FTAB dispatch
       FTAB (SMFCODE.SR):  1 LKENT lookup or enter    2 LOOK lookup
         3 ENTR enter new file    4 SETRB set to page,char (read only)
         5 SETWB set to page,char 6 GETW   7 PUTW   8 FLODM load VM
         9 FSAVM save VM         10 FEOF  11 REWIND 12 FLUSH  13 SETEOF
         14 FSHORT shorten       15 FDEL  16 GETS   17 PUTS  18 RELSET
         19 ENTD enter directory 20 FPAGE 21 FRSEQ  22 FWSEQ 23 RENM  24 FEXIST
       Helpers: GINT1/GINT2 FECH one/two integers; GARG FECH an object;
       SPRIN/ERRET store INST as the value and return passively (ERET);
       RVAL/ARRET intern AC0 and return actively (ARET).
    Model: the file store is m.files {name: {"words": [16-bit words], "pos": int,
    "ro": bool}}; m.inst is the current file handle dict {"__file__": True, "name"}.
    Positions are word indices (SETRB/SETWB page,char = page*256 + char).  Modelled:
    1-7, 10-15, 18, 19, 21-24, plus 8 FLODM (load m.mem from a snapshot the file
    holds as [count, addr, val, ...]; returns FALS like INOUT's load), 9 FSAVM
    (write that snapshot of m.mem; VM objects other than numeric memory are not
    saved), 16 GETS (read len(dest) char words into a str/list destination, value =
    destination, ARET), 17 PUTS (write a str/list as char words, ERET).  Not
    modelled (raises ST72Error): 20 FPAGE (hardware page I/O)."""
    m.trace.append("FCODE")
    cmd = m.value
    if isinstance(cmd, str) and cmd.isdigit():
        cmd = int(cmd)
    if not isinstance(cmd, int):
        raise ST72Error(f"FCODE: VALUE is not an integer command: {cmd!r}")
    inst = m.inst
    if not isinstance(inst, dict):
        raise ST72Error("FCODE: a file instance (dict) is required in INST")
    name = inst.get("name")
    files = m.files
    f = files.get(name) if isinstance(name, str) else None

    def need_file() -> dict:
        if f is None:
            raise ST72Error(f"FCODE: no open file {name!r}")
        return f

    def arg_int() -> int:
        return _arg_int(FECH(m))

    def sp_ret():                                # SPRIN: value = INST, passive return
        m.a0 = inst
        SVAL(m)
        return ERET(m)

    def rv_ret(val: int):                        # RVAL: INTN/SVLI, ARET
        m.a0 = val & 0xFFFF
        m.value = INTN(m.a0)
        SVLI(m)
        return ARET(m)

    def valid_name() -> bool:
        return isinstance(name, str) and len(name) > 0

    if cmd == 1:                                 # LKENT: lookup or enter
        if not valid_name():
            return FALS(m)
        if f is None:
            files[name] = {"words": [], "pos": 0, "ro": False}
        else:
            f["pos"] = 0
        return sp_ret()
    if cmd == 2:                                 # LOOK: lookup only
        if not valid_name() or f is None:
            return FALS(m)
        f["pos"] = 0
        return sp_ret()
    if cmd in (3, 19):                           # ENTR / ENTD: enter a new file
        if not valid_name() or f is not None:
            return FALS(m)
        files[name] = {"words": [], "pos": 0, "ro": False}
        return sp_ret()
    if cmd in (4, 5):                            # SETRB / SETWB: page, char
        page, ch = arg_int(), arg_int()
        f = need_file()
        if cmd == 5 and f["ro"]:
            raise ST72Error("FCODE: file is read-only")
        f["pos"] = page * 256 + ch
        return sp_ret()
    if cmd == 6:                                 # GETW: read one word
        f = need_file()
        if f["pos"] >= len(f["words"]):
            raise ST72Error("FCODE: GETW past end of file")
        w = f["words"][f["pos"]]
        f["pos"] += 1
        return rv_ret(w)
    if cmd == 7:                                 # PUTW: write one word
        val = arg_int() & 0xFFFF
        f = need_file()
        if f["ro"]:
            raise ST72Error("FCODE: file is read-only")
        while len(f["words"]) <= f["pos"]:
            f["words"].append(0)
        f["words"][f["pos"]] = val
        f["pos"] += 1
        return sp_ret()
    if cmd == 8:                                 # FLODM: load memory from the file
        f = need_file()
        w = f["words"]
        if not w:
            raise ST72Error("FCODE: FLODM: empty file")
        n = w[0]
        if len(w) < 1 + 2 * n:
            raise ST72Error("FCODE: FLODM: truncated snapshot")
        snap = {w[1 + 2 * i] & 0xFFFF: w[2 + 2 * i] & 0xFFFF for i in range(n)}
        m.mem.clear()
        m.mem.update(snap)
        f["pos"] = 1 + 2 * n
        return FALS(m)                           # INOUT: load returns false
    if cmd == 9:                                 # FSAVM: save memory into the file
        f = need_file()
        if f["ro"]:
            raise ST72Error("FCODE: file is read-only")
        ents = sorted(m.mem.items())
        f["words"] = [len(ents)] + [x for k, v in ents
                                    for x in (k & 0xFFFF, v & 0xFFFF)]
        f["pos"] = len(f["words"])
        return ERET(m)
    if cmd == 16:                               # GETS: file chars -> string object
        dest = FECH(m)                           # GARG: the destination string
        if isinstance(dest, str):
            n = len(dest)
        elif isinstance(dest, list):
            n = len(dest)
        else:
            raise ST72Error(f"FCODE: GETS destination must be str or list: {dest!r}")
        f = need_file()
        if f["pos"] + n > len(f["words"]):
            raise ST72Error("FCODE: GETS past end of file")
        chars = [w & 0xFF for w in f["words"][f["pos"]:f["pos"] + n]]
        f["pos"] += n
        if isinstance(dest, list):
            dest[:] = chars
            res: Any = dest
        else:
            res = "".join(chr(c) for c in chars)
        m.a0 = res
        SVAL(m)
        return ARET(m)                           # ARRET: active return, value kept
    if cmd == 17:                               # PUTS: string object -> file chars
        src = FECH(m)                            # FECH the string to write
        if isinstance(src, str):
            chars = [ord(c) & 0xFF for c in src]
        elif isinstance(src, list):
            chars = [int(c) & 0xFF for c in src]
        else:
            raise ST72Error(f"FCODE: PUTS source must be str or list: {src!r}")
        f = need_file()
        if f["ro"]:
            raise ST72Error("FCODE: file is read-only")
        for c in chars:
            while len(f["words"]) <= f["pos"]:
                f["words"].append(0)
            f["words"][f["pos"]] = c
            f["pos"] += 1
        return ERET(m)                           # ERRET: passive return
    if cmd == 20:
        raise ST72Error("FCODE: command 20 (FPAGE page I/O) not modelled")
    if cmd == 10:                                # FEOF: at end → INST, else FALS
        f = need_file()
        if f["pos"] >= len(f["words"]):
            return sp_ret()
        return FALS(m)
    if cmd == 11:                                # REWIND
        need_file()["pos"] = 0
        return sp_ret()
    if cmd == 12:                                # FLUSH (no buffering in the model)
        need_file()
        return sp_ret()
    if cmd == 13:                                # SETEOF: position to end
        f = need_file()
        f["pos"] = len(f["words"])
        return sp_ret()
    if cmd == 14:                                # FSHORT: shorten to page, char
        page, ch = arg_int(), arg_int()
        f = need_file()
        n = page * 256 + ch
        if f["ro"] or n > len(f["words"]):
            return FALS(m)
        del f["words"][n:]
        f["pos"] = min(f["pos"], n)
        return sp_ret()
    if cmd == 15:                                # FDEL: delete the file
        if f is None:
            return FALS(m)
        del files[name]
        return ERET(m)
    if cmd == 18:                                # RELSET: relative position
        n = arg_int()
        f = need_file()
        f["pos"] = max(0, f["pos"] + n)
        return sp_ret()
    if cmd == 21:                                # FRSEQ: file words -> memory
        addr, count = arg_int(), arg_int()
        f = need_file()
        for i in range(max(0, count)):
            w = f["words"][f["pos"]] if f["pos"] < len(f["words"]) else 0
            f["pos"] += 1
            m.mem[addr + i] = w & 0xFFFF
        return sp_ret()
    if cmd == 22:                                # FWSEQ: memory words -> file
        addr, count = arg_int(), arg_int()
        f = need_file()
        if f["ro"]:
            raise ST72Error("FCODE: file is read-only")
        for i in range(max(0, count)):
            while len(f["words"]) <= f["pos"]:
                f["words"].append(0)
            f["words"][f["pos"]] = m.mem.get(addr + i, 0) & 0xFFFF
            f["pos"] += 1
        return sp_ret()
    if cmd == 23:                                # RENM: rename
        new = FECH(m)                            # GARG: the new name object
        if not isinstance(new, str) or not new or f is None or new in files:
            raise ST72Error("FCODE: rename failed")
        files[new] = files.pop(name)
        inst["name"] = new
        return ERET(m)
    if cmd == 24:                                # FEXIST: file exists?
        if valid_name() and f is not None:
            return ERET(m)
        return FALS(m)
    raise ST72Error(f"FCODE: unknown command {cmd}")


def TURTL(m: Interp):
    """CODE 21 — TURTL.SR `TURTLC`: turtle graphics.

       TURTLC: LDAF INST ; SNN 0,0 ; JMP @.EVAL     ; INST nil -> let Smalltalk ISNEW
               peek next token: '.' or NIL -> PARET  ; value = INST, ERET
               'go'   -> GO:   AMPC ; GTINS ; FECH length ; DOGOC ; PTINS ; JMP TURTLC
               'goto' -> GOTO: AMPC ; GTINS ; FECH x ; FECH y ; draw vector ; PTINS
               'turn' -> TURN: AMPC ; FECH deg ; DIREC = (DIREC + deg) mod 360 ;
                               JMP TURTLC
               else   -> JMP @.EVAL
       Instance fields (TURTL.SR): STATE, PENDN (=0 pen up), COLOR (0 white, 1 black,
       2 xor), WIDTH (clamped 0..8), DIREC (0..359, up=270), X/FX, Y/FY, FRM.
    Model: the turtle instance is a dict in m.inst with those field names (PENDN,
    COLOR, WIDTH, DIREC, X, FX, Y, FY); lines are rasterised into m.screen with
    dx = cos(dir)*len, dy = sin(dir)*len (y grows downward, so up = 270);
    FX/FY hold the fractional part as a float; the Smalltalk clipping frame FRM is
    not applied.  With pen up (PENDN = 0) the turtle moves without drawing."""
    m.trace.append("TURTL")
    if m.inst is None:
        return ERET(m)                           # JMP @.EVAL (ISNEW in Smalltalk)
    if not isinstance(m.inst, dict):
        raise ST72Error(f"TURTL: INST is not a turtle state dict: {m.inst!r}")
    st = m.inst
    for k, v in (("PENDN", 0), ("COLOR", 0), ("WIDTH", 1), ("DIREC", 0),
                 ("X", 0), ("FX", 0), ("Y", 0), ("FY", 0)):
        st.setdefault(k, v)
    while True:
        tok = _peek_token(m)
        if tok in ("", "."):
            m.a0 = st
            SVAL(m)
            return ERET(m)                       # PARET
        if tok == "go":
            _next_token(m)
            dist = int(FECH(m))
            rad = math.radians(st["DIREC"])
            x0 = st["X"] + st["FX"]
            y0 = st["Y"] + st["FY"]
            ddx, ddy = math.cos(rad) * dist, math.sin(rad) * dist
            if st["PENDN"] != 0:
                _turtle_line(m, x0, y0, x0 + ddx, y0 + ddy, st["COLOR"], st["WIDTH"],
                             st.get("FRM"))
            tot = x0 + ddx
            st["X"] = math.floor(tot)
            st["FX"] = tot - st["X"]
            tot = y0 + ddy
            st["Y"] = math.floor(tot)
            st["FY"] = tot - st["Y"]
            continue
        if tok == "goto":
            _next_token(m)
            nx, ny = int(FECH(m)), int(FECH(m))  # GTINX (X), GTINY (Y)
            x0 = st["X"] + st["FX"]
            y0 = st["Y"] + st["FY"]
            if st["PENDN"] != 0:
                _turtle_line(m, x0, y0, nx, ny, st["COLOR"], st["WIDTH"],
                             st.get("FRM"))
            st["X"], st["FX"], st["Y"], st["FY"] = nx, 0, ny, 0   # GFINX/GFINY
            continue
        if tok == "turn":
            _next_token(m)
            deg = int(FECH(m))
            st["DIREC"] = (st["DIREC"] + deg) % 360
            continue
        return ERET(m)                           # JMP @.EVAL (out to Smalltalk)


def _mouse_x_adjust(tab: int) -> int:
    """MOUSEC XTAB (ALTINIT.SR): adjust mouse X by the DCB tab word:
       SP 1,1 (skip if tab >= 0) ; MOVR 1,1 (one-bit right shift when tab < 0) ;
       LDA 2,TMASK (0o17400) ; AND 2,1 ; MOVS 1,1 (swap bytes) ; LEF2, LEF2 (*16) ;
       SUB 1,0.  With the image's DCB word 0o1040 this is 32."""
    if tab & 0x8000:
        tab = (tab >> 1) & 0x7FFF
    v = tab & 0o17400
    v = ((v & 0xFF) << 8) | ((v >> 8) & 0xFF)
    return (v << 4) & 0xFFFF


def MOUSE(m: Interp):
    """CODE 35 — ALTINIT.SR `MOUSEC`: the mouse call.

       MOUSEC: ZER 1,1 ; JSR @.LARG ; JSR @.IVAL       ; arg = ARG0
               SP 0,0 ; JMP MERR                         ; negative -> error
               LDA 1,C8 (8) ; SLT 0,1 ; JMP MXY          ; arg < 8 -> buttons
               LDA 2,BLOC (0o177030) ; LDA 1,0,2 ; COM 1,1 ; AND 1,0
       MRET:   JSR @.INTN ; JSR @.SVLI ; JMP @.EVAL
       MXY:    arg-8 ; SZR -> MERR (arg > 9) ; LDA 2,MLOC (XMOUS)
               arg == 0 -> X: LDA 0,0,2 ; adjust by the DCB tab word
               else     -> Y: LDA 0,1,2
       MERR:   JSR @.QERR ; .TXT "Mouse arg not in range 0-9."
    Model: arg 0..7 -> (~m.mouse_btn) & arg (button word 0o177030 is active low;
    m.mouse_btn defaults to 0o177777 = no button down); arg 8 -> m.mouse_x minus the
    DCB tab-word adjustment _mouse_x_adjust(m.mouse_tab) (image DCB word 1); arg 9 ->
    m.mouse_y; other args (negative or > 9) raise the QERR text."""
    m.trace.append("MOUSE")
    a = cur(m).args
    if not a:
        raise ST72Error("MOUSE: frame has no ARG0")
    arg = _arg_int(a[0])
    if arg < 0 or arg > 9:
        raise ST72Error("Mouse arg not in range 0-9.")
    if arg < 8:
        res = (~m.mouse_btn) & arg & 0xFFFF      # COM 1,1 ; AND 1,0
    elif arg == 8:
        res = (m.mouse_x - _mouse_x_adjust(m.mouse_tab)) & 0xFFFF
    else:
        res = m.mouse_y & 0xFFFF
    m.a0 = res
    m.value = INTN(res)
    SVLI(m)
    return ERET(m)


def ONEWAY(m: Interp):
    """CODE 33 — BLAST.SR `ONEC` (file header TWOWAY.SR): transmit one Ethernet packet.

       ONEC: jsr blast (zero the post/interrupt/load locations; SIO command 3 ether
             reset; SIO command 1 ether output; wait until @eploc != 0) ;
             jmp exit (JSR @.INTN ; JSR @.SVAL ; JSR @.ARET) — post code in AC0.
    Model: there is no Ethernet device; the packet is not transmitted and the post
    code is 0 (the model returns 0 as the value)."""
    m.trace.append("ONEWAY")
    m.a0 = 0
    m.value = INTN(0)
    SVAL(m)
    return ARET(m)


def TWOWAY(m: Interp):
    """CODE 34 — BLAST.SR `TWOC`: send a packet, then start the receiver.

       TWOC: jsr blast (send; post code in AC0) ; mov 0,2 (save post code) ;
             zero eploc ; SIO command 2 (bits for ether input) ; mov 2,0 ;
             jmp exit (INTN ; SVAL ; ARET) — transmit post code in AC0.
    Model: no Ethernet device: nothing is sent or received and the post code is 0."""
    m.trace.append("TWOWAY")
    m.a0 = 0
    m.value = INTN(0)
    SVAL(m)
    return ARET(m)


def X1(m: Interp):
    """CODE 0/23/41/44..49 — COMM.SR `X1C`: INVALID CODE ESCAPE.

       X1C: JSR @.QERR ; .TXT "INVALID CODE ESCAPE."
       The CODE0 table points every unused slot at X1; CODESC also jumps here when the
       code number is out of range (SLEU vs CMAX)."""
    m.trace.append("X1")
    raise ST72Error("INVALID CODE ESCAPE.")


def VFLUSH(m: Interp):
    """CODE 32 — ALTINIT.SR `FLUSHC`: display flush.

       FLUSHC: JMP @.EVAL    ;DUMMIED, SINCE NO PAGING
       The routine is a no-op in this build (no paging): the image simply returns to
       the evaluator, so the model leaves the value untouched and returns."""
    m.trace.append("VFLUSH")
    return ERET(m)


def JUNTA(m: Interp):
    """CODE 31 — ALTINIT.SR `JUNTAC`: expand VMEM to fill the Alto.

       JUNTAC: DIR ; JSRII .NEWP1 (install page 1)
               LDA 0,@.MEMBI ; LDA 2,@.LAST ; INCZR 2,2 ; MOVZL 2,2
               STA 2,@.MEMBI ; LDA 1,@.MEMSI ; JSR @.MOVE   ; move VMEM to the end
               JSR ALDIS                                    ; allocate the display
               JSR @.PNT ; CTABL-. ; JSRII .CLR ; .-.        ; clear the display
               EIR ; JMP @.EVAL
    Model: VMEM relocation/page 1 switching is not modelled (the model's memory is a
    Python dict); the visible effect is the cleared display — m.screen is blanked."""
    m.trace.append("JUNTA")
    m.screen = [0] * (SCREEN_H * RASTER)
    return ERET(m)


def XPAND(m: Interp):
    """CODE 38 — ALTINIT.SR `XPANDC`: change the display height.

       XPANDC: LDAF ARG0 ; JSR @.IVAL        ; AC0 = argument
               LDA 1,.DHITE ; SUB 0,1         ; AC1 = DHITE - arg
               LDA 0,MINHT ; SLE 0,1 ; MOV 0,1 ; DHITE = max(MINHT, AC1)
               STA 1,.DHITE ; JSR ALDIS ; JMP @.EVAL
       MINHT: 70 (octal = 56 rows: don't let DHITE get smaller than 56).
    Model: m.dhite (default 684 rows, the booted display height .DHITE = 0o1254) is
    updated with the same clamp; ALDIS relocation is not modelled."""
    m.trace.append("XPAND")
    a = cur(m).args
    if not a:
        raise ST72Error("XPAND: frame has no ARG0")
    arg = _arg_int(a[0])
    m.dhite = max(56, m.dhite - arg)            # MINHT = 0o70 = 56
    return ERET(m)


def SSCOD(m: Interp):
    """CODE 40 — SSCAN.SR `SSCODC`: the substrector package (@CODE entry).

       Operation codes (SSCAN.SR header):
         0  S1[LB1 to UB1] _ all BYTE        (propagate)
         1  S1[LB1 to UB1] find first BYTE
         2  S1[LB1 to UB1] find last BYTE
         3  S1[LB1 to UB1] find first non BYTE
         4  S1[LB1 to UB1] find last non BYTE
         5  S1[LB1 to UB1] _ S2[LB2 to UB2]  (copy S2 into S1)
         6  S2[LB2 to UB2] _ S1[LB1 to UB1]  (copy S1 into S2)
       Activation fields: OP, BYTE, S1, LB1, UB1, S2, LB2, UB2.
       SSCODC: jsr garg (ARG0..ARG7) ; S1 class: SCLAS string or vector ;
               byte = IVAL(BYTE) ; bound clamps lb >= 1 and ub <= length ;
               jsr sscan (jump table: PROPA, FFB, FLB, FFNB, FLNB, C12, C21) ;
               integer result -> INTN/SVLI ; strector result -> SVAL.
       Model: S1/S2 are a Python str (string; elements are character codes) or list
       (vector of ints); bounds are 1-based inclusive as in the image; finds return
       the 1-based index or 0; copies (5/6) return the destination strector; op 0
       stores chr/val into S1 (a str destination is replaced in the frame args) and
       returns the byte."""
    m.trace.append("SSCOD")
    a = cur(m).args
    if len(a) < 8:
        raise ST72Error("SSCOD: needs 8 arguments (OP, BYTE, S1, LB1, UB1, S2, LB2, UB2)")
    op = _arg_int(a[0])
    byte = _arg_int(a[1])
    s1 = a[2]
    lb1, ub1 = _arg_int(a[3]), _arg_int(a[4])
    s2 = a[5]
    lb2, ub2 = _arg_int(a[6]), _arg_int(a[7])

    def clamp(s, lb, ub):
        return max(lb, 1), min(ub, len(s))

    def get(s, i):
        v = s[i - 1]
        return ord(v) if isinstance(v, str) else int(v)

    def put(s, i, val):
        if isinstance(s, str):
            return s[:i - 1] + chr(val & 0xFF) + s[i:]
        s[i - 1] = val
        return s

    def int_result(res):
        m.a0 = res
        m.value = INTN(res)
        SVLI(m)
        return ERET(m)

    def str_result(res):
        m.a0 = res
        SVAL(m)
        return ERET(m)

    if op in (1, 2, 3, 4):
        lb1, ub1 = clamp(s1, lb1, ub1)
        idxs = list(range(lb1, ub1 + 1))
        if op in (2, 4):
            idxs.reverse()
        for i in idxs:
            hit = get(s1, i) == byte
            if hit == (op in (1, 2)):
                return int_result(i)
        return int_result(0)
    if op == 0:
        lb1, ub1 = clamp(s1, lb1, ub1)
        for i in range(lb1, ub1 + 1):
            s1 = put(s1, i, byte)
        a[2] = s1
        return int_result(byte)
    if op == 5:                                  # S1 <- S2
        lb1, ub1 = clamp(s1, lb1, ub1)
        lb2, ub2 = clamp(s2, lb2, ub2)
        n = min(ub1 - lb1 + 1, ub2 - lb2 + 1)
        for k in range(max(0, n)):
            s1 = put(s1, lb1 + k, get(s2, lb2 + k))
        a[2] = s1
        return str_result(s1)
    if op == 6:                                  # S2 <- S1
        lb1, ub1 = clamp(s1, lb1, ub1)
        lb2, ub2 = clamp(s2, lb2, ub2)
        n = min(ub1 - lb1 + 1, ub2 - lb2 + 1)
        for k in range(max(0, n)):
            s2 = put(s2, lb2 + k, get(s1, lb1 + k))
        a[5] = s2
        return str_result(s2)
    raise ST72Error(f"SSCOD: unknown operation {op}")


def STCLR(m: Interp):
    """CODE 52 — CLEAR.SR `STCLRC`: block store clear — clear/fill a display rectangle.

       STCLRC: LDA 0,FIVE ; STA 0,MSCNT ; BOTH: JSRII .GTMS (GTMES gets the 5 arguments
               from the activation record) ; CLEARC ...
       CLEARC: BASTB = table ptr ; CLRVLU = arg[4] ; JSRII .INSC (intersect source table
               with the display) ; no intersection -> return ; set XY / block store +
               mask the rectangle ; CLRTN ; JMP @.EVAL
       Clearvalue 0 = white, -1 = black (CLEAR.SR header comment).
    Model: the activation arguments are (x, width, y, height, clearvalue); the rectangle
    is applied to m.screen (the model's 512x684 Alto bitmap words), clipped to the
    display."""
    m.trace.append("STCLR")
    a = cur(m).args
    if len(a) < 5:
        raise ST72Error("STCLR: needs 5 arguments (x, width, y, height, clearvalue)")
    x, w, y, h, val = (_arg_int(v) for v in a[:5])
    _rect_apply(m, x, w, y, h, value=val)
    return ERET(m)


def STCMP(m: Interp):
    """CODE 53 — CLEAR.SR `STCMPC`: complement a display rectangle.

       STCMPC: NIL 0,0 ; STA 0,COMSW ; LDA 0,FOUR ; STA 0,MSCNT ; JMP BOTH
       (the common CLEARC path with the complement switch set; 4 arguments).
    Model: arguments (x, width, y, height); the rectangle's pixels are XOR-ed in m.screen."""
    m.trace.append("STCMP")
    a = cur(m).args
    if len(a) < 4:
        raise ST72Error("STCMP: needs 4 arguments (x, width, y, height)")
    x, w, y, h = (_arg_int(v) for v in a[:4])
    _rect_apply(m, x, w, y, h, complement=True)
    return ERET(m)


def STBLT(m: Interp):
    """CODE 54 — BLKMV.SR `STBLTC`: move a display block.

       BLKMV.SR header: 7 arguments — SRCEX, WDTH, SRCEY, HEIGHT, DESTX, DESTY, MODE;
       MODE 0 clears the destination before OR-ing the source (overwrite), MODE 1 does
       not (overlay).  STBLTC: 7 arguments from the activation record, then BLKMV.
    Model: the move is applied to m.screen (read from a snapshot so overlapping moves
    work like a block copy), clipped to the display."""
    m.trace.append("STBLT")
    a = cur(m).args
    if len(a) < 7:
        raise ST72Error("STBLT: needs 7 arguments (sx, w, sy, h, dx, dy, mode)")
    sx, w, sy, h, dx, dy, mode = (_arg_int(v) for v in a[:7])
    _rect_move(m, sx, w, sy, dx, dy, h, mode, clear_source=False)
    return ERET(m)


def STBCL(m: Interp):
    """CODE 55 — BLKMV.SR `STBCLC`: move a display block and clear the source.

       BLKMV.SR: move-and-clear simply clears the portion of the source area not
       intersecting with the destination; same 7 arguments as STBLT.
    Model: _rect_move with clear_source (source pixels outside the destination overlap
    are cleared in m.screen)."""
    m.trace.append("STBCL")
    a = cur(m).args
    if len(a) < 7:
        raise ST72Error("STBCL: needs 7 arguments (sx, w, sy, h, dx, dy, mode)")
    sx, w, sy, h, dx, dy, mode = (_arg_int(v) for v in a[:7])
    _rect_move(m, sx, w, sy, dx, dy, h, mode, clear_source=True)
    return ERET(m)


def FILIN(m: Interp):
    """CODE 16, entry 0o35460 — CRUTCH.SR `FILINC`: FILIN — open a file for reading.

       FILINC: ZER 1,1 ; JSR @.LARG ; STA 0,FI2      ; ARG0 = the atom (file) name
               JSR @.PNT ; FGET-. ; .TGET ← FGET      ; get-char now comes from the file
               LDA 0,FI2 ; LDA 1,MXATM ; SLEU 0,1 ; JMP FILERR   ; must be an atom
               LOAD (print name) ; copy pname to core
               JSR @.PNT ; FILEOF-. ; OPENAFILE(pname, DISKROCH, FILERR)
               SNZ 0,0 ; JMP FILERR ; STA 0,STREAM ; JMP @.EVAL
       FILERR: .TGET ← TTGET ; JSR @.QERR ; .TXT "filin choked!"
    Model: ARG0 is a file name (a string, or a dict with "chars"/"name"); the file is
    read and its text stored in m.file_in with m.tget = "FGET"; an unreadable file or a
    non-atom name restores m.tget = "TTGET" and raises ST72Error("filin choked!").  The
    image leaves the opened file as the character source for READ/EVAL."""
    m.trace.append("FILIN")
    args = cur(m).args
    arg0 = args[0] if args else None
    name = arg0
    if isinstance(arg0, dict):
        name = arg0.get("chars") or arg0.get("name")
    if not isinstance(name, str) or not name:
        m.tget = "TTGET"
        raise ST72Error("filin choked!")
    try:
        with open(name, "r", encoding="latin-1") as fh:
            text = fh.read()
    except OSError:
        m.tget = "TTGET"
        raise ST72Error("filin choked!")
    m.tget = "FGET"
    m.file_in = text
    return ARET(m)


def USERL(m: Interp):
    """CODE 7, entry 0o36053 — CRUTCH.SR `USERLC`: USER LOOP (PRINT EVAL READ).

       USERLC: LDA 0,VALUE ; JSR POCTC ; JSR CRLFC      ; print the value + CR LF
               LDAF ARG0 ; JSR @.REFD                  ; free the previous list
               NIL 0,0 ; STAF ARG0                     ; ARG0 = NIL
               JSRII .READ ; STAF ARG0 ; INC 0,0 ; STAF PC ; JMP @.EVAL
    Model: the value and a newline go to m.out (POCTC / CRLFC); the typed list is read
    with _read_list, installed as ARG0 (frame args[0]), and its body is evaluated through
    EVAL (_eval_body) as the image does with STAF PC ; JMP @.EVAL; the result is the value
    and ARET finishes."""
    m.trace.append("USERL")
    m.out.append("" if m.value is None else str(m.value))     # POCTC
    m.out.append("\n")                                          # CRLFC
    args: list[Any] = cur(m).args
    if args:
        args[0] = None                                       # REFD ; STAF ARG0 = NIL
    else:
        args.append(None)
    lst = _read_list(m)                                      # JSRII .READ
    args[0] = lst                                            # STAF ARG0
    res = _eval_body(m, lst)                                 # INC 0,0 ; STAF PC ; JMP EVAL
    m.a0 = res
    SVAL(m)
    return ARET(m)


def STOP(m: Interp):
    """CODE 8, entry 0o35426 — CRUTCH.SR `STOPC`: STOP.

       STOPC: JSRII .CR2V (COR2VM: save the core state) ; LDA 2,BSTACK ; JMP @BRETURN
    Model: the interpreter stops — m.halted is set and the current value returned (there
    is no BCPL return stack or core paging in the model)."""
    m.trace.append("STOP")
    m.halted = True
    return m.value


def READ1(m: Interp):
    """CODE 2, entry 0o36067 — CRUTCH.SR `READ1C`: READ — read a parenthesized list
    from the TTY.

       READ1C: JSRII .READ ; JSR @.SVLI ; JMP @.ARET
       READC:  TPUT 55, 76 (prompt characters) ; TTRD reads the typed line into the
               buffer ; READ2 appends RPAR + NIL ; MAKLIS scans the tokens, pushing
               nested "(" sublists on a stack, allocating the list (LSCLA) and its
               sublists ; returns the list pointer.
    Model: the typed line comes from the keyboard queue (KBCKC) up to the do-it code 10
    (or an empty queue); tokens are split on whitespace, nested "(" ")" become nested
    Python lists, digit tokens become ints and everything else stays a string.  The list
    becomes the value (SVLI) and ARET finishes."""
    m.trace.append("READ1")
    m.a0 = _read_list(m)
    SVLI(m)
    return ARET(m)


def _eval_body(m: Interp, body: list) -> Any:
    """Evaluate a list body (CODE2.SR LEVAL / CRUTCH.SR USERLC `STAF PC ; JMP @.EVAL`):
    the elements are tokens executed through EVAL; `.` or NIL resets the value to nil;
    a nested sublist is evaluated recursively as its own body.  Simple tokens between
    barriers run as one temporary Msg so expressions like ["3","*","4"] combine."""
    saved_msg, saved_inst = m.msg, m.inst
    result: Any = None
    seg: list[str] = []

    def flush() -> None:
        nonlocal result, seg
        if seg:
            m.msg = Msg(list(seg))
            m.value = result
            EVAL(m)
            result = m.value
            seg = []

    for el in body:
        if el is None or el == ".":
            flush()
            result = None
        elif isinstance(el, list):
            flush()
            result = _eval_body(m, el)
        else:
            seg.append(str(el))
    flush()
    m.msg, m.inst = saved_msg, saved_inst
    m.value = result
    return result


def _list_eval(m: Interp, body: list) -> Any:
    """CODE2.SR `LEVAL` (STV3 list eval): save MESS in ARG0, set MESS <- SELF, value
    nil, then evaluate the vector's body words one at a time; `.` (QPER) sets the value
    to nil and continues; nil ends the list; restore MESS and ARET the result.

    Model: the body runs through _eval_body (nested sublists evaluated recursively);
    the caller's stream is restored and the result ARETted."""
    saved_inst = m.inst
    m.inst = m.self_val
    res = _eval_body(m, body)
    m.inst = saved_inst
    m.a0 = res
    SVAL(m)
    return ARET(m)


def STRVE(m: Interp):
    """CODE 3, entry 0o2463 — CODE2.SR `STRVEC`: the string and vector class handler.

       STRVEC: INST nil -> STV4: FECH the length (IVAL; SP: negative -> ERR2 "Subscript
       out of bounds"), allocate a new structure of that length, SVAL, ERET.
       STRVA: peek the next token: "[" -> STV1 subscript (FECH index, bounds-checked
       LEN <= index -> ERR2; "_" -> STVST store byte/word, else STRLD load byte/word as
       an integer); "length" -> STV2 (length, INRET); "eval" -> STV3 list eval (vectors;
       strings fall through to STVA1); '.'/nil/"?" -> PASRT (return INST); else out to
       EVAL.

    Model: strings are Python str (byte elements), vectors are Python list (word
    elements, NIL = None); subscript store replaces the element.
    """
    m.trace.append("STRVE")
    if m.inst is None:                                 # STV4: create a new structure
        n = FECH(m)
        if not isinstance(n, int) or isinstance(n, bool):
            raise ST72Error(f"STRVE: new structure length not an integer: {n!r}")
        if n < 0:
            raise ST72Error("Subscript out of bounds")
        # SKIPV checks the receiver's class (CLAS == LSCLA -> vector, else string);
        # the model takes m.self_val as the class name ("SCLAS"/"string" -> string).
        if m.self_val in ("string", "SCLAS"):
            m.inst = "\0" * n                         # new string, zero bytes
        else:
            m.inst = [None] * n                        # new vector, NIL filled
        m.a0 = m.inst
        SVAL(m)
        return ERET(m)
    inst = m.inst
    is_vec = isinstance(inst, list)
    if not isinstance(inst, str) and not is_vec:
        raise ST72Error(f"STRVE: unexpected instance {inst!r}")
    tok = _peek_token(m)
    if tok == "[":                                     # STV1: subscript
        _next_token(m)
        sub = FECH(m)
        if not isinstance(sub, int) or isinstance(sub, bool):
            raise ST72Error(f"STRVE: subscript not an integer: {sub!r}")
        if sub < 0 or sub >= len(inst):
            raise ST72Error("Subscript out of bounds")
        if _peek_token(m) == "_":                      # STVST: store
            _next_token(m)
            v = FECH(m)
            if is_vec:
                inst[sub] = v
            else:
                ch = chr(v & 0xFF) if isinstance(v, int) else str(v)[0]
                m.inst = inst[:sub] + ch + inst[sub + 1:]
            m.a0 = m.inst
            SVAL(m)
            return ARET(m)
        if is_vec:                                     # vector load (ARET)
            m.a0 = inst[sub]
            SVAL(m)
            return ARET(m)
        m.a0 = ord(inst[sub])                          # STRLD byte + INRET
        INRET(m)
        return ARET(m)
    if tok == "length":                                # STV2
        _next_token(m)
        m.a0 = len(m.inst)
        INRET(m)
        return ARET(m)
    if tok == "eval":                                  # STV3: vectors only
        if is_vec:
            _next_token(m)
            return _list_eval(m, m.inst)
        return ERET(m)                                 # STVA1: string -> out to EVAL
    if tok in ("", ".", "?"):                          # PASRT: return INST
        m.a0 = m.inst
        SVAL(m)
        return ERET(m)
    return ERET(m)                                     # STVA1: out to EVAL


def _peek_after(m: Interp) -> str:
    """Look at the token after the current one without consuming anything."""
    save = m.msg.pos
    _next_token(m)
    t = _peek_token(m)
    m.msg.pos = save
    return t


def _activate(m: Interp, body: list) -> None:
    """EVAL.SR ACTIV: run a template's @DO vector.  The eight activation fields
    (CLASS/PC/MODE/MESS/GLOB/RETN/INST/ARG0) map to the model's saved msg/inst; the
    body tokens run through EVAL in a fresh Msg (the caller's stream is restored)."""
    m.trace.append("ACTIV")
    saved_msg, saved_inst = m.msg, m.inst
    m.msg = _msg_from_text(" ".join(str(t) for t in body))
    try:
        EVAL(m)
    finally:
        m.msg, m.inst = saved_msg, saved_inst


def _tori(m: Interp, val: Any) -> None:
    """EVAL.SR TORI: run a value against the rest of the message.
    nil -> RNIL (value nil); a Template (with a `do` body) or a template dict whose
    @DO is a token list -> ACTIV; a number with an operator next -> the number class
    continues (_num_apply); anything else -> the value itself (PASRT)."""
    if val is None:
        m.value = None
        return
    if isinstance(val, Atom):                    # QUOT/ARET apply: ATOM1C messages
        m.inst = val
        m.a0 = val
        SVAL(m)
        ATOM1(m)
        return
    if isinstance(val, Template) and val.do is not None:
        _activate(m, list(val.do))
        return
    if isinstance(val, dict) and isinstance(val.get("@DO"), (list, tuple)) and val["@DO"]:
        _activate(m, list(val["@DO"]))
        return
    if isinstance(val, int) and not isinstance(val, bool) and _peek_token(m) in TAB1:
        _num_apply(m, val)
        return
    m.value = val


def _bind(m: Interp, value: Any) -> None:
    """EVAL.SR BIND: after FMODE produced a value: if the message is void (`""` or
    `.`) the value is the result (JMP @.EVAL); otherwise PUT the value and run it
    (TORI) — a number applies to the following operator, a template activates."""
    m.a0 = value
    SVAL(m)
    if _peek_token(m) in ("", "."):
        return
    _tori(m, value)


def _fmode(m: Interp) -> None:
    """EVAL.SR FMODE — the ':' bind: FM3 ':" token' quote (the token string itself),
    FM6 ':# name' no-eval (GLOB[name] without applying it), FM7 ': token' FETCH
    (FECH the token); then BIND."""
    nxt = _peek_token(m)
    if nxt == '"':                               # FM3: :" quote -> atom (QUOT)
        _next_token(m)
        tok = _next_token(m)
        if tok == "":
            raise ST72Error("FMODE: no token to quote")
        value: Any = _intern_atom(m, tok)
    elif nxt == "#":                             # FM6: :# no-eval
        _next_token(m)
        name = _next_token(m)
        if name not in m.glob:
            raise ST72Error("symbol has no value.")
        value = m.glob[name]
    else:                                        # FM7: FETCH
        value = FECH(m)
    _bind(m, value)


def _mach(m: Interp) -> str:
    """EVAL.SR MACH/MACHLP/MACH1/MACH2 — the '%' match-peek.
    Takes the pattern token; PEEK: if the next message token equals the pattern it is
    consumed and the evaluator proceeds.  Else MACHLP scans ahead for a '?' clause
    and inside it a '%' whose following token equals the pattern; if found, the
    stream resumes there.  No '?' at all -> MACH1: the value is EMPTY (the model's
    FALS -1) run on the message; a '?' with no '%' -> MACH2: resume after the '?'."""
    msg: Msg = m.msg
    pat = _next_token(m)                         # APC: the pattern token
    if _peek_token(m) == pat:                    # PEEK matches (PEEK advances)
        _next_token(m)
        return "match"
    while True:
        q = msg.find("?", msg.pos)               # NEXT for '?'
        if q is None:                            # MACH1: no ?-clause
            m.value = -1                         # EMPTY -> RUN false
            m.a0 = -1
            return "false"
        t = q + 1                                # T: token after '?'
        pc = t
        pct = None
        while True:
            pct = msg.find("%", pc)              # NEXT for '%'
            if pct is None:
                break
            msg.pos = pct + 1
            if _peek_token(m) == pat:
                _next_token(m)
                return "match"
            break                                # failed again: MACHLP
        if pct is None:                          # MACH2: resume at T
            msg.pos = t
            return "resume"


def EVAL(m: Interp):
    """EVAL.SR `EVAL`/`EL1`/`EMODE`/`EFIND`/`TORI`/`AMODE` — the evaluator loop.

    Consumes the message stream (a Msg built from m.src; handlers read it through
    _peek_token/_next_token) until it is exhausted:
      '.'        -> EM1: value <- nil, continue
      '@CODE n'  -> CODES: code escape (COMM.SR CODESC: dispatch CODE n)
      ':'        -> FMODE + BIND (_fmode): ':"' quote, ':#' no-eval, ':' FETCH
      '%'        -> MACH (_mach): match-peek with ?-clauses
      '!'        -> FARET: fetch the next token and ARET (active return)
      '?'        -> CONDS: splice the following parenthesised list into the message
      number     -> NUM1 (number class: operator table)
      name bound in GLOB -> EFIND/TORI: the binding's value is run (_tori: an Atom is
                    applied through ATOM1, @DO activation, number continuation, or the
                    value itself)
      unbound name -> EVAL.SR EFIND: FIND in GLOB fails -> ERR1 "symbol has no value."
                    (measured in nova_emulator: typing `x _ 5` errors; atoms are bound
                    by applying them, e.g. `:"x _ 5` -> ATOM1 ATM2 PUT)
    Unknown words raise ERR1 "symbol has no value." (as EFIND does)."""
    if m.msg is None:
        m.msg = _msg_from_text(m.src[m.pos:])
        m.src = ""
        m.pos = 0
    while True:
        tok = _peek_token(m)
        if tok == "":
            return m.value
        if tok == ".":                           # EM1
            _next_token(m)
            m.value = None
            continue
        if tok == "@CODE":                       # CODES
            _next_token(m)
            n = _next_token(m)
            if not n.isdigit():
                raise ST72Error(f"EVAL: @CODE needs a number, got {n!r}")
            dispatch(int(n), m)
            continue
        if tok == ":":                           # FMODE
            _next_token(m)
            _fmode(m)
            continue
        if tok == "#":                           # no-eval separator (typed '#'):
            _next_token(m)                       # the image's evaluator skips it
            continue
        if tok == "%":                           # MACH
            _next_token(m)
            _mach(m)
            continue
        if tok == "!":                           # FARET
            _next_token(m)
            v = FECH(m)
            m.a0 = v
            SVAL(m)
            ARET(m)
            continue
        if tok == "?":                           # CONDS
            _next_token(m)
            if _peek_token(m) != "(":
                raise ST72Error("CONDS: expected '(' after '?'")
            _next_token(m)
            lst: list[Any] = []
            depth = 1
            while True:
                t = _next_token(m)
                if t == "":
                    raise ST72Error("CONDS: unterminated '(' list")
                if t == "(":
                    depth += 1
                elif t == ")":
                    depth -= 1
                    if depth == 0:
                        break
                lst.append(t)
            m.msg.splice(lst)
            continue
        if re.fullmatch(r"\d+\.\d+", tok):      # FLOAT.SR: decimal literal (FP class)
            _next_token(m)
            val = float(tok)
            while True:
                op = _peek_token(m)
                if op not in FP_OPS:
                    break
                _next_token(m)
                ot = _next_token(m)
                if not (ot.isdigit() or re.fullmatch(r"\d+\.\d+", ot)):
                    raise ST72Error(f"FLOAT: operand is not a number: {ot!r}")
                arg = float(ot)
                if op == "+":
                    val = val + arg
                elif op == "-":
                    val = val - arg
                elif op == "*":
                    val = val * arg
                elif op == "/":
                    val = val / arg
                else:
                    ok = {"<": val < arg, "=": val == arg, "<=": val <= arg,
                          ">": val > arg, "#": val != arg, ">=": val >= arg}[op]
                    if not ok:
                        m.value = FalsVal()
                        break
            else:
                continue
            if isinstance(m.value, FalsVal):
                continue
            m.value = val
            continue
        if tok.isdigit():
            NUM1(m)
            continue
        if re.match(r"[A-Za-z_]", tok):
            if tok in ("ipart", "fpart") and tok not in m.glob:
                _next_token(m)
                base = m.value
                if not isinstance(base, (int, float)) or isinstance(base, bool):
                    base = m.a0
                if tok == "ipart":
                    val: Any = int(float(base))
                else:
                    val = float(base) - int(float(base))
                while True:
                    op = _peek_token(m)
                    if op not in FP_OPS:
                        break
                    _next_token(m)
                    ot = _next_token(m)
                    if not (ot.isdigit() or re.fullmatch(r"\d+\.\d+", ot)):
                        raise ST72Error(f"{tok}: operand is not a number: {ot!r}")
                    arg = int(ot) if ot.isdigit() else float(ot)
                    if op == "+":
                        val = val + arg
                    elif op == "-":
                        val = val - arg
                    elif op == "*":
                        val = val * arg
                    elif op == "/":
                        val = val / arg
                    else:
                        ok = {"<": val < arg, "=": val == arg, "<=": val <= arg,
                              ">": val > arg, "#": val != arg, ">=": val >= arg}[op]
                        if not ok:
                            val = FalsVal()
                            break
                m.value = val
                continue
            if tok not in m.glob:
                raise ST72Error("symbol has no value.")   # EFIND FIND -> ERR1
            _next_token(m)
            _tori(m, m.glob[tok])                # EFIND -> TORI
            continue
        raise ST72Error(f"EVAL: unexpected token {tok!r}; symbol has no value.")


# READ.SR character-class table CTYP: the 256-byte string in VMEM at 0o36456, read with
# GTB (class = ctyp[nxtchr+1]). Classes are bit masks: 0 = "'", 1 = other, 2+1 = digits
# (3), 4+1 = letters (5), 8+1 = whitespace (9); RDSCAN keeps chars where mask & class != 0.
CTYP_RANGES = [
    (0x0000, 0x0008, 1), (0x0009, 0x0009, 9), (0x000A, 0x000B, 1), (0x000C, 0x000D, 9),
    (0x000E, 0x001F, 1), (0x0020, 0x0020, 9), (0x0021, 0x0026, 1), (0x0027, 0x0027, 0),
    (0x0028, 0x002F, 1), (0x0030, 0x0039, 3), (0x003A, 0x0040, 1), (0x0041, 0x005A, 5),
    (0x005B, 0x0060, 1), (0x0061, 0x007A, 5), (0x007B, 0x00FF, 1),
]
CTYP = [0] * 256
for _a, _b, _c in CTYP_RANGES:
    for _i in range(_a, _b + 1):
        CTYP[_i] = _c

FP_OPS = ["+", "-", "*", "/", "<", "=", "<=", ">", "#", ">="]   # FPCLAS X1 table


def _to_float(v) -> float:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    raise ST72Error(f"not a number: {v!r}")


def MKINSC(m: Interp, size: int, cls: Any) -> Instance:
    """CODE.SR `MKINSC` (also ALLOC.SR `MKINC`): MAKE INSTANCE.

       MKINSC: STA 0,SIZE ; STA 1,CLASS ; STA 3,MKRT ; JSR @.LALO (get storage) ;
       STA 2,IPT1 ; MOV 2,1 ; LDA 0,CLASS ; STOR (install class field) ;
       NIL 0,0 ; JMP NLP1 ; NILP: INC 1,1 ; STOR (nil each word) ; NLP1: DSZ ISIZE ;
       JMP NILP ; MAKX: LDA 0,IPT1 (return pointer).
    AC0 = SIZE(TOTAL), AC1 = CLASS, returns an Instance: word 0 = class pointer,
    words 1..SIZE-1 = nil.  The image allocator rounds to even/8-word boundaries
    (LALO/LAL8, RCMSK=177770); the model allocates exactly SIZE words.  Reference
    counts in the image are 3-bit fields with an overflow table (REFCC/OVIC); the
    model stores `refs` on the Instance without the overflow table."""
    m.trace.append("MKINSC")
    inst = Instance(cls, size)
    m.a0 = inst
    return inst


def ISNEW(m: Interp):
    """CODE 5, entry 0o2265 — CODE.SR `ISNEWC`: ISNEW? — test the instance and allocate a
    new one if it is nil.

       ISNEWC: LOAD GLOB.INSTANCE ; SNL 0,0 ; JMP @.FALS (not nil -> FALSE);
       LOAD class def -> CLSPT ; SGET "size" ; IVAL ; INC 1 ; MKINSC (allocate and nil-fill,
       install class) ; STOR into the instance field ; JMP @.ERET.
    Model: GLOB[INST] is a Template(size); MKINSC allocates SIZE = class size + 1
    words (word 0 class pointer, rest nil)."""
    m.trace.append("ISNEW")
    t = m.glob.get(m.inst)
    if not isinstance(t, Template):
        raise ST72Error(f"ISNEW: GLOB[{m.inst!r}] is not a template")
    if t.instance is not None:
        return FALS(m)
    t.instance = MKINSC(m, t.size + 1, t)      # INC 0,0 on the class `size`
    m.a0 = t.instance
    SVAL(m)
    return ERET(m)


def APRET(m: Interp):
    """CODE 13, entry 0o2252 — CODE.SR `APRETC`: APPLY-RETURN.

       APRETC: JSR @.FECH (fetch the value) ; GLOB1 <- GLOB ;
       APR1: JSR @.SRET (return this process) ; until SELF = GLOB1 (back at the global
       frame) ; JMP @.ARET (apply the value)."""
    m.trace.append("APRET")
    v = FECH(m)
    m.a0 = v
    SVAL(m)
    while len(m.frames) > 1:                 # SRET up to the global (top-level) frame
        m.frames.pop()
    return ARET(m)


def FPCOD(m: Interp):
    """CODE 42, entry 0o13150 — FPCLAS.SR `FPCODC`: FLOATING-POINT CLASS.

       FPCODC: LDA 0,VALUE ; JSR @.IVAL ; JSR .+1 ; ADD 0,3 ; JMP 2,3 — dispatch on the
       value preceding the code escape: 0 -> ISNW (isnew?), 1 -> IPART, 2 -> FPART.
       ISNW: INST not nil -> FECH the float (FLDI), return it (FST, SVLI, ARET); else OPS:
       peek next token — '.' or ')' -> RSELF; INDX in X1 (+ - * / < = <= > # >=); not
       known -> @.EVAL; else AMPC the operator, FECH the argument, apply: the six
       comparisons give self if the mask matches else FALSE, arithmetic gives the result.
       IPART: FTR truncate; FPART: fractional part."""
    m.trace.append("FPCOD")
    k = m.value
    if k == 0:                                   # ISNW
        if m.inst is not None:
            x = _to_float(FECH(m))
            m.a0 = x
            SVAL(m)
            return ARET(m)
        tok = _peek_token(m)
        if tok in ("", ".", ")"):                # passive return (RSELF)
            m.a0 = m.inst
            SVAL(m)
            return RSELFC(m)
        if tok not in FP_OPS:
            return ERET(m)                       # JMP @.EVAL
        _next_token(m)
        arg = _to_float(FECH(m))
        ix = FP_OPS.index(tok)
        a = _to_float(m.self_val if m.self_val is not None else 0.0)
        if ix < 4:
            res = (a + arg, a - arg, a * arg, a / arg)[ix]
            m.a0 = res
            SVAL(m)
            return ARET(m)
        ok = {"<": a < arg, "=": a == arg, "<=": a <= arg, ">": a > arg,
              "#": a != arg, ">=": a >= arg}[tok]
        if not ok:
            return FALS(m)
        m.a0 = m.self_val
        SVAL(m)
        return ERET(m)
    if k == 1:                                   # IPART
        x = _to_float(m.self_val if m.self_val is not None else m.a0)
        m.a0 = int(x)
        SVAL(m)
        return ARET(m)
    if k == 2:                                   # FPART
        x = _to_float(m.self_val if m.self_val is not None else m.a0)
        m.a0 = x - int(x)
        SVAL(m)
        return ARET(m)
    raise ST72Error(f"FPCOD: bad dispatch value {k!r}")


def SEQNC(m: Interp):
    """CODE 22, entry 0o3621 — READ.SR `SEQCOD`: SEQUENCE CODE.

       SEQCOD: peek the next token: `_ ?` -> SEQLA (assignment form); `contents` -> SEQCNT
       (AMPC; SQSET; SEQCT -> SVLI -> ARET: the contents); `next` -> SQNXT (AMPC; SQNXS:
       step the stream pointer, return the next element as an integer, nil at the end);
       else JMP @.EVAL."""
    m.trace.append("SEQNC")
    tok = _peek_token(m)
    if tok == "_":                              # SEQLA: store a byte / string at PTR
        _next_token(m)
        v = FECH(m)
        seq = m.inst
        if isinstance(seq, str):
            pos = m.seqpos
            if isinstance(v, str):              # SEQLA1: string arg -> SMF copy chars
                data = [ord(c) & 0xFF for c in v]
            else:                               # PUTC: IVAL char
                data = [int(v) & 0xFF]
            for byte in data:
                if pos >= len(seq):             # SEQPB -> GROW (length * 3/2)
                    nlen = max(pos + 1, len(seq) * 3 // 2 + 1)
                    seq = seq + "\0" * (nlen - len(seq))
                seq = seq[:pos] + chr(byte) + seq[pos + 1:]
                pos += 1
            m.inst = seq
            m.seqpos = pos
        elif isinstance(seq, list):            # VSEQ: store word entries
            pos = m.seqpos
            data = ([ord(c) for c in v] if isinstance(v, str) else [v])
            for el in data:
                if pos >= len(seq):
                    nlen = max(pos + 1, len(seq) * 3 // 2 + 1)
                    seq.extend([None] * (nlen - len(seq)))
                seq[pos] = el
                pos += 1
            m.seqpos = pos
        else:
            raise ST72Error(f"SEQNC: not a sequence: {seq!r}")
        m.a0 = m.inst
        SVAL(m)
        return ERET(m)
    if tok == "contents":                        # SEQCNT: SEQCT allocates a COPY
        _next_token(m)
        seq = m.inst
        m.a0 = list(seq) if isinstance(seq, list) else seq
        SVLI(m)
        return ARET(m)
    if tok == "next":                            # SQNXT / SQNXS
        _next_token(m)
        seq = m.inst
        if not isinstance(seq, (str, list, tuple)):
            raise ST72Error(f"SEQNC: not a sequence: {seq!r}")
        if m.seqpos >= len(seq):
            m.a0 = None                          # endsq: NIL for a string / 0 for a vector
            m.value = None
            return ERET(m)
        ch = seq[m.seqpos]
        m.seqpos += 1
        m.a0 = ord(ch) if isinstance(ch, str) else ch   # RIVAL: INTN
        m.a0 = INTN(m.a0)
        m.value = m.a0
        return ERET(m)
    return ERET(m)                               # JMP @.EVAL


def FOR1(m: Interp):
    """CODE 24, entry 0o3124 — CODE2.SR `FOR1C`: FOR — fast looping with induction variable.

       FOR1C: FVAL <- start - step (LARG 1 start, LARG 4 step); put it in the induction
       variable (LARG 3); FORLP: val <- val + step, store; DONE if the normalised val
       exceeds stop (LARG ...; step < 0 complements); else evaluate the body (LARG 5,
       EVTK) and jump back to FORLP.
    Model: frame args = (var, start, stop, step, body); the body is a callable."""
    m.trace.append("FOR1")
    args = cur(m).args
    if len(args) != 5:
        raise ST72Error("FOR1: frame args must be (var, start, stop, step, body)")
    var, start, stop, step, body = args
    val = start - step                           # START-STEP (computed once before the loop)
    m.glob[var] = val
    while True:
        val = val + step
        m.glob[var] = val
        v, s = (val, stop) if step >= 0 else (-val, -stop)
        if v > s:                                # SLE -> JMP @.ERET
            m.a0 = val
            SVAL(m)
            return ERET(m)
        if callable(body):
            body(m)                              # LARG 5; JSRII .EVTK
        else:
            raise ST72Error("FOR1: body is not callable")


def RDSCAN(m: Interp):
    """CODE 14, entry 0o3271 — READ.SR `RDSCC`: read a token from the source stream.

       RDSCC: FECH the `:mask` argument (IVAL -> MASK); save PC; CTYP (0o36456) -> CTBS;
       SNST seq reset; NXTCH <- first source char; if MASK = 0 -> PUTIT (one-character
       string); NEXLP: GTB gives ctyp[NXTCH] — while (MASK & class) != 0 append the char
       (SEQPB, AC2 = 1: string) and read the next source char; class & mask = 0 -> DONE,
       return the new string.
    Model: the source is the message stream — when EVAL is running, RDSCAN reads
    characters from the Msg's raw text at the character offset of the current token
    (Msg.starts) and updates Msg.pos to the first token after the scanned characters
    (a partially scanned token keeps its remainder); outside EVAL it reads m.src
    from m.pos.  The class table is CTYP above."""
    m.trace.append("RDSCAN")
    mask = FECH(m)
    if not isinstance(mask, int) or isinstance(mask, bool):
        raise ST72Error(f"RDSCAN: mask is not an integer: {mask!r}")
    out: list[str] = []
    if m.msg is not None and m.msg.text is not None and m.msg.starts is not None:
        msg = m.msg
        if msg.pos >= len(msg.toks):
            raise ST72Error("RDSCAN: source exhausted")
        text = msg.text
        p = msg.starts[msg.pos]
        while p < len(text) and text[p].isspace():
            p += 1
        if p >= len(text):
            raise ST72Error("RDSCAN: source exhausted")
        if mask == 0:                                 # PUTIT: one character
            out.append(text[p])
            p += 1
        else:
            while p < len(text) and mask & CTYP[ord(text[p])] != 0:   # SEQPB
                out.append(text[p])
                p += 1
        # map the character position back to a token index
        i = msg.pos
        while i < len(msg.toks) and msg.starts[i] < p:
            end_i = msg.starts[i] + len(msg.toks[i])
            if p < end_i:                              # stopped inside a token
                msg.toks[i] = msg.toks[i][p - msg.starts[i]:]
                msg.starts[i] = p
                break
            i += 1
        msg.pos = i
    else:
        while m.pos < len(m.src) and m.src[m.pos].isspace():
            m.pos += 1
        if m.pos >= len(m.src):
            raise ST72Error("RDSCAN: source exhausted")
        if mask == 0:                                     # PUTIT
            out.append(m.src[m.pos])
            m.pos += 1
        else:
            while (m.pos < len(m.src)
                   and mask & CTYP[ord(m.src[m.pos])] != 0): # SEQPB
                out.append(m.src[m.pos])
                m.pos += 1
    m.a0 = "".join(out)
    m.value = m.a0
    return ARET(m)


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


def _glyph_width(code: int) -> int:
    ent = st72_font.FONT.get(code)
    return int(ent[2]) if ent and ent[2] > 0 else 8


def CONVERT(m: Interp, code: int, x: int, y: int) -> bool:
    """The display glyph routine (DSPCH.SR, entry 0o15532 -> 0o7110 -> 0o15542; glyph
    table at VMEM 0o41224, extracted into tools/st72_font.FONT by extract_font.py):
    look the character's glyph up and blit its xh rows into the display bitmap.

    Model: st72_font.FONT[code] = (hd, xh, width, rows); row r, glyph bit k (MSB =
    leftmost) is OR-ed into m.screen at pixel (x + k, y + r).  Returns False when the
    code has no glyph."""
    ent = st72_font.FONT.get(code)
    if ent is None or ent[1] <= 0:
        return False
    hd, xh, width, rows = ent
    for r in range(xh):
        yy = y + r
        if not 0 <= yy < SCREEN_H:
            continue
        gr = rows[r]
        for k in range(width):
            if (gr >> (15 - k)) & 1:
                xx = x + k
                if 0 <= xx < SCREEN_W:
                    m.screen[yy * RASTER + xx // 16] |= 1 << (15 - xx % 16)
    return True


def _draw_text(m: Interp, text: str) -> None:
    """Blit text into m.screen through CONVERT at the model glyph cursor (m.scr_x,
    m.scr_y), advancing x by each glyph's width."""
    for ch in text:
        CONVERT(m, ord(ch), m.scr_x, m.scr_y)
        m.scr_x += _glyph_width(ord(ch))


def DSPCH(m: Interp, echo: bool = False):
    """CODE 51, entry 0o15532 — DSPCH.SR: the display message.

       0o15532 LDA 0,101 (VALUE) ; JSR @.IVAL ; LDA 2,@.+4 (table 0o7106) ; ADDZ 0,2 ;
       0o15536 LDA 2,0,2 ; JMP @0,2 ; entry 0o7110 -> 0o15542 draws the character.
       A digit is turned into its character by the same '+' branch: the image runs
       ADD 1,0 at 0o1341 with AC0=48 ('0') and AC1=7 -> 55 = '7' (TYPING_3PLUS4.md).
       Numbers are shown in decimal with a leading '-' when negative — the image's
       result line for 7*7 is "49", for 65 is "65", for 48+7 is "55", for 1-20 is
       "-19" (decoded from the emulator framebuffer with the image glyphs).
    echo=True is the model's typed-character echo path (keyboard_loop): the key code
    is shown as its character ('A' stays 'A', not the number 65)."""
    m.trace.append("DSPCH")
    if not echo and isinstance(m.a0, FalsVal):
        m.out.append("false")
        _draw_text(m, "false")
        return m.value
    if not echo and isinstance(m.a0, float):
        # FLOAT.SR decimal output: up to 9 significant digits, always with a point
        s = f"{m.a0:.9g}"
        if "." not in s and "e" not in s and "E" not in s and "inf" not in s:
            s += ".0"
        m.out.append(s)
        _draw_out_text(m, s, m.scr_x, m.scr_y)
        return m.value
    v = m.a0 & 0xFFFF
    if echo:
        text = chr(v)
    else:
        s = v - 0x10000 if v & 0x8000 else v
        if 0 <= s <= 9:
            sub = Interp(f"48+{s}")             # 48 + digit -> character code
            v = NUM1(sub)
            m.trace += [f"display:{t}" for t in sub.trace]
            text = chr(v)
        else:
            text = str(s)                       # decimal digits, '-' for negative
    m.out.append(text)
    if not echo and re.match(r"^-\d+$", text):
        _draw_out_text(m, text, m.scr_x, m.scr_y)
    else:
        _draw_text(m, text)                     # CONVERT into m.screen at (scr_x, scr_y)
    return m.value


# ---------------------------------------------------------------- DSPCH modes 1..8
# DSPCH.SR header:
#   0 = APPEND STRING OR CHAR (DODSP)
#   1 = CLEAR           (CLEARS: LAST=0, last line 1, clear frame)
#   2 = SCROL           (SCROL: strip top line, move remainder up one line)
#   3 = SHOW            (SHOW: scan convert the frame buffer from beginning to LAST)
#   4 = CLEAR FRAME     (FCLER: replies 0 ok, 1 no window/display intersection,
#                        2 no window/frame intersection)
#   5 = CLEAR WINDOW    (WCLER: replies 0 ok, 1 no window/display intersection)
#   6 = FIND TOKEN      (FDTOK: args X,Y -> VEC[tokcnt, leftx, width, topy])
#   7 = FIND CHAR       (FDCHR: args X,Y -> VEC[subscript, leftx, width, topy])
#   8 = FIND WORD       (FDWRD: args X,Y -> VEC[subscript, leftx, width, topy])
#   other               (UNIMP: reply -1 = unimplemented mode value; the model
#                        returns -1 as the mode reply)
# The model's frame buffer is DspFrame: `buf` text (lines separated by \n), `last`
# the last-good byte pointer, and frame/window rectangles in screen pixels.


def _dsp_clear_rect(m: Interp, rect: tuple[int, int, int, int]) -> None:
    x0, y0, w, h = rect
    for y in range(max(0, y0), min(SCREEN_H, y0 + h)):
        for x in range(max(0, x0), min(RASTER, x0 + w)):
            _set_pixel(m, x, y, False)


def _dsp_lines(d: DspFrame) -> list[str]:
    return d.buf.split("\n") if d.buf else []


def _dsp_layout(d: DspFrame) -> tuple[int, int, int]:
    """Frame origin x, first baseline y and line height (14 rows in the model)."""
    if d.frame is None:
        return 16, 528, LINE_H
    return d.frame[0], d.frame[1], LINE_H


def _dsp_geom_char(line: str, x: int, x0: int) -> tuple[int, int, int] | None:
    """Return (index, leftx, width) of the character at screen x, or None."""
    cx = x0
    for i, ch in enumerate(line):
        w = 4 if ch == " " else (st72_font.FONT[ord(ch)][2] if ord(ch) in st72_font.FONT else 8)
        if cx <= x < cx + w:
            return i, cx, w
        cx += w
    return None


def CLEARS(m: Interp):
    """DSPCH.SR `CLEARC` (mode 1): ZER LAST; SINS; ONE -> last line; LINS; FY; SINS;
    CY; JSRII .FCLR (clear the frame).  Model: reset buffer/last and clear the
    frame rectangle; reply 0."""
    m.trace.append("CLEARS")
    d = m.dsp
    d.buf = ""
    d.last = 0
    if d.frame is not None:
        _dsp_clear_rect(m, d.frame)
    return 0


def SCROL(m: Interp):
    """DSPCH.SR `SCROLL` (mode 2): strip the top line off the frame buffer and move
    the remainder up one line (the header comment's SCROL description).  Model:
    drop the first line of buf; reply 0."""
    m.trace.append("SCROL")
    d = m.dsp
    lines = _dsp_lines(d)
    if len(lines) > 1:
        d.buf = "\n".join(lines[1:])
        d.last = len(d.buf)
    else:
        d.buf = ""
        d.last = 0
    return 0


def SHOW(m: Interp):
    """DSPCH.SR `SHOWC` (mode 3): scan convert the frame buffer from the beginning
    to LAST through JSRII .PSTG (model: draw each line with the image glyphs into
    the frame rectangle); reply 0."""
    m.trace.append("SHOW")
    d = m.dsp
    x0, y0, lh = _dsp_layout(d)
    for li, line in enumerate(_dsp_lines(d)):
        x = x0
        y = y0 + li * lh
        for ch in line:
            if ch == " ":
                x += 4
            else:
                x = _draw_glyph_at(m, ord(ch), x, y)
    return 0


def FCLER(m: Interp):
    """DSPCH.SR `FCLER` (mode 4): clear the frame where the frame and window
    intersect.  Replies per DSPCH.SR header: 0 intersection window/frame and
    clearing done; 1 no intersection window/display; 2 no intersection window/
    frame.  Model: frame/window rectangles on the 512x684 display."""
    m.trace.append("FCLER")
    d = m.dsp
    screen = (0, 0, RASTER, SCREEN_H)
    if d.frame is None:
        return 2
    if d.window is not None and DspFrame._rect_inter(d.window, screen) is None:
        return 1
    win = d.window if d.window is not None else screen
    inter = DspFrame._rect_inter(d.frame, win)
    if inter is None:
        return 2
    _dsp_clear_rect(m, inter)
    return 0


def WCLER(m: Interp):
    """DSPCH.SR `WCLER` (mode 5): clear the window where it intersects the display.
    Replies: 0 cleared; 1 no intersection window/display.  Model: clear the
    window rectangle clipped to the screen."""
    m.trace.append("WCLER")
    d = m.dsp
    screen = (0, 0, RASTER, SCREEN_H)
    if d.window is None:
        return 1
    inter = DspFrame._rect_inter(d.window, screen)
    if inter is None:
        return 1
    _dsp_clear_rect(m, inter)
    return 0


def _dsp_find(m: Interp, kind: str, x: int, y: int):
    """Common body of DSPCH.SR FIND TOKEN/WORD/CHAR (FDTOK/FDCHR/FDWRD): use the
    frame/window geometry to locate the line at Y and the character/word/token at
    X, returning the four-word VEC of the DSPCH.SR header comment:
      token: VEC[1]=tokcnt  (1-based token number on the line)
      char:  VEC[1]=subscript (0-based char index in the line)
      word:  VEC[1]=subscript of the first char of the word
      VEC[2]=left x, VEC[3]=width, VEC[4]=top y
    Not found -> VEC[1] = -1 (the image's not-found reply); -2 is the mouse-off-
    window reply (SHOWC NTIN: RTNC=-2 when the mouse is outside the window)."""
    d = m.dsp
    x0, y0, lh = _dsp_layout(d)
    if d.window is not None and DspFrame._rect_inter(d.window, (x, y, 1, 1)) is None:
        return [-2, 0, 0, 0]
    lines = _dsp_lines(d)
    if not lines:
        return [-1, 0, 0, 0]
    li = (y - y0) // lh
    if li < 0 or li >= len(lines):
        return [-1, 0, 0, 0]
    line = lines[li]
    top = y0 + li * lh
    g = _dsp_geom_char(line, x, x0)
    if g is None:
        return [-1, 0, 0, 0]
    i, cx, w = g
    if kind == "char":
        return [i, cx, w, top]
    # token / word boundaries: whitespace separates; word = alphanumeric run,
    # token = non-whitespace run (model's tokenization rules)
    if kind == "word":
        pred = lambda ch: ch.isalnum() or ch == "_"
    else:
        pred = lambda ch: not ch.isspace()
    a = i
    while a > 0 and pred(line[a - 1]):
        a -= 1
    b = i
    while b + 1 < len(line) and pred(line[b + 1]):
        b += 1
    left = x0
    for ch in line[:a]:
        left += 4 if ch == " " else (st72_font.FONT[ord(ch)][2] if ord(ch) in st72_font.FONT else 8)
    width = 0
    for ch in line[a:b + 1]:
        width += 4 if ch == " " else (st72_font.FONT[ord(ch)][2] if ord(ch) in st72_font.FONT else 8)
    if kind == "word":
        return [a, left, width, top]
    # token count: tokens before this one + 1
    toks = [t for t in TOKEN_RE.findall(line)]
    cnt = 0
    pos = 0
    tokcnt = 1
    for t in toks:
        idx = line.find(t, pos)
        if idx <= a <= idx + len(t) - 1:
            tokcnt = cnt + 1
            break
        pos = idx + len(t)
        cnt += 1
    return [tokcnt, left, width, top]


def FDTOK(m: Interp):
    """DSPCH.SR `FDTOKC` (mode 6): set the token switch, call ALL (GTMES -> SHOWC);
    returns VEC[tokcnt, leftx, width, topy].  Model: `_dsp_find(..., 'token', x, y)`
    with args from m.dsp.x/y or m.mouse_x/mouse_y."""
    m.trace.append("FDTOK")
    return _dsp_find(m, "token", getattr(m, "mouse_x", 0), getattr(m, "mouse_y", 0))


def FDCHR(m: Interp):
    """DSPCH.SR `FDCHRC` (mode 7): set the find-char switch, call ALL; returns
    VEC[subscript, leftx, width, topy]."""
    m.trace.append("FDCHR")
    return _dsp_find(m, "char", getattr(m, "mouse_x", 0), getattr(m, "mouse_y", 0))


def FDWRD(m: Interp):
    """DSPCH.SR `FDWRDC` (mode 8): set the word switch, call ALL; returns
    VEC[subscript of first char, leftx, width, topy]."""
    m.trace.append("FDWRD")
    return _dsp_find(m, "word", getattr(m, "mouse_x", 0), getattr(m, "mouse_y", 0))


DSPCH_MODES = {0: "DODSP", 1: "CLEARS", 2: "SCROL", 3: "SHOW", 4: "FCLER",
               5: "WCLER", 6: "FDTOK", 7: "FDCHR", 8: "FDWRD", 9: "UNIMP"}


def dspch_dispatch(m: Interp, mode: int, x: int = 0, y: int = 0):
    """DSPCH.SR `DSPCHC`: IVAL VALUE; JSR @.IVAL; LDA 2,@.JPTB; ADDZ 0,2;
    LDA 2,0,2; JMP @0,2 — the 0..9 jump table:
      JMPTBA: DODSP, CLEARS, STSCL, SHOW, FCLER, WCLER, FDTOK, FDCHR, FDWRD, UNIMP.
    Mode 0 is the typed display path (the model's DSPCH); 1 CLEARS, 2 SCROL,
    3 SHOW, 4 FCLER, 5 WCLER, 6 FDTOK, 7 FDCHR, 8 FDWRD, other -> -1 (UNIMP).
    NOT parity-verified: the image's modes 1..8 are display-buffer operations used
    by mouse/LOUT callers, with no typed-line path in eval_parity to compare."""
    m.trace.append(f"DSPCH:{DSPCH_MODES.get(mode, 'UNIMP')}")
    if mode == 0:
        DSPCH(m)
        return 0
    if mode == 1:
        return CLEARS(m)
    if mode == 2:
        return SCROL(m)
    if mode == 3:
        return SHOW(m)
    if mode == 4:
        return FCLER(m)
    if mode == 5:
        return WCLER(m)
    if mode == 6:
        m.mouse_x, m.mouse_y = x, y
        return FDTOK(m)
    if mode == 7:
        m.mouse_x, m.mouse_y = x, y
        return FDCHR(m)
    if mode == 8:
        m.mouse_x, m.mouse_y = x, y
        return FDWRD(m)
    m.trace.append("UNIMP")
    return -1


def doit(m: Interp, line: str):
    """The do-it character (ASCII 10 — what the emulator UI sends for a backslash):
    evaluate the typed line through EVAL (numbers go NUM1 -> operator table -> INTNR, as
    before; names and messages now work too) and display the result with DSPCH."""
    m.src = line
    m.pos = 0
    m.msg = None
    m.a0 = 0
    m.value = 0
    EVAL(m)                                     # m.value <- result (NUM1 for numbers)
    m.last_result = m.value
    if m.value is None:                         # nil: the image shows no result text
        return None
    m.a0 = m.value if isinstance(m.value, (int, float)) and not isinstance(m.value, bool) else 0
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
            DSPCH(m, echo=True)                 # typed-character echo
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
    CHOKE,                                   # 0 & (prefix; NUM1 handles it)
    NUM20,                                   # 1 +
    NUM21,                                   # 2 *
    NUM22,                                   # 3 -
    NUM23,                                   # 4 /
    NUM25,                                   # 5 =
    NUM25A,                                  # 6 #
    NUM24,                                   # 7 <
    NUM24A,                                  # 8 <=
    NUM26A,                                  # 9 >=
    NUM26,                                   # 10 >
    NUM27,                                   # 11 mod
    NUM30,                                   # 12 &/ shift
    NUM31,                                   # 13 &+ or
    NUM32,                                   # 14 &* and
    NUM33,                                   # 15 &- xor
]


# ------------------------------------------------------- registry of the 56 slots
def _load_table() -> list[dict]:
    with open(os.path.join(ROOT, "docs", "code_table.json")) as f:
        return json.load(f)


# handler name -> transliterated function (the other slots are stubs)
IMPLEMENTED = {
    "NUM1": NUM1, "KYBD": KYBD, "DSPCH": DSPCH, "RPT1": RPT1, "AGAIN": AGAIN,
    "DONE1": DONE1, "NULL": NULL, "EMPT1": EMPT1, "ATOM1": ATOM1, "MAT1": MAT1,
    "FET1": FET1, "STRVE": STRVE, "ISNEW": ISNEW, "APRET": APRET, "FPCOD": FPCOD,
    "SEQNC": SEQNC, "FOR1": FOR1, "RDSCAN": RDSCAN,
    "QUOT1": QUOT1, "PUT1": PUT1, "GET1": GET1, "QFET": QFET, "PEEKR": PEEKR,
    "MEM1": MEM1, "APLY1": APLY1, "LEECH": LEECH, "EQ1": EQ1, "READ1": READ1,
    "TO1": TO1, "XEQ": XEQ, "USERL": USERL, "STOP": STOP, "FILIN": FILIN,
    "STCLR": STCLR, "STCMP": STCMP, "STBLT": STBLT, "STBCL": STBCL, "SSCOD": SSCOD,
    "X1": X1, "VFLUSH": VFLUSH, "JUNTA": JUNTA, "XPAND": XPAND,
    "TURTL": TURTL, "MOUSE": MOUSE, "ONEWAY": ONEWAY, "TWOWAY": TWOWAY, "FCODE": FCODE,
}


def build_registry() -> dict[int, FunctionType]:
    """code -> function, one per CODE slot, named after the handler."""
    reg: dict[int, FunctionType] = {}
    for e in _load_table():
        code, name = e["code"], e["handler"]
        if name in IMPLEMENTED:
            reg[code] = IMPLEMENTED[name]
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
    ok2 = all(callable(f) for f in HANDLERS.values()) and "NUM1" in IMPLEMENTED
    print(f"implemented ({len(IMPLEMENTED)}): {', '.join(sorted(IMPLEMENTED))}")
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

    # ---- evaluator scaffolding: frames (ARECs), repeat marks, POPRP, signals
    # 11. NULL: ARG0 nil -> FALS; ARG0 value -> returned
    mn = Interp()
    mn.frames.append(Frame("eval", [None]))
    r_nil = NULL(mn)
    mn2 = Interp()
    mn2.frames.append(Frame("eval", [7]))
    r_val = NULL(mn2)
    print(f"NULL: arg None -> value={r_nil} (FALS marker -1); arg 7 -> value={r_val}")
    checks.append(("NULL returns FALS for a nil ARG0 and the value otherwise",
                   r_nil == -1 and r_val == 7 and "FALS" in mn.trace))

    # 12. DONE1: store ARG0, POPRP up to the repeat mark, leave with the value
    mdo = Interp()
    mdo.frames = [Frame("eval"), Frame("repeat"), Frame("eval", [42])]
    try:
        DONE1(mdo)
    except _Done as d:
        done_val = d.value
    print(f"DONE1: value={done_val}, frames left={[f.mode for f in mdo.frames]}")
    checks.append(("DONE1 unwinds to the repeat mark and leaves with ARG0 = 42",
                   done_val == 42 and len(mdo.frames) == 1 and mdo.frames[0].mode == "eval"))

    # 13. AGAIN: unwind to the repeat mark, stay there, raise the loop signal
    mag = Interp()
    mag.frames = [Frame("eval"), Frame("repeat"), Frame("eval")]
    again_raised = False
    try:
        AGAIN(mag)
    except _Again:
        again_raised = True
    print(f"AGAIN: raised={again_raised}, frames left={[f.mode for f in mag.frames]}")
    checks.append(("AGAIN unwinds to the repeat frame and signals the loop",
                   again_raised and [f.mode for f in mag.frames] == ["eval", "repeat"]))

    # 14. RPT1: body runs 3 times (AGAIN twice, DONE1 at 3) and returns 30
    calls: list[int] = []
    def body(m):
        calls.append(1)
        if len(calls) < 3:
            m.frames.append(Frame("eval"))
            AGAIN(m)
        m.frames.append(Frame("eval", [len(calls) * 10]))
        DONE1(m)
    mr = Interp()
    mr.frames = [Frame("eval", [body])]
    rv = RPT1(mr)
    print(f"RPT1: body ran {len(calls)} times, returned {rv}, frames left={len(mr.frames)}")
    checks.append(("RPT1 loops the body with AGAIN and leaves on DONE1 with the value",
                   len(calls) == 3 and rv == 30 and len(mr.frames) == 1))

    # 15. EMPT1: void message (end or '.') -> RSELF (INST); any other token -> out to EVAL
    me = Interp()
    me.inst = 42
    re1 = EMPT1(me)
    me2 = Interp()
    me2.pos = 0
    me2.src = "xyz"
    re2 = EMPT1(me2)
    print(f"EMPT1: void -> {re1} (RSELF/INST), token 'xyz' -> {re2} (falls out to EVAL)")
    checks.append(("EMPT1 returns INST on a void message and falls out otherwise",
                   re1 == 42 and "RSELF" in me.trace and re2 is None and "ERET" in me2.trace))

    # 16. EVAL: an unbound name errors "symbol has no value." (EVAL.SR EFIND, measured
    #     in the image); the atom is applied through a quote: :"x _ 3+4 -> GLOB[x] = 7
    ma = Interp("x _ 3+4")
    err16 = ""
    try:
        EVAL(ma)
    except ST72Error as e:
        err16 = str(e)
    mq = Interp(':"x _ 3+4')
    EVAL(mq)
    print(f"EVAL('x _ 3+4') -> {err16!r}; EVAL(':\"x _ 3+4'): "
          f"GLOB={mq.glob} value={mq.value}")
    checks.append(("EVAL errors on an unbound name; :\"x _ 3+4 assigns GLOB[x]=7 "
                   "through ATOM1 + NUM1 (value nil, as the image)",
                   "symbol has no value." in err16
                   and mq.glob.get("x") == 7 and mq.value is None))

    # 17. ATOM1 "=" compare branch
    mq1 = Interp("= 5")
    mq1.inst = 5
    q1 = ATOM1(mq1)
    mq2 = Interp("= 6")
    mq2.inst = 5
    q2 = ATOM1(mq2)
    print(f"ATOM1 '=': 5 = 5 -> {q1}; 5 = 6 -> {q2} (FALS -1)")
    checks.append(("ATOM1 '=' returns the value when equal, FALS otherwise",
                   q1 == 5 and q2 == -1))

    # 18. MAT1 matches the next message token against the read name
    mm1 = Interp("x x")
    mm1.inst = "x"
    r1 = MAT1(mm1)
    mm2 = Interp("x y")
    mm2.inst = "x"
    r2 = MAT1(mm2)
    print(f"MAT1: 'x x' -> {r1!r}; 'x y' -> {r2} (FALS -1)")
    checks.append(("MAT1 matches the next token and returns FALS otherwise",
                   r1 == "x" and r2 == -1))

    # 19. FET1 looks a name up in GLOB
    mf = Interp("total")
    mf.glob["total"] = 42
    rv_f = FET1(mf)
    mf2 = Interp("total #")
    mf2.glob["total"] = 42
    rv_f2 = FET1(mf2)
    print(f"FET1: 'total' -> {rv_f}; 'total #' (no-eval) -> {rv_f2}")
    checks.append(("FET1 fetches a name from GLOB (with and without the no-eval #)",
                   rv_f == 42 and rv_f2 == 42))

    # 20. STRVE: length, subscript load, subscript store
    ms = Interp("length")
    ms.inst = "hello"
    slen = STRVE(ms)
    ms2 = Interp("[1")
    ms2.inst = "hello"
    sch = STRVE(ms2)
    ms3 = Interp("[1 _ 90")
    ms3.inst = "hello"
    STRVE(ms3)
    print(f"STRVE: length={slen}; [1 -> {sch} (ord('e')={ord('e')}); "
          f"[1 _ 90 -> {ms3.inst!r}")
    checks.append(("STRVE length, subscript load and byte store",
                   slen == 5 and sch == ord("e") and ms3.inst == "hZllo"))

    # 21. STRVE passive return: no message token -> the string itself
    ms4 = Interp("")
    ms4.inst = "hello"
    sv = STRVE(ms4)
    print(f"STRVE passive: {sv!r}")
    checks.append(("STRVE returns the string (INST) on a void message", sv == "hello"))

    # 22. ISNEW: allocate the instance once, FALS when the instance field is filled
    mi = Interp()
    mi.inst = "box"
    mi.glob["box"] = Template("box", 3)
    inst1 = ISNEW(mi)
    inst2 = ISNEW(mi)
    tbox = mi.glob["box"]
    print(f"ISNEW: first -> {inst1} (words {len(inst1.words) if isinstance(inst1, Instance) else '?'}); "
          f"second -> {inst2}")
    checks.append(("ISNEW allocates SIZE=class size+1 via MKINSC (word 0 class, rest "
                   "nil) and returns FALS when the instance exists",
                   isinstance(inst1, Instance) and len(inst1.words) == 4
                   and inst1.words[0] is tbox and inst1.fields == [None] * 3
                   and inst1.refs == 1 and inst2 == -1))

    # 23. APRET: fetch value, unwind to the global frame, apply
    mp = Interp("3+4")
    mp.frames = [Frame("eval"), Frame("eval"), Frame("eval")]
    apv = APRET(mp)
    print(f"APRET: value={apv}, frames left={len(mp.frames)}")
    checks.append(("APRET fetches 3+4 = 7 and unwinds the frames to the global frame",
                   apv == 7 and len(mp.frames) == 1))

    # 24. FPCOD: isnew? load, operator dispatch with comparisons, IPART, FPART
    mf1 = Interp("3.5")
    mf1.value = 0
    mf1.inst = "f"
    r1 = FPCOD(mf1)
    mf2 = Interp("+ 2.5")
    mf2.value = 0
    mf2.inst = None
    mf2.self_val = 1.5
    r2 = FPCOD(mf2)
    mf3 = Interp("> 2.5")
    mf3.value = 0
    mf3.inst = None
    mf3.self_val = 1.5
    r3 = FPCOD(mf3)
    mf4 = Interp()
    mf4.value = 1
    mf4.self_val = 3.7
    r4 = FPCOD(mf4)
    mf5 = Interp()
    mf5.value = 2
    mf5.self_val = 3.7
    r5 = FPCOD(mf5)
    ok24 = (r1 == 3.5 and r2 == 4.0 and r3 == -1 and r4 == 3
            and abs(r5 - 0.7) < 1e-9)
    print(f"FPCOD: load {r1}; 1.5+2.5={r2}; 1.5>2.5 -> {r3}; IPART 3.7 -> {r4}; "
          f"FPART 3.7 -> {r5}")
    checks.append(("FPCOD: load, +, comparison -> FALS, IPART, FPART", ok24))

    # 25. SEQNC: % contents and % next, nil at the end
    mq = Interp("next")
    mq.inst = "abc"
    n1 = SEQNC(mq)
    mq.src = "next"
    mq.pos = 0
    n2 = SEQNC(mq)
    mq.src = "contents"
    mq.pos = 0
    cnt = SEQNC(mq)
    mq.src = "next"
    mq.pos = 0
    n3 = SEQNC(mq)
    mq.src = "next"
    mq.pos = 0
    n4 = SEQNC(mq)
    print(f"SEQNC: next {n1}, {n2}, contents {cnt!r}, then {n3}, end {n4}")
    checks.append(("SEQNC: % next walks the string, % contents returns it, nil at the end",
                   [n1, n2, n3] == [ord("a"), ord("b"), ord("c")]
                   and cnt == "abc" and n4 is None))

    # 26. FOR1: induction variable up and down
    up: list = []
    def body_up(m):
        up.append(m.glob["i"])
    mu = Interp()
    mu.frames = [Frame("eval", ("i", 1, 3, 1, body_up))]
    FOR1(mu)
    dn: list = []
    def body_dn(m):
        dn.append(m.glob["i"])
    md = Interp()
    md.frames = [Frame("eval", ("i", 3, 1, -1, body_dn))]
    FOR1(md)
    print(f"FOR1: up {up}; down {dn}")
    checks.append(("FOR1 loops the induction variable with step +1 and -1",
                   up == [1, 2, 3] and dn == [3, 2, 1]))

    # 27. burst coverage: all 17 handlers the 3+4 burst reaches are implemented
    burst = ["STRVE", "NUM1", "ATOM1", "MAT1", "SEQNC", "FPCOD", "EMPT1", "FET1",
             "ISNEW", "DSPCH", "RDSCAN", "DONE1", "APRET", "RPT1", "FOR1", "NULL", "KYBD"]
    done = [n for n in burst if n in IMPLEMENTED]
    left = [n for n in burst if n not in done]
    print(f"3+4 burst handlers implemented: {len(done)}/{len(burst)}; left: {left}")
    checks.append(("all 17 handlers of the 3+4 burst are implemented", not left))

    # 28. RDSCAN with the image's CTYP class table: digit mask, letter mask, mask 0, mask 3
    mr1 = Interp("2 3+4")
    r1 = RDSCAN(mr1)
    mr2 = Interp("4 abc!")
    r2 = RDSCAN(mr2)
    mr3 = Interp("0 xyz")
    r3 = RDSCAN(mr3)
    mr4 = Interp("3 3+4")
    r4 = RDSCAN(mr4)
    print(f"RDSCAN: mask 2 on '3+4' -> {r1!r}; mask 4 on 'abc!' -> {r2!r}; "
          f"mask 0 -> {r3!r}; mask 3 -> {r4!r}")
    checks.append(("RDSCAN reads a digit run, a letter run, one char for mask 0, digits+ops for mask 3",
                   r1 == "3" and r2 == "abc" and r3 == "x" and r4 == "3+4"))

    # 29. NUM1 comparison operators (= # < <= > >=), CODE.SR NUM25/NUM25A/NUM24/NUM24A/
    #     NUM26/NUM26A: true returns self (the left operand), false returns the FALS marker
    cmp_cases = [("4 = 4", 4), ("4 = 5", -1),
                 ("3 < 4", 3), ("4 < 3", -1), ("4 <= 4", 4), ("4 <= 5", 4),
                 ("5 <= 4", -1), ("5 > 4", 5), ("4 > 5", -1), ("5 >= 5", 5),
                 ("5 >= 4", 5), ("4 >= 5", -1)]
    cmp_got = [(e, NUM1(Interp(e))) for e, _ in cmp_cases]
    ok29 = all(got == want for (_, want), (_, got) in zip(cmp_cases, cmp_got))
    print("comparisons: " + ", ".join(f"{e}->{got}" for e, got in cmp_got))
    checks.append(("comparisons = # < <= > >= return self on true, FALS (-1) on false",
                   ok29))

    # 30. NUM27 mod: 7 mod 3 = 1, 9 mod 4 = 1; negative dividend 0-7 (65529) mod 3 = 2
    #     (MODC: modulus - residual); mod by zero gives 0 and divide by zero gives the
    #     numerator (Nova DIV overflow skip leaves AC1; measured in nova_emulator:
    #     9 mod 0 -> 0, 1 / 0 -> 1, 2 / 0 -> 2)
    mmod = Interp("7 mod 3")
    mod1 = NUM1(mmod)
    mod2 = NUM1(Interp("9 mod 4"))
    mod3 = NUM1(Interp("65529 mod 3"))
    mod0 = NUM1(Interp("7 mod 0"))
    div0a = NUM1(Interp("1 / 0"))
    div0b = NUM1(Interp("2 / 0"))
    print(f"mod: 7 mod 3 -> {mod1}; 9 mod 4 -> {mod2}; 65529(-7) mod 3 -> {mod3}; "
          f"7 mod 0 -> {mod0}; 1 / 0 -> {div0a}; 2 / 0 -> {div0b}; "
          f"trace {' -> '.join(mmod.trace)}")
    checks.append(("mod: 7 mod 3 = 1, 9 mod 4 = 1, -7 mod 3 = 2, mod 0 -> 0; "
                   "division by 0 -> numerator (image DIV overflow)",
                   mod1 == 1 and mod2 == 1 and mod3 == 2 and mod0 == 0
                   and div0a == 1 and div0b == 2
                   and "NUM27" in mmod.trace))

    # 31. logical ops &/ shift, &+ or, &* and, &- xor (CODE.SR NUM30..NUM33)
    log_cases = [("1 &/ 3", 8), ("2 &/ 3", 16), ("8 &/ 65535", 4), ("6 &+ 1", 7),
                 ("6 &* 3", 2), ("6 &- 3", 5)]
    log_got = [(e, NUM1(Interp(e))) for e, _ in log_cases]
    ok31 = all(got == want for (_, want), (_, got) in zip(log_cases, log_got))
    mlog = Interp("2 &/ 3")
    NUM1(mlog)
    print("logical: " + ", ".join(f"{e}->{got}" for e, got in log_got)
          + f"; trace {' -> '.join(mlog.trace)}")
    checks.append(("logical ops: &/ shift (left/right), &+ or, &* and, &- xor",
                   ok31 and "NUM30" in mlog.trace and "NUM1:&" in mlog.trace))

    # 32. "&" must be followed by one of / + * - (X8); anything else is the CHOKE error
    bad_amp = False
    try:
        NUM1(Interp("1 &x 2"))
    except ST72Error:
        bad_amp = True
    print(f"'1 &x 2' raises ST72Error: {bad_amp}")
    checks.append(("'&' followed by a bad token is the CHOKE error", bad_amp))

    # 33. QUOT1: the next token becomes the value (quote)
    mq1 = Interp("hello world")
    q1 = QUOT1(mq1)
    print(f"QUOT1: 'hello world' -> {q1!r}; pos={mq1.pos}")
    checks.append(("QUOT1 takes the next token as the value", q1 == "hello" and mq1.pos == 5))

    # 34. PEEKR: the next token without consuming it
    mpk = Interp("abc def")
    pk1 = PEEKR(mpk)
    pk2 = PEEKR(mpk)
    print(f"PEEKR: {pk1!r}, {pk2!r}; pos={mpk.pos}")
    checks.append(("PEEKR returns the next token and leaves the message pointer",
                   pk1 == "abc" and pk2 == "abc" and mpk.pos == 0))

    # 35. QFET: quoted fetch consumes the token; NIL (None) on an empty message
    mqf = Interp("one two")
    qf1 = QFET(mqf)
    qf2 = QFET(mqf)
    qf3 = QFET(mqf)
    print(f"QFET: {qf1!r}, {qf2!r}, then {qf3!r}")
    checks.append(("QFET consumes and returns the next token, NIL at the end",
                   qf1 == "one" and qf2 == "two" and qf3 is None))

    # 36. PUT1: store value (ARG2) under name (ARG1) in the table (ARG0)
    mput = Interp()
    tab: dict = {"a": 1}
    mput.frames.append(Frame("apply", [tab, "x", 42]))
    PUT1(mput)
    print(f"PUT1: table {tab}")
    checks.append(("PUT1 stores ARG2 under ARG1 in the ARG0 table",
                   tab.get("x") == 42 and tab.get("a") == 1))

    # 37. GET1: SGET the name (ARG1) from the table (ARG0); NIL when missing or not a table
    mget = Interp()
    mget.frames.append(Frame("apply", [{"x": 42}, "x"]))
    g1 = GET1(mget)
    mget2 = Interp()
    mget2.frames.append(Frame("apply", [{"x": 42}, "y"]))
    g2 = GET1(mget2)
    mget3 = Interp()
    mget3.frames.append(Frame("apply", [42, "x"]))
    g3 = GET1(mget3)
    print(f"GET1: x in table -> {g1}; missing y -> {g2}; non-table -> {g3}")
    checks.append(("GET1 returns the entry, NIL when absent or ARG0 is not a table",
                   g1 == 42 and g2 is None and g3 is None))

    # 38. DSPCH numeric display: decimal digits, leading '-' for negatives — the image's
    #     own result lines (decoded from the emulator framebuffer) for these expressions
    disp = {}
    for expr in ("7*7", "65", "48+7", "1-20", "7+7", "3+4"):
        mm = Interp()
        doit(mm, expr)
        disp[expr] = "".join(mm.out)
    print("DSPCH results: " + ", ".join(f"{e} -> {s!r}" for e, s in disp.items()))
    checks.append(("DSPCH numbers in decimal: 7*7->49, 65->65, 48+7->55, 1-20->-19",
                   disp["7*7"] == "49" and disp["65"] == "65" and disp["48+7"] == "55"
                   and disp["1-20"] == "-19" and disp["7+7"] == "14"
                   and disp["3+4"] == "7"))

    # 39. the echo path shows the typed character, not its code as a number
    mech = Interp()
    put_kb(mech, ord("A"))
    keyboard_loop(mech)
    mech2 = Interp()
    doit(mech2, "65")
    print(f"echo 'A' -> {mech.out}; result 65 -> {mech2.out}")
    checks.append(("echo of a typed key shows the character; result 65 shows '65'",
                   mech.out == ["A"] and mech2.out == ["65"]))

    # 40. MEM1 read: core[ARG0] -> interned value (absent word reads 0)
    mrd = Interp()
    mrd.frames.append(Frame("apply", [100]))
    mrd.mem[100] = 42
    rd1 = MEM1(mrd)
    mrd2 = Interp()
    mrd2.frames.append(Frame("apply", [200]))
    rd2 = MEM1(mrd2)
    print(f"MEM1 read: core[100]=42 -> {rd1}; core[200] (unset) -> {rd2}")
    checks.append(("MEM1 reads core[ARG0] and interning it; unset word reads 0",
                   rd1 == 42 and rd2 == 0 and "MEM1" in mrd.trace and "ERET" in mrd.trace))

    # 41. MEM1 store with "_": next token is the value (number or GLOB), ARG0 is the address
    mst = Interp("_ 42")
    mst.frames.append(Frame("apply", [100]))
    st1 = MEM1(mst)
    mst2 = Interp("_ v")
    mst2.glob["v"] = 7
    mst2.frames.append(Frame("apply", [101]))
    st2 = MEM1(mst2)
    print(f"MEM1 store: '_ 42' at 100 -> {st1} mem={mst.mem}; '_ v' at 101 -> {st2} "
          f"mem={mst2.mem}")
    checks.append(("MEM1 '_ value' stores the value at core[ARG0] (number or GLOB name)",
                   mst.mem.get(100) == 42 and st1 == 42 and mst2.mem.get(101) == 7
                   and st2 == 7))

    # 42. APLY1: apply ARG1 as the new message to receiver ARG0; NIL ARG1 = apply to
    #     list (MODE apply, MESS <- SELF)
    map1 = Interp()
    map1.frames.append(Frame("eval", ["receiver", "1 + 2"]))
    APLY1(map1)
    map2 = Interp()
    map2.self_val = "the-self-list"
    map2.frames.append(Frame("eval", ["receiver", None]))
    APLY1(map2)
    print(f"APLY1: message src={map1.src!r} pos={map1.pos} value={map1.value!r} "
          f"mode={map1.frames[-1].mode}; NIL -> mode={map2.frames[-1].mode} "
          f"inst={map2.inst!r}")
    checks.append(("APLY1 sets MESS to ARG1 and receiver as value; NIL -> apply to list",
                   map1.src == "1 + 2" and map1.pos == 0 and map1.value == "receiver"
                   and map1.frames[-1].mode == "apply" and "APLY1" in map1.trace
                   and map2.frames[-1].mode == "apply" and map2.inst == "the-self-list"
                   and map2.value == "receiver"))

    # 43. LEECH: subscript read/write on lists and dicts; missing ']' is the ERR1 text
    ml1 = Interp("[ 2 ]")
    ml1.frames.append(Frame("eval", [[10, 20, 30]]))
    e1 = LEECH(ml1)
    ml2 = Interp("[ a ]")
    ml2.frames.append(Frame("eval", [{"a": 5}]))
    e2 = LEECH(ml2)
    lst = [10, 20, 30]
    ml3 = Interp("[ 1 ] _ 99")
    ml3.frames.append(Frame("eval", [lst]))
    LEECH(ml3)
    bad_br = False
    try:
        ml4 = Interp("[ 2")
        ml4.frames.append(Frame("eval", [[1, 2]]))
        LEECH(ml4)
    except ST72Error as e:
        bad_br = "Missing right bracket" in str(e)
    print(f"LEECH: list[2] -> {e1}; dict['a'] -> {e2}; store -> {lst}; "
          f"missing ']' raises {bad_br}")
    checks.append(("LEECH reads list/dict subscripts, stores on '_ value', errors on ']'",
                   e1 == 30 and e2 == 5 and lst == [10, 99, 30] and bad_br))

    # 44. EQ1: pointer compare of the two FECH values; equal -> ERET, else FALS
    meq1 = Interp("5 5")
    eq1 = EQ1(meq1)
    meq2 = Interp("5 6")
    eq2 = EQ1(meq2)
    meq3 = Interp("v v")
    meq3.glob["v"] = "obj"
    eq3 = EQ1(meq3)
    print(f"EQ1: '5 5' -> {eq1}; '5 6' -> {eq2}; 'v v' -> {eq3}")
    checks.append(("EQ1 returns equal operands via ERET, FALS (-1) when different",
                   eq1 == 5 and eq2 == -1 and eq3 == "obj"
                   and "FALS" in meq2.trace and "FALS" not in meq1.trace))

    # 45. READ1: read a parenthesized list from the keyboard queue, nested sublists
    mrd1 = Interp()
    for ch in "a 1 (b 2)\\":
        put_kb(mrd1, 10 if ch == "\\" else ord(ch))
    rl1 = READ1(mrd1)
    mrd2 = Interp()
    for ch in "( x\n":
        put_kb(mrd2, 10 if ch == "\n" else ord(ch))
    rl2 = READ1(mrd2)
    print(f"READ1: 'a 1 (b 2)' -> {rl1}; '( x' -> {rl2}")
    checks.append(("READ1 reads a typed list from the queue with nested sublists",
                   rl1 == ["a", 1, ["b", 2]] and rl2 == [["x"]]
                   and mrd1.value == rl1 and "READ1" in mrd1.trace))

    # 46. TO1: class definition (name, sections separated by ':', atom table)
    mto = Interp("point a b : c d : e")
    vto = TO1(mto)
    tpl = mto.glob.get("point")
    ok46 = (vto == "point" and isinstance(tpl, dict)
            and tpl["@TITL"] == "point" and tpl["@SIZE"] == 2
            and tpl["act"] == ["a", "b"] and tpl["ins"] == ["c", "d"]
            and tpl["cls"] == ["e"]
            and tpl["table"] == {"a": "ARG0", "b": "ARG1", "c": 0, "d": 1, "e": None}
            and "TO1" in mto.trace)
    mto2 = Interp("pair x : y 5")
    TO1(mto2)
    tpl2 = mto2.glob.get("pair", {})
    print(f"TO1: point -> {tpl}; stops at non-atom: {_peek_token(mto2)!r}")
    checks.append(("TO1 builds the template table: act/ins/cls sections, offsets, @SIZE",
                   ok46 and tpl2.get("act") == ["x"] and tpl2.get("ins") == ["y"]
                   and _peek_token(mto2) == "5"))

    # 47. XEQ: execute a Nova ALU instruction word on AC0..AC2
    def alu_word(src, dst, func, shift=0, carry=0, noload=0, skip=0):
        return 0o100000 | (src << 13) | (dst << 11) | (func << 8) | (shift << 6) \
               | (carry << 4) | (noload << 3) | skip
    w_add = alu_word(1, 0, 6)            # ADD 1,0
    w_sub = alu_word(1, 0, 5)            # SUB 1,0
    w_neg = alu_word(0, 1, 1)            # NEG 0,1
    mx1 = Interp(str(w_add))
    mx1.frames.append(Frame("eval", [3, 4, 0]))
    x1 = XEQ(mx1)
    mx2 = Interp(str(w_sub))
    mx2.frames.append(Frame("eval", [3, 4, 0]))
    x2 = XEQ(mx2)
    mx3 = Interp(str(w_neg))
    mx3.frames.append(Frame("eval", [5, 4, 0]))
    x3 = XEQ(mx3)
    mx4 = Interp(str(alu_word(1, 0, 6, skip=4)))   # ADD 1,0,SZR with 0+0
    mx4.frames.append(Frame("eval", [0, 0, 0]))
    XEQ(mx4)
    print(f"XEQ: ADD 1,0 3+4 -> {x1}; SUB 1,0 3,4 -> {x2}; NEG 0,1 -> a1={mx3.a1}; "
          f"ADD 1,0,SZR 0+0 skip={mx4.skip}")
    checks.append(("XEQ executes Nova ALU words (ADD, SUB, NEG) and sets skip flags",
                   x1 == 7 and mx1.cry == 0 and x2 == 0xFFFF and mx3.a1 == 0xFFFB
                   and mx4.skip is True and x3 == 5))

    # 48. STOP: halt the interpreter (CRUTCH.SR STOPC returns to the host loop)
    mstop = Interp()
    mstop.value = 5
    sres = STOP(mstop)
    print(f"STOP: returns {sres}, halted={mstop.halted}, trace={mstop.trace}")
    checks.append(("STOP halts the model and returns the current value",
                   sres == 5 and mstop.halted is True and "STOP" in mstop.trace))

    # 49. USERL: print value + newline, read a list from the queue into ARG0, then
    #     evaluate its body through EVAL (USERLC: STAF PC ; JMP @.EVAL)
    mus = Interp()
    mus.value = 7
    mus.glob["x"] = 2
    for ch in "x + 5":
        put_kb(mus, ord(ch))
    put_kb(mus, 10)
    ur = USERL(mus)
    print(f"USERL: out={mus.out!r}, ARG0={mus.frames[-1].args[0]!r}, value={ur!r}")
    checks.append(("USERL prints the value, reads the typed list into ARG0 and "
                   "evaluates it through EVAL (x + 5 -> 7)",
                   mus.out[:2] == ["7", "\n"]
                   and mus.frames[-1].args[0] == ["x", "+", 5]
                   and ur == 7 and "USERL" in mus.trace))

    # 50. FILIN: open a file by name (ARG0 string or dict with chars/name); failure raises
    #     "filin choked!" and leaves the get-char source at TTGET
    import tempfile
    fd, fpath = tempfile.mkstemp(suffix=".st72")
    with os.fdopen(fd, "w") as fh:
        fh.write("hello\n")
    mfi = Interp()
    mfi.frames.append(Frame("eval", [fpath]))
    FILIN(mfi)
    ok_a = mfi.file_in == "hello\n" and mfi.tget == "FGET"
    os.unlink(fpath)
    mfi2 = Interp()
    mfi2.frames.append(Frame("eval", [fpath + ".missing"]))
    bad_open = False
    try:
        FILIN(mfi2)
    except ST72Error as e:
        bad_open = "filin choked!" in str(e)
    mfi3 = Interp()
    mfi3.frames.append(Frame("eval", [42]))
    bad_atom = False
    try:
        FILIN(mfi3)
    except ST72Error as e:
        bad_atom = "filin choked!" in str(e)
    print(f"FILIN: opened={ok_a}, missing raises {bad_open} (tget={mfi2.tget}), "
          f"non-atom raises {bad_atom}")
    checks.append(("FILIN opens a file (m.file_in, tget=FGET), else 'filin choked!'",
                   ok_a and bad_open and bad_atom and mfi2.tget == "TTGET"
                   and mfi3.tget == "TTGET" and "FILIN" in mfi.trace))

    # 51. STCLR / STCMP: fill and complement a rectangle on the model bitmap, clipped
    msc = Interp()
    msc.frames.append(Frame("eval", [0, 16, 0, 1, 0o177777]))   # x=0 w=16 y=0 h=1 black
    STCLR(msc)
    r1 = msc.screen[0]
    msc.frames[-1].args = [0, 16, 0, 1]                        # complement same rect
    STCMP(msc)
    r2 = msc.screen[0]
    msc.frames[-1].args = [-8, 16, 0, 1, 0o177777]             # x=-8: left half clipped
    STCLR(msc)
    r3 = msc.screen[0]
    msc.frames[-1].args = [0, 16, 0, 1, 0]
    STCLR(msc)
    r4 = msc.screen[0]
    print(f"STCLR/STCMP: fill=0o{r1:o}, complement=0o{r2:o}, clipped(-8,w=16)=0o{r3:o}, "
          f"clear=0o{r4:o}")
    checks.append(("STCLR fills (black) / clears, STCMP complements, clipped to display",
                   r1 == 0xFFFF and r2 == 0 and r3 == 0xFF00 and r4 == 0))

    # 52. STBLT / STBCL: move a block (mode 1 overlay), STBCL clears the source outside
    #     the destination overlap
    mmv = Interp()
    mmv.screen[0] = 0b1010000000000000          # source pixels 0 and 2 set (x=0..7)
    mmv.frames.append(Frame("eval", [0, 8, 0, 1, 16, 0, 1]))    # move to x=16 overlay
    STBLT(mmv)
    mv1 = mmv.screen[1]
    mmv.frames[-1].args = [0, 8, 0, 1, 8, 0, 1]                # STBCL to x=8
    STBCL(mmv)
    mv2_src, mv2_dst = mmv.screen[0], mmv.screen[1]
    print(f"STBLT: dest word1=0o{mv1:o}; STBCL: src word0=0o{mv2_src:o}, "
          f"word1=0o{mv2_dst:o}")
    checks.append(("STBLT moves pixels (overlay), STBCL clears the source outside dest",
                   mv1 == 0b1010000000000000 and mv2_dst == 0b1010000000000000
                   and mv2_src == 0b0000000010100000))

    # 53. CONVERT: glyph from st72_font.FONT blitted into m.screen (word-aligned '3')
    mcv = Interp()
    CONVERT(mcv, ord("3"), 16, 529)
    f3 = st72_font.FONT[ord("3")]
    ok53 = all(mcv.screen[(529 + r) * 32 + 1] == f3[3][r] for r in range(f3[1]))
    print(f"CONVERT: '3' at (16,529) word1 row0=0o{mcv.screen[529 * 32 + 1]:o} "
          f"(FONT row0=0o{f3[3][0]:o}), rows match: {ok53}")
    checks.append(("CONVERT blits the image glyph rows into m.screen at (x, y)", ok53))

    # 54. DSPCH draws into m.screen through CONVERT and advances the cursor
    mdr = Interp()
    doit(mdr, "7*7")
    f4, f9 = st72_font.FONT[ord("4")], st72_font.FONT[ord("9")]
    ok54 = (mdr.out == ["49"] and mdr.scr_x == 16 + 8 + 8
            and mdr.screen[543 * 32 + 2] == 0
            and all(mdr.screen[(543 + r) * 32 + 1] == (f4[3][r] | (f9[3][r] >> 8))
                    for r in range(f4[1])))
    mde = Interp()
    put_kb(mde, ord("A"))
    keyboard_loop(mde)
    ok54 = ok54 and mde.screen[543 * 32 + 1] != 0 and mde.scr_x == 16 + 9
    print(f"DSPCH: screen row 543 word1=0o{mdr.screen[543 * 32 + 1]:o} "
          f"word2=0o{mdr.screen[543 * 32 + 2]:o}, cursor x={mdr.scr_x}; "
          f"echo 'A' word1=0o{mde.screen[543 * 32 + 1]:o} x={mde.scr_x}")
    checks.append(("DSPCH draws its text into m.screen with CONVERT and advances x",
                   ok54))

    # 55. SSCOD: substrector ops — find first/last byte (str), fill, copy both ways
    ms1 = Interp()
    ms1.frames.append(Frame("eval", [1, ord("l"), "hello", 1, 5, None, 0, 0]))
    f_first = SSCOD(ms1)                              # find first 'l' in "hello"
    ms2 = Interp()
    ms2.frames.append(Frame("eval", [2, ord("l"), "hello", 1, 5, None, 0, 0]))
    f_last = SSCOD(ms2)                               # find last 'l'
    ms3 = Interp()
    ms3.frames.append(Frame("eval", [3, ord("e"), "hello", 1, 5, None, 0, 0]))
    f_nb = SSCOD(ms3)                                 # first non-'e' -> 1
    ms4 = Interp()
    ms4.frames.append(Frame("eval", [4, ord("a"), "aaa", 1, 3, None, 0, 0]))
    f_none = SSCOD(ms4)                               # last non-'a' -> 0
    vec = [0, 0, 0, 0]
    src = [1, 2, 3]
    ms5 = Interp()
    ms5.frames.append(Frame("eval", [5, 0, vec, 1, 4, src, 1, 3]))
    c1 = SSCOD(ms5)
    dst2 = [0, 0]
    ms6 = Interp()
    ms6.frames.append(Frame("eval", [6, 0, [7, 8], 1, 2, dst2, 1, 2]))
    c2 = SSCOD(ms6)
    fill = [0, 0, 0, 0]
    ms7 = Interp()
    ms7.frames.append(Frame("eval", [0, 9, fill, 2, 3, None, 0, 0]))
    fb = SSCOD(ms7)
    print(f"SSCOD: first l={f_first}, last l={f_last}, first non-e={f_nb}, "
          f"last non-a={f_none}; copy5 vec={vec} ret={c1}; copy6 dst2={dst2} "
          f"ret={c2}; fill={fill} byte={fb}")
    checks.append(("SSCOD find first/last byte and non-byte, fill, copy both ways",
                   f_first == 3 and f_last == 4 and f_nb == 1 and f_none == 0
                   and vec == [1, 2, 3, 0] and c1 is vec
                   and dst2 == [7, 8] and c2 is dst2
                   and fill == [0, 9, 9, 0] and fb == 9))

    # 56. the model composes its own 512x684 screen (press(): put_kb + keyboard_loop,
    #     lines bookkeeping, compose_screen) — same layout as the image (display_parity)
    mps = Interp()
    for ch in "3+4\\":
        press(mps, ch)
    w = mps.screen
    wr = lambda y, wx: w[y * RASTER + wx]            # noqa: E731
    f7 = st72_font.FONT[ord("7")]
    ok56 = (mps.lines == [("in", "3+4", True), ("out", "7", False)] and mps.cur == ""
            and wr(515, 0) == st72_font.BANNER[3][0]
            and wr(528, 1) == 0o7740
            and wr(529, 2) == 0o17400
            and wr(529, 3) == 0o1070
            and all(wr(543 + r, 1) == f7[3][r] for r in range(f7[1]))
            and wr(556, 1) == 0o7740)
    print(f"compose_screen: lines={mps.lines}, banner=0o{wr(515, 0):o} "
          f"prompt=0o{wr(528, 1):o} 3=0o{wr(529, 2):o} 4+bar=0o{wr(529, 3):o} "
          f"result7=0o{wr(543, 1):o} newprompt=0o{wr(556, 1):o}")
    checks.append(("the model composes its own screen (press: 3+4 + do-it -> layout)",
                   ok56))

    # 57. X1: INVALID CODE ESCAPE (codes 0, 23, 41, 44..49 and out-of-range)
    x1_msgs = []
    for code in (0, 23, 41, 44, 49):
        mx = Interp()
        try:
            dispatch(code, mx)
        except ST72Error as e:
            x1_msgs.append(str(e))
    print(f"X1: dispatch(0/23/41/44/49) -> {x1_msgs[:2]} ... ({len(x1_msgs)} raises)")
    checks.append(("X1 raises INVALID CODE ESCAPE for the unlinked CODE slots",
                   len(x1_msgs) == 5 and all("INVALID CODE ESCAPE" in s for s in x1_msgs)
                   and "X1" in IMPLEMENTED))

    # 58. VFLUSH: FLUSHC is a no-op dummy (no paging) — value untouched
    mv = Interp()
    mv.value = 12
    rv = VFLUSH(mv)
    print(f"VFLUSH: value -> {rv}, trace={mv.trace}")
    checks.append(("VFLUSH (FLUSHC dummy) leaves the value untouched",
                   rv == 12 and "VFLUSH" in mv.trace))

    # 59. JUNTA: clears the display (m.screen blank)
    mj = Interp()
    mj.screen[0] = 0o177777
    mj.screen[1000] = 0o12345
    JUNTA(mj)
    print(f"JUNTA: screen set words after clear -> {sum(1 for w in mj.screen if w)}")
    checks.append(("JUNTA clears the model display (m.screen all zero)",
                   all(w == 0 for w in mj.screen) and "JUNTA" in mj.trace))

    # 60. XPAND: DHITE = max(MINHT 56, DHITE - arg)
    mh = Interp()
    h0 = mh.dhite
    mh.frames.append(Frame("eval", [100]))
    XPAND(mh)
    h1 = mh.dhite
    mh.frames[-1].args = [684]
    XPAND(mh)
    h2 = mh.dhite
    mh.frames[-1].args = [-84]
    XPAND(mh)
    h3 = mh.dhite
    print(f"XPAND: DHITE {h0} -> {h1} (arg 100) -> {h2} (clamped at 56) -> {h3} (arg -84)")
    checks.append(("XPAND clamps DHITE at MINHT=56 and reduces by the arg",
                   h0 == 684 and h1 == 584 and h2 == 56 and h3 == 140
                   and "XPAND" in mh.trace))

    # 61. MOUSE: arg 0..7 buttons (word 0o177030 active low), 8 = X, 9 = Y, else MERR
    mm1 = Interp()
    mm1.frames.append(Frame("eval", [2]))
    adj = _mouse_x_adjust(mm1.mouse_tab)
    b_up = MOUSE(mm1)                                 # no button down -> 0
    mm1.mouse_btn = 0o177776                          # button 1 down (bit 0 low)
    mm1.frames[-1].args = [1]
    b1 = MOUSE(mm1)
    mm1.frames[-1].args = [2]
    b2 = MOUSE(mm1)
    mm1.mouse_x, mm1.mouse_y = 123, 45
    mm1.frames[-1].args = [8]
    mx = MOUSE(mm1)
    mm1.frames[-1].args = [9]
    my = MOUSE(mm1)
    bad_m = []
    for arg in (-1, 10):
        mm1.frames[-1].args = [arg]
        try:
            MOUSE(mm1)
        except ST72Error as e:
            bad_m.append("Mouse arg not in range 0-9." in str(e))
    print(f"MOUSE: buttons up->{b_up}, btn1(a=1)->{b1}, btn1(a=2)->{b2}; "
          f"X->{mx} (tab adj {adj}), Y->{my}; bad args raise {bad_m}")
    checks.append(("MOUSE: buttons active-low AND arg, X minus DCB tab adjust, "
                   "Y for 9, MERR for bad arg",
                   b_up == 0 and b1 == 1 and b2 == 0 and adj == 32
                   and mx == 123 - 32 and my == 45
                   and bad_m == [True, True] and "MOUSE" in mm1.trace))

    # 62. TURTL: go / turn / goto on the model display bitmap
    st = {"PENDN": 1, "COLOR": 1, "WIDTH": 1, "DIREC": 0, "X": 10, "FX": 0,
          "Y": 10, "FY": 0}
    mt = Interp("go 20 turn 90 go 10 goto 5 40 .")
    mt.inst = st
    tr = TURTL(mt)
    def px(mm, x, y):
        return bool(mm.screen[y * RASTER + x // 16] & (1 << (15 - x % 16)))
    ok62 = (px(mt, 20, 10) and px(mt, 30, 10) and px(mt, 30, 15)
            and px(mt, 30, 20) and px(mt, 5, 40) and not px(mt, 20, 11)
            and st["DIREC"] == 90 and st["X"] == 5 and st["Y"] == 40
            and tr is st)
    st2 = {"PENDN": 0, "COLOR": 1, "WIDTH": 1, "DIREC": 0, "X": 10, "FX": 0,
           "Y": 10, "FY": 0}
    mt2 = Interp("go 20 .")
    mt2.inst = st2
    TURTL(mt2)
    ok62 = ok62 and not any(mt2.screen) and st2["X"] == 30
    print(f"TURTL: dir={st['DIREC']} pos=({st['X']},{st['Y']}); penup draws nothing={not any(mt2.screen)}")
    checks.append(("TURTL go/turn/goto draw into m.screen; pen up only moves",
                   ok62 and "TURTL" in mt.trace))

    # 63. ONEWAY / TWOWAY (BLAST.SR ether): no device in the model -> post code 0
    me1 = Interp()
    me2 = Interp()
    e1, e2 = ONEWAY(me1), TWOWAY(me2)
    print(f"ONEWAY -> {e1}, TWOWAY -> {e2}")
    checks.append(("ONEWAY/TWOWAY return post code 0 (no Ethernet device in the model)",
                   e1 == 0 and e2 == 0 and "ONEWAY" in me1.trace
                   and "TWOWAY" in me2.trace))

    # 64. FCODE 1-3, 15, 23, 24: enter/lookup/lkent/exists/rename/delete
    def mkfile(mm, name):
        inst = {"__file__": True, "name": name}
        mm.inst = inst
        return inst
    mf = Interp()
    inst = mkfile(mf, "data")
    mf.value = 3
    r_enter = FCODE(mf)                              # ENTR: new file
    ent_ok = "data" in mf.files and r_enter is inst
    mf.value = 24
    r_ex1 = FCODE(mf)                                # FEXIST: yes
    mf.value = 3
    r_dup = FCODE(mf)                                # ENTR again: exists -> FALS
    mf.value = 2
    r_look = FCODE(mf)                               # LOOK: found
    mkfile(mf, "nope")
    mf.value = 2
    r_nolook = FCODE(mf)                             # LOOK: missing -> FALS
    mkfile(mf, "newfile")
    mf.value = 1
    FCODE(mf)                                        # LKENT: creates
    lk_ok = "newfile" in mf.files
    mkfile(mf, "data")
    mf.src, mf.pos = "b", 0
    mf.glob["b"] = "renamed"
    mf.value = 23
    FCODE(mf)                                        # RENM: data -> renamed
    ren_ok = ("renamed" in mf.files and "data" not in mf.files
              and isinstance(mf.inst, dict) and mf.inst.get("name") == "renamed")
    mf.value = 15
    FCODE(mf)                                        # FDEL
    mf.value = 24
    r_gone = FCODE(mf)                               # FEXIST: no -> FALS
    print(f"FCODE files: enter={ent_ok} ex1={r_ex1} dup={r_dup} look={r_look is inst} "
          f"nolook={r_nolook} lkent={lk_ok} ren={ren_ok} del+exists={r_gone}")
    checks.append(("FCODE 1/2/3/15/23/24: enter, lookup, lkent, rename, delete, exists",
                   ent_ok and r_ex1 != -1 and r_dup == -1 and r_look is inst
                   and r_nolook == -1 and lk_ok and ren_ok and r_gone == -1
                   and "FCODE" in mf.trace))

    # 65. FCODE 4-7, 10-14, 18: page,char positioning, GETW/PUTW, EOF, rewind,
    #     seteof, fshort, relset
    mw = Interp()
    mkfile(mw, "f1")
    mw.value = 3
    FCODE(mw)                                        # ENTR
    mw.src, mw.pos, mw.value = "0 2", 0, 5
    FCODE(mw)                                        # SETWB page 0 char 2 -> pos 2
    p1 = mw.files["f1"]["pos"]
    mw.src, mw.pos, mw.value = "4660", 0, 7
    r_put = FCODE(mw)                                # PUTW 4660 at 2 -> pos 3
    words1 = list(mw.files["f1"]["words"])
    mw.src, mw.pos, mw.value = "0 2", 0, 4
    FCODE(mw)                                        # SETRB -> pos 2
    mw.value = 6
    r_get = FCODE(mw)                                # GETW -> 4660, pos 3
    mw.value = 10
    r_eof1 = FCODE(mw)                               # FEOF at pos 3 == len 3 -> INST
    mw.value = 11
    FCODE(mw)                                        # REWIND -> pos 0
    mw.value = 10
    r_eof0 = FCODE(mw)                               # FEOF -> FALS
    mw.src, mw.pos, mw.value = "2", 0, 18
    FCODE(mw)                                        # RELSET +2
    p2 = mw.files["f1"]["pos"]
    mw.value = 13
    FCODE(mw)                                        # SETEOF -> pos 3
    mw.src, mw.pos, mw.value = "0 1", 0, 14
    FCODE(mw)                                        # FSHORT page 0 char 1 -> 1 word
    words2 = list(mw.files["f1"]["words"])
    print(f"FCODE words: setwb pos={p1} put->{words1} pos={mw.files['f1']['pos']} get={r_get} "
          f"eof@3={r_eof1 is mw.inst} eof@0={r_eof0} relset pos={p2} short->{words2}")
    checks.append(("FCODE 4-7/10-14/18: SETWB/PUTW/GETW/FEOF/REWIND/RELSET/SETEOF/FSHORT",
                   p1 == 2 and words1 == [0, 0, 4660] and r_get == 4660
                   and r_eof1 is mw.inst and r_eof0 == -1 and p2 == 2
                   and words2 == [0]))

    # 66. FCODE 21/22: FRSEQ / FWSEQ between file words and m.mem; unmodelled 20
    mq = Interp()
    mkfile(mq, "f2")
    mq.value = 3
    FCODE(mq)                                        # ENTR
    mq.mem[100], mq.mem[101] = 0x1234, 0x5678
    mq.src, mq.pos, mq.value = "100 2", 0, 22
    FCODE(mq)                                        # FWSEQ mem 100.. -> file
    wq = list(mq.files["f2"]["words"])
    mq.value = 11
    FCODE(mq)                                        # REWIND
    mq.src, mq.pos, mq.value = "200 2", 0, 21
    FCODE(mq)                                        # FRSEQ file -> mem 200..
    seq_ok = (wq == [0x1234, 0x5678] and mq.mem.get(200) == 0x1234
              and mq.mem.get(201) == 0x5678)
    bad20 = False
    mq.value = 20
    try:
        FCODE(mq)
    except ST72Error as e:
        bad20 = "not modelled" in str(e)
    print(f"FCODE seq: words={[hex(w) for w in wq]}, mem200={hex(mq.mem.get(200, 0))} "
          f"mem201={hex(mq.mem.get(201, 0))}; cmd 20 raises {bad20}")
    checks.append(("FCODE 21/22 FRSEQ/FWSEQ copy words between m.mem and the file",
                   seq_ok and bad20))

    # 67. FCODE 8/9: FSAVM/FLODM snapshot of m.mem; cmd 20 FPAGE still raises
    ms = Interp()
    mkfile(ms, "snap")
    ms.value = 3
    FCODE(ms)                                        # ENTR
    ms.mem[100], ms.mem[200] = 0x1234, 0xABCD
    ms.value = 9
    FCODE(ms)                                        # FSAVM
    snap_w = list(ms.files["snap"]["words"])
    ms.mem.clear()
    ms.value = 8
    r_ld = FCODE(ms)                                 # FLODM -> FALS
    ok67 = (snap_w == [2, 100, 0x1234, 200, 0xABCD] and r_ld == -1
            and ms.mem.get(100) == 0x1234 and ms.mem.get(200) == 0xABCD
            and len(ms.mem) == 2)
    bad20b = False
    ms.value = 20
    try:
        FCODE(ms)
    except ST72Error as e:
        bad20b = "not modelled" in str(e)
    print(f"FCODE save/load: words={[hex(w) for w in snap_w]} load->{r_ld} "
          f"mem={ {k: hex(v) for k, v in ms.mem.items()} } cmd20 raises={bad20b}")
    checks.append(("FCODE 8/9 FSAVM/FLODM save and reload m.mem; 20 FPAGE still raises",
                   ok67 and bad20b))

    # 68. FCODE 16/17: GETS/PUTS char words with list and str destinations
    mz = Interp()
    mkfile(mz, "txt")
    mz.value = 3
    FCODE(mz)                                        # ENTR
    mz.glob["s"] = "Hello"
    mz.src, mz.pos, mz.value = "s", 0, 17
    FCODE(mz)                                        # PUTS "Hello"
    w68 = list(mz.files["txt"]["words"])
    mz.value = 11
    FCODE(mz)                                        # REWIND
    dest = [0, 0, 0, 0, 0]
    mz.glob["d"] = dest
    mz.src, mz.pos, mz.value = "d", 0, 16
    r_gl = FCODE(mz)                                 # GETS into list
    ok68a = w68 == [72, 101, 108, 108, 111] and dest == [72, 101, 108, 108, 111]         and r_gl is dest
    mz.value = 11
    FCODE(mz)                                        # REWIND
    mz.glob["e"] = "....."
    mz.src, mz.pos, mz.value = "e", 0, 16
    r_gs = FCODE(mz)                                 # GETS into str -> new string
    print(f"FCODE chars: PUTS words={w68}; GETS list->{dest}; GETS str->{r_gs!r}")
    checks.append(("FCODE 16/17 PUTS/GETS move char words to and from str/list",
                   ok68a and r_gs == "Hello"))

    # 69. XEQ-2 memory references: LDA/STA/ISZ/DSZ, PC-relative, indirect
    def xeq_t(args, word, pc=0, mem=None):
        mm = Interp(str(word))
        mm.frames.append(Frame("eval", list(args)))
        mm.pc = pc
        if mem:
            mm.mem.update(mem)
        XEQ(mm)
        return mm
    x_lda = xeq_t([0, 0, 0, 0], 0o20000 | 0o100, mem={0o100: 77})
    x_sta = xeq_t([0, 0x1234, 0, 0], 0o40000 | (1 << 11) | 0o101)
    x_isz = xeq_t([0, 0, 0, 0], (2 << 11) | 0o102, mem={0o102: 5})
    x_isz2 = xeq_t([0, 0, 0, 0], (2 << 11) | 0o102, mem={0o102: 0o177777})
    x_dsz = xeq_t([0, 0, 0, 0], (3 << 11) | 0o103, mem={0o103: 1})
    x_rel = xeq_t([0, 0, 0, 0], 0o20000 | (1 << 8) | 0o100, pc=0o200,
                  mem={0o300: 55, 0o120: 0o404})
    x_ind = xeq_t([0, 0, 0, 0], 0o20000 | (1 << 10) | 0o120, pc=0o200,
                  mem={0o120: 0o177, 0o177: 88})
    print(f"XEQ mem: LDA->{x_lda.frames[-1].args[0]} STA mem101=0o{x_sta.mem[0o101]:o} "
          f"ISZ->{x_isz.mem[0o102]} skip={x_isz.skip} wrap->{x_isz2.mem[0o102]} "
          f"skip={x_isz2.skip} n={x_isz2.xeq_next} DSZ->{x_dsz.mem[0o103]} "
          f"skip={x_dsz.skip}; PC-rel->{x_rel.frames[-1].args[0]} ind->{x_ind.frames[-1].args[0]}")
    checks.append(("XEQ memory refs: LDA/STA/ISZ/DSZ with wrap skip, PC-rel and @",
                   x_lda.frames[-1].args[0] == 77 and x_sta.mem[0o101] == 0x1234
                   and x_isz.mem[0o102] == 6 and x_isz.skip is False
                   and x_isz.xeq_next == 1 and x_isz2.mem[0o102] == 0
                   and x_isz2.skip is True and x_isz2.xeq_next == 2
                   and x_dsz.mem[0o103] == 0 and x_dsz.skip is True
                   and x_rel.frames[-1].args[0] == 55
                   and x_ind.frames[-1].args[0] == 88))

    # 70. XEQ-2 control and arithmetic I/O: JMP, JSR, JSRII, MUL, DIV, CYCLE
    x_jmp = xeq_t([0, 0, 0, 0], 0o100)
    x_jsr = xeq_t([0, 0, 0, 0], (1 << 11) | 0o110, pc=0o500)
    x_jsrii = xeq_t([0, 0, 0, 0], 0o64400 | 0o120, pc=0o400,
                    mem={0o520: 0o777, 0o777: 0o1234})
    x_mul = xeq_t([5, 3, 4, 0], 0o61020)
    x_div = xeq_t([0, 100, 7, 0], 0o61021)
    x_divo = xeq_t([1, 0, 1, 0], 0o61021)
    x_cyc = xeq_t([1, 0, 0, 0], 0o60003)
    print(f"XEQ ctl: JMP->{x_jmp.xeq_next} JSR a3=0o{x_jsr.a3:o}->{x_jsr.xeq_next} "
          f"JSRII a3=0o{x_jsrii.a3:o}->{x_jsrii.xeq_next} MUL->{x_mul.frames[-1].args[:2]} "
          f"DIV->{x_div.frames[-1].args[:2]} next={x_div.xeq_next} "
          f"overflow next={x_divo.xeq_next} CYCLE->{x_cyc.a0}")
    checks.append(("XEQ control/specials: JMP, JSR, JSRII, MUL, DIV, CYCLE",
                   x_jmp.xeq_next == 0o100 and x_jsr.a3 == 0o501
                   and x_jsr.xeq_next == 0o110 and x_jsrii.a3 == 0o401
                   and x_jsrii.xeq_next == 0o1234
                   and x_mul.frames[-1].args[:2] == [0, 17]
                   and x_div.frames[-1].args[:2] == [2, 14] and x_div.skip is True
                   and x_div.xeq_next == 2 and x_divo.xeq_next == 1
                   and x_divo.skip is False and x_cyc.a0 == 8))

    # 71. XEQ-2 BLT/BLKS/EIR/CONVERT; other I/O words raise
    x_blks = xeq_t([7, 0o100, 0, 0xFFFE], 0o61006)
    x_blt = xeq_t([0o200, 0o300, 0, 0xFFFE], 0o61005,
                  mem={0o201: 11, 0o202: 22})
    x_eir = xeq_t([0, 0, 0, 0], 0o61001)
    conv_mem = {0o1000: 0o2000, 0o2000: 0o100, 0o2001: 0, 0o3000: 0o20,
                0o3001: 1, 0o2777: 0o100000}
    x_conv = xeq_t([0o3000, 0, 0o2000, 0o1000], 0o67000, mem=conv_mem)
    io_bad = False
    try:
        xeq_t([0, 0, 0, 0], 0o61010)
    except ST72Error as e:
        io_bad = "not modelled" in str(e)
    print(f"XEQ more: BLKS 0o77={x_blks.mem.get(0o77)} 0o100={x_blks.mem.get(0o100)}; "
          f"BLT 0o277={x_blt.mem.get(0o277)} 0o300={x_blt.mem.get(0o300)} a0=0o{x_blt.a0:o}; "
          f"EIR->{x_eir.xeq_next} CONVERT 0o3100={x_conv.mem.get(0o3100, 0)} "
          f"a3=0o{x_conv.a3:o}; bad IO raises={io_bad}")
    checks.append(("XEQ BLT/BLKS/EIR/CONVERT work; unknown I/O raises ST72Error",
                   x_blks.mem.get(0o77) == 7 and x_blks.mem.get(0o100) == 7
                   and x_blt.mem.get(0o277) == 11 and x_blt.mem.get(0o300) == 22
                   and x_blt.a0 == 0o203 and x_eir.xeq_next == 1
                   and x_conv.mem.get(0o3100) == 1 and x_conv.a3 == 0o10
                   and x_conv.a1 == 0 and io_bad))

    # 72. EVAL FMODE/BIND: ':x + 2' fetches x and runs the number on the rest
    e72a = Interp(":x + 2")
    e72a.glob["x"] = 5
    r72a = EVAL(e72a)
    e72b = Interp(":x")
    e72b.glob["x"] = 5
    r72b = EVAL(e72b)
    print(f"EVAL bind: ':x + 2' -> {r72a}, ':x' -> {r72b}")
    checks.append(("EVAL FMODE/BIND: ':x + 2' -> 7 and ':x' -> 5",
                   r72a == 7 and r72b == 5))

    # 73. EVAL quote-bind ':"tok' and no-eval ':#name'
    e73a = Interp(':"hello')
    r73a = EVAL(e73a)
    e73b = Interp(":#n + 1")
    e73b.glob["n"] = 4
    r73b = EVAL(e73b)
    print(f"EVAL quote/no-eval: ':\"hello' -> {r73a!r}; ':#n + 1' (n=4) -> {r73b}")
    checks.append(("EVAL ':\"tok' quotes the token; ':#name' looks up without eval",
                   r73a == "hello" and r73b == 5))

    # 74. EVAL '!' FARET: fetch the next token and ARET
    e74 = Interp("! x")
    e74.glob["x"] = 9
    r74 = EVAL(e74)
    print(f"EVAL FARET: '! x' (x=9) -> {r74}")
    checks.append(("EVAL '!' (FARET) fetches the next token and returns it", r74 == 9))

    # 75. EVAL '%' MACH: match, ?-clause match, fallback false, '?' without '%'
    e75a = Interp("% a a 5")
    r75a = EVAL(e75a)
    e75b = Interp("% a b ? % a 7")
    r75b = EVAL(e75b)
    e75c = Interp("% a")
    r75c = EVAL(e75c)
    e75d = Interp("% a b ? 9")
    r75d = EVAL(e75d)
    print(f"EVAL MACH: match->{r75a}; ?-clause '%'->{r75b}; no '?'->{r75c}; "
          f"'?' no '%'->{r75d}")
    checks.append(("EVAL '%' MACH: peek match, ?-clause resume, false, ? resume",
                   r75a == 5 and r75b == 7 and r75c == -1 and r75d == 9))

    # 76. EVAL '?' CONDS: splice the following parenthesised list into the stream
    e76 = Interp("? ( 5 + 2 )")
    r76 = EVAL(e76)
    e76b = Interp("? ( 1 + 2 )")
    r76b = EVAL(e76b)
    print(f"EVAL CONDS: '? ( 5 + 2 )' -> {r76}; '? ( 1 + 2 )' -> {r76b}")
    checks.append(("EVAL '?' (CONDS) splices the list into the message stream",
                   r76 == 7 and r76b == 3))

    # 77. EVAL TORI/ACTIV: a Template (or @DO dict) runs its body as a message;
    #     @CODE n dispatches a CODE slot; unknown punctuation raises ERR1 text
    e77a = Interp("dbl")
    e77a.glob["dbl"] = Template("dbl", 0, ["3", "+", "4"])
    r77a = EVAL(e77a)
    e77b = Interp("m")
    e77b.glob["m"] = {"@TITL": "m", "@DO": ["6", "*", "7"]}
    r77b = EVAL(e77b)
    e77c = Interp("@CODE 32")
    r77c = EVAL(e77c)
    e77err = ""
    try:
        EVAL(Interp('"'))
    except ST72Error as e:
        e77err = str(e)
    print(f"EVAL TORI: template '3+4'->{r77a}; @DO dict '6*7'->{r77b}; "
          f"'@CODE 32' trace={e77c.trace}; bad token -> {e77err!r}")
    checks.append(("EVAL TORI/ACTIV runs Template and @DO bodies; @CODE dispatches",
                   r77a == 7 and r77b == 42 and "VFLUSH" in e77c.trace
                   and "ACTIV" in e77a.trace and "symbol has no value." in e77err))

    # 78. RDSCAN on the Msg stream: letters mask (4), stopping at a class boundary,
    #     a partial token keeps its remainder
    r78a = Interp()
    r78a.msg = _msg_from_text("4 hello world 42")
    v78a = RDSCAN(r78a)
    p78a = _peek_token(r78a)
    r78b = Interp()
    r78b.msg = _msg_from_text("4 abc123 x")
    v78b = RDSCAN(r78b)
    p78b = _peek_token(r78b)
    print(f"RDSCAN Msg: letters -> {v78a!r} next={p78a!r}; partial -> {v78b!r} "
          f"next={p78b!r}")
    checks.append(("RDSCAN reads the Msg text: letters mask, remainder token kept",
                   v78a == "hello" and p78a == "world" and v78b == "abc"
                   and p78b == "123"))

    # 79. RDSCAN digits mask (2) and inside EVAL through @CODE 14
    r79 = Interp()
    r79.msg = _msg_from_text("2 42 abc")
    v79 = RDSCAN(r79)
    p79 = _peek_token(r79)
    e79 = Interp("@CODE 14 4 abc 7")
    v79e = EVAL(e79)
    print(f"RDSCAN digits -> {v79!r} next={p79!r}; EVAL '@CODE 14 4 abc 7' -> {v79e}")
    checks.append(("RDSCAN digits mask; EVAL @CODE 14 scans a token then continues",
                   v79 == "42" and p79 == "abc" and v79e == 7
                   and "RDSCAN" in e79.trace))

    # 80. FALS displays as EMPTY (image: `4 = 5` shows EMPTY), and doit evaluates
    #     through EVAL so typed names work (`x _ 5` binds x and shows 5)
    m80 = Interp()
    for ch in "4 = 5\\":
        press(m80, ch)
    m80b = Interp()
    for ch in "x _ 5\\":
        press(m80b, ch)
    print(f"press '4 = 5\\' -> {m80.lines[-1]}, 'x _ 5\\' -> {m80b.lines[-1]} "
          f"GLOB={m80b.glob}")
    checks.append(("FALS displays false; doit runs EVAL (unbound x opens the error "
                   "frame with the message content)",
                   m80.lines[-1] == ("out", "false", False)
                   and m80b.err_frame == {"err": "symbol has no value.",
                                          "content": "x _ 5", "lines": []}
                   and m80b.lines[-1] == ("in", "x _ 5", True)
                   and "x" not in m80b.glob))

    # 81. TURTL FRM frame clips drawn pixels
    st81 = {"PENDN": 1, "COLOR": 1, "WIDTH": 1, "DIREC": 0, "X": 10, "FX": 0,
            "Y": 10, "FY": 0, "FRM": (10, 20, 0, 100)}
    m81 = Interp("go 30 .")
    m81.inst = st81
    TURTL(m81)
    def px81(x, y):
        return bool(m81.screen[y * RASTER + x // 16] & (1 << (15 - x % 16)))
    print(f"TURTL FRM (10..20): drawn at 15={px81(15, 10)}, outside at 25={px81(25, 10)}")
    checks.append(("TURTL FRM frame clips the line at xmax",
                   px81(15, 10) and not px81(25, 10)
                   and st81["X"] == 40))

    # 82. atom interning (MKATOM) and ATOM1 "chars" returns the print name
    m82 = Interp(':"x _ 5')
    EVAL(m82)
    atom1 = m82.atoms.get("x")
    m82b = Interp("chars")
    m82b.inst = atom1
    pname = ATOM1(m82b)
    m82c = Interp("x")
    m82c.glob["x"] = 5
    EVAL(m82c)
    m82d = Interp(':"foo')
    EVAL(m82d)
    print(f"ATOM: interned x={atom1!r} ({type(atom1).__name__}); chars -> {pname!r}; "
          f"EVAL 'x'(bound) -> {m82c.value!r}; EVAL 'foo' -> {m82d.value!r} "
          f"({type(m82d.value).__name__})")
    checks.append(("atoms are interned (Atom) and ATOM1 'chars' returns the PNAME",
                   isinstance(atom1, Atom) and atom1 is m82.atoms.get("x")
                   and isinstance(m82d.value, Atom) and pname == "x"
                   and type(pname) is str and m82c.value == 5
                   and "ATOM1" in m82b.trace))

    # 83. STRVE new structure (STV4) and vector subscript load/store
    m83 = Interp("4")
    m83.inst = None
    newvec = STRVE(m83)
    m83b = Interp("[2 _ 42")
    m83b.inst = [None] * 4
    STRVE(m83b)
    m83c = Interp("[2")
    m83c.inst = m83b.inst
    got = STRVE(m83c)
    print(f"STRVE new(4) -> {newvec}; [2 _ 42 -> {m83b.inst}; [2 -> {got}")
    checks.append(("STRVE STV4 makes a new NIL vector; vector [load/store work",
                   newvec == [None, None, None, None]
                   and m83b.inst == [None, None, 42, None] and got == 42))

    # 84. STRVE list eval (STV3/LEVAL): run the vector body through EVAL, '.' -> nil
    m84 = Interp("eval")
    m84.inst = ["3", "*", "4"]
    r84 = STRVE(m84)
    m84b = Interp("eval")
    m84b.inst = ["1", ".", "2"]
    r84b = STRVE(m84b)
    print(f"STRVE eval: ['3','*','4'] -> {r84}; ['1','.','2'] -> {r84b}")
    checks.append(("STRVE list eval runs the body tokens; '.' resets the value",
                   r84 == 12 and r84b == 2))

    # 85. EMPT1 X4 operators: 'or' evaluates and returns the argument; '?' skips its
    #     clause and returns INST (RSELF)
    m85a = Interp("or 5")
    m85a.inst = "EMPTY"
    r85a = EMPT1(m85a)
    m85b = Interp("? 9")
    m85b.inst = "EMPTY"
    r85b = EMPT1(m85b)
    print(f"EMPT1: 'or 5' -> {r85a}; '? 9' -> {r85b}")
    checks.append(("EMPT1 operators: 'or' returns the evaluated argument, '?' RSELF",
                   r85a == 5 and r85b == "EMPTY" and "RSELF" in m85b.trace))

    # 86. SEQNC '% _' (SEQLA): byte store into a string (grows when past the end),
    #     string argument copies its chars, vector stores words
    m86 = Interp("_ 65")
    m86.inst = "abc"
    SEQNC(m86)
    m86b = Interp("_ 90")
    m86b.inst = list("abc")
    m86b.inst = "abc"
    m86b.seqpos = 5
    SEQNC(m86b)
    m86c = Interp("_ s")
    m86c.inst = "hello"
    m86c.glob["s"] = "hi"
    SEQNC(m86c)
    m86d = Interp("_ 42")
    m86d.inst = [0, 0, 0]
    m86d.seqpos = 1
    SEQNC(m86d)
    print(f"SEQNC '% _': byte -> {m86.inst!r} pos {m86.seqpos}; grow -> {m86b.inst!r}; "
          f"string arg -> {m86c.inst!r}; vector -> {m86d.inst}")
    checks.append(("SEQNC '% _' stores a byte (growing the string), copies a string "
                   "argument, stores vector words",
                   m86.inst == "Abc" and m86.seqpos == 1
                   and m86b.inst[:5] == "abc\0\0" and m86b.inst[5] == "Z"
                   and m86c.inst == "hillo" and m86d.inst == [0, 42, 0]))

    # 87. GLOB keys are the interned atoms (the same Atom object as m.atoms[name])
    m87 = Interp(':"x _ 5')
    EVAL(m87)
    key87 = next(iter(m87.glob))
    print(f"GLOB key type={type(key87).__name__}, is m.atoms['x']: "
          f"{key87 is m87.atoms.get('x')}")
    checks.append(("GLOB is keyed by the interned Atom object",
                   isinstance(key87, Atom) and key87 is m87.atoms.get("x")
                   and m87.glob[key87] == 5))

    # 88. nested sublists in list eval: each sublist runs as its own body
    m88 = Interp("eval")
    m88.inst = ["1", ".", ["2", "*", "3"]]
    r88 = STRVE(m88)
    m88b = Interp("eval")
    m88b.inst = [[4, "+", 5]]
    r88b = STRVE(m88b)
    print(f"STRVE list eval nested: ['1','.',['2','*','3']] -> {r88}; "
          f"[[4,'+',5]] -> {r88b}")
    checks.append(("list eval handles nested sublists recursively",
                   r88 == 6 and r88b == 9))

    # 89. STRVE STV4 class choice: SCLAS/string receiver -> new string; else vector
    m89 = Interp("3")
    m89.inst = None
    m89.self_val = "string"
    sv89 = STRVE(m89)
    m89b = Interp("3")
    m89b.inst = None
    vv89 = STRVE(m89b)
    print(f"STV4 new(3): class string -> {sv89!r}; default -> {vv89!r}")
    checks.append(("STV4 creates a string for the string class, a vector otherwise",
                   isinstance(sv89, str) and sv89 == "\0\0\0"
                   and vv89 == [None, None, None]))

    # 90. SEQNC '% contents' returns a copy (SEQCT allocates via SVALOC/SSCAN)
    m90 = Interp("contents")
    m90.inst = [1, 2, 3]
    cp90 = SEQNC(m90)
    cp90.append(4)
    print(f"SEQNC contents copy: {cp90}, original {m90.inst}")
    checks.append(("SEQNC '% contents' returns a fresh copy of a vector",
                   cp90 == [1, 2, 3, 4] and m90.inst == [1, 2, 3]
                   and cp90 is not m90.inst))

    # 91. typed '#': image evaluator skips the '#' token (7 # 3 -> 3; NUM1 leaves it)
    m91 = Interp("7 # 3")
    r91 = EVAL(m91)
    n91 = NUM1(Interp("7 # 3"))
    print(f"EVAL('7 # 3') -> {r91}; NUM1('7 # 3') -> {n91}")
    checks.append(("typed '#' is not the NUM25A operator in the image: EVAL skips it, "
                   "NUM1 returns the number",
                   r91 == 3 and n91 == 7))

    # 92. negative number layout: 7-px bar at x+2..x+8 rows +2/+3, digits from x+10
    m92 = Interp()
    m92.lines = [("in", "", True), ("out", "-1", False)]
    m92.cur = ""
    compose_screen(m92)
    def px92(x, y):
        return (m92.screen[y * RASTER + x // 16] >> (15 - x % 16)) & 1
    bar92 = [px92(x, 544) for x in range(18, 25)]     # line 1 at y=542: bar rows 544-545
    gap92 = [px92(x, 544) for x in (25, 26)]
    print(f"negative layout: bar {bar92}, gap {gap92}, digit x27 row552: {px92(27, 552)}")
    checks.append(("negative output draws the image's 7-px bar and puts digits at x+10",
                   all(bar92) and not any(gap92) and px92(27, 552)
                   and not px92(16, 544)))

    # 93. MOUSE DCB tab word, negative branch: SP 1,1 does not skip MOVR when the tab
    #     word is negative (bit 15 set), so MOVR shifts it right one bit first
    adj93a = _mouse_x_adjust(0o1040)
    adj93b = _mouse_x_adjust(0x8100)               # negative (bit 15): MOVR >> 1
    print(f"MOUSE tab adjust: 0o1040 -> {adj93a}; 0x8100 (MOVR branch) -> {adj93b}")
    checks.append(("MOUSE DCB tab adjust handles the negative-tab MOVR branch",
                   adj93a == 32 and adj93b == (lambda t: (((t & 0o17400) & 0xFF) << 8 | ((t & 0o17400) >> 8)) << 4 & 0xFFFF)((0x8100 >> 1) & 0x7FFF)))

    # 94. scroll window: 12 slots starting at y=514 with the banner as slot 0; after
    #     overflow the banner scrolls away and the oldest visible line sits at y=514
    m94 = Interp()
    m94.lines = [(("in", "3+4", True) if i % 2 == 0 else ("out", "7", False))
                 for i in range(11)]                # 11 lines + input = 12 slots = 13 items
    m94.cur = ""
    compose_screen(m94)
    def px94(x, y):
        return (m94.screen[y * RASTER + x // 16] >> (15 - x % 16)) & 1
    # banner text row 515 is gone (replaced by slot 0 = in line "3+4" prompt box/text)
    banner95 = sum(1 for x in range(40, 160) if px94(x, 515))   # banner text area only
    prompt_top = sum(1 for x in range(16, 32) if px94(x, 514))   # prompt box at y=514
    print(f"scroll window: banner pixels at row 515 = {banner95}; "
          f"slot0 prompt pixels at row 514 = {prompt_top}")
    checks.append(("scroll window: banner scrolls away, oldest visible line at y=514",
                   prompt_top > 0 and banner95 < 10))

    # 95. error frame geometry (measured from nova_emulator for `x _ 5`): frame border
    #     x=62..481 y=526..669, error text on the input row at x=64, "vector:" title
    #     at y=542, 16x9 cursor arrow at x=118, message content at x=134, prompt at 556
    m95 = Interp()
    for ch in "x _ 5\\":
        press(m95, ch)
    def px95(x, y):
        return (m95.screen[y * RASTER + x // 16] >> (15 - x % 16)) & 1
    ok95 = (px95(62, 526) and px95(481, 669) and px95(62, 669) and px95(481, 526)
            and px95(118, 544) and px95(128, 544) and px95(68, 556)
            and not px95(40, 530))
    print(f"error frame: border={px95(62, 526)},{px95(481, 669)}; arrow="
          f"{px95(118, 544)}; prompt={px95(68, 556)}; err_frame={m95.err_frame}")
    checks.append(("error frame draws the measured border, title line, cursor arrow "
                   "and inner prompt",
                   bool(ok95) and m95.err_frame is not None
                   and m95.err_frame["err"] == "symbol has no value."))

    # 96. error frame continuation: the next do-it lines (and results) go inside the
    #     same frame, starting at y=input+28, and the main window is unchanged
    m96 = Interp()
    for ch in "x _ 5\\":
        press(m96, ch)
    for ch in "4+5\\":
        press(m96, ch)
    print(f"error frame continuation: lines={m96.err_frame['lines'] if m96.err_frame else None}")
    checks.append(("error frame continues: next input/result append inside the frame",
                   m96.err_frame is not None
                   and m96.err_frame["lines"] == [("in", "4+5", True),
                                                  ("out", "9", False)]
                   and m96.lines == [("in", "x _ 5", True)]))

    # 97. FLOAT.SR decimal literals and display: up to 9 significant digits, always
    #     with a point (measured: 4.0 -> "4.0", 1.0/3 -> "0.333333333", 10.0/3 ->
    #     "3.33333333", 1.5+2 -> "3.5", 1.5<1.4 -> false)
    def run97(line):
        mm = Interp()
        for ch in line + "\\":
            press(mm, ch)
        return mm
    outs97 = {ln: [t for k, t, _ in run97(ln).lines if k == "out"]
              for ln in ("4.0", "1.0 / 3", "10.0 / 3", "1.5 + 2", "1.5 < 1.4",
                         "1.5 + 2 + 3", "2.75 fpart", "2.75 ipart", "1.5 ipart + 1")}
    print(f"float outputs: {outs97}")
    checks.append(("FLOAT literals/ops/ipart/fpart with the image's 9-digit display",
                   outs97 == {"4.0": ["4.0"], "1.0 / 3": ["0.333333333"],
                              "10.0 / 3": ["3.33333333"], "1.5 + 2": ["3.5"],
                              "1.5 < 1.4": ["false"], "1.5 + 2 + 3": ["6.5"],
                              "2.75 fpart": ["0.75"], "2.75 ipart": ["2"],
                              "1.5 ipart + 1": ["2"]}))

    # 98. ALLOC.SR/CODE.SR MKINSC: AC0=SIZE(TOTAL), AC1=CLASS -> word 0 class,
    #     words 1..SIZE-1 nil (ISNEWC passes class size + 1)
    m98 = Interp()
    t98 = Template("box", 3)
    inst98 = MKINSC(m98, 4, t98)
    bad98 = False
    try:
        MKINSC(m98, 0, t98)
    except ST72Error:
        bad98 = True
    inst98.set_field(1, 77)
    print(f"MKINSC: {inst98}; bad size raised={bad98}")
    checks.append(("MKINSC lays out word 0 = class pointer, words 1.. nil; size 0 rejected",
                   isinstance(inst98, Instance) and inst98.words[0] is t98
                   and inst98.fields == [None, 77, None] and inst98.field(1) == 77
                   and inst98.refs == 1 and bad98))

    # 99. DSPCH modes 1..8 (DSPCH.SR jump table JMPTBA): frame buffer, clear frame/
    #     window replies, show/scroll, find token/char/word vectors
    m99 = Interp()
    d99 = m99.dsp
    d99.frame = (16, 528, 300, 42)
    d99.window = (0, 520, 512, 60)
    d99.buf = "abc def"
    d99.last = 7
    r_show = dspch_dispatch(m99, 3)                 # SHOW
    px_show = _pixel_on = (m99.screen[528 * RASTER + 16 // 16] >> 15) & 1
    r_scrol = dspch_dispatch(m99, 2)                # SCROL
    d99.buf = "abc def"                             # restore content
    d99.buf = "abc def\nl2"
    r_tok = dspch_dispatch(m99, 6, 45, 528)         # FDTOK: 'def' is token 2
    r_chr = dspch_dispatch(m99, 7, 45, 528)         # FDCHR: index 4
    r_wrd = dspch_dispatch(m99, 8, 45, 528)         # FDWRD: index 4
    d99.buf = ""
    r_nofind = dspch_dispatch(m99, 6, 45, 528)
    d99.buf = "abc"
    d99.window = (0, 0, 10, 10)
    r_offwin = dspch_dispatch(m99, 7, 45, 528)
    d99.window = (0, 520, 512, 60)
    d99.frame = (16, 528, 300, 42)
    r_fcl = dspch_dispatch(m99, 4)                  # FCLER
    r_wcl = dspch_dispatch(m99, 5)                  # WCLER
    r_clr = dspch_dispatch(m99, 1)                  # CLEARS
    r_un = dspch_dispatch(m99, 9)                   # UNIMP
    print(f"DSPCH modes: show={r_show} scrol={r_scrol} tok={r_tok} chr={r_chr} "
          f"wrd={r_wrd} nofind={r_nofind} offwin={r_offwin} fcl={r_fcl} wcl={r_wcl} "
          f"clr={r_clr} unimp={r_un} buf={d99.buf!r} last={d99.last}")
    checks.append(("DSPCH modes 1-8: SHOW/SCROL/CLEARS and FCLER/WCLER replies; "
                   "FDTOK/FDCHR/FDWRD return the four-word vector",
                   r_show == 0 and r_scrol == 0 and r_fcl == 0 and r_wcl == 0
                   and r_clr == 0 and r_un == -1 and d99.buf == "" and d99.last == 0
                   and r_tok == [2, 41, 19, 528]      # a6 b8 c7 sp4 -> d at x=41
                   and r_chr == [4, 41, 7, 528]       # 'd' width 7
                   and r_wrd == [4, 41, 19, 528]      # 'def' 7+7+5
                   and r_nofind == [-1, 0, 0, 0]
                   and r_offwin == [-2, 0, 0, 0]))

    ok = all(v for _, v in checks)
    for n, v in checks:
        print(f"  [{'PASS' if v else 'FAIL'}] {n}")
    print(f"{sum(v for _, v in checks)}/{len(checks)} st72-handlers checks passed")
    return 0 if (ok or not args.verify) else 1


if __name__ == "__main__":
    sys.exit(main())
