# What runs when you type `3+4`

Hand-written; numbers from `python3 tools/typing_trace.py --verify` (4/4 checks pass).
The trace steps the real emulator, types `3`, `+`, `4` through the keyboard queue and then the
do-it character (ASCII 10 — the emulator UI sends it for a backslash), and logs every computed
CODE dispatch at `0o13415` (`JMP @0,3`, table base `0o13416`; the code number is the index of
the cell in AC3 in the 56-word table).

## 1. Each typed character: the same short echo cycle

For each of `3`, `+`, `4` the next nine CODE dispatches are identical (about 9 500
instructions):

```
EMPT1 -> STRVE -> NUM1 -> NUM1 -> DSPCH -> ATOM1 -> STRVE -> NUM1 -> KYBD
```

| handler | code | entry | source | role |
|---|---:|---|---|---|
| `KYBD` | 20 | `0o2743` | CODE2.SR | read a char via `TTGETC` (see `KEYBOARD_WAIT.md`) |
| `EMPT1` | 11 | `0o1610` | CODE.SR | empty-token reader |
| `STRVE` | 3 | `0o2463` | CODE2.SR | string evaluation |
| `NUM1` | 4 | `0o1154` | CODE.SR | number reader |
| `DSPCH` | 51 | `0o15532` | DSPCH.SR | echo the character; display table at `0o7106`, entry `0o7110` → `0o15542` |
| `ATOM1` | 29 | `0o1506` | CODE.SR | atom reader |

## 2. The do-it character: one long interpretative burst

After the do-it character **230 CODE dispatches** run in 234 500 instructions — 16 distinct
handlers, then the closing `KYBD`:

| handler | code | entry | count | source |
|---|---:|---|---:|---|
| STRVE | 3 | 0o2463 | 55 | CODE2.SR |
| NUM1 | 4 | 0o1154 | 52 | CODE.SR |
| ATOM1 | 29 | 0o1506 | 35 | CODE.SR |
| MAT1 | 17 | 0o2014 | 17 | CODE.SR |
| SEQNC | 22 | 0o3621 | 15 | READ.SR |
| FPCOD | 42 | 0o13150 | 12 | FPCLAS.SR (floating-point classify) |
| EMPT1 | 11 | 0o1610 | 10 | CODE.SR |
| FET1 | 18 | 0o1732 | 9 | CODE.SR |
| ISNEW | 5 | 0o2265 | 7 | CODE.SR |
| DSPCH | 51 | 0o15532 | 5 | DSPCH.SR |
| RDSCAN | 14 | 0o3271 | 3 | READ.SR |
| DONE1 | 25 | 0o1107 | 2 | CODE.SR |
| APRET | 13 | 0o2252 | 2 | CODE.SR |
| RPT1 | 1 | 0o1101 | 2 | CODE.SR (REPEAT loop) |
| FOR1 | 24 | 0o3124 | 2 | CODE.SR |
| NULL | 37 | 0o2246 | 1 | CODE.SR |
| KYBD | 20 | 0o2743 | 1 | CODE2.SR — back to waiting |

First-appearance order: `NUM1, EMPT1, DONE1, DSPCH, STRVE, FET1, SEQNC, ISNEW, ATOM1, MAT1,
APRET, RPT1, RDSCAN, FPCOD, FOR1, NULL`.

There is no single "add" handler in that list: the sum is computed by the in-image evaluator
and number objects that the `MAT1`/`FET1`/`SEQNC`/`FPCOD`/`FOR1` calls run over; the result
comes back to `DSPCH`, which draws it. After the burst the CPU is back in the `TTGETC` wait
loop (PC in `0o25772…0o26001` / `0o26040…0o26046`).

## 3. The screen

`docs/img/typed-3plus4.png` (framebuffer dumped after the run): the welcome line, then the
input box with `3+4!`, then `7` with the cursor on the result line.

Check 4 compares that framebuffer with one from typing just `7`: the echo band (rows 529–540)
differs, the result band (rows 620–683) is **bit-identical** — the image of `3+4` is the
image of `7`.

## Verify gate

`python3 tools/typing_trace.py --verify` → 4/4:

1. each typed character runs the same echo cycle
2. the do-it runs one long interpretative burst of CODE handlers
3. the CPU returns to the TTGETC wait loop
4. the result line for `3+4` is identical to the result line for `7`
