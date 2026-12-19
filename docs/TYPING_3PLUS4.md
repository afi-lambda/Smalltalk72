# What runs when you type `3+4`

Hand-written; numbers from `python3 tools/typing_trace.py --verify` (7/7 checks pass). The
tool steps the real emulator, types `3`, `+`, `4` through the keyboard queue and then the
do-it character (ASCII 10 — the emulator UI sends it for a backslash), and logs every computed
CODE dispatch at `0o13415` (`JMP @0,3`, table base `0o13416`).

## What the "CODE table" is

It is not a CPU instruction table. It is the Smalltalk-72 **evaluator's built-in message
handlers**, 56 slots indexed 0..55. At the dispatch site `0o13415` the CPU executes
`JMP @0,3` with AC3 holding the address of the slot's cell (`0o13416 + code`), whose content
is the routine's entry address. Each handler is the kernel's answer to one kind of token in
the message text: a number, an atom, a string, a repeat loop, a display operation, a
keystroke, and so on. The names (`NUM1`, `STRVE`, `MAT1`, …) are the original authors'
labels; the "what it does" column below is taken from each routine's own comment in the
source.

## The steps for `3+4`, in words

1. **Typing each character** — `KYBD` (code 20) reads the character from the keyboard queue
   via `TTGETC`; the evaluator runs its read/eval cycle and `DSPCH` (code 51) echoes the
   character into the input box (the pixel path is in `GLYPH_RENDER.md`). The nine
   dispatches are the same for `3`, `+` and `4`.
2. **The do-it character** — the evaluator reads the whole line as a message program. Among
   the 230 CODE dispatches:
   - `NUM1` (code 4, the number handler) reads the number token `3` and puts 3 in AC0.
   - `NUM1` then peeks at the next token and looks it up in its operator table
     (`TAB1`: `& + * - / = # < <= >= > MOD` and the `&`-prefixed versions). The next token is
     `+`, index 1 (`QPLUS`); `NUM1` reads the operand `4` into AC1 and jumps through its
     operator dispatch to the `+` branch, `NUM20`:
     ```
     0o1341  ADD 1,0     ; AC0 = AC0 + AC1
     0o1342  JMP INTNR   ; intern and store the result
     0o1325  JSR @.INTN  ; make the integer object
     0o1326  JSR @.SVLI  ; store it as the value
     0o1327  JMP @.ERET  ; return to the evaluator
     ```
     **Observed: step 675638, `ADD 1,0` at `0o1341` with AC0 = 3, AC1 = 4 → AC0 = 7.**
   - The other handlers (`ATOM1`, `STRVE`, `MAT1`, `SEQNC`, `FET1`, `ISNEW`, `APRET`,
     `FPCOD`, `FOR1`, `RDSCAN`, `DONE1`, `RPT1`, `NULL`, `EMPT1`) are the evaluator working
     through the rest of the text in the box — see the glossary.
3. **Displaying `7`** — the number is turned into a printed character through the same `+`
   branch: **step 684681, `ADD 1,0` at `0o1341` with AC0 = 0o60 (48, the code of `'0'`) and
   AC1 = 7 → 55 = 0o67 = `'7'`**. `DSPCH` then blits that character; the result line is
   bit-identical to the line produced by typing `7` (check 4).

## Glossary: the handlers this input reaches

