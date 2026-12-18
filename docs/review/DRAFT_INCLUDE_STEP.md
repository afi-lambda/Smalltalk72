# Round-3 artefacts: draft include, disposition ledger, census, whole-routine test

Follows `docs/review/advice_next_step_r3.md`: produce a draft include (17/18 supported
bindings), a disposition ledger, a source-derived census, and one whole-routine test that
reads the draft itself — then stop.

## 1. Draft `SMDISP.SYMS` and the ledger

- `docs/review/SMDISP.SYMS.draft` — **18 equates** (octal, in the dialect's own style), each
  with the files that support it. Names without a recovered value are **absent**, not
  defaulted: a placeholder an assembler could accept is worse than a missing line.
- `docs/review/DISPOSITION.md` — one row for each of the **25 external names** the 22
  display-editor files reference (from the census): **18 recovered**, **7 not** —
  `CLEAR` (declared in the superseded `DISPLAY.SR`), `FONT` (the lost `FONT.SR`), and five
  declared in surviving files (`DWIDE` PAGE0.SR, `MEMBITS` MEM.SR, `MUL` ALTINIT.SR, `SCLAS`
  PAGE0.SR, `SMF` SSCAN.SR). A surviving declaration is a lead, not a recovered value.
- The census's 25 differs from the earlier count of 24 in the inventory-derived list because
  the census drops a name a file defines itself (`.SVALO` is a DSPCH.SR label) and adds two
  constants the inventory refs missed (`DWIDE`, `MUL`).

## 2. Census of external-reference sites (`docs/EXTERNAL_SITES.md`)

- 22 display-editor files, **289 sites**, **103 distinct names** (most are references to
  another display file's own labels, which are not the include's job).
- **51 of 289 sites (17.6 %)** name one of the 18 recovered symbols; the other 238 name
  something with no candidate value yet.
- Sortable by name and file, with rejected walks and unresolved names left in the
  denominator, per the review.

## 3. Whole-routine test reading the draft itself

`tools/reassemble.py --symms docs/review/SMDISP.SYMS.draft` parses the draft equates (not a
parallel table), assembles the routine, and compares words. Predeclared: draft, dialect
rules, span, unsupported policy.

| fragment | words | exact | mismatch | unsupported | data | external uses verified |
|---|---:|---:|---:|---:|---:|---:|
| `FPCLAS.SR` `FPCODC` @0o13150 | 20 | 20 | 0 | 0 | 0 | 6 |
| `SMFCODE.SR` `FCODEC` @0o20203 | 30 | 29 | 0 | 1 | 0 | 2 |
| `CODE2.SR` `XEQC` @0o3233 (whole routine) | 25 | 15 | 0 | 3 | 7 | 4 |

`XEQC` is the whole-routine run: start from the CODE table (CODE 30 → 0o3233), span 25 words
through `JMP @.ARET`; the 7 unscored words are its inline literals (`AC0X-.`, `1`, `3`,
`TOEX: 0`, …), the 3 unsupported are `.LSI` ×2 and `.INTN` — symbols the display include does
not declare. All 4 external uses that come from the draft (`VALUE`, `.IVAL` ×2, `.SVLI`,
`.ARET`) verified, no supported word mismatched → pass by the predeclared criterion.

## 4. The statistic

`V / N` for the display include: **V = 0 of N = 289 display sites verified** (12 external
instruction uses verified in three non-display fragments; 0 in the 22 display files yet).
Why zero: display routines other than the six in the CODE table (DSPCH, STCLR, STCMP, STBLT,
STBCL, FCODE) have no entry anchor, and CLEAR.SR's and BLKMV.SR's walks were rejected after
4–5 words. So the census answers the reviewer's B-vs-C question directly: **238 of 289 sites
have no candidate value at all**, and the largest cluster of those sits in the two display
files whose anchors are already known but whose walks stopped early. Repairing those walks (C)
is the cheaper move for coverage; chasing the 7 unresolved names (B) adds at most a handful
of sites.

## 5. What the tests do not establish

An exact word proves the emitted operand bits, not that the value is the symbol's full
definition: a `JSR @cell` match verifies the reference to the cell, not what the cell holds
(reviewer's warning, recorded in `NOTES_next_step_r3.md`). None of the three fragments is a
clean hold-out: all three were inspected during rule tuning.
