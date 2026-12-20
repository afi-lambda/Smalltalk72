# EVAL parity: the model's typed-line path against nova_emulator

Hand-written; numbers from `python3 tools/eval_parity.py` (and
`python3 tools/eval_parity.py --verify` for the gate).

`tools/eval_parity.py` types a line at the real image in `nova_emulator`
(`put_kb` each character, then the do-it key 10), waits for the keyboard wait
loop (0o26040) after every key, captures the 512x684 framebuffer at 0o124200,
and compares it word for word with the Python model's screen for the same keys
(`tools/st72_handlers.press`: `put_kb` + `keyboard_loop` + `compose_screen`).

## Parity lines (full screen, word for word): 13 lines + 3 sessions = 16/16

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

## Parity sessions (several lines in one boot, word for word)

| session | differing words | note |
|---|---:|---|
| `3+4`, `2*3` | 0 | line advance: input at 528, result at 542, next input at 556 |
| 6 entries: `3+4`, `2*3`, `7*7`, `4 = 4`, `0 - 1`, `5+5` | 0 | overflow scrolls the 12-slot window: out1 at y=514, banner scrolled off |
| 8 entries: the 6 above + `1+2`, `6*7` | 0 | two more scroll steps |

The scroll rule (measured): the text window is 12 slots of 14 rows starting at y=514;
slot 0 initially holds the banner (`st72_font.BANNER`, rows 512..527 including the top
border); each entry adds an input line and a result line, and the current prompt is the
last slot. When `[banner] + lines + input` exceeds 12 slots the oldest entry scrolls off
the top (rows shift up by 14; the top border at 512..513 stays fixed). `compose_screen`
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

## Measured divergences (recorded, not hidden)

| line | differing words | what the image does | what the model does |
|---|---:|---|---|
| `x _ 5` | 595 | prints "symbol has no value." at x=64 on the same row y=528 as the echoed input (normal font, narrow glyph widths), then opens a frame: left border x=62-63, top rows 526-527 from x=62 to the right border; inside: "vector:" at y=542 x=64, a filled cursor arrow at x~118..133, then "x ← 5", prompt box at y=556 x=64 | raises the same error in EVAL, but shows its own "error: symbol has no value." line at x=16 on a new line; no frame machinery |
| `x` | 592 | same unbound-name error and nested vector frame | same as `x _ 5` |

## Source-transcribed only (not reachable from typed keyboard input)

The EVAL-2 constructs `%` (MACH), `?` (CONDS), `!` (FARET), `:#` no-eval,
`@DO` template activations, `@CODE` escapes and `RDSCAN` on the `Msg` stream are
transcribed from EVAL.SR / READ.SR and unit-checked in
`tools/st72_handlers.py --verify`; they are NOT claimed as emulator parity here
because the image's keyboard loop cannot be driven into them with a single typed
line in this emulator build.

## Open

The two remaining divergences are the image's error/display-frame machinery:
the error text is printed at x=64 on the input row (inside the frame the error
opens), and the frame shows the message vector as a "vector:" titled box with a
cursor arrow. Closing them needs the DSPCH.SR/DISPLAY frame and error-printing
routines modelled (frame geometry measured above: border x=62-63, top rows
526-527, title/arrow/content at y=542, prompt at y=556).