| handler | code | entry | what it actually does | source |
|---|---:|---|---|---|
| `RPT1` | 1 | `0o1101` | "REPEAT" — evaluates its argument, then jumps back to itself (the repeat loop) | CODE.SR |
| `STRVE` | 3 | `0o2463` | "string evaluation" — handler for a text-string token | CODE2.SR |
| `NUM1` | 4 | `0o1154` | "NUMBER CLASS" — number reader; peeks the next token against its operator table, reads the operand, computes (`NUM20` ADD, `NUM21` MUL, `NUM22` SUB, `NUM23` DIV, `NUM27` MOD, comparisons, shifts), interns the result | CODE.SR |
| `ISNEW` | 5 | `0o2265` | "ISNEW? — test instance and allocate if nil" | CODE.SR |
| `EMPT1` | 11 | `0o1610` | "EMPTY CLASS OPS" — the empty token between delimiters | CODE.SR |
| `APRET` | 13 | `0o2252` | "APPLY-RETURN" — fetch a value and apply it | CODE.SR |
| `RDSCAN` | 14 | `0o3271` | read message (code 14): reads its `:mask` argument and copies the arguments | READ.SR |
| `MAT1` | 17 | `0o2014` | "MATCH" — picks up a token name to match an argument pattern | CODE.SR |
| `FET1` | 18 | `0o1732` | "NESTED FETCHES" — nested global/variable lookup | CODE.SR |
| `KYBD` | 20 | `0o2743` | keyboard message — reads the next typed character (or tests if one is ready) | CODE2.SR |
| `SEQNC` | 22 | `0o3621` | "SEQUENCE CODE" — `%` operations: `%_ ?`, `%contents`, `%next` | READ.SR |
| `FOR1` | 24 | `0o3124` | "FOR — fast looping with induction variable" | CODE2.SR |
| `DONE1` | 25 | `0o1107` | "DONE" — saves its argument, pops frames up to the enclosing repeat, returns | CODE.SR |
| `ATOM1` | 29 | `0o1506` | "ATOM PROCESS" — reads an identifier token and looks it up | CODE.SR |
| `NULL` | 37 | `0o2246` | "NULL — tests if a local variable is undefined" | CODE.SR |
| `FPCOD` | 42 | `0o13150` | "FLOATING-POINT CLASS" — dispatches on the value before a code escape: isnew? / integer part / fraction part | FPCLAS.SR |
| `DSPCH` | 51 | `0o15532` | display message — 8-entry table at `0o7106`; entry `0o7110` → `0o15542` draws the character | DSPCH.SR |

## The numbers as traced

Echo cycle, identical for each of `3`, `+`, `4` (about 9 500 instructions):

```
EMPT1 -> STRVE -> NUM1 -> NUM1 -> DSPCH -> ATOM1 -> STRVE -> NUM1 -> KYBD
```

Do-it burst: **230 CODE dispatches in 234 500 instructions**, 16 handlers then the closing
`KYBD`:

| handler | code | entry | count | source |
|---|---:|---|---:|---|
| STRVE | 3 | 0o2463 | 55 | CODE2.SR |
| NUM1 | 4 | 0o1154 | 52 | CODE.SR |
| ATOM1 | 29 | 0o1506 | 35 | CODE.SR |
| MAT1 | 17 | 0o2014 | 17 | CODE.SR |
| SEQNC | 22 | 0o3621 | 15 | READ.SR |
| FPCOD | 42 | 0o13150 | 12 | FPCLAS.SR |
| EMPT1 | 11 | 0o1610 | 10 | CODE.SR |
| FET1 | 18 | 0o1732 | 9 | CODE.SR |
| ISNEW | 5 | 0o2265 | 7 | CODE.SR |
| DSPCH | 51 | 0o15532 | 5 | DSPCH.SR |
| RDSCAN | 14 | 0o3271 | 3 | READ.SR |
| DONE1 | 25 | 0o1107 | 2 | CODE.SR |
| APRET | 13 | 0o2252 | 2 | CODE.SR |
| RPT1 | 1 | 0o1101 | 2 | CODE.SR |
| FOR1 | 24 | 0o3124 | 2 | CODE2.SR |
| NULL | 37 | 0o2246 | 1 | CODE.SR |
| KYBD | 20 | 0o2743 | 1 | CODE2.SR — back to waiting |

First-appearance order: `NUM1, EMPT1, DONE1, DSPCH, STRVE, FET1, SEQNC, ISNEW, ATOM1, MAT1,
APRET, RPT1, RDSCAN, FPCOD, FOR1, NULL`. After the burst the CPU is back in the `TTGETC`
wait loop (PC in `0o25772…0o26001` / `0o26040…0o26046`).

## The screen

`docs/img/typed-3plus4.png` (framebuffer dumped after the run): the welcome line, then the
input box with `3+4!`, then `7` with the cursor on the result line. Check 4 compares that
framebuffer with one from typing just `7`: the echo band (rows 529–540) differs, the result
band (rows 620–683) is **bit-identical** — the image of `3+4` is the image of `7`.

## Verify gate

`python3 tools/typing_trace.py --verify` → 7/7:

1. each typed character runs the same echo cycle
2. the do-it runs one long interpretative burst of CODE handlers
3. the CPU returns to the TTGETC wait loop
4. the result line for `3+4` is identical to the result line for `7`
5. `0o1325` is `INTNR` (`JSR .INTN; JSR .SVLI; JMP @.ERET`)
6. `NUM20` adds `3+4=7` at `0o1341`
7. the same `ADD 1,0` computes `48+7=55` = `'7'` (0o67) for the display
