# EVAL parity: the model's typed-line path against nova_emulator

Hand-written; numbers from `python3 tools/eval_parity.py` /
`--verify` (gate).

`tools/eval_parity.py` types a line at the image in `nova_emulator` (`put_kb`,
then do-it key 10), waits for the keyboard wait loop (`0o26040`) after every
key, captures the 512×684 framebuffer at `0o124200`, and compares it word for
word with the model for the same keys through
`tools/st72/session.press` (imported through the façade; `put_kb` + `keyboard_loop`
+ `display.compose`).
Case counts and words are printed by the tool; the manifest pins all 35 points.

## Parity lines (29 lines + 6 sessions = 35/35; 0 differing words of 21,888)

| line | note |
|---|---|
| `3+4`, `2*3`, `7*7` | number class, operator table, multiplication, multi-digit result |
| `4 = 4`, `4 = 5`, `4 < 5` | comparison true returns left operand; false shows `false` |
| `0 - 1`, `0 - 12` | negative result: 7-px bar at x+2..x+8, rows +2/+3, digits from x+10 |
| `7 # 3` | typed `#` is skipped by EVAL; result 3 |
| `:"x _ 5` | quote binds an atom through ATOM1 `_`; no result line (value nil) |
| `7 mod 3`, `9 mod 0` | mod; mod by zero → 0 |
| `1 / 0` | Nova DIV overflow leaves the numerator → 1 |
| `x _ 5`, `x` | unbound-name error at x=64 on the input row + `vector:` error frame |

### Float lines (FLOAT.SR; all 0 differing words)

| line | output | note |
|---|---|---|
| `1.5`, `4.0` | `1.5`, `4.0` | decimal literal, always with a point |
| `1.5 + 2`, `0.5 * 4`, `10.0 / 4` | `3.5`, `2.0`, `2.5` | mixed arithmetic |
| `1.0 / 3`, `0.1 + 0.2` | `0.333333333`, `0.3` | 9 significant digits |
| `1.5 < 2.5`, `1.5 < 1.4` | `1.5`, `false` | comparison true returns left operand |
| `1.5 + 2 + 3`, `2.5 * 2` | `6.5`, `5.0` | operator chain |
| `2.75 fpart`, `2.75 ipart`, `1.5 ipart + 1` | `0.75`, `2`, `2` | part words with optional following operator |

## Parity sessions (all 0 differing words)

| session | note |
|---|---|
| `3+4`, `2*3` | line advance: input 528, result 542, next input 556 |
| 6 entries: `3+4`, `2*3`, `7*7`, `4 = 4`, `0 - 1`, `5+5` | scrolls the 12-slot window; out1 at y=514, banner off |
| 8 entries: the 6 above + `1+2`, `6*7` | two more scroll steps |
| `x _ 5`, `4+5`; `x`, `6*7`; `x _ 5`, `4+5`, `2*3` | error frame continues at y=556/570, prompt 584; one and two lines inside |

Scroll rule (measured): the text window is 12 slots of 14 rows from y=514;
slot 0 initially holds `st72_font.BANNER` (rows 512..527, including top border);
each entry adds an input line and a result line, current prompt last. When
`[banner] + lines + input` exceeds 12 slots the oldest scrolls off (rows shift
up 14; top border stays fixed). `Display.compose` reproduces it; `press` bounds
history at 200 entries.

Measured semantics worth keeping:

- `false` prints as `false` (not `EMPTY`); `FalsVal` still compares equal to -1.
- Typed `#`: the image's NUM1 doesn't match `#` against QNEQ, so NUM1 returns the
  number and EVAL skips `#` (`7 # 3` → 3); NUM25A remains source-transcribed.
- Unbound names: EVAL's EFIND raises ERR1 "symbol has no value."; atoms bind by
  application (`:"x _ 5` → ATOM1 `_` sets `GLOB[x]=5`, no result line).
- Division/mod by zero: Nova DIV overflow leaves AC1 (numerator): `1/0` → 1,
  `2/0` → 2; mod by zero → 0.

## Error frame (measured, then modelled)

No separate error line: the input stays echoed at x=32; error text is drawn at
x=64 on the same row. Then a frame: rectangle x=62..481, `top = input row - 2`,
height 144 (2-px border), interior cleared first, error text at (64, input row),
`vector:` at (64, input row+14), 16×9 cursor arrow at x=118 rows +2..+10,
message content at x=134, prompt box at (64, input row+28) with typed text from x=80. `Display.compose` /
`_draw_error_frame` reproduce it; `press` draws the input line's do-it bar before
`display.open_error_frame(err, content)` clears it.

After an error the frame is the active REPL: the next do-it appends input and
result lines to the open `ErrFrame.lines` (via `Display.add_error_line`), drawn
at `input_row+28, +42, …` in 8 slots to the bottom border. The main window keeps
the error input; the frame body is not scrolled again.

## Boundaries

The EVAL-2 constructs `%` (MACH), `?` (CONDS), `!` (FARET), `:#`, `@DO`, `@CODE`
and `RDSCAN` on `Msg` are source-transcribed and unit-checked, not claimed as
typed-line parity (the emulator keyboard loop cannot be driven into them with one
typed line). DSPCH modes 1–8 and MKINSC layout are source-based checks 98–99; no
open measured typed-line divergences. Remaining boundaries (`NEGATIVES.md`).
