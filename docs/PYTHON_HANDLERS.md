# CODE handlers as Python functions

Hand-written; numbers from `python3 tools/st72_handlers.py --verify` (99/99 checks pass).

`tools/st72/model.py` turns the CODE table into Python: one function per Nova handler,
named exactly as in `docs/code_table.json` (`NUM1`, `STRVE`, `MAT1`, …), registered by
code number: `HANDLERS = {0: X1, 1: RPT1, 2: READ1, 3: STRVE, 4: NUM1, …}` (56 slots).
`dispatch(code, m)` is the image's `JMP @0,3`. The module lives in the `tools/st72/`
package (Phase 3 of `docs/PLAN_model_architecture.md`); `tools/st72_handlers.py` is the
compatibility facade that re-exports every name and keeps the `--verify` CLI. Phase 4
moved the framebuffer and presentation geometry into the synchronous `Display` object in
`tools/st72/display.py`; `Interp` holds the model state plus `display` and `mouse` ports.

The state object `Interp` holds what the Nova routine works on: the four ACs
(`a0`..`a3`), the value cell, the input text (message stream) and a call trace.

## Implemented (the `3+4` numeric path)

Each function is a transliteration of its Nova routine, with the source lines in its
docstring:

| function | Nova | behaviour |
|---|---|---|
| `NUM1(m)` | CODE 4, entry `0o1154`, CODE.SR `NUM1C` | reads a number token into AC0, peeks the next token, looks it up in `TAB1`; if not an operator → `RSELFC`; else `OPIX` (AC2) = index, operand → AC1, dispatch `OPS[OPIX]`.  For the `&` prefix (`&/ &+ &* &-`) the second token is looked up in `X8` (slots 12..15), else the `CHOKE` error |
| `CHOKE(m)` | `0o1220` | slot 0 (`&`) → error |
| `NUM20(m)` | `0o1341` | `ADD 1,0; JMP INTNR` |
| `NUM21(m)` | `0o1343` | `MOV 0,2; ZER 0,0; JSR @.MUL; MOV 1,0; JMP INTNR` |
| `NUM22(m)` | `0o1350` | `SUB 1,0; JMP INTNR` |
| `NUM23(m)` | `0o1352` | sign bookkeeping, `JSR @.DIV`, `JMP INTNR`; divide by zero takes Nova DIV's overflow path and returns the numerator (`1 / 0` -> 1, image-measured) |
| `INTNR(m)` | `0o1325` | `JSR @.INTN; JSR @.SVLI; JMP @.ERET` |
| `RSELFC(m)` | `0o1335` | `LDAF INST; JSR @.SVAL; JMP @.ERET` |
| `NUM25`, `NUM25A` | `0o1421`, `0o1416` | `=` `#`: equal / not-equal → self, else `FALS` |
| `NUM24`, `NUM24A`, `NUM26`, `NUM26A` | `0o1426`, `0o1424`, `0o1434`, `0o1432` | `< <= > >=`: signed compare → self (left operand), else `RFALSE` |
| `NUM27` | `0o1372` | `mod` via `MODC`: non-negative remainder modulo abs(modulus); `mod 0` -> 0 (image shows `9 mod 0` -> 0) |
| `NUM30`..`NUM33` | `0o1454`, `0o1466`, `0o1472`, `0o1474` | `&/` shift (left/right count), `&+` or, `&*` and, `&-` xor |
| `RFALSE` | `0o1443` | active false return: peek `?` (consume), value = FALS marker |
| `INTN`, `SVLI`, `ERET` | cells `0o171`, `0o152`, `0o157` | intern / store value / return |
| `QUOT1(m)` | CODE 9, `0o1503`, CODE.SR `QUOT1C` | quote: next token becomes the value (string), `SVAL`, `ARET` |
| `PUT1(m)` | CODE 12, `0o1574`, CODE.SR `PUT1C` | `PUT`: ARG0 table (dict) ← ARG1 name = ARG2 value (`SPUT`), `ERET` |
| `GET1(m)` | CODE 28, `0o1715`, CODE.SR `GET1C` | `GET`: `SGET` ARG1 name from ARG0 table; missing/non-table → NIL (`None`) |
| `MEM1(m)` | CODE 26, `0o1666`, CODE.SR `MEM1C` | core value: no `_` → read `m.mem[ARG0]` (absent = 0), `INTN`, `SVLI`, `ERET`; `_ next` → fetch value token (number or GLOB name), store at `m.mem[ARG0]` |
| `APLY1(m)` | CODE 10, `0o2765`, CODE2.SR `APLY1C` | APPLY: ARG1 is the new message stream (`m.src`); NIL ARG1 → apply to list (MODE = apply, `m.inst = self_val`); receiver ARG0 → value (`SVAL`), `ARET` |
| `FCODE(m)` | CODE 50, SMFCODE.SR `FCODEC` | the file-function escape (FTAB 1..24): model store `m.files` {name: `FileState(words, pos, ro)`}, INST handle `FileHandle(name)`; modelled: 1 LKENT, 2 LOOK, 3/19 ENTR/ENTD, 4/5 SETRB/SETWB (page*256+char), 6 GETW, 7 PUTW, 10 FEOF, 11 REWIND, 12 FLUSH, 13 SETEOF, 14 FSHORT, 15 FDEL, 18 RELSET, 21/22 FRSEQ/FWSEQ (file ↔ `m.mem`), 23 RENM, 24 FEXIST, 8 FLODM / 9 FSAVM (`m.mem` snapshot as `[count, addr, val…]`, load returns `FALS`), 16 GETS / 17 PUTS (char words ↔ str/list); only 20 FPAGE (page I/O) raises "not modelled" |
| `TURTL(m)` | CODE 21, TURTL.SR `TURTLC` | turtle graphics: `TurtleState` in `m.inst` (`PENDN`, `COLOR`, `WIDTH`, `DIREC`, `X/FX`, `Y/FY`, optional `FRM` = `(xmin, xmax, ymin, ymax)` clipping frame); tokens `go <len>`, `goto <x> <y>`, `turn <deg>` drawn into the display framebuffer (Bresenham, width 1..8, clipped to `FRM`); `.`/end → value = instance; pen up only moves |
| `MOUSE(m)` | CODE 35, ALTINIT.SR `MOUSEC` | arg 0..7 → `(~m.mouse.button()) & arg` (word 0o177030 active low, default 0o177777), 8 → `m.mouse.position()[0] - _mouse_x_adjust(m.mouse.tab())` (DCB tab word 0o1040 → 32, as `MOUSEC XTAB`), 9 → Y; negative/>9 → "Mouse arg not in range 0-9." |
| `ONEWAY(m)` | CODE 33, BLAST.SR `ONEC` | transmit one Ethernet packet → model has no device: packet not sent, post code 0 |
| `TWOWAY(m)` | CODE 34, BLAST.SR `TWOC` | send + start receiver → model: nothing sent/received, post code 0 |
| `X1(m)` | CODE 0/23/41/44–49, COMM.SR `X1C` | unused CODE slots + out-of-range code numbers: `JSR @.QERR` "INVALID CODE ESCAPE." → raises `ST72Error` |
| `VFLUSH(m)` | CODE 32, ALTINIT.SR `FLUSHC` | dummy in this build (`JMP @.EVAL`, no paging): no-op, value untouched |
| `JUNTA(m)` | CODE 31, ALTINIT.SR `JUNTAC` | expand VMEM to fill the Alto / allocate + clear display: model clears the display framebuffer (relocation not modelled) |
| `XPAND(m)` | CODE 38, ALTINIT.SR `XPANDC` | display height: `m.dhite = max(56, m.dhite - arg)` (`MINHT=070`; default 684 rows) |
| `SSCOD(m)` | CODE 40, SSCAN.SR `SSCODC` | substrector ops on Python str/list strectors, 1-based inclusive bounds clamped by `bound`: 0 fill, 1/2 find first/last byte, 3/4 find first/last non-byte (index or 0), 5/6 copy S2→S1 / S1→S2 (returns dest) |
| `STCLR(m)` | CODE 52, CLEAR.SR `STCLRC` | clear/fill a display rectangle (5 args: x, width, y, height, clearvalue) in the display framebuffer |
| `STCMP(m)` | CODE 53, CLEAR.SR `STCMPC` | complement a display rectangle (4 args) in the display framebuffer |
| `STBLT(m)` | CODE 54, BLKMV.SR `STBLTC` | move a block (7 args: sx, w, sy, h, dx, dy, mode; mode 0 clears dest, mode 1 overlay) |
| `STBCL(m)` | CODE 55, BLKMV.SR `STBCLC` | move block and clear the source pixels outside the destination overlap |
| `FILIN(m)` | CODE 16, `0o35460`, CRUTCH.SR `FILINC` | FILIN: ARG0 is a file name (string or dict `chars`/`name`); opens it, stores the text in `m.file_in`, `m.tget = "FGET"`; failure / non-atom → restores `TTGET` and raises "filin choked!" |
| `USERL(m)` | CODE 7, `0o36053`, CRUTCH.SR `USERLC` | USER LOOP: print the value + newline to `m.out` (`POCTC`/`CRLFC`), read the typed list (`_read_list`) into ARG0, evaluate its body through EVAL (`_eval_body`, as `STAF PC ; JMP @.EVAL`), result = value, `ARET` |
| `STOP(m)` | CODE 8, `0o35426`, CRUTCH.SR `STOPC` | STOP: halt the model (`m.halted = True`), return the current value (no BCPL return stack / page save in the model) |
| `XEQ(m)` | CODE 30, `0o3233`, CODE2.SR `XEQC` | execute one Nova word from FECH on the frame ACs (args[0..3] = AC0..AC3, `m.pc`, carry `m.cry`, skip `m.skip`, next PC `m.xeq_next`): ALU, LDA/STA, JMP/JSR/ISZ/DSZ, JSRII/MUL/DIV/BLT/BLKS/CYCLE/CONVERT/EIR; other I/O raises ST72Error |
| `TO1(m)` | CODE 19, `0o2033`, CODE.SR `TO1C` | TO — define a class table: name, declared atoms split into sections by `:`, template dict in GLOB (`@TITL`, `@DO`, `@SIZE`, `act`/`ins`/`cls`, atom `table` with offsets) |
| `EQ1(m)` | CODE 15, `0o2233`, CODE.SR `EQ1C` | EQ (pointer compare): FECH both operands; equal → `ERET` (VALUE = 2nd operand), else `FALS` |
| `READ1(m)` | CODE 2, `0o36067`, CRUTCH.SR `READ1C` | READ: take the typed line from the keyboard queue up to do-it, split tokens, nested `(` `)` → nested Python lists, `SVLI`, `ARET` |
| `LEECH(m)` | CODE 27, `0o3010`, CODE2.SR `LEECHC` | LEECH, the subscript `[`: ARG0 container (list/dict, or int bit word with `&`), ARG1 index; read → `SVAL`/`SVLI`, `ARET`; `] _ value` → store; missing `]` → error "Missing right bracket." |
| `QFET(m)` | CODE 36, `0o2342`, CODE.SR `QFETC` | quoted fetch: read next token (message pointer step), NIL at end, `SVAL`, `ARET` |
| `PEEKR(m)` | CODE 39, `0o2355`, CODE.SR `PEEKC` | peek next token without consuming it, NIL at end, `SVAL`, `ARET` |

