# How a typed `3` is rendered on screen

Hand-written; numbers from `python3 tools/glyph_trace.py --verify` (7/7 checks pass). The tool
boots the emulator to the idle loop, snapshots the framebuffer, feeds `3`, records every
`CONVERT` (word `0o67000`) executed at `0o13764` and every glyph copy (`STA 0,0,2` at
`0o13754`) into the character scratch buffer, and compares the result with the font words.

## Display memory

- framebuffer base `0o124200`, 512 x 684 pixels, 16 bits per word, **32 words per scanline**
  (row `y`, word `w` at `0o124200 + y*32 + w`), most significant bit leftmost.
- character scratch buffer (character generator rows) at `0o5662` (14 words).
- display control table at `0o6501`: `nwrds = 32`, `dba = 15` (bit offset 0 = left edge of
  the word).
- in-image font: the glyph of `3` sits at `0o73123` (10 words); the cursor pattern at `0o72403`.

## The two `CONVERT` calls for one keystroke

A `CONVERT` call reads the glyph words from the character scratch buffer (rows
`block - xh … block - 1`), ORs each one into the destination bitmap word at bit offset `dba`
and steps by `nwrds` per row.

1. **Cursor** — descriptor at `0o5700`: width 16, hd 0, xh 14. 14 words copied from
   `0o72403` into `0o5662`. Destination `AC0 = 0o165141` → bitmap **row 528, word 1**
   (`0o165201`). Draws the insertion-cursor glyph (the rounded box before the text).
2. **Character `3`** — descriptor at `0o5674`: width 8, hd 1, xh 10. 10 words copied from the
   font at `0o73123` into `0o5662`. Destination `AC0 = 0o165142` → bitmap **row 529,
   word 2** (`0o165242`). Draws the digit.

`CONVERT` is a real Nova instruction the display code uses (mnemonic appears in `SCAN.SR`,
`LNOUT.SR`, `NEWLN.SR`, `OPEN.SR`; the routine here is the one at `0o13714`–`0o13775`). The
emulator implements it in software (`nova_emulator.py:340`) because there is no Alto display
hardware to do it.

## The glyph as stored (and as it lands in the bitmap)

```
row  word   bits               pixels
529  017400 ...#####........
530  037400 ..######........
531  003000 .....##.........
532  006000 ....##..........
533  016000 ...###..........
534  006000 ....##..........
535  003000 .....##.........
536  103000 #....##.........
537  147000 ##..###.........
538  076000 .#####..........
```

Bitmap rows 529–538 word 2 after the keystroke equal these ten words exactly; nothing else in
the framebuffer changes for the character (the cursor is the 14 rows at row 528 word 1).

## Why the bitmap looks like that

The font glyph for `3` in this image is a 5-6 pixel wide, 10-row pattern with left-edge
bits on rows 7–9, which the glyph trace reproduces verbatim; the rendered result on screen is
in `docs/img/typed-3-glyph.png` (zoomed crop of rows 500–560: the cursor box then `3`).

## Verify gate

`python3 tools/glyph_trace.py --verify` → 7/7:

1. cursor CONVERT: block `0o5700`, 16 x 14, row 528 word 1
2. character CONVERT: block `0o5674`, 8 x 10, hd 1, row 529 word 2
3. 10 font words at `0o73123` copied into scratch `0o5662`
4. 14 cursor words copied from `0o72403`
5. bitmap rows 529–538 word 2 equal the font glyph
6. scratch `0o5662` holds the glyph words at the character CONVERT
7. only rows 529–538 change in word 2
