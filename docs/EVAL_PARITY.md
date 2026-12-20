# EVAL parity: the model's typed-line path against nova_emulator

Hand-written; numbers from `python3 tools/eval_parity.py` (and
`python3 tools/eval_parity.py --verify` for the gate).

`tools/eval_parity.py` types a line at the real image in `nova_emulator`
(`put_kb` each character, then the do-it key 10), waits for the keyboard wait
loop (0o26040) after every key, captures the 512x684 framebuffer at 0o124200,
and compares it word for word with the Python model's screen for the same keys
(`tools/st72_handlers.press`: `put_kb` + `keyboard_loop` + `display.compose(m.lines,
m.cur)`).

## Parity lines (full screen, word for word): 29 lines + 6 sessions = 35/35

| line | differing words of 21,888 | note |
|---|---:|---|
| `3+4` | 0 | number class, operator table, result glyph |
| `2*3` | 0 | multiplication branch |
| `7*7` | 0 | multi-digit positive result |
| `4 = 4` | 0 | comparison true (left operand) |
| `4 = 5` | 0 | false shows `false` (lowercase glyphs, 11-row layout) |
| `0 - 1` | 0 | negative result: 7-px bar at x+2..x+8, rows +2/+3, digits from x+10 |
| `0 - 12` | 0 | two-digit negative result, same bar layout |
| `7 # 3` | 0 | typed `#` is skipped by EVAL; NUM1 leaves it; result 3 |
| `:"x _ 5` | 0 | quote binds an atom through ATOM1 `_`, no result line (value nil) |
| `4 < 5` | 0 | comparison true returns the left operand |
| `7 mod 3` | 0 | mod |
| `1 / 0` | 0 | Nova DIV overflow path leaves AC1 (numerator) -> 1 |
| `9 mod 0` | 0 | mod by zero -> 0 (residual stays 0) |
| `x _ 5` | 0 | unbound name error: text at x=64 on the input row + `vector:` error frame |
| `x` | 0 | same error frame for a one-token message |

### Float lines (FLOAT.SR decimal literals; all 0 differing words)

| line | output | note |
|---|---|---|
| `1.5`, `4.0` | `1.5`, `4.0` | decimal literal, always with a point |
| `1.5 + 2` | `3.5` | mixed float/int arithmetic |
| `0.5 * 4` | `2.0` | |
| `10.0 / 4` | `2.5` | |
| `1.0 / 3` | `0.333333333` | 9 significant digits |
| `0.1 + 0.2` | `0.3` | 9 significant digits, trailing noise dropped |
| `1.5 < 2.5`, `1.5 < 1.4` | `1.5`, `false` | comparison true returns left operand |
| `1.5 + 2 + 3` | `6.5` | operator chain |
| `2.5 * 2` | `5.0` | |
| `2.75 fpart`, `2.75 ipart` | `0.75`, `2` | fractional / integer part words |
| `1.5 ipart + 1` | `2` | integer result with following operator |

## Parity sessions (several lines in one boot, word for word)

| session | differing words | note |
|---|---:|---|
| `3+4`, `2*3` | 0 | line advance: input at 528, result at 542, next input at 556 |
| 6 entries: `3+4`, `2*3`, `7*7`, `4 = 4`, `0 - 1`, `5+5` | 0 | overflow scrolls the 12-slot window: out1 at y=514, banner scrolled off |
| 8 entries: the 6 above + `1+2`, `6*7` | 0 | two more scroll steps |
| `x _ 5`, `4+5` | 0 | error frame continues: input/result go inside the frame at y=556/570, prompt at 584 |
| `x`, `6*7` | 0 | error frame + result inside it |
| `x _ 5`, `4+5`, `2*3` | 0 | two lines inside the error frame |

