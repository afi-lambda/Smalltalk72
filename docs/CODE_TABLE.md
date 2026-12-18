# Smalltalk-72 CODE dispatch table

Source of truth: `interpreter/COMM.SR`, table `CODESC`/`CODE0` — 56 entries,
CODE 0 through CODE 55. Dispatch: `CODESC` steps the PC, reads the CODE number,
bounds-checks against `CMAX`, indexes `CODE0`, and jumps through the entry.
`X1` is the error stub (`INVALID CODE ESCAPE.`).

`Defined in` is resolved from the label that the entry names, not from COMM.SR.
`Python` lists functions in `~/smalltalk72-python-nova-interp` whose docstring
states it mirrors that routine (mechanical cross-reference, `--python-repo`).

| CODE | Handler | Defined in | Python | Note |
|---:|---|---|---|---|
| 0 | `X1` | `COMM.SR`, `CRUTCH.SR`, `FPCLAS.SR`, `acomm.sr` | — |  |
| 1 | `RPT1` | `CODE.SR` | — |  |
| 2 | `READ1` | `CRUTCH.SR` | — |  |
| 3 | `STRVE` | `CODE2.SR` | — |  |
| 4 | `NUM1` | `CODE.SR` | `st72_prims.py:prim_number` |  |
| 5 | `ISNEW` | `CODE.SR` | `st72_prims.py:prim_isnew` |  |
| 6 | `AGAIN` | `CODE.SR` | — |  |
| 7 | `USERL` | `CRUTCH.SR` | — |  |
| 8 | `STOP` | `CRUTCH.SR` | — |  |
| 9 | `QUOT1` | `CODE.SR` | `st72_prims.py:prim_quot` |  |
| 10 | `APLY1` | `CODE2.SR` | — |  |
| 11 | `EMPT1` | `CODE.SR` | `st72_prims.py:prim_empty` |  |
| 12 | `PUT1` | `CODE.SR` | `st72_prims.py:prim_put` |  |
| 13 | `APRET` | `CODE.SR` | `st72_prims.py:prim_apret` |  |
| 14 | `RDSCAN` | `READ.SR` | — |  |
| 15 | `EQ1` | `CODE.SR` | — |  |
| 16 | `FILIN` | `CRUTCH.SR` | — |  |
| 17 | `MAT1` | `CODE.SR` | `st72_prims.py:prim_match` |  |
| 18 | `FET1` | `CODE.SR` | `st72_prims.py:prim_fetch` |  |
| 19 | `TO1` | `CODE.SR` | `st72_prims.py:prim_to` |  |
| 20 | `KYBD` | `CODE2.SR` | — |  |
| 21 | `TURTL` | `TURTL.SR` | — |  |
| 22 | `SEQNC` | `READ.SR` | — |  |
| 23 | `X1` | `COMM.SR`, `CRUTCH.SR`, `FPCLAS.SR`, `acomm.sr` | — |  |
| 24 | `FOR1` | `CODE2.SR` | — |  |
| 25 | `DONE1` | `CODE.SR` | — |  |
| 26 | `MEM1` | `CODE.SR` | `st72_prims.py:prim_mem` |  |
| 27 | `LEECH` | `CODE2.SR` | — |  |
| 28 | `GET1` | `CODE.SR` | `st72_prims.py:prim_get` |  |
| 29 | `ATOM1` | `CODE.SR` | — |  |
| 30 | `XEQ` | `CODE2.SR` | — |  |
| 31 | `JUNTA` | `ALTINIT.SR`, `aaltinit.sr` | — |  |
| 32 | `VFLUSH` | `ALTINIT.SR`, `aaltinit.sr` | — |  |
| 33 | `ONEWAY` | `BLAST.SR` | — |  |
| 34 | `TWOWAY` | `BLAST.SR` | — |  |
| 35 | `MOUSE` | `ALTINIT.SR`, `aaltinit.sr` | — |  |
| 36 | `QFET` | `CODE.SR` | `st72_prims.py:prim_qfet` |  |
| 37 | `NULL` | `CODE.SR` | — |  |
| 38 | `XPAND` | `ALTINIT.SR`, `aaltinit.sr` | — |  |
| 39 | `PEEKR` | `CODE.SR` | — |  |
| 40 | `SSCOD` | `SSCAN.SR` | — |  |
| 41 | `X1` | `COMM.SR`, `CRUTCH.SR`, `FPCLAS.SR`, `acomm.sr` | — |  |
| 42 | `FPCOD` | `FPCLAS.SR` | — |  |
| 43 | `SPLOT` | — | — |  |
| 44 | `X1` | `COMM.SR`, `CRUTCH.SR`, `FPCLAS.SR`, `acomm.sr` | — |  |
| 45 | `X1` | `COMM.SR`, `CRUTCH.SR`, `FPCLAS.SR`, `acomm.sr` | — |  |
| 46 | `X1` | `COMM.SR`, `CRUTCH.SR`, `FPCLAS.SR`, `acomm.sr` | — |  |
| 47 | `X1` | `COMM.SR`, `CRUTCH.SR`, `FPCLAS.SR`, `acomm.sr` | — |  |
| 48 | `X1` | `COMM.SR`, `CRUTCH.SR`, `FPCLAS.SR`, `acomm.sr` | — |  |
| 49 | `X1` | `COMM.SR`, `CRUTCH.SR`, `FPCLAS.SR`, `acomm.sr` | — |  |
| 50 | `FCODE` | `SMFCODE.SR` | — |  |
| 51 | `DSPCH` | `DSPCH.SR` | — | entry --to sundry display routines including |
| 52 | `STCLR` | `CLEAR.SR` | — | clear --see clear for explanations |
| 53 | `STCMP` | `CLEAR.SR` | — | COMPblock--see clear for explanations |
| 54 | `STBLT` | `BLKMV.SR` | — | moveblock--see bclmv for explanations |
| 55 | `STBCL` | `BLKMV.SR` | — | moveandclear --see BCLMV for explanations |

Handlers without a defining file in this tree: [43]