`OPS` is the operator jump table (`0o1261 + i`): `[CHOKE, NUM20, NUM21, NUM22, NUM23,
NUM25, NUM25A, NUM24, NUM24A, NUM26A, NUM26, NUM27]` for
`TAB1 = & + * - / = # < <= >= > mod`; the four logical forms `&/ &+ &* &-` are looked up in
`X8` after a `&` (slots 12..15).  In the running image the `mod` token is case-sensitive
(lowercase `mod` gave `7 mod 3` -> `1`; `MOD` did not return to the wait loop).

The complete operator jump table (CODE.SR `NUM20`..`NUM33`, 16 entries, image table at
`0o1261`..`0o1300`) is now transliterated: `NUM25` `=`, `NUM25A` `#`, `NUM24` `<`,
`NUM24A` `<=`, `NUM26A` `>=`, `NUM26` `>`, `NUM27` `mod` (via `MODC`), `NUM30` `&/`
(shift), `NUM31` `&+` (or), `NUM32` `&*` (and), `NUM33` `&-` (xor) — plus `RFALSE`
(`0o1443`, the active false return with its `?`-clause peek: the model's FALS marker).
Comparisons return the left operand on true (the image's RSELFC "self") and the FALS
marker on false.  Verified against the emulator: `3 < 4` -> `3`, `4 < 3` -> `false`,
`4 = 4` -> `4`, `4 = 5` -> `false`, `5 > 4` -> `5`, `4 > 5` -> `false`, `7 mod 3` ->
`1`, `1 &/ 3` -> `8`, `2 &/ 3` -> `16`, `6 &+ 1` -> `7`, `6 &* 3` -> `2`, `6 &- 3` ->
`5` (decoded from the image's result line); `<=`/`>=`/`#` tokens did not reach the
image's operators through the reader (`4 <= 5` looped, `4 # 5` showed the second
number) — the handlers themselves are transliterated from CODE.SR.

Runs:

```
3+4 -> 7   trace NUM1 -> NUM20 -> INTNR -> ERET
3-4 -> 0o177777   trace NUM1 -> NUM22 -> INTNR -> ERET
6*7 -> 42 via NUM21 ; 9/2 -> 4 via NUM23 ; 42 -> 42 via RSELFC
```

## Evaluator scaffolding and control-flow handlers

The state now carries what the evaluator's control handlers work on:

- `Frame(mode, args)` — one activation record (AREC): `mode` is `"eval"` (C2, EVAL.SR
  `EMODE`), `"apply"` (C3, `AMODE`), or the pop marks `"repeat"` (`RPTMK`) / `"for"`
  (`FORMK`); `args` is the `ARG0..` cells. `Interp.frames` is the AREC stack (`[0]` = top
  level), `Interp.glob` the GLOB table, `Interp.self_val`, `Interp.inst`.
- `cur(m)` — the current activation record; `POPRP(m)` — CODE.SR `POPRP`: pop activations
  until `MODE` is the repeat/for mark (top level → error "I couldn't find an enclosing
  repeat"); `_Again` / `_Done` — the signals AGAINC and DONE1C raise to their repeat loop.

| function | Nova | behaviour |
|---|---|---|
| `RPT1(m)` | CODE 1, `0o1101`, CODE.SR `RPT1C` | REPEAT: `LDAF ARG0; JSRII .EVTK; JMP RPT1C` — evaluate the body over and over on a `"repeat"` frame; `AGAIN` loops it, `DONE1` leaves it with a value |
| `AGAIN(m)` | CODE 6, CODE.SR `AGAINC` | `JSR POPRP; JMP 0,3` — unwind to the repeat/for mark and signal the loop |
| `DONE1(m)` | CODE 25, `0o1107`, CODE.SR `DONE1C` | `LDAF ARG0; JSR @.SVAL; JSR POPRP; JMP @.ERET` — store ARG0, unwind to the repeat, return it (the repeat activation is returned too) |
| `NULL(m)` | CODE 37, `0o2246`, CODE.SR `NULLC` | `LDAF ARG0; SNL 0,0; JMP @.FALS; JMP @.ERET` — nil → FALSE, else ARG0 |
| `EMPT1(m)` | CODE 11, `0o1610`, CODE.SR `EMPT1C` | sets INST to EMPTY if nil; peeks the next token: void (nil or `.`) → `RSELF` (returns INST); token in X4 (`? or and > = <`) → consume operator, FECH the next input: `?` skips its clause and returns INST, the others return the argument value; anything else → out to `@.EVAL` |
| `RSELF(m)`, `SVAL(m)`, `RSELFC(m)` | `RSELFC` `0o1335`, cell `0o151` | return INST / store AC0 as the value |

In the model the body of a repeat is a Python callable stored in `ARG0` (standing in for the
message-stream body the real `EVTKS` evaluates). Checks 11–15 run `NULL`, `DONE1`, `AGAIN`,
a `RPT1` loop (`AGAIN` twice, `DONE1` on the third pass → value 30) and `EMPT1`.

## Atoms, fetch, strings, and the EVAL loop

| function | Nova | behaviour |
|---|---|---|
| `FECH(m)` | JSR @.FECH, EVAL.SR `FETCH` | evaluate the next token: number → `NUM1` (number + operator + operand); atom → its `GLOB` binding |
| `ARET(m)` | JMP @.ARET, `0o7704` | after a value: peek next token; `.`/end → `ERET` (passive); else MODE ← `apply` |
| `ATOM1(m)` | CODE 29, `0o1506`, CODE.SR `ATOM1C` | INST nil → NEWAT (MKATOM intern in `m.atoms`, `Atom(str)`, NATMS=4000); peek next: `_` → FECH value, PUT in GLOB (value nil after ATM2's `JMP @.ERET`, as the image shows no result); `chars` → LOAD the print name (PNAME) and ARET; `eval` → FIND binding; `=` → FECH and compare (equal → value, else FALS); end → `RSELFC`. Reached by applying an atom value (`:"x _ 5` → quote yields the atom, TORI applies ATOM1) |
| `MAT1(m)` | CODE 17, `0o2014`, CODE.SR `MAT1C` | read a token name, peek the next message token: equal → ERET (the name), else FALS |
| `FET1(m)` | CODE 18, `0o1732`, CODE.SR `FET1C` | read a name, look it up in GLOB (trailing `#` = no-eval form); unbound → error "symbol has no value" |
| `STRVE(m)` | CODE 3, `0o2463`, CODE2.SR `STRVEC` | strings (Python `str`, byte elements) and vectors (Python `list`, NIL=`None`): INST nil → STV4 new structure of the FECH'd length (class `SCLAS`/`string` in `m.self_val` → zero-byte string, else NIL vector); `[` subscript (bounds check, `_` → store, else load; string byte as integer, vector word), `length` → INRET, `eval` on a vector → STV3/LEVAL list eval (`_eval_body`: tokens through EVAL, `.` resets value, nested sublists recursive), `.`/nil/`?` → passive return of INST; strings with `eval`/other tokens fall out to EVAL |
| `Msg` | EVAL.SR MESS | the mutable message stream (`toks`, `pos`; `find`, `splice`); EVAL builds one from the text and handlers read it through `_peek_token`/`_next_token` |
| `EVAL(m)` | EVAL.SR `EVAL`/`EL1`/`EMODE`/`EFIND`/`TORI`/`AMODE` | the model evaluator loop: `.` → nil (EM1); `@CODE n` → `dispatch(n, m)` (CODESC); `:` → `_fmode` + `_bind`; `%` → `_mach`; `!` → FARET (FECH then ARET); `?` → `_conds` splice (CONDS); `#` → no-eval separator skipped; number → `NUM1`; name bound in GLOB → EFIND/TORI (`_tori`: Atom applied through ATOM1, `@DO` activation, number continuation, else the value); **unbound name → ERR1 "symbol has no value."** (EFIND FIND fails, as the image errors on typed `x _ 5`); unknown punctuation → same ERR1 |
| `FLOAT` (in `EVAL`/`DSPCH`) | FLOAT.SR / FPCLAS.SR | decimal literals (`1.5`), `+ - * / < = <= > # >=` chains with mixed int operands, 9-significant-digit output with `.0` for whole values, `ipart`/`fpart` words (truncation toward zero / fractional part) with optional following operator |
| `Instance`, `MKINSC(m, size, cls)` | ALLOC.SR `MKINSC`/`MKINC`; CODE.SR `MKINSC` | SIZE total words: word 0 = class pointer (`LDA 0,CLASS ; STOR`), words 1..SIZE-1 nil (`NIL 0,0` loop); `refs=1`; ISNEWC passes class `size` + 1 (`INC 0,0`); size 0 rejected. Allocator boundary rounding and the 3-bit refcount overflow table are not modelled |
| `DspFrame`, `dspch_dispatch(m, mode, x, y)` | DSPCH.SR `DSPCHC` jump table `JMPTBA` | dispatch 0..9: mode 0 → `DSPCH` (typed display), 1 `CLEARS`, 2 `SCROL`, 3 `SHOW`, 4 `FCLER`, 5 `WCLER`, 6 `FDTOK`, 7 `FDCHR`, 8 `FDWRD`, other → -1 (`UNIMP`); frame buffer `DspFrame` (`buf`, `last`, `frame`/`window` rects) |
| `CLEARS`/`SCROL`/`SHOW`/`FCLER`/`WCLER`/`FDTOK`/`FDCHR`/`FDWRD` | DSPCH.SR same names | mode 1 resets buffer/LAST and clears frame; 2 drops top line; 3 scan-converts buffer into the frame rect with image glyphs; 4 clears frame∩window (replies 0/1/2); 5 clears window∩screen (0/1); 6/7/8 return the four-word vector `[token#,or sub, leftx, width, topy]` (`-1` not found, `-2` mouse off window). Model-level semantics from DSPCH.SR; no typed-line parity path |
| `_fmode(m)` | EVAL.SR FMODE/BIND | after `:`: `:" tok` quotes the token, `:# name` looks it up in GLOB without evaluation, `: tok` FETCHes it; `_bind` runs the value on the rest (number → `_num_apply`; template → activation) or leaves it as the result when the message is void |
| `_mach(m)` | EVAL.SR MACH/MACHLP/MACH1/MACH2 | `% pattern`: matches the next token (consumes it); otherwise scans ahead for a `?` clause containing a `%` whose token matches; no `?` → value FALS (-1); `?` with no `%` → resumes after the `?` |
| `_tori` / `_activate(m, body)` | EVAL.SR TORI/ACTIV | runs a value: nil → nil; `Template` with a `do` body or a dict whose `@DO` is a token list → `ACTIV` (the body runs as a nested message through EVAL, caller's stream restored); number with operator next → `_num_apply`; else the value |

`doit(m, line)` (the do-it key) evaluates the typed line through `EVAL` (numbers go
`NUM1`, unbound names raise "symbol has no value.", nil shows no result line); atoms
are bound by applying them: `:"x _ 5` binds `GLOB[x] = 5`; `FALS` is a `FalsVal`
(still `== -1`) and `DSPCH` writes `false` for it, as the running image does
(`docs/EVAL_PARITY.md`, `tools/eval_parity.py --verify`).

Run: `EVAL(':"x _ 3+4')` → `GLOB = {'x': 7}` (trace `ATOM1 -> NUM1 -> NUM20 -> INTNR ->
ERET -> ERET`); `EVAL("x _ 3+4")` → ERR1 "symbol has no value."; `5 = 5` → 5, `5 = 6` → FALS; `MAT1("x x")` → `x`, `MAT1("x y")` → FALS;
`FET1("total")` → 42; `STRVE` on `"hello"`: `length` → 5, `[1` → 101 (`'e'`), `[1 _ 90` →
`"hZllo"`.

## The rest of the `3+4` burst handlers

| function | Nova | behaviour |
|---|---|---|
| `ISNEW(m)` | CODE 5, `0o2265`, CODE.SR `ISNEWC` | the instance slot of `GLOB[INST]` (a `Template(size)`): if filled → FALS; else allocate the instance dict (class, size, nil fields) and return it |
| `APRET(m)` | CODE 13, `0o2252`, CODE.SR `APRETC` | `FECH` the value, unwind frames (`SRET`) back to the global frame, then `ARET` (apply) |
| `FPCOD(m)` | CODE 42, `0o13150`, FPCLAS.SR `FPCODC` | dispatch on `VALUE`: 0 = ISNW — INST set → fetch and return the float; INST nil → operator dispatch (`+ - * / < = <= > # >=`; `.`/`)` passive return; comparisons give self or FALS); 1 = IPART; 2 = FPART |
| `SEQNC(m)` | CODE 22, `0o3621`, READ.SR `SEQCOD` | sequence `%` messages: `contents` → a copy of the sequence (SEQCNT/SEQCT allocates via SVALOC/SSCAN); `next` → step the pointer, return the next element as an integer (nil at the end, SQNXS); `_` (SEQLA) → store a byte at the pointer (growing the string ×3/2 via GROW), copy a string argument char by char (SEQLA1/SMF), store vector words (VSEQ); else out to EVAL |
| `FOR1(m)` | CODE 24, `0o3124`, CODE2.SR `FOR1C` | `FOR` loop with induction variable: frame args `(var, start, stop, step, body)`; val ← start − step; loop val += step, store in `GLOB[var]`, stop when the normalised val passes stop, else run the body (`EVTK`) |
| `RDSCAN(m)` | CODE 14, `0o3271`, READ.SR `RDSCC` | read a token by class mask: `FECH` the `:mask`; keep chars while `mask & CTYP[char] != 0` (mask 0 → one char), stop at the first non-matching char (not consumed), return the string. On a `Msg` (inside EVAL) it scans the raw text at the current token's offset and advances `Msg.pos`, keeping the remainder of a partially scanned token; outside EVAL it reads `m.src` from `m.pos` |

`CTYP` was recovered from the image: it is the 256-byte string in VMEM at `0o36456`
(`MEMBITS` cell `0o70` = `0o30342`, so `mem[0o30342 + 0o36456]`…), read by `GTB` with a
one-byte swap. The classes are bit masks: `0` = `'`, `1` = other, `3` = digits (bit 2),
`5` = letters (bit 4), `9` = space/tab/CR (bit 8); mask 2 reads digits, mask 4 letters,
mask 3 digits plus other (`3+4` whole). The three `RDSCC` calls in the `3+4` do-it burst
collect `'3'`, `'+'`, `'4'`.

All 17 handlers the `3+4` burst reaches are implemented (check 27).

## Not yet transliterated

1 of the 56 CODE slots is still a stub: `SPLOT`(43) — its CODE cell is zero in this
build (the routine is not linked), so there is nothing to transliterate; the slot
keeps raising `NotImplementedError`. `docs/img/handler-status.svg` shows the current
state (55 slots implemented via 47 functions — `X1` covers the 9 unlinked slots —
and 1 stub).

## Keyboard wait loop and do-it

Also implemented in the model, with the same names as the routines:

| function | Nova | behaviour |
|---|---|---|
| `put_kb(m, ch)` | emulator `put_kb` (`nova_emulator.py:375`) | write the char at PW, bump PW mod `0o100` (KBQ = `0o26136`, PR `0o26133`, PW `0o26134`, both start `0o60`) |
| `KBCKC(m)` | ALTINIT.SR `0o25772` | queue empty (PR = PW) → `None`; else return KBQ[PR] and advance PR |
| `TTGETC(m)` | ALTINIT.SR `0o26037` | the wait loop `0o26040`–`0o26045`; in the model an empty queue = the CPU idling in this loop |
| `KYBD(m)` | CODE 20, `0o2743`, CODE2.SR `KYBDC` | VALUE=0 waits (`TTGETC`), VALUE=1 tests (`KBCKC`, false → `FALS`); the character is interned by `INRET` and returned |
| `press(m, ch)` | model loop with display | one key: `put_kb` + `keyboard_loop`, line bookkeeping on do-it (`m.lines`, `m.cur`), then `m.display.compose(m.lines, m.cur)`; `ST72Error` → `m.display.open_error_frame(err, content)` (no error line), idle state |
| `compose_screen(m)` | compatibility wrapper | `m.display.compose(m.lines, m.cur)` (see `Display.compose`) |
| `Display.compose(lines, cur)` | the image screen layout | fills the display framebuffer: box border, then the scrollable text window (12 slots of 14 rows from y=514, slot 0 initially the banner from `st72_font.BANNER`; `[banner] + lines + input` longer than 12 scrolls the oldest entry off the top), 14-row lines (prompt box at x=16, chars from x=32, do-it bar, results from x=16 with negative-number `draw_out_text`), glyphs via `CONVERT`; if an error frame is open draws it via `_draw_error_frame` |
| `Display._draw_error_frame(y_input, cur)` | measured error frame | clears x=62..481 rows y-2..y+141, 2-px border, error text at (64, y_input), `vector:` at (64, y+14), 16x9 cursor arrow at x=118, message content at x=134; frame body lines (prompt box x=64, input text x=80, result x=64) from y+28, 8 slots; `error_frame()["lines"]` continues across do-its |
| `DSPCH(m, echo=False)` | CODE 51, `0o15532`, DSPCH.SR | displays AC0; a digit goes through the same `+` branch (`48 + digit`); other numbers in decimal with `-` for negatives (image results: `7*7` → `49`, `65` → `65`, `48+7` → `55`, `1-20` → `-19`); `echo=True` is the typed-character echo path (`'A'` shows `A`); the text is appended to `m.out` and drawn through `Display.draw_text` at the output cursor (`Display.cursor()`, default result line x=16, row 543) |
| `Display.convert(code, x, y)` / `CONVERT(m, code, x, y)` | DSPCH.SR 0o15532 → 0o7110 → 0o15542; glyph table VMEM 0o41224 | blit the image glyph (`st72_font.FONT[code]`) into the framebuffer at pixel (x, y): row r, bit k (MSB leftmost) → pixel (x+k, y+r); `Display.draw_text` advances x by the glyph width; the module-level `CONVERT(m, ...)` is the compatibility wrapper |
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

## pygame front-end

`tools/st72_pygame.py` uses pygame the same way `nova_emulator.py`'s `AltoDisplay` does:
a 512x684 window backed by the Alto display bitmap layout (32 16-bit words per scan
line, bit 15 of a word = leftmost pixel, dirty-word repaint), but nothing is emulated —
keys go into the model's keyboard queue (`put_kb`) and the model's own handlers produce
the text. The screen layout is the one the real image draws (checked against the
emulator, see `tools/display_parity.py`):

- rows 512-513: box top border; rows 514-526: banner `Welcome to SMALLTALK [May 30]`
  — both are image framebuffer rows (`tools/st72_font.BANNER`, extracted from
  `bkupmem.js` at `0o124200`); box sides at cols 14-15 / 496-497, bottom rows 682-683
- one 14-row line per line of text starting at row 528: an input line has the 16-px
  prompt box glyph at x=16 (words `0o7740, 0o17760, ...` observed on the booted
  screen) and characters from x=32, each advancing by its glyph width (8 px); a result
  line (after do-it) is drawn from x=16 on the next line; the do-it echo is the 3-px
  bar after the last character (rows base+1..8, base+10..12)
- `ModelDisplay.press(ch)` runs `put_kb` + `keyboard_loop`, then mirrors the model's
  echo: characters build the input line, `\` closes it with the bar, the model's new
  `out` text becomes the result line, and a fresh input line follows. A line the model
  rejects (`ST72Error`) is shown as an `error: ...` output line instead of crashing;
  the model is reset to the idle loop.
- keys: printable chars → `put_kb(ord(ch))`; `\` or Return → 10 (do-it); F5 → reset;
  ESC → quit
- `python3 tools/st72_pygame.py` opens the window; `--verify` runs a headless session
  (6/6 checks: bitmap geometry, `3+4\` → out `3+47` with `last_result == 7`, screen
  words equal to the emulator-observed layout — prompt `0o7740` at row 528 word 1,
  `'3'` `0o17400` at row 529 word 2, `'4'`+bar `0o1070` at row 529 word 3, result `'7'`
  `0o37400` at row 543 word 1, new prompt at row 556 — error line, reset, and window
  repaint on Expose / periodic refresh)
- X11 without a window manager (Termux:X11 on Android) does not keep window contents:
  when the Android keyboard overlay hides the window and goes away the X server sends
  Expose and expects the client to redraw. `handle_events()` full-repaints on any
  expose-like event (`WINDOWEXPOSED`/`SHOWN`/`RESTORED`/`FOCUSGAINED`/`MOVED`) and
  also forces a full repaint every 2 s as a safety net; `run()` flips once right after
  the first render so the boot screen appears before any key
- `python3 tools/display_parity.py` → 0 differing words: the whole 512x684 bitmap is
  word-for-word identical to nova_emulator's framebuffer after typing `3+4` + do-it
- `docs/img/pygame_3plus4.png` — the window content for `3+4\` (same picture as
  `typed-3plus4.png`)

The font is extracted from the image (`tools/extract_font.py` → `tools/st72_font.py`,
94 glyphs for ASCII 32..126 plus the 16 banner rows; `` ` `` is skipped — the image's
offset table does not hold a glyph block for that code): the display routine at
`0o13720` looks a char up through the offset table at VMEM `0o41224` (`TBL + c +
offset + 1` → descriptor with `hd`/`xh`, block `[desc?, xh rows, width word]`, width =
word >> 1). The `'3'` glyph rows equal the ones in `GLYPH_RENDER.md`; `--verify` 4/4.

## Diagrams

Generated by `tools/diagrams_handlers.py` (reads `code_table.json`, `IMPLEMENTED`, the
live `3+4\` trace and `st72_font.py` at generation time):

- `docs/img/handlers-loop.svg` — `put_kb` → `keyboard_loop()` → `KYBD` / echo `DSPCH` /
  do-it `doit()` → back to `KYBD`, the `dispatch(code, m)` table and `Interp` state.
- `docs/img/num1-dispatch.svg` — `NUM1` with `TAB1`, `X8`, the 16-entry jump table and
  the results verified against the image.
- `docs/img/handler-status.svg` — the 56 CODE slots, implemented vs stub.
- `docs/img/screen-and-trace.svg` — key → model `press()`/`Display.compose()` → dirty-word blit →
  Termux:X11, and the screen layout with the `display_parity.py` proof.
- `docs/img/keyboard-wait-doit.svg` — the keyboard queue, the image's `KBCKC`/`TTGETC`
  wait loop, the model's `keyboard_loop()`, and the do-it path for `3+4\`.
- `docs/img/keyboard-echo.svg` — one ordinary key (`r != 10`): queue pop, `m.buf`/`m.cur`,
  `DSPCH(echo=True)` → glyph, `Display.compose` → framebuffer, loop.

## Verify gate

`python3 tools/st72_handlers.py --verify` → 99/99:

The checks themselves live in `tools/st72_checks.py` (`run_all()`), extracted from the CLI
module in Phase 1 of `docs/PLAN_model_architecture.md`; Phase 3 then moved the model into
`tools/st72/` (`constants.py`, `model.py`, `display.py`) and left `tools/st72_handlers.py`
as the re-export facade and `--verify` CLI. `python3 -m pytest tests/ -q` runs the same
code (one pytest case per check plus a count and verdict case) and is not needed by
`--verify`: 117 passed at the Phase 6 tree (101 checks + 3 façade-identity + 3
display-ordering + 10 typed-record tests). The pinned lint/type gates stay clean over
`tools/st72/*.py`, `tools/st72_handlers.py` and `tools/st72_checks.py` (ruff 0, mypy 0;
strict flags on the three core modules via `mypy.ini`), with no check text or outcome
changed. `python3 tools/quality.py --verify` runs all of it plus the pygame, parity,
recovery, SVG, architecture and manifest gates: GREEN 11/11.

Items 98 and 99 are **source-based model checks, not image-parity checks**: no framebuffer
comparison can confirm them (`docs/NEGATIVES.md`: the allocator overflow table and exact
DSPCH scan conversion were never measured). Image parity is what `tools/eval_parity.py`
and `tools/display_parity.py` measure.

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
11. `NULL` returns FALS for a nil ARG0 and the value otherwise
12. `DONE1` unwinds to the repeat mark and leaves with ARG0 = 42
13. `AGAIN` unwinds to the repeat frame and signals the loop
14. `RPT1` loops the body with AGAIN and leaves on DONE1 with the value (3 passes, 30)
15. `EMPT1` returns INST on a void message and falls out to EVAL otherwise
16. `EVAL('x _ 3+4')` assigns `GLOB[x] = 7` through `ATOM1` + `NUM1`
17. `ATOM1` `=` returns the value when equal, FALS otherwise
18. `MAT1` matches the next token and returns FALS otherwise
19. `FET1` fetches a name from GLOB (with and without the no-eval `#`)
20. `STRVE` length, subscript load and byte store
21. `STRVE` returns the string (INST) on a void message
22. `ISNEW` allocates once and returns FALS when the instance exists
23. `APRET` fetches `3+4 = 7` and unwinds the frames to the global frame
24. `FPCOD`: load, `+`, comparison → FALS, IPART, FPART
25. `SEQNC`: `% next` walks the string, `% contents` returns it, nil at the end
26. `FOR1` loops the induction variable with step +1 and −1
27. all 17 handlers of the `3+4` burst are implemented
28. `RDSCAN` reads a digit run, a letter run, one char for mask 0, digits+ops for mask 3
29. comparisons `= # < <= > >=`: self (left value) on true, FALS (−1) on false
30. `mod`: `7 mod 3 = 1`, `9 mod 4 = 1`, `-7 mod 3 = 2`, `mod 0` raises
31. logical ops: `&/` shift (left and right), `&+` or, `&*` and, `&-` xor
32. `&` followed by a bad token is the `CHOKE` error
33. `QUOT1` takes the next token as the value
34. `PEEKR` returns the next token without consuming it (pointer unchanged)
35. `QFET` consumes and returns the next token, NIL (`None`) at the end
36. `PUT1` stores ARG2 under ARG1 in the ARG0 table
37. `GET1` returns the entry, NIL when absent or ARG0 is not a table
38. `DSPCH` numbers in decimal: `7*7`→49, `65`→65, `48+7`→55, `1-20`→−19 (image-decoded)
39. echo of a typed key shows the character; result `65` shows `65`
40. `MEM1` reads `core[ARG0]` and interning it; an unset word reads 0
41. `MEM1` `_ value` stores the value at `core[ARG0]` (number or GLOB name)
42. `APLY1` sets MESS to ARG1 and the receiver as value; NIL → apply to list
43. `LEECH` reads list/dict subscripts, stores on `_ value`, errors on missing `]`
44. `EQ1` returns equal operands via `ERET`, `FALS` (−1) when different
45. `READ1` reads a typed list from the queue with nested sublists
46. `TO1` builds the template table: act/ins/cls sections, offsets, `@SIZE`
47. `XEQ` executes Nova ALU words (ADD, SUB, NEG) and sets the skip flags
48. `STOP` halts the model and returns the current value
49. `USERL` prints the value + newline and reads the typed list into ARG0
50. `FILIN` opens a file (`m.file_in`, `tget=FGET`), else "filin choked!"
51. `STCLR` fills (black) / clears, `STCMP` complements, clipped to the display
52. `STBLT` moves pixels (overlay), `STBCL` clears the source outside the destination
53. `CONVERT` blits the image glyph rows into `m.screen` at (x, y)
54. `DSPCH` draws its text into `m.screen` with `CONVERT` and advances `x`
55. `SSCOD` find first/last byte and non-byte, fill, copy both ways
56. the model composes its own screen (`press`: 3+4 + do-it → image layout)
57. `X1` raises INVALID CODE ESCAPE for the unlinked CODE slots
58. `VFLUSH` (`FLUSHC` dummy) leaves the value untouched
59. `JUNTA` clears the model display (`m.screen` all zero)
60. `XPAND` clamps `DHITE` at `MINHT=56` and reduces by the arg
61. `MOUSE`: buttons active-low AND arg, X/Y for 8/9, MERR for bad arg
62. `TURTL` `go`/`turn`/`goto` draw into `m.screen`; pen up only moves
63. `ONEWAY`/`TWOWAY` return post code 0 (no Ethernet device in the model)
64. `FCODE` 1/2/3/15/23/24: enter, lookup, lkent, rename, delete, exists
65. `FCODE` 4-7/10-14/18: SETWB/PUTW/GETW/FEOF/REWIND/RELSET/SETEOF/FSHORT
66. `FCODE` 21/22 FRSEQ/FWSEQ copy words between `m.mem` and the file
67. `FCODE` 8/9 FSAVM/FLODM save and reload `m.mem`; 20 FPAGE still raises
68. `FCODE` 16/17 PUTS/GETS move char words to and from str/list
69. `XEQ` memory refs: LDA/STA/ISZ/DSZ with wrap skip, PC-rel and `@`
70. `XEQ` control/specials: JMP, JSR, JSRII, MUL, DIV, CYCLE
71. `XEQ` BLT/BLKS/EIR/CONVERT work; unknown I/O raises `ST72Error`
72. EVAL FMODE/BIND: `:x + 2` → 7 and `:x` → 5
73. EVAL `:"tok` quotes the token; `:#name` looks up without eval
74. EVAL `!` (FARET) fetches the next token and returns it
75. EVAL `%` MACH: peek match, ?-clause resume, false, ? resume
76. EVAL `?` (CONDS) splices the list into the message stream
77. EVAL TORI/ACTIV runs `Template` and `@DO` bodies; `@CODE` dispatches
78. RDSCAN reads the Msg text: letters mask, remainder token kept
79. `RDSCAN` digits mask; EVAL `@CODE 14` scans a token then continues
80. FALS displays `EMPTY`; `doit` runs EVAL (`x _ 5` binds `GLOB[x]` = 5)
81. `TURTL` FRM frame clips the line at xmax
82. atoms are interned (`Atom`) and `ATOM1` `chars` returns the PNAME
83. `STRVE` STV4 makes a new NIL vector; vector `[` load/store work
84. `STRVE` list eval runs the body tokens; `.` resets the value
85. `EMPT1` operators: `or` returns the evaluated argument, `?` RSELF
86. `SEQNC` `% _` stores a byte (growing the string), copies a string argument, stores vector words
87. GLOB is keyed by the interned `Atom` object
88. list eval handles nested sublists recursively
89. STV4 creates a string for the string class, a vector otherwise
90. SEQNC `% contents` returns a fresh copy of a vector
91. typed `#` is not the NUM25A operator in the image: EVAL skips it, NUM1 returns the number
92. negative output draws the image's 7-px bar and puts digits at x+10
93. MOUSE DCB tab adjust handles the negative-tab MOVR branch
94. scroll window: banner scrolls away, oldest visible line at y=514
95. error frame draws the measured border, title line, cursor arrow and inner prompt
96. error frame continues: next input/result append inside the frame
97. FLOAT literals/ops/ipart/fpart with the image's 9-digit display
98. MKINSC lays out word 0 = class pointer, words 1.. nil; size 0 rejected — *source-based model check, not image parity*
99. DSPCH modes 1-8: SHOW/SCROL/CLEARS and FCLER/WCLER replies; FDTOK/FDCHR/FDWRD return the four-word vector — *source-based model check, not image parity*

These 99 lines quote the check descriptions verbatim: the manifest IDs are slugs of those
strings, so they are frozen. A few still say `m.screen` from the pre-Phase-4 wording
(checks 53/54/59/62) and stay that way on purpose; the display now owns the framebuffer,
and the checks read it through `Display` queries.