The scroll rule (measured): the text window is 12 slots of 14 rows starting at y=514;
slot 0 initially holds the banner (`st72_font.BANNER`, rows 512..527 including the top
border); each entry adds an input line and a result line, and the current prompt is the
last slot. When `[banner] + lines + input` exceeds 12 slots the oldest entry scrolls off
the top (rows shift up by 14; the top border at 512..513 stays fixed). `Display.compose`
reproduces this and `press` keeps the full line history (bounded at 200 entries).

What closed the earlier divergences:

- `false`: the image prints the false object as the word `false` (not `EMPTY`;
  the earlier model guess was wrong). `FalsVal` still compares equal to -1.
- negative numbers: the image's negative result has a 7-pixel bar at x+2..x+8 on
  rows y+2 and y+3 and the digits start at x+10 (measured for `0 - 1`, `0 - 9`,
  `0 - 12`); the model's `_draw_out_text` reproduces it.
- typed `#`: the image's NUM1 INDX does not match the typed `#` atom against
  QNEQ (the atom hash in this build differs), so NUM1 returns the number and EVAL
  skips the `#` token (`7 # 3` -> 3, `4#4` -> 4). The model does the same; the
  NUM25A handler remains source-transcribed for direct calls.
- unbound names: EVAL.SR EFIND FINDs in GLOB and calls ERR1 "symbol has no value."
  when missing; the model now raises that instead of calling ATOM1 for a bare
  name. Atoms are bound by applying them: `:"x _ 5` quotes the atom, TORI applies
  ATOM1 (`_` PUTs GLOB[x]=5; ATM2 jumps to ERET without SVAL, so the image shows
  no result line and the model returns value nil without drawing a result).
- division/mod by zero: the image's Nova DIV overflow path (AC0 >= AC2, e.g. divisor
  0) skips leaving AC1 (the numerator magnitude): `1 / 0` -> 1, `2 / 0` -> 2;
  mod by zero -> 0 (`9 mod 0` -> 0). The model no longer raises for these.
- multi-line sessions: the scroll window rule above (12 slots of 14 rows from y=514,
  banner scrolls away) replaces the model's fixed 11-line trim.

## Error frame (measured, then modelled)

The image's error display (measured from `x _ 5` and `x`): no separate error line.
The input line stays echoed at x=32; the error text is drawn at x=64 on the *same*
row (normal font, narrow glyph widths); then a frame is drawn: rectangle x=62..481,
y=top..top+143 (2-px border; top = input row - 2), interior cleared first, then
border, error text at (64, input row), `vector:` at (64, input row+14), a 16x9
cursor-arrow bitmap at x=118 rows +2..+10, the message content at x=134, and the
prompt box at (64, input row+28) with typed text from x=80. `Display.compose` /
`Display._draw_error_frame` reproduce this; `press` calls
`display.open_error_frame(err, content)` and draws the input line's do-it bar before the
frame clears it.

## Source-transcribed only (not reachable from typed keyboard input)

The EVAL-2 constructs `%` (MACH), `?` (CONDS), `!` (FARET), `:#` no-eval,
`@DO` template activations, `@CODE` escapes and `RDSCAN` on the `Msg` stream are
transcribed from EVAL.SR / READ.SR and unit-checked in
`tools/st72_handlers.py --verify`; they are NOT claimed as emulator parity here
because the image's keyboard loop cannot be driven into them with a single typed
line in this emulator build.

## Error frame continuation

After an error the frame stays the active REPL: the next do-it appends its input
line (prompt box at x=64, text from x=80, do-it bar) and result line (from x=64)
to `err_frame["lines"]`, drawn at y=input_row+28, +42, ... inside the frame (8
slots down to the bottom border). The main window keeps the error input line; the
frame body is not scrolled again (not reached by the parity sessions).

## Open

All measured typed-line and multi-line session divergences are closed (35/35
parity cases, including float literals/arithmetic/comparisons and `ipart`/
`fpart`). DSPCH modes 1-8 and the instance/MKINSC layout are transcribed at the
model level and covered by unit checks 98-99 (no typed-line parity path); their
remaining internals and the device/IO negatives, CFG holes and SPLOT are listed
in `docs/NEGATIVES.md`.
