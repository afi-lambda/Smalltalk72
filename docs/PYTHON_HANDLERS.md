# CODE handlers as Python functions

Hand-written; numbers from `python3 tools/st72_handlers.py --verify` (6/6 checks pass).

`tools/st72_handlers.py` turns the CODE table into Python: one function per Nova handler,
named exactly as in `docs/code_table.json` (`NUM1`, `STRVE`, `MAT1`, …), registered by
code number: `HANDLERS = {0: X1, 1: RPT1, 2: READ1, 3: STRVE, 4: NUM1, …}` (56 slots).
`dispatch(code, m)` is the image's `JMP @0,3`.

The state object `Interp` holds what the Nova routine works on: the four ACs
(`a0`..`a3`), the value cell, the input text (message stream) and a call trace.

## Implemented (the `3+4` numeric path)

Each function is a transliteration of its Nova routine, with the source lines in its
docstring:

| function | Nova | behaviour |
|---|---|---|
| `NUM1(m)` | CODE 4, entry `0o1154`, CODE.SR `NUM1C` | reads a number token into AC0, peeks the next token, looks it up in `TAB1`; if not an operator → `RSELFC`; else `OPIX` (AC2) = index, operand → AC1, dispatch `OPS[OPIX]` |
| `CHOKE(m)` | `0o1220` | slot 0 (`&`) → error |
| `NUM20(m)` | `0o1341` | `ADD 1,0; JMP INTNR` |
| `NUM21(m)` | `0o1343` | `MOV 0,2; ZER 0,0; JSR @.MUL; MOV 1,0; JMP INTNR` |
| `NUM22(m)` | `0o1350` | `SUB 1,0; JMP INTNR` |
| `NUM23(m)` | `0o1352` | sign bookkeeping, `JSR @.DIV`, `JMP INTNR` |
| `INTNR(m)` | `0o1325` | `JSR @.INTN; JSR @.SVLI; JMP @.ERET` |
| `RSELFC(m)` | `0o1335` | `LDAF INST; JSR @.SVAL; JMP @.ERET` |
| `INTN`, `SVLI`, `ERET` | cells `0o171`, `0o152`, `0o157` | intern / store value / return |

`OPS` is the operator jump table (`0o1261 + i`): `[CHOKE, NUM20, NUM21, NUM22, NUM23,
NUM25, NUM25A, NUM24, NUM24A, NUM26A, NUM26, NUM27]` for
`TAB1 = & + * - / = # < <= >= > MOD`.

Runs:

```
3+4 -> 7   trace NUM1 -> NUM20 -> INTNR -> ERET
3-4 -> 0o177777   trace NUM1 -> NUM22 -> INTNR -> ERET
6*7 -> 42 via NUM21 ; 9/2 -> 4 via NUM23 ; 42 -> 42 via RSELFC
```

## Not yet transliterated

Every other CODE slot (52 of 56, including `STRVE`, `ATOM1`, `MAT1`, `SEQNC`, `FPCOD`,
`RPT1`, `DONE1`, …) is registered as a real Python function of the same
name whose body raises `NotImplementedError` with the source file — the table is complete
and each slot can be filled in one at a time. The behavioural notes for the 17 handlers
the `3+4` burst reaches are in `TYPING_3PLUS4.md`.

## Keyboard wait loop and do-it

Also implemented in the model, with the same names as the routines:

| function | Nova | behaviour |
|---|---|---|
| `put_kb(m, ch)` | emulator `put_kb` (`nova_emulator.py:375`) | write the char at PW, bump PW mod `0o100` (KBQ = `0o26136`, PR `0o26133`, PW `0o26134`, both start `0o60`) |
| `KBCKC(m)` | ALTINIT.SR `0o25772` | queue empty (PR = PW) → `None`; else return KBQ[PR] and advance PR |
| `TTGETC(m)` | ALTINIT.SR `0o26037` | the wait loop `0o26040`–`0o26045`; in the model an empty queue = the CPU idling in this loop |
| `KYBD(m)` | CODE 20, `0o2743`, CODE2.SR `KYBDC` | VALUE=0 waits (`TTGETC`), VALUE=1 tests (`KBCKC`, false → `FALS`); the character is interned by `INRET` and returned |
| `DSPCH(m)` | CODE 51, `0o15532`, DSPCH.SR | displays AC0; a digit goes through the same `+` branch (`48 + digit`, `NUM1("48+7")` → 55 = `'7'`) |
| `FALS`, `INRET` | cell `0o170`, CODE2.SR `INRET` | false value; `JSR @.INTN; JMP @.ERET` |
| `doit(m, line)` | the do-it character (10) | evaluate the typed line with `NUM1`, display the result with `DSPCH` |
| `keyboard_loop(m)` | idle loop | `KYBD` → echo `DSPCH` into the line buffer → on 10 `doit` → `KYBD` again; returns idle (`m.waiting`) when the queue is empty |

Running the model on the queued text `3+4` + do-it:

```
out = ['3', '+', '4', '7']   waiting = True
trace = KYBD -> DSPCH -> KYBD -> DSPCH -> KYBD -> DSPCH -> KYBD
        -> NUM1 -> NUM20 -> INTNR -> ERET -> DSPCH -> KYBD
```

which is the same shape as the emulator trace (`TYPING_3PLUS4.md`): one `KYBD`/`DSPCH` echo
per typed character, then on do-it `NUM1` → `NUM20` ADD → `INTNR` → `DSPCH` for the result,
then back to waiting for the keyboard.

## Verify gate

`python3 tools/st72_handlers.py --verify` → 10/10:

1. 56 handlers registered, names equal `code_table.json`
2. every slot is a callable function; `NUM1` implemented
3. `3+4` = 7 via `NUM1 -> NUM20 -> INTNR -> ERET`
4. `3-4` = −1 (`0o177777`) via `NUM22`
5. `6*7` = 42 via `NUM21`, `9/2` = 4 via `NUM23`
6. a bare number returns self via `RSELFC`
7. `KBCKC` pops from the 0o100-byte queue and PW wraps at 0o100
8. the wait loop echoes `3+4`, the do-it computes 7 and displays it, back to waiting
9. the loop trace is `(KYBD, DSPCH)x3, KYBD, NUM1, NUM20, INTNR, ERET, DSPCH, KYBD`
10. displaying a digit uses the 48+digit `+` branch (`48+7 -> '7'`)
