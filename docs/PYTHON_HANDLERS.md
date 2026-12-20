# CODE handlers as Python functions

Hand-written; numbers from `python3 tools/st72_handlers.py --verify` (99/99).

`tools/st72/model.py` turns the CODE table into Python: one function per Nova
handler, named as in `docs/code_table.json`, registered by code number
(`HANDLERS = {0: X1, 1: RPT1, 2: READ1, 3: STRVE, 4: NUM1, …}`, 56 slots).
`dispatch(code, m)` is the image's `JMP @0,3`; each function's docstring keeps
its CODE number, entry address and Nova source lines. `Interp` holds the Nova
state (`a0`..`a3`, value, globals, frames, message stream, instances) plus the
synchronous `Display` (`tools/st72/display.py`, owning framebuffer/cursor/error
frame/geometry) and `MouseInput` read port. `tools/st72_handlers.py` is the
compatibility façade and `--verify` CLI.

## Handler map

| Handlers (CODE) | Nova / behaviour |
|---|---|
| `NUM1` (4) | reads a number into AC0, peeks the next token in `TAB1` (`& + * - / = # < <= >= > mod`); if an operator, reads the operand and dispatches `OPS[OPIX]`; `&`-prefixed logical ops use `X8`; malformed `&` → `CHOKE`. |
| `NUM20`..`NUM23`, `NUM27`, `NUM25`/`NUM25A`, `NUM24`/`NUM24A`/`NUM26`/`NUM26A`, `NUM30`..`NUM33` | `+ - * / mod`, `=` `#`, `< <= > >=`, `&/` shift, `&+` or, `&*` and, `&-` xor. True comparisons return the left operand; false returns `RFALSE`/`FALS` (`false`). Division/mod by zero follow Nova overflow: numerator / 0, mod 0 → 0. `mod` is lowercase only in the image. |
| `INTNR`, `INTN`, `SVLI`, `ERET`, `RSELFC`, `RSELF`, `SVAL`, `RFALSE`, `FALS` | intern/store/return the value; `RSELFC` returns the current instance/value; `RFALSE` is the active false return. |
| `QUOT1` (9), `ATOM1` (29), `MAT1` (17), `FET1` (18) | quote next token; atom interning (`Atom(str)`, `chars`/`eval`/`=`/`_` operations); token match; global fetch (trailing `#` = no-eval; unbound → "symbol has no value."). |
| `STRVE` (3), `Msg`, `EVAL` | strings (`str`) and vectors (`list`, `None` = NIL): new from FECH'd length, subscript load/store, `length`, `eval` list evaluation; `Msg` is the mutable token stream; EVAL handles `.` nil, `@CODE n`, `:bind`/`:#`/`:"` quote, `%` match, `?` splice, `!`, `#` skip, numbers, names, `@DO` template activations. Unbound names raise "symbol has no value."; `doit` runs EVAL. |
| `FLOAT` in EVAL/`DSPCH`, `FPCOD` (42) | decimal literals, `+ - * / < = <= > # >=` with mixed ints, 9-significant-digit display with `.0` for whole floats, `ipart`/`fpart`; FPCOD dispatch isnew?/operator/IPART/FPART. |
| `READ1` (2), `RDSCAN` (14), `SEQNC` (22), `RPT1` (1), `AGAIN` (6), `DONE1` (25), `FOR1` (24), `NULL` (37), `EMPT1` (11) | typed-list reader with nested sublists; class-mask token scan (`CTYP` recovered from image VMEM `0o36456`); `%` sequence ops (`contents`/`next`/`_`); repeat/for loops and their unwind marks; nil test; empty-token operators (`or`, `?`, `>` `=` `<`). |
| `MEM1` (26), `LEECH` (27), `PUT1` (12), `GET1` (28), `EQ1` (15), `TO1` (19), `APLY1` (10), `APRET` (13), `ISNEW` (5), `XEQ` (30) | memory cell read/write; subscript/bit indexing; table put/get; pointer compare; class-template build; apply new message stream; apply-return/unwind; instance slot allocation; execute one Nova word from FECH (ALU, loads/stores, jumps, JSR, ISZ/DSZ, JSRII/MUL/DIV/BLT/BLKS/CYCLE/CONVERT; other I/O raises). |
| `USERL` (7), `STOP` (8), `FILIN` (16), `FCODE` (50) | read/eval/print loop; halt model; open file into `m.file_in`; file-system escape on `m.files: dict[str, FileState]` (`FileHandle(name)`) — 23 commands modelled, 20 `FPAGE` raises. |
| `KYBD` (20), `DSPCH` (51) | keyboard read (`TTGETC`/`KBCKC`); display output: numbers in decimal, `false` for FALS, digit display via the `48+digit` `+` branch, echo path for typed keys; text via `Display.draw_text`/cursor. |
| `TURTL` (21), `MOUSE` (35), `XPAND` (38), `STCLR` (52), `STCMP` (53), `STBLT` (54), `STBCL` (55) | turtle graphics in `TurtleState` clipped to `FRM`; active-low buttons and DCB tab adjust (tab word `0o1040` → 32); display height clamp; rectangle clear/complement, block move and clear-source. |
| `JUNTA` (31), `VFLUSH` (32), `ONEWAY` (33), `TWOWAY` (34), `X1` (0,23,41,44–49), `SPLOT`(43) | JUNTA clears the display (no relocation); VFLUSH no-op; Ethernet returns post code 0; X1 raises `INVALID CODE ESCAPE.`; SPLOT is unlinked (CODE cell 0) and raises `NotImplementedError`. |
| `Instance`, `MKINSC`, `DspFrame`, `dspch_dispatch` | instance allocation: word 0 class pointer, words 1.. nil, `refs=1`; DSPCH modes 0–8 (`DSPCH`/`CLEARS`/`SCROL`/`SHOW`/`FCLER`/`WCLER`/`FDTOK`/`FDCHR`/`FDWRD`), replies and four-word find vectors; unsupported mode → -1. Allocator rounding/overflow table and exact scan conversion are not modelled (`NEGATIVES.md`). |

