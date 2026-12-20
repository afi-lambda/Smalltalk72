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

Phase 3 of docs/PLAN_model_architecture.md moved this code, unchanged, out of the
former single-module `tools/st72_handlers.py` into the `st72` package. `st72.display`
holds the framebuffer/glyph routines this module calls; `tools/st72_handlers.py` is the
compatibility facade and CLI (`--verify`, pytest adapter over `tools/st72_checks.py`).
Handler bodies, provenance docstrings and the Nova source citations are untouched by
the move.
"""

from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass, field
from typing import Any, Callable, cast

from st72.display import Display

HERE = os.path.dirname(os.path.abspath(__file__))   # tools/st72
ROOT = os.path.dirname(os.path.dirname(HERE))       # repo root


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

    def __new__(cls) -> FalsVal:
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

    def __init__(self, name: str, size: int = 0, do: list[Any] | None = None) -> None:
        self.name = name
        self.size = size
        self.instance: Instance | None = None   # MKINSC result once ISNEW allocates it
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


@dataclass(slots=True)
class FileState:
    """One SMFCODE.SR FTAB file: its 16-bit words, the word position, and the
    read-only flag.  This is the model's stand-in for the file's VMEM image and
    FTAB cells; positions are word indices (SETRB/SETWB page,char = page*256+char).
    """

    words: list[int] = field(default_factory=list)
    pos: int = 0
    ro: bool = False


@dataclass(slots=True)
class FileHandle:
    """The INST value of an open file (the image's file object): the file's name.

    The model used to carry `{"__file__": True, "name": ...}` here; the type is now
    the marker, so a non-file INST is rejected by `isinstance`.  FCODE returns and
    compares this same object (`SPRIN` stores INST as VALUE), so identity is kept.
    """

    name: str | None = None


@dataclass(slots=True)
class TurtleState:
    """TURTL.SR turtle instance fields (STATE, PENDN, COLOR, WIDTH, DIREC, X/FX,
    Y/FY, FRM).  PENDN = 0 is pen up; COLOR 0 white / 1 black / 2 xor; WIDTH is
    clamped by the display to 0..8; DIREC is 0..359 with up = 270; FX/FY hold the
    fractional position.  FRM, when present, is the (xmin, xmax, ymin, ymax)
    clipping frame -- the image's clipping frame is otherwise not applied.
    """

    PENDN: int = 0
    COLOR: int = 0
    WIDTH: int = 1
    DIREC: int = 0
    X: int = 0
    FX: float = 0.0
    Y: int = 0
    FY: float = 0.0
    FRM: tuple[int, int, int, int] | None = None


class MouseInput:
    """The Alto mouse input port (ALTINIT.SR `MOUSEC`).

    The model keeps the *decision* (MOUSE's arg range and QERR text); this object keeps
    the input words and the read semantics: args 0..7 are `(~button) & arg` on the
    active-low button word 0o177030, arg 8 is X minus the DCB tab-word adjustment, arg 9
    is Y.  Front ends set position/button words; nothing in the model mutates them by
    reading."""

    __slots__ = ("_x", "_y", "_btn", "_tab")

    def __init__(self) -> None:
        self._x = 0                       # Alto mouse X (emulator MOUSE_X_ADDR 0o424)
        self._y = 0                       # Alto mouse Y (emulator MOUSE_Y_ADDR 0o425)
        self._btn = 0o177777              # button word 0o177030, active low (no button)
        self._tab = 0o1040                # DCB tab word: image DCB 0o72 word 1 = 0o1040

    def read(self, arg: int) -> int:
        """MOUSEC's value for a 0..9 argument (the caller checks the range)."""
        if arg < 8:
            return (~self._btn) & arg & 0xFFFF      # COM 1,1 ; AND 1,0
        if arg == 8:
            return (self._x - _mouse_x_adjust(self._tab)) & 0xFFFF
        return self._y & 0xFFFF

    def set_position(self, x: int, y: int) -> None:
        self._x, self._y = x, y

    def position(self) -> tuple[int, int]:
        return self._x, self._y

    def set_button(self, word: int) -> None:
        self._btn = word

    def button(self) -> int:
        return self._btn

    def set_tab(self, word: int) -> None:
        self._tab = word

    def tab(self) -> int:
        return self._tab


class Msg:
    """EVAL.SR MESS: a message stream — the mutable token list the evaluator consumes
    (PC = pos).  EVAL builds one from the text; handlers read it through
    _peek_token/_next_token.  CONDS splices a new tail into the stream (splice) and
    MACH moves the position while searching ?-clauses."""

    __slots__ = ("toks", "pos", "text", "starts")

    def __init__(self, toks: Any = (), text: str | None = None,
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

    def splice(self, toks: Any) -> None:
        """CONDS: STOR the list into MESSX.PC — the list's tokens are inserted at the
        current position (the position stays on the first list token; what followed
        the '?' in the stream stays after the list)."""
        self.toks[self.pos:self.pos] = list(toks)


class Frame:
    """One activation record (AREC): MODE and the ARG0.. cells.

    MODE is "eval" (C2, EVAL.SR EMODE), "apply" (C3, AMODE) or the repeat marks
    "repeat" (RPTMK) / "for" (FORMK) that POPRP unwinds to."""

    __slots__ = ("mode", "args")

    def __init__(self, mode: str = "eval", args: Any = ()) -> None:
        self.mode = mode
        self.args: list[Any] = list(args)


class _Again(Exception):
    """AGAINC: return to the enclosing repeat/for loop (`JMP 0,3`)."""


class _Done(Exception):
    """DONE1C: leave the repeat with a value."""

    def __init__(self, value: Any) -> None:
        super().__init__(value)
        self.value = value


class Interp:
    """Working state of the kernel while a handler runs: the four ACs, the value cell, the
    text being read (message stream), the keyboard queue (KBPW/KBPR/KBQ, 0o26133/0o26134/
    0o26136) and the output."""

    __slots__ = ("a0", "a1", "a2", "a3", "value", "src", "pos", "out", "trace",
                 "kbq", "kbpr", "kbpw", "buf", "waiting", "cry", "skip",
                 "frames", "glob", "self_val", "inst", "seqpos", "last_result", "mem",
                 "halted", "tget", "file_in", "display", "mouse",
                 "lines", "cur", "dhite", "files", "pc", "xeq_next", "msg", "atoms")

    def __init__(self, src: str = "", display: Display | None = None) -> None:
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
        self.glob: dict[str, Any] = {}       # GLOB: name -> value
        self.self_val: Any = None             # SELF (receiver: atom, string, number, list)
        self.inst: Any = None                 # INST (atom, class name, string, vector, int)
        self.seqpos = 0                       # sequence stream pointer (SEQ)*
        self.last_result: Any = None          # value of the last do-it (display)*
        self.mem: dict[int, int] = {}          # core words for MEM1 (address -> 16-bit word)
        self.cry = 0                           # Nova carry (XEQ / _nova_exec_alu)
        self.skip = False                      # skip result of the last XEQ ALU op
        self.halted = False                    # STOP (CRUTCH.SR STOPC) returned to the host
        self.tget = "TTGET"                    # CRUTCH get-char pointer: TTGET or FGET
        self.file_in: str | None = None        # text of the file opened by FILIN
        self.display = display if display is not None else Display()   # framebuffer
        self.lines: list[tuple[str, str, bool]] = []   # completed lines (kind, text, bar)
        self.cur = ""                          # text of the input line being typed
        self.dhite = 684                       # .DHITE (cell 0o122): display height in rows
        self.mouse = MouseInput()              # Alto mouse input port (MOUSE handler)
        self.files: dict[str, FileState] = {}  # FCODE model file store: name -> file
        self.pc = 0                            # XEQ: address of the instruction word
        self.xeq_next: int | None = None       # XEQ: next PC returned by the word
        self.msg: Any = None                   # EVAL: the Msg stream being consumed (None = m.src)
        self.atoms: dict[str, Atom] = {}       # MKATOM intern table (name -> Atom), NATMS entries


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
        return cast(str, t)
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


def ERET(m: Interp) -> Any:
    """JMP @.ERET (cell 0o157 -> 0o7747): pop and return to the evaluator."""
    m.trace.append("ERET")
    return m.value


# ----------------------------------------------------------- keyboard (ALTINIT.SR)
def put_kb(m: Interp, ch: Any) -> None:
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


def MEM1(m: Interp) -> Any:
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


def FALS(m: Interp) -> Any:
    """JMP @.FALS (cell 0o170 -> 0o1443 RFALSE): the false value."""
    m.trace.append("FALS")
    m.value = FalsVal()                        # the model's false marker (== -1)
    return ERET(m)


def INRET(m: Interp) -> int:
    """CODE2.SR `INRET`: JSR @.INTN ; JMP @.ERET — intern the character and return it."""
    m.value = INTN(m.a0)
    return m.value


def RFALSE(m: Interp) -> Any:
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
def NUM1(m: Interp) -> Any:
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


def _num_apply(m: Interp, num: int) -> Any:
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


def CHOKE(m: Interp) -> Any:
    """CODE.SR `CHOKE` (0o1220) — `JMP @.ERR`: slot 0 of the operator jump table."""
    raise ST72Error("CHOKE: jump to .ERR")


def NUM20(m: Interp) -> Any:
    """CODE.SR `NUM20` (0o1341) — ADDITION: `ADD 1,0 ; JMP INTNR`."""
    m.trace.append("NUM20")
    m.a0 = (m.a0 + m.a1) & 0xFFFF
    return INTNR(m)


def NUM21(m: Interp) -> Any:
    """CODE.SR `NUM21` (0o1343) — MULTIPLICATION:
       MOV 0,2 ; ZER 0,0 (SUBC 0,0) ; JSR @.MUL ; MOV 1,0 ; JMP INTNR
       MUL leaves the low product in AC1, so MOV 1,0 returns it."""
    m.trace.append("NUM21")
    m.a2 = m.a0
    m.a0 = 0
    m.a1 = (m.a1 * m.a2) & 0xFFFF
    m.a0 = m.a1
    return INTNR(m)


def NUM22(m: Interp) -> Any:
    """CODE.SR `NUM22` (0o1350) — SUBTRACTION: `SUB 1,0 ; JMP INTNR`."""
    m.trace.append("NUM22")
    m.a0 = (m.a0 - m.a1) & 0xFFFF
    return INTNR(m)


def NUM23(m: Interp) -> Any:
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


def NUM25(m: Interp) -> Any:
    """CODE.SR `NUM25` (0o1421) — EQUAL: `SEQ 0,1 ; JMP @.FALS ; JMP RSELFC`
       (image: SUBN 0,1,SZR ; JMP @170 ; JMP 0o1335).  Equal -> return self (left
       value); not equal -> FALS."""
    m.trace.append("NUM25")
    if (m.a0 & 0xFFFF) == (m.a1 & 0xFFFF):
        return RSELFC(m)
    return FALS(m)


def NUM25A(m: Interp) -> Any:
    """CODE.SR `NUM25A` (0o1416) — NOT EQUAL: `SNE 0,1 ; JMP @.FALS ; JMP RSELFC`
       (image: SUBN 0,1,SNR ; JMP @170 ; JMP 0o1335).  Not equal -> self; equal -> FALS."""
    m.trace.append("NUM25A")
    if (m.a0 & 0xFFFF) != (m.a1 & 0xFFFF):
        return RSELFC(m)
    return FALS(m)


def NUM24(m: Interp) -> Any:
    """CODE.SR `NUM24` (0o1426) — LESS THAN: `MOV 0,2 ; MOV 1,0 ; MOV 2,1 ; JMP NUM26`
       — swap the two operands and run the greater-than test on them.  The image's
       true return (RSELFC) gives the instance (= left operand, e.g. `3 < 4` -> 3), so
       the model tests AC1 > AC0 without clobbering AC0."""
    m.trace.append("NUM24")
    if _s16(m.a1) > _s16(m.a0):
        return RSELFC(m)
    return RFALSE(m)


def NUM24A(m: Interp) -> Any:
    """CODE.SR `NUM24A` (0o1424) — LESS/EQUAL: `SNE 0,1 ; JMP RSELFC` — if the operands
       differ fall through to NUM24 (less-than); if equal return self."""
    m.trace.append("NUM24A")
    if (m.a0 & 0xFFFF) == (m.a1 & 0xFFFF):
        return RSELFC(m)
    return NUM24(m)


def NUM26A(m: Interp) -> Any:
    """CODE.SR `NUM26A` (0o1432) — GREATER/EQUAL: `SNE 0,1 ; JMP RSELFC` — if the operands
       differ fall through to NUM26 (greater-than); if equal return self."""
    m.trace.append("NUM26A")
    if (m.a0 & 0xFFFF) == (m.a1 & 0xFFFF):
        return RSELFC(m)
    return NUM26(m)


def NUM26(m: Interp) -> Any:
    """CODE.SR `NUM26` (0o1434) — GREATER THAN:
       `SUBZR 2,2 ; AND 1,2 ; ADDL 0,2 ; ADC# 1,0,SNC ; JMP RFALSE ; JMP RSELFC`
       — the signed-compare sequence (works for -30000 < 30000).  True -> self; else
       RFALSE (the false return, with the "?"-clause check)."""
    m.trace.append("NUM26")
    if _s16(m.a0) > _s16(m.a1):
        return RSELFC(m)
    return RFALSE(m)


def NUM27(m: Interp) -> Any:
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


def NUM30(m: Interp) -> Any:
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


def NUM31(m: Interp) -> Any:
    """CODE.SR `NUM31` (0o1466) — &+ OR: `COM 1,1 ; AND 1,0 ; ADC 1,0 ; JMP INTNR`."""
    m.trace.append("NUM31")
    m.a0 = (m.a0 | m.a1) & 0xFFFF
    return INTNR(m)


def NUM32(m: Interp) -> Any:
    """CODE.SR `NUM32` (0o1472) — &* AND: `AND 1,0 ; JMP INTNR`."""
    m.trace.append("NUM32")
    m.a0 = (m.a0 & m.a1) & 0xFFFF
    return INTNR(m)


def NUM33(m: Interp) -> Any:
    """CODE.SR `NUM33` (0o1474) — &- XOR: `COM 0,2 ; COM 1,3 ; AND 2,1 ; AND 3,0 ;
       ADD 1,0 ; JMP INTNR` — (~A & B) + (A & ~B) = A xor B."""
    m.trace.append("NUM33")
    m.a0 = (m.a0 ^ m.a1) & 0xFFFF
    return INTNR(m)


def INTNR(m: Interp) -> Any:
    """CODE.SR `INTNR` (0o1325) — `JSR @.INTN ; JSR @.SVLI ; JMP @.ERET`."""
    m.trace.append("INTNR")
    m.a0 = INTN(m.a0)
    SVLI(m)
    return ERET(m)


def RSELFC(m: Interp) -> Any:
    """CODE.SR `RSELFC` (0o1335) — `LDAF INST ; JSR @.SVAL ; JMP @.ERET`: return self."""
    m.trace.append("RSELFC")
    m.value = m.a0
    return ERET(m)


def RSELF(m: Interp) -> Any:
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


def RPT1(m: Interp) -> Any:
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


def AGAIN(m: Interp) -> Any:
    """CODE 6 — CODE.SR `AGAINC`: AGAIN — `JSR POPRP ; JMP 0,3`: unwind to the repeat/for
    mark and go back to its loop."""
    m.trace.append("AGAIN")
    POPRP(m)
    raise _Again()


def DONE1(m: Interp) -> Any:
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


def NULL(m: Interp) -> Any:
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


def EMPT1(m: Interp) -> Any:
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
def FECH(m: Interp) -> Any:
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


def ARET(m: Interp) -> Any:
    """JMP @.ARET (EVAL.SR `ARET`, 0o7704): after a value is in VALUE, peek the next token —
    '.' or nil -> ERET (passive); otherwise MODE <- apply (C3) and back to EVAL."""
    tok = _peek_token(m)
    if tok in ("", "."):
        return ERET(m)
    cur(m).mode = "apply"
    return ERET(m)


# ------------------------------------------------------- handlers: atoms, fetch, strings
def ATOM1(m: Interp) -> Any:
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


def MAT1(m: Interp) -> Any:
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


def FET1(m: Interp) -> Any:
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


def QUOT1(m: Interp) -> Any:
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


def PUT1(m: Interp) -> Any:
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


def GET1(m: Interp) -> Any:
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


def QFET(m: Interp) -> Any:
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


def PEEKR(m: Interp) -> Any:
    """CODE 39, entry 0o2355 — CODE.SR `PEEKC`: PEEK AT NEXT TOKEN.

       PEEKC: JSR LGMPC1 (read GLOB.MESS.PC.1) ; JMP ZZZ (SVAL ; JMP @.ARET).
    Model: the next message token as a string, left unconsumed (the message pointer is
    not written back); empty → NIL (None)."""
    m.trace.append("PEEKR")
    tok = _peek_token(m)
    m.a0 = tok if tok != "" else None
    SVAL(m)
    return ARET(m)


def APLY1(m: Interp) -> Any:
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


def LEECH(m: Interp) -> Any:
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


def XEQ(m: Interp) -> Any:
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


def TO1(m: Interp) -> Any:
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
    sections: dict[str, list[Any]] = {"act": [], "ins": [], "cls": []}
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
    table: dict[Any, Any] = {}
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


def EQ1(m: Interp) -> Any:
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


def press(m: Interp, ch: str) -> Interp:
    """One key through the model: put_kb + keyboard_loop; the typed line and its
    result (or an error line) become m.lines entries on do-it, and the display is
    recomposed.  On ST72Error the line shows "error: ..." and the evaluator state is
    reset to idle (like a fresh Interp)."""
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
        if m.display.error_frame() is not None:
            # inside the open error frame: lines continue at y=input+28 (slot 0)
            if err is not None:
                m.display.add_error_line("in", typed, True)
                m.display.add_error_line("out", str(err), False)
            else:
                m.display.add_error_line("in", typed, True)
                m.display.add_error_line("out", new, False)
            m.buf = ""
            m.cur = ""
            m.out = []
            m.msg = None
            m.display.compose(m.lines, m.cur)
            return m
        m.lines.append(("in", typed, True))
        if err is not None:
            # the image prints the error at x=64 on the input row and opens the
            # "vector:" frame with the message content (no separate error line)
            m.display.open_error_frame(str(err), " ".join(_tokenize(typed)))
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
            m.display.close_error_frame()
            m.lines.append(("out", new, False))
        m.cur = ""
        if len(m.lines) > 200:                       # keep the history bounded; the
            del m.lines[:-200]                       # window shows the last 12 slots
    else:
        m.cur += new or ch
    m.display.compose(m.lines, m.cur)
    return m


def _read_list(m: Interp) -> list[Any]:
    """The typed line from the keyboard queue up to the do-it code 10 (or an empty
    queue), split into tokens; nested "(" ")" become nested Python lists, digit tokens
    become ints.  Shared by READ1 and USERL (both call CRUTCH.SR READC in the image)."""
    chars: list[str] = []
    while True:
        c = KBCKC(m)
        if c is None or c == 10:
            break
        chars.append(chr(c))
    toks = re.findall(r"\(|\)|[^\s()]+", "".join(chars))
    stack: list[list[Any]] = [[]]
    for t in toks:
        if t == "(":
            new: list[Any] = []
            stack[-1].append(new)
            stack.append(new)
        elif t == ")":
            if len(stack) > 1:
                stack.pop()
        else:
            stack[-1].append(int(t) if t.isdigit() else t)
    return stack[0]


def _arg_int(v: Any) -> int:
    if isinstance(v, int):
        return v
    if isinstance(v, str) and v.lstrip("-").isdigit():
        return int(v)
    raise ST72Error(f"display op: not an integer argument: {v!r}")


def FCODE(m: Interp) -> Any:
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
    Model: the file store is m.files {name: FileState(words, pos, ro)}; m.inst is the
    current file handle FileHandle(name).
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
    if not isinstance(inst, FileHandle):
        raise ST72Error("FCODE: a file instance (dict) is required in INST")
    name = inst.name
    files = m.files
    f = files.get(name) if isinstance(name, str) else None

    def need_file() -> FileState:
        if f is None:
            raise ST72Error(f"FCODE: no open file {name!r}")
        return f

    def arg_int() -> int:
        return _arg_int(FECH(m))

    def sp_ret() -> Any:                         # SPRIN: value = INST, passive return
        m.a0 = inst
        SVAL(m)
        return ERET(m)

    def rv_ret(val: int) -> Any:                 # RVAL: INTN/SVLI, ARET
        m.a0 = val & 0xFFFF
        m.value = INTN(m.a0)
        SVLI(m)
        return ARET(m)

    def valid_name() -> bool:
        return isinstance(name, str) and len(name) > 0

    if cmd == 1:                                 # LKENT: lookup or enter
        if not (isinstance(name, str) and name):
            return FALS(m)
        if f is None:
            files[name] = FileState()
        else:
            f.pos = 0
        return sp_ret()
    if cmd == 2:                                 # LOOK: lookup only
        if not valid_name() or f is None:
            return FALS(m)
        f.pos = 0
        return sp_ret()
    if cmd in (3, 19):                           # ENTR / ENTD: enter a new file
        if not (isinstance(name, str) and name) or f is not None:
            return FALS(m)
        files[name] = FileState()
        return sp_ret()
    if cmd in (4, 5):                            # SETRB / SETWB: page, char
        page, ch = arg_int(), arg_int()
        f = need_file()
        if cmd == 5 and f.ro:
            raise ST72Error("FCODE: file is read-only")
        f.pos = page * 256 + ch
        return sp_ret()
    if cmd == 6:                                 # GETW: read one word
        f = need_file()
        if f.pos >= len(f.words):
            raise ST72Error("FCODE: GETW past end of file")
        w = f.words[f.pos]
        f.pos += 1
        return rv_ret(w)
    if cmd == 7:                                 # PUTW: write one word
        val = arg_int() & 0xFFFF
        f = need_file()
        if f.ro:
            raise ST72Error("FCODE: file is read-only")
        while len(f.words) <= f.pos:
            f.words.append(0)
        f.words[f.pos] = val
        f.pos += 1
        return sp_ret()
    if cmd == 8:                                 # FLODM: load memory from the file
        f = need_file()
        words = f.words
        if not words:
            raise ST72Error("FCODE: FLODM: empty file")
        n = words[0]
        if len(words) < 1 + 2 * n:
            raise ST72Error("FCODE: FLODM: truncated snapshot")
        snap = {words[1 + 2 * i] & 0xFFFF: words[2 + 2 * i] & 0xFFFF for i in range(n)}
        m.mem.clear()
        m.mem.update(snap)
        f.pos = 1 + 2 * n
        return FALS(m)                           # INOUT: load returns false
    if cmd == 9:                                 # FSAVM: save memory into the file
        f = need_file()
        if f.ro:
            raise ST72Error("FCODE: file is read-only")
        ents = sorted(m.mem.items())
        f.words = [len(ents)] + [x for k, v in ents
                                 for x in (k & 0xFFFF, v & 0xFFFF)]
        f.pos = len(f.words)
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
        if f.pos + n > len(f.words):
            raise ST72Error("FCODE: GETS past end of file")
        chars = [w & 0xFF for w in f.words[f.pos:f.pos + n]]
        f.pos += n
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
        if f.ro:
            raise ST72Error("FCODE: file is read-only")
        for c in chars:
            while len(f.words) <= f.pos:
                f.words.append(0)
            f.words[f.pos] = c
            f.pos += 1
        return ERET(m)                           # ERRET: passive return
    if cmd == 20:
        raise ST72Error("FCODE: command 20 (FPAGE page I/O) not modelled")
    if cmd == 10:                                # FEOF: at end → INST, else FALS
        f = need_file()
        if f.pos >= len(f.words):
            return sp_ret()
        return FALS(m)
    if cmd == 11:                                # REWIND
        need_file().pos = 0
        return sp_ret()
    if cmd == 12:                                # FLUSH (no buffering in the model)
        need_file()
        return sp_ret()
    if cmd == 13:                                # SETEOF: position to end
        f = need_file()
        f.pos = len(f.words)
        return sp_ret()
    if cmd == 14:                                # FSHORT: shorten to page, char
        page, ch = arg_int(), arg_int()
        f = need_file()
        n = page * 256 + ch
        if f.ro or n > len(f.words):
            return FALS(m)
        del f.words[n:]
        f.pos = min(f.pos, n)
        return sp_ret()
    if cmd == 15:                                # FDEL: delete the file
        if f is None:
            return FALS(m)
        assert isinstance(name, str)             # f is not None => INST["name"] is a str
        del files[name]
        return ERET(m)
    if cmd == 18:                                # RELSET: relative position
        n = arg_int()
        f = need_file()
        f.pos = max(0, f.pos + n)
        return sp_ret()
    if cmd == 21:                                # FRSEQ: file words -> memory
        addr, count = arg_int(), arg_int()
        f = need_file()
        for i in range(max(0, count)):
            w = f.words[f.pos] if f.pos < len(f.words) else 0
            f.pos += 1
            m.mem[addr + i] = w & 0xFFFF
        return sp_ret()
    if cmd == 22:                                # FWSEQ: memory words -> file
        addr, count = arg_int(), arg_int()
        f = need_file()
        if f.ro:
            raise ST72Error("FCODE: file is read-only")
        for i in range(max(0, count)):
            while len(f.words) <= f.pos:
                f.words.append(0)
            f.words[f.pos] = m.mem.get(addr + i, 0) & 0xFFFF
            f.pos += 1
        return sp_ret()
    if cmd == 23:                                # RENM: rename
        new = FECH(m)                            # GARG: the new name object
        if not isinstance(new, str) or not new or f is None or new in files:
            raise ST72Error("FCODE: rename failed")
        assert isinstance(name, str)             # f is not None => INST name is a str
        files[new] = files.pop(name)
        inst.name = new
        return ERET(m)
    if cmd == 24:                                # FEXIST: file exists?
        if valid_name() and f is not None:
            return ERET(m)
        return FALS(m)
    raise ST72Error(f"FCODE: unknown command {cmd}")


def TURTL(m: Interp) -> Any:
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
    Model: the turtle instance is a TurtleState in m.inst with those field names (PENDN,
    COLOR, WIDTH, DIREC, X, FX, Y, FY); lines are rasterised into the display
    framebuffer with
    dx = cos(dir)*len, dy = sin(dir)*len (y grows downward, so up = 270);
    FX/FY hold the fractional part as a float; the Smalltalk clipping frame FRM is
    not applied.  With pen up (PENDN = 0) the turtle moves without drawing."""
    m.trace.append("TURTL")
    if m.inst is None:
        return ERET(m)                           # JMP @.EVAL (ISNEW in Smalltalk)
    if not isinstance(m.inst, TurtleState):
        raise ST72Error(f"TURTL: INST is not a turtle state dict: {m.inst!r}")
    st = m.inst
    while True:
        tok = _peek_token(m)
        if tok in ("", "."):
            m.a0 = st
            SVAL(m)
            return ERET(m)                       # PARET
        if tok == "go":
            _next_token(m)
            dist = int(FECH(m))
            rad = math.radians(st.DIREC)
            x0 = st.X + st.FX
            y0 = st.Y + st.FY
            ddx, ddy = math.cos(rad) * dist, math.sin(rad) * dist
            if st.PENDN != 0:
                m.display.turtle_line(x0, y0, x0 + ddx, y0 + ddy, st.COLOR, st.WIDTH,
                                      st.FRM)
            tot = x0 + ddx
            st.X = math.floor(tot)
            st.FX = tot - st.X
            tot = y0 + ddy
            st.Y = math.floor(tot)
            st.FY = tot - st.Y
            continue
        if tok == "goto":
            _next_token(m)
            nx, ny = int(FECH(m)), int(FECH(m))  # GTINX (X), GTINY (Y)
            x0 = st.X + st.FX
            y0 = st.Y + st.FY
            if st.PENDN != 0:
                m.display.turtle_line(x0, y0, nx, ny, st.COLOR, st.WIDTH, st.FRM)
            st.X, st.FX, st.Y, st.FY = nx, 0, ny, 0   # GFINX/GFINY
            continue
        if tok == "turn":
            _next_token(m)
            deg = int(FECH(m))
            st.DIREC = (st.DIREC + deg) % 360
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


def MOUSE(m: Interp) -> Any:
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
    Model: arg 0..7 -> (~button) & arg (button word 0o177030 is active low; the input
    port's button defaults to 0o177777 = no button down); arg 8 -> mouse X minus the
    DCB tab-word adjustment _mouse_x_adjust(tab) (image DCB word 1); arg 9 -> mouse Y;
    other args (negative or > 9) raise the QERR text.  The read semantics live in
    MouseInput.read; the arg range and QERR stay in the handler.
    """
    m.trace.append("MOUSE")
    a = cur(m).args
    if not a:
        raise ST72Error("MOUSE: frame has no ARG0")
    arg = _arg_int(a[0])
    if arg < 0 or arg > 9:
        raise ST72Error("Mouse arg not in range 0-9.")
    res = m.mouse.read(arg)
    m.a0 = res
    m.value = INTN(res)
    SVLI(m)
    return ERET(m)


def ONEWAY(m: Interp) -> Any:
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


def TWOWAY(m: Interp) -> Any:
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


def X1(m: Interp) -> Any:
    """CODE 0/23/41/44..49 — COMM.SR `X1C`: INVALID CODE ESCAPE.

       X1C: JSR @.QERR ; .TXT "INVALID CODE ESCAPE."
       The CODE0 table points every unused slot at X1; CODESC also jumps here when the
       code number is out of range (SLEU vs CMAX)."""
    m.trace.append("X1")
    raise ST72Error("INVALID CODE ESCAPE.")


def VFLUSH(m: Interp) -> Any:
    """CODE 32 — ALTINIT.SR `FLUSHC`: display flush.

       FLUSHC: JMP @.EVAL    ;DUMMIED, SINCE NO PAGING
       The routine is a no-op in this build (no paging): the image simply returns to
       the evaluator, so the model leaves the value untouched and returns."""
    m.trace.append("VFLUSH")
    return ERET(m)


def JUNTA(m: Interp) -> Any:
    """CODE 31 — ALTINIT.SR `JUNTAC`: expand VMEM to fill the Alto.

       JUNTAC: DIR ; JSRII .NEWP1 (install page 1)
               LDA 0,@.MEMBI ; LDA 2,@.LAST ; INCZR 2,2 ; MOVZL 2,2
               STA 2,@.MEMBI ; LDA 1,@.MEMSI ; JSR @.MOVE   ; move VMEM to the end
               JSR ALDIS                                    ; allocate the display
               JSR @.PNT ; CTABL-. ; JSRII .CLR ; .-.        ; clear the display
               EIR ; JMP @.EVAL
    Model: VMEM relocation/page 1 switching is not modelled (the model's memory is a
    Python dict); the visible effect is the cleared display — the display bitmap is
    blanked."""
    m.trace.append("JUNTA")
    m.display.clear()
    return ERET(m)


def XPAND(m: Interp) -> Any:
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


def SSCOD(m: Interp) -> Any:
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

    def clamp(s: Any, lb: int, ub: int) -> tuple[int, int]:
        return max(lb, 1), min(ub, len(s))

    def get(s: Any, i: int) -> int:
        v = s[i - 1]
        return ord(v) if isinstance(v, str) else int(v)

    def put(s: Any, i: int, val: int) -> Any:
        if isinstance(s, str):
            return s[:i - 1] + chr(val & 0xFF) + s[i:]
        s[i - 1] = val
        return s

    def int_result(res: int) -> Any:
        m.a0 = res
        m.value = INTN(res)
        SVLI(m)
        return ERET(m)

    def str_result(res: Any) -> Any:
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


def STCLR(m: Interp) -> Any:
    """CODE 52 — CLEAR.SR `STCLRC`: block store clear — clear/fill a display rectangle.

       STCLRC: LDA 0,FIVE ; STA 0,MSCNT ; BOTH: JSRII .GTMS (GTMES gets the 5 arguments
               from the activation record) ; CLEARC ...
       CLEARC: BASTB = table ptr ; CLRVLU = arg[4] ; JSRII .INSC (intersect source table
               with the display) ; no intersection -> return ; set XY / block store +
               mask the rectangle ; CLRTN ; JMP @.EVAL
       Clearvalue 0 = white, -1 = black (CLEAR.SR header comment).
    Model: the activation arguments are (x, width, y, height, clearvalue); the rectangle
    is applied to the display framebuffer, clipped to the display."""
    m.trace.append("STCLR")
    a = cur(m).args
    if len(a) < 5:
        raise ST72Error("STCLR: needs 5 arguments (x, width, y, height, clearvalue)")
    x, w, y, h, val = (_arg_int(v) for v in a[:5])
    m.display.fill_rect(x, w, y, h, value=val)
    return ERET(m)


def STCMP(m: Interp) -> Any:
    """CODE 53 — CLEAR.SR `STCMPC`: complement a display rectangle.

       STCMPC: NIL 0,0 ; STA 0,COMSW ; LDA 0,FOUR ; STA 0,MSCNT ; JMP BOTH
       (the common CLEARC path with the complement switch set; 4 arguments).
    Model: arguments (x, width, y, height); the rectangle's pixels are XOR-ed in the
    display framebuffer."""
    m.trace.append("STCMP")
    a = cur(m).args
    if len(a) < 4:
        raise ST72Error("STCMP: needs 4 arguments (x, width, y, height)")
    x, w, y, h = (_arg_int(v) for v in a[:4])
    m.display.fill_rect(x, w, y, h, complement=True)
    return ERET(m)


def STBLT(m: Interp) -> Any:
    """CODE 54 — BLKMV.SR `STBLTC`: move a display block.

       BLKMV.SR header: 7 arguments — SRCEX, WDTH, SRCEY, HEIGHT, DESTX, DESTY, MODE;
       MODE 0 clears the destination before OR-ing the source (overwrite), MODE 1 does
       not (overlay).  STBLTC: 7 arguments from the activation record, then BLKMV.
    Model: the move is applied to the display framebuffer (read from a snapshot so
    overlapping moves work like a block copy), clipped to the display."""
    m.trace.append("STBLT")
    a = cur(m).args
    if len(a) < 7:
        raise ST72Error("STBLT: needs 7 arguments (sx, w, sy, h, dx, dy, mode)")
    sx, w, sy, h, dx, dy, mode = (_arg_int(v) for v in a[:7])
    m.display.move_rect(sx, w, sy, dx, dy, h, mode, clear_source=False)
    return ERET(m)


def STBCL(m: Interp) -> Any:
    """CODE 55 — BLKMV.SR `STBCLC`: move a display block and clear the source.

       BLKMV.SR: move-and-clear simply clears the portion of the source area not
       intersecting with the destination; same 7 arguments as STBLT.
    Model: move_rect with clear_source (source pixels outside the destination overlap
    are cleared in the display framebuffer)."""
    m.trace.append("STBCL")
    a = cur(m).args
    if len(a) < 7:
        raise ST72Error("STBCL: needs 7 arguments (sx, w, sy, h, dx, dy, mode)")
    sx, w, sy, h, dx, dy, mode = (_arg_int(v) for v in a[:7])
    m.display.move_rect(sx, w, sy, dx, dy, h, mode, clear_source=True)
    return ERET(m)


def FILIN(m: Interp) -> Any:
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


def USERL(m: Interp) -> Any:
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


def STOP(m: Interp) -> Any:
    """CODE 8, entry 0o35426 — CRUTCH.SR `STOPC`: STOP.

       STOPC: JSRII .CR2V (COR2VM: save the core state) ; LDA 2,BSTACK ; JMP @BRETURN
    Model: the interpreter stops — m.halted is set and the current value returned (there
    is no BCPL return stack or core paging in the model)."""
    m.trace.append("STOP")
    m.halted = True
    return m.value


def READ1(m: Interp) -> Any:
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


def _eval_body(m: Interp, body: list[Any]) -> Any:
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


def _list_eval(m: Interp, body: list[Any]) -> Any:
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


def STRVE(m: Interp) -> Any:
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


def _activate(m: Interp, body: list[Any]) -> None:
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


def EVAL(m: Interp) -> Any:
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
                    val = int(float(base))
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


def _to_float(v: Any) -> float:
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


def ISNEW(m: Interp) -> Any:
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


def APRET(m: Interp) -> Any:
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


def FPCOD(m: Interp) -> Any:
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


def SEQNC(m: Interp) -> Any:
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


def FOR1(m: Interp) -> Any:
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


def RDSCAN(m: Interp) -> Any:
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


def KYBD(m: Interp) -> Any:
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


def DSPCH(m: Interp, echo: bool = False) -> Any:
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
        m.display.draw_text("false")
        return m.value
    if not echo and isinstance(m.a0, float):
        # FLOAT.SR decimal output: up to 9 significant digits, always with a point
        ftext = f"{m.a0:.9g}"
        if "." not in ftext and "e" not in ftext and "E" not in ftext and "inf" not in ftext:
            ftext += ".0"
        m.out.append(ftext)
        x, y = m.display.cursor()
        m.display.draw_out_text(ftext, x, y)
        return m.value
    v: int = m.a0 & 0xFFFF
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
        x, y = m.display.cursor()
        m.display.draw_out_text(text, x, y)
    else:
        m.display.draw_text(text)               # CONVERT at the display cursor
    return m.value


def _dsp_lines(m: Interp) -> list[str]:
    """The DSPCH frame buffer's lines (a query; the buffer stays in the display)."""
    text = m.display.frame_text()
    return text.split("\n") if text else []


def CLEARS(m: Interp) -> Any:
    """DSPCH.SR `CLEARC` (mode 1): ZER LAST; SINS; ONE -> last line; LINS; FY; SINS;
    CY; JSRII .FCLR (clear the frame).  Model: reset buffer/last and clear the
    frame rectangle; reply 0."""
    m.trace.append("CLEARS")
    m.display.set_frame_text("")
    m.display.set_frame_last(0)
    frame = m.display.frame_rect()
    if frame is not None:
        m.display.clear_rect_clipped(frame)
    return 0


def SCROL(m: Interp) -> Any:
    """DSPCH.SR `SCROLL` (mode 2): strip the top line off the frame buffer and move
    the remainder up one line (the header comment's SCROL description).  Model:
    drop the first line of buf; reply 0."""
    m.trace.append("SCROL")
    lines = _dsp_lines(m)
    if len(lines) > 1:
        buf = "\n".join(lines[1:])
        m.display.set_frame_text(buf)
        m.display.set_frame_last(len(buf))
    else:
        m.display.set_frame_text("")
        m.display.set_frame_last(0)
    return 0


def SHOW(m: Interp) -> Any:
    """DSPCH.SR `SHOWC` (mode 3): scan convert the frame buffer from the beginning
    to LAST through JSRII .PSTG (model: draw each line with the image glyphs into
    the frame rectangle); reply 0."""
    m.trace.append("SHOW")
    x0, y0, lh = m.display.frame_layout()
    for li, line in enumerate(_dsp_lines(m)):
        x = x0
        y = y0 + li * lh
        for ch in line:
            if ch == " ":
                x += 4
            else:
                x = m.display.draw_glyph(ord(ch), x, y)
    return 0


def FCLER(m: Interp) -> Any:
    """DSPCH.SR `FCLER` (mode 4): clear the frame where the frame and window
    intersect.  Replies per DSPCH.SR header: 0 intersection window/frame and
    clearing done; 1 no intersection window/display; 2 no intersection window/
    frame.  Model: frame/window rectangles on the 512x684 display."""
    m.trace.append("FCLER")
    screen = m.display.screen_rect()
    frame = m.display.frame_rect()
    if frame is None:
        return 2
    window = m.display.window_rect()
    if window is not None and m.display.rect_intersection(window, screen) is None:
        return 1
    win = window if window is not None else screen
    inter = m.display.rect_intersection(frame, win)
    if inter is None:
        return 2
    m.display.clear_rect_clipped(inter)
    return 0


def WCLER(m: Interp) -> Any:
    """DSPCH.SR `WCLER` (mode 5): clear the window where it intersects the display.
    Replies: 0 cleared; 1 no intersection window/display.  Model: clear the
    window rectangle clipped to the screen."""
    m.trace.append("WCLER")
    window = m.display.window_rect()
    screen = m.display.screen_rect()
    if window is None:
        return 1
    inter = m.display.rect_intersection(window, screen)
    if inter is None:
        return 1
    m.display.clear_rect_clipped(inter)
    return 0


def _dsp_find(m: Interp, kind: str, x: int, y: int) -> list[int]:
    """Common body of DSPCH.SR FIND TOKEN/WORD/CHAR (FDTOK/FDCHR/FDWRD): use the
    frame/window geometry to locate the line at Y and the character/word/token at
    X, returning the four-word VEC of the DSPCH.SR header comment:
      token: VEC[1]=tokcnt  (1-based token number on the line)
      char:  VEC[1]=subscript (0-based char index in the line)
      word:  VEC[1]=subscript of the first char of the word
      VEC[2]=left x, VEC[3]=width, VEC[4]=top y
    Not found -> VEC[1] = -1 (the image's not-found reply); -2 is the mouse-off-
    window reply (SHOWC NTIN: RTNC=-2 when the mouse is outside the window)."""
    x0, y0, lh = m.display.frame_layout()
    window = m.display.window_rect()
    if window is not None and m.display.rect_intersection(window, (x, y, 1, 1)) is None:
        return [-2, 0, 0, 0]
    lines = _dsp_lines(m)
    if not lines:
        return [-1, 0, 0, 0]
    li = (y - y0) // lh
    if li < 0 or li >= len(lines):
        return [-1, 0, 0, 0]
    line = lines[li]
    top = y0 + li * lh
    g = m.display.char_cell(line, x, x0)
    if g is None:
        return [-1, 0, 0, 0]
    i, cx, w = g
    if kind == "char":
        return [i, cx, w, top]
    # token / word boundaries: whitespace separates; word = alphanumeric run,
    # token = non-whitespace run (model's tokenization rules)
    def pred(ch: str) -> bool:
        if kind == "word":
            return ch.isalnum() or ch == "_"
        return not ch.isspace()
    a = i
    while a > 0 and pred(line[a - 1]):
        a -= 1
    b = i
    while b + 1 < len(line) and pred(line[b + 1]):
        b += 1
    left = x0
    for ch in line[:a]:
        left += m.display.char_width(ch)
    width = 0
    for ch in line[a:b + 1]:
        width += m.display.char_width(ch)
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


def FDTOK(m: Interp) -> Any:
    """DSPCH.SR `FDTOKC` (mode 6): set the token switch, call ALL (GTMES -> SHOWC);
    returns VEC[tokcnt, leftx, width, topy].  Model: `_dsp_find(..., 'token', x, y)`
    with args from the mouse input port (the display keeps the frame cells)."""
    m.trace.append("FDTOK")
    x, y = m.mouse.position()
    return _dsp_find(m, "token", x, y)


def FDCHR(m: Interp) -> Any:
    """DSPCH.SR `FDCHRC` (mode 7): set the find-char switch, call ALL; returns
    VEC[subscript, leftx, width, topy]."""
    m.trace.append("FDCHR")
    x, y = m.mouse.position()
    return _dsp_find(m, "char", x, y)


def FDWRD(m: Interp) -> Any:
    """DSPCH.SR `FDWRDC` (mode 8): set the word switch, call ALL; returns
    VEC[subscript of first char, leftx, width, topy]."""
    m.trace.append("FDWRD")
    x, y = m.mouse.position()
    return _dsp_find(m, "word", x, y)


DSPCH_MODES = {0: "DODSP", 1: "CLEARS", 2: "SCROL", 3: "SHOW", 4: "FCLER",
               5: "WCLER", 6: "FDTOK", 7: "FDCHR", 8: "FDWRD", 9: "UNIMP"}


def dspch_dispatch(m: Interp, mode: int, x: int = 0, y: int = 0) -> Any:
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
        m.mouse.set_position(x, y)
        return FDTOK(m)
    if mode == 7:
        m.mouse.set_position(x, y)
        return FDCHR(m)
    if mode == 8:
        m.mouse.set_position(x, y)
        return FDWRD(m)
    m.trace.append("UNIMP")
    return -1


def doit(m: Interp, line: str) -> Any:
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


#: Every CODE slot is a handler taking the Interp and returning the model's value.
Handler = Callable[[Interp], Any]


def _not_yet(name: str, note: str) -> Handler:
    def handler(m: Interp) -> Any:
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
def _load_table() -> list[dict[str, Any]]:
    with open(os.path.join(ROOT, "docs", "code_table.json")) as f:
        return cast("list[dict[str, Any]]", json.load(f))


# handler name -> transliterated function (the other slots are stubs)
IMPLEMENTED: dict[str, Handler] = {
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


def build_registry() -> dict[int, Handler]:
    """code -> function, one per CODE slot, named after the handler."""
    reg: dict[int, Handler] = {}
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


def eval_number(text: str) -> tuple[Any, Interp]:
    """NUM1 path for a numeric expression: returns (value, Interp)."""
    m = Interp(text)
    val = NUM1(m)
    return val, m
