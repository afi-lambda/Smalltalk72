# What runs from reset to the keyboard wait loop

Hand-written; numbers from `python3 tools/boot_trace.py --verify` (6/6 checks pass). The tool
steps the real emulator from the reset PC and stops at the first fetch of `CKI` (`0o26040`,
the `TTGETC` wait loop of `KEYBOARD_WAIT.md`).

## Reset stub (0o20474)

```
0o20474  MOV  0,0
0o20475  SUBC 1,1
0o20476  STA  1,@.-11        ; -> 0o452
0o20477  EIR                 ; enable interrupts
0o20500  MOVN 0,0,SNR
0o20501  JMP  @170           ; -> 0o1443 = .RFALSE  (alternate branch)
0o20502  JMP  @156           ; -> 0o7667 = .EVAL   (taken; cell 0o156 holds 0o7667)
```

Seven instructions, then the machine is the Smalltalk-72 evaluator: `.EVAL` runs the startup
program stored in the image (the text that paints "Welcome to SMALLTALK [May 30]" and the
input box) and falls into the keyboard wait.

## The window: 51,813 instructions

Routines reached, by the emulator's symbol table (addresses decimal → octal in the tool):

| routine | address | source | hits | role |
|---|---|---:|---:|---|
| `.LOAD` (`LOADE`) | 0o23623 | MEM.SR | 1954 | VMEM read primitive — `mem[MEMBITS + AC1] → AC0`, the in-image interpreter's word fetch |
| `EVAL` | 0o7667 | EVAL.SR | 75 | evaluator entry (target of the reset stub) |
| `EMODE` | 0o7716 | EVAL.SR | 75 | evaluator mode / trap control |
| `MATCHTOKEN` | 0o23756 | — (name from emulator symbol table) | 33 | compares VMEM characters through `MEMBITS`; no source label of that name survives |
| `ACTIV` | 0o10112 | EVAL.SR | 27 | active-return activation |
| `ERET` / `SVAL` | 0o7747 / 0o5417 | EVAL.SR / FUNCS.SR | 20 / 20 | evaluator return / value save |
| `ARET` | 0o7724 | EVAL.SR | 2 | — |

`0o23623` holds MEM.SR's `LOADE` instruction pattern
(`054420 034070 137000 021400 002414` = `STA 3,.+20; LDA 3,70; ADD 1,3; LDA 0,0,3; JMP @.+14`) —
that is the gate for the `LOAD` attribution.

## The 20 CODE dispatches

Dispatch site `0o13415` (`JMP @0,3`, table base `0o13416`); the numbers in parentheses are the
instruction count at the dispatch:

```
NUM1(7005)  DSPCH(7442)  NUM1(23370) DSPCH(23808) ATOM1(38058) EMPT1(38700)
ATOM1(39756) STRVE(40746) NUM1(43102) NULL(43539)  NUM1(44056)  RPT1(45643)
STRVE(45899) NUM1(46307)  NUM1(47505) DSPCH(47942) ATOM1(49038) STRVE(50339)
NUM1(51337)  KYBD(51775)
```

Handlers: `NUM1` 7, `DSPCH` 3, `ATOM1` 3, `STRVE` 3, `EMPT1` 1, `NULL` 1, `RPT1` 1, `KYBD` 1.
The last dispatch is `KYBD` (`0o2743`) at instruction 51,775; `KYBD` calls `TTGETC`, whose
first `CKI` fetch is instruction 51,813.

## Reading

Reset stub → `JMP @.EVAL` → the image's saved startup text runs under the in-image
interpreter (`LOADE` word fetch 1954 times, scanner `MATCHTOKEN`, evaluator
`EVAL`/`EMODE`/`SVAL`/`ERET`/`ACTIV`, and a handful of CODE handlers — `DSPCH` three times
for the greeting and box) → final `KYBD` dispatch → `TTGETC`/`KBCKC` wait loop.

## Verify gate

`python3 tools/boot_trace.py --verify` → 6/6:

1. reset stub ends in `JMP @.EVAL` (cell `0o156` → `0o7667`)
2. first keyboard-wait fetch at 51,813
3. the 20 boot CODE dispatches, in order
4. symbol-table hit counts match
5. `0o23623` holds MEM.SR `LOADE`
6. the last CODE dispatch before the wait loop is `KYBD` at 51,775