All 55 linked slots are implemented; 47 functions cover them (`X1` covers the 9
unlinked slots), `SPLOT` is the only stub. `docs/img/handler-status.svg` shows
slot ownership.

## Keyboard loop and display

- `put_kb(m, ch)` writes into the 0o100-byte queue (PR `0o26133`, PW `0o26134`,
  both start `0o60`); `KBCKC` pops or returns `None`; `TTGETC` models the
  `0o26040` wait loop as an empty queue; `KYBD` waits (VALUE=0) or tests (VALUE=1).
- `press(m, ch)` (in `tools/st72/session.py`) = `put_kb` + `keyboard_loop`, line
  bookkeeping on do-it (`m.lines`, `m.cur`), then
  `m.display.compose(m.lines, m.cur)`; `ST72Error` opens the error frame
  (`display.open_error_frame`). `doit` evaluates a line and displays the result;
  `keyboard_loop` echoes each non-do-it key through `DSPCH(echo=True)` and returns
  idle (`m.waiting`) when the queue is empty.
- `Display.compose` draws the measured 512×684 layout: box border, text window of
  12 slots of 14 rows from y=514 (slot 0 = banner rows 512..527; oldest scrolls
  off, top border fixed), prompt box at x=16 / text from x=32 / results from x=16,
  negative results with the 7-px bar at x+2..+8 and digits from x+10, glyphs via
  `Display.convert` (font `st72_font.FONT`, 94 glyphs). Error frame: x=62..481,
  144 px high, border 2 px, error text at x=64, `vector:` at +14, cursor arrow
  16×9 at x=118, content at x=134, prompt at x=64; continuation lines append via
  `ErrFrame.lines` in 8 slots.
- `tools/st72_pygame.py` is only an event source + blitter over
  `display.framebuffer()` (dirty-word repaint, full repaint on expose and every
  2 s for Termux:X11); keys: printable → `put_kb`, `\`/Return → 10, F5 reset,
  ESC quit. `--verify` runs 6/6 headless checks; `display_parity.py` matches the
  emulator bitmap word for word.

## Verify gate

`python3 tools/st72_handlers.py --verify` → 99/99. The checks live in
`tools/st72_checks.py` (`run_all()`); `python3 -m pytest tests/ -q` runs the same
checks plus façade-identity, display-ordering and typed-record tests (125 passed).
`tools/quality.py --verify` runs all gates (ruff/mypy 0, strict core typing via
`mypy.ini`, architecture probe, pygame 6/6, parity 35/35, recovery 7/7, SVGs,
manifest) → GREEN 11/11.

Checks 98 and 99 are **source-based model checks, not image parity**; image
parity is `eval_parity.py` and `display_parity.py`. Check descriptions are frozen
manifest IDs: a few still say `m.screen` (53/54/59/62) or `mod 0 raises` (30)
from earlier text; the current behaviour is in the code and `EVAL_PARITY.md`.

Unimplemented/simplified boundaries: `docs/NEGATIVES.md`.
