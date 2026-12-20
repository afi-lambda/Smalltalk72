# EVAL parity: the model's typed-line path against nova_emulator

Hand-written; numbers from `python3 tools/eval_parity.py` (and
`python3 tools/eval_parity.py --verify` for the gate).

`tools/eval_parity.py` types a line at the real image in `nova_emulator`
(`put_kb` each character, then the do-it key 10), waits for the keyboard wait
loop (0o26040) after every key, captures the 512x684 framebuffer at 0o124200,
and compares it word for word with the Python model's screen for the same keys
(`tools/st72_handlers.press`: `put_kb` + `keyboard_loop` + `compose_screen`).

## Parity lines (full screen, word for word)

| line | differing words of 21,888 | note |
|---|---:|---|
| `3+4` | 0 | number class, operator table, result glyph |
| `2*3` | 0 | multiplication branch |

These are the two typed lines the model reproduces bit-for-bit.

## Measured divergences (recorded, not hidden)

| line | differing words | what the image does | what the model does |
|---|---:|---|---|
| `7 # 3` | 8 | shows `3`: typed `#` does not reach the NUM25A operator through the keyboard path (the same quirk noted earlier for `<=`, `>=`) | follows CODE.SR TAB1: `NUM25A #` → 7 |
| `4 = 5` | 33 | shows the false object as `EMPTY` drawn over 11 raster rows | now shows `EMPTY` too (`FalsVal`), but with the normal 10-row glyph at row 543 |
| `0 - 1` | 13 | value is `- 1`; the minus glyph is laid out on a different row/column grid | `-1` with the model's glyph grid |
| `x _ 5` | 570 | evaluates the typed name as a message (binds `x = 5`) and scrolls the display (rule at rows 526-527) | binds `x = 5` through EVAL (`doit` now runs EVAL) but composes the lines statically without the image's scroll rule |
| `x` | 551 | same typed-name screen layout difference | evaluates `x` → 5 |

## What this batch changed in the model because of the comparison

- `doit()` now runs `EVAL` over the typed line (numbers still go through `NUM1`);
  previously it could only evaluate numeric expressions.
- `FALS` returns a `FalsVal` (still `== -1` for comparisons) and `DSPCH` shows
  `EMPTY` for it, as the image does.
- `TURTL` applies the clipping frame `FRM` (state tuple `(xmin, xmax, ymin, ymax)`)
  and `MOUSE` applies the DCB tab-word X adjustment (`_mouse_x_adjust`, image DCB
  word 1 = 0o1040 → 32) — both source fixes from TURTL.SR and ALTINIT.SR, checked in
  `tools/st72_handlers.py --verify` (81/81).

## Source-transcribed only (not reachable from typed keyboard input)

The EVAL-2 constructs `%` (MACH), `?` (CONDS), `!` (FARET), `:"` / `:#` binds,
`@DO` template activations, `@CODE` escapes and `RDSCAN` on the `Msg` stream are
transcribed from EVAL.SR / READ.SR and unit-checked in
`tools/st72_handlers.py --verify`; they are NOT claimed as emulator parity here
because the image's keyboard loop cannot be driven into them with a single typed
line in this emulator build.

## Open

The remaining differences above are display-layout and keyboard-reachability
issues, not value differences on the two parity lines; closing them would need
the image's scrolling/redraw rule (the rule at rows 526-527) and the EMPTY print
layout traced in the emulator.
