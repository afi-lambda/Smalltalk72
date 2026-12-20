# Smalltalk-72 Nova sources — architecture and "implemented where" map

`README.md` indexes all documentation and generated artifacts. This file is the
interpretation of the source tree; sections 1–12 read `interpreter/*.SR`, and
section 13 is the contract for the Python model (`tools/st72/`).

Four generated source/image diagrams (by `tools/diagrams.py`):
[`img/memory-map.svg`](img/memory-map.svg) (VMEM, activation record, MODE, macros),
[`img/eval-loop.svg`](img/eval-loop.svg) (token stream → EVAL → CODE table → handler),
[`img/modules.svg`](img/modules.svg) (module stack and in-degree counts), and
[`img/coverage.svg`](img/coverage.svg) (the four builds, linkable vs missing).

![VMEM layout and activation record](img/memory-map.svg)

Where a claim is inference it says so. Model plan/history: `PLAN_model_architecture.md`.

---

## 1. What this tree is

69 files, 22,438 lines, from `github.com/pablomarx/Smalltalk72` (HEAD `a1efa79`). It is
not one program. It is four builds plus strays:

| Group | Files | Lines | Assembles against | State |
|---|---:|---:|---|---|
| `core-1972` | 23 | 8,652 | `SMALL.SYMS`, `SMALL.PARMS`, `SMALL.OPS` | **complete symbol tables present** |
| `display-editor` | 22 | 3,951 | `SMDISP.SYMS` | table **missing** — cannot reassemble |
| `animation-1975` | 18 | 7,516 | `ANIM.OPS/SYMS/PARMS`, `ASMALL.PARMS`, `PAGE1.PARMS` | tables **missing** |
| `files-disk` | 6 | 2,319 | `SMFILES.OPS/SYMS` | tables **missing** |

Two files are not Nova assembly at all: `CRANK.SR` is BCPL (`let CRANK() be [...]`) and
`luserSyms.sr` is a BCPL `manifest[...]` of Smalltalk user globals. `SMALL.SYMS` names
four files that are **not in the tree** — `DISPLAY.SR`, `FILES.SR`, `FONT.SR`,
`SPLINE.SR` — and CODE 43 (`SPLOT`) has no definer as a result. `ALLOC.SR` includes
`MICRO.PARMS`, `ALTINIT.SR`/`TURTL.SR`/`PAGE1.SR` include `PAGE1.PARMS`: also missing.

Consequence worth stating before any porting work: **only the 1972 core is close to
assemblable — 19 of its 23 files resolve every include.** The other four need missing
tables too (`ALLOC` → `MICRO.PARMS`; `ALTINIT`, `PAGE1`, `TURTL` → `PAGE1.PARMS`). The
display editor, the disk file system, and the 1975 animation overlay are readable but not
linkable at all. Full accounting: [`MISSING.md`](MISSING.md).

---

## 2. Reading order

1. `SMALL.OPS` (28 lines) — the activation-record field offsets and the three VMEM access
   macros. Everything else is written in terms of these.
2. `SMALL.PARMS` (66 lines) — VMEM geometry, class addresses, and the token hashes the
   assembler hard-codes (`QPER` for `.`, `QCOLN` for `:`, `QCODE` for `CODE`, …).
3. `PAGE0.SR` (66 lines) — the zero-page state block: `SELF`, `VALUE`, memory bound
   pointers, the class table, display control block.
4. `EVAL.SR` (398 lines) — the eval/apply loop.
5. `COMM.SR` (96 lines) — the CODE dispatch table and the `LOCS` block. The densest
   96 lines in the tree.
6. Then `CODE.SR` → `FUNCS.SR` → `MEM.SR` → `READ.SR`, and finally `CRUTCH.SR` (boot).

---

## 3. The machine underneath

Data General **Nova**, 16-bit, 32K words. Numbers in the sources are **octal** by default
with explicit `.RDX 10` switches (e.g. `SMALL.PARMS` around `DWIDE=32`, display geometry
in decimal, then `.RDX 8` back). Assembly sections used here:

- `.ZREL` — zero-page, direct-address, non-relocatable (state and pointers)
- `.SREL` — relocatable, self-relative
- `.NREL` — non-relocatable, size/offset constants (`SIZEC: LASTOFCODE-.`)
- `.BLK` — reservation (`LAST.SR: .BLK MSIZE ;RESIDENT VMEM BEGINS`)

A recurring comment in `CODE.SR`, `CODE2.SR`, `FUNCS.SR` states the discipline:
*"ALL STATICS IN THIS MODULE MUST BE REFERRED TO IN PAGE1.SR, SO THAT THEY CAN BE
RELOCATED WHEN [THE MODULE] GETS MOVED"*. Smalltalk VMEM needs contiguous high memory,
so these modules get physically moved; `PAGE1.SR` is the table that makes that possible.
That constraint is why the file split is not aesthetic — it is load-bearing.

---

## 4. Memory model

`SMALL.PARMS`:

```
NATMS= 4000        ; NUMBER OF ATOMS (MUST BE POWER OF TWO)   -> 2048 decimal
MSAVE= NATMS       ; SAVE AREA
FREE=  MSAVE+4     ; FREE LIST HEADER
TOPLEV= MSAVE+10   ; TOP-LEVEL TABLE (USER)
SINTB= TOPLEV+2    ; SMALL INTEGER TABLE BASE
SINT1= -200        ; SMALLEST SMALL INT
MXNUM= SINTB+1001  ; HIGHEST ADDR OF SMALL INTS
```

So the front of VMEM is: atoms, then save area, free list, top-level table, and a fixed
table of small integers at fixed addresses. `EVAL.SR` recognises atoms and small integers
**by address**, not by tag (`.SIB: SINTB`, `.MXNUM: MXNUM`, with the comment "ATOMS AND
SML INTS RECOGNIZED BY ADDR") — a fast path that a Python port must reproduce as an
address-range test, not an `isinstance` check.

Objects are reference-counted: `PAGE0.SR` defines `RCMSK: 177770` ("MASK TO KILL REF CT"),
i.e. two low bits of a pointer/header carry the count. `ALLOC.SR` exports `.REFD`, `.REFI`,
`.LALO`, `.LAL4`, `OVINIT` — decrement/increment and the low/high allocators.

Class block addresses are literals in `PAGE0.SR` (`MASTER 5210`, `NCLAS 5260`, `LSCLA
5350`, `ATCLS 5430`, `SCLAS 5470`, `ARCLS 5540`, `FPCLAS 5610`, `EMPTY 5126` — octal).
They are fixed, so the class table *is* the memory map.

Display geometry lives in `SMALL.PARMS`: 32 words per line (`DWIDE`), 684 scan lines
(`DHITE`), 512 bits wide — matching the 512×684 Alto bitmap the Python emulator renders.

---

## 5. The activation record — the central data structure

`SMALL.OPS` defines the whole ABI in 28 lines:

```
CLAS=0  PC=1  MODE=2  MESS=3  GLOB=4  RETN=5  INST=6  ARG0=7
LDAF = LDA 0,@50    ; load AC0 from an activation field
STAF = STA 0,@50    ; store AC0 into one
LOAD = JSR @65      ; AC0 <- VMEM[AC1]
DLOAD= JSR @66      ; AC0,AC1 <- VMEM[AC1]
STOR = JSR @67      ; VMEM[AC1] <- AC0
```

Eight fields per activation, in this order, and *all* code addresses them through these
offsets. `MODE` is the discipline: **2 = eval, 3 = apply, >3 = Nova return** (comment in
`EVAL.SR` around the dispatch: `//MODE=2, EVAL`, `//MODE=3, APPLY`, `//MODE>3, NOVA
RETURN`). `MESS` is the message stream position — the ST-72 evaluator consumes a token
stream per activation rather than an expression tree. `GLOB` is the global table pointer
for name lookup; `RETN` the caller; `INST` the instance the message is being applied to.

The VMEM access macros are not inlined code: they are `JSR @65/66/67` — indirect calls
into `MEM.SR`, whose page-0 slots are `.LOAD`, `.DLOAD`, `.STOR`. That indirection is
what lets the interpreter, the display, and paging share one address space.

---

## 6. The evaluator

`EVAL.SR` is 398 lines and exports eight symbols: the entry points `.ARET`, `.EVAL`,
`.ERET`, `.FECH`, the state pointers `MESSX`, `GLOBX`, and the token/field helpers
`EVTKS`, `EFINDS`. The loop structure, from its own section comments:

```
/* EVALUATOR LOOP */
  SET UP DISPATCH ADDR
  MODE=2  EVAL
  MODE=3  APPLY
  MODE>3  NOVA RETURN
/* EVAL MODE */
  TEST FOR "."      (self / fetch)
  TEST FOR "@CODE"  (code escape)
  TEST FOR ":"      (bind)
  TEST FOR "%"      (match)
  TEST FOR "!"      (store)
  TEST FOR NIL      (fall-through return)
/* RETURN */        return this process; if RETN is NIL, stop
/* LOOK UP TOKEN IN GLOBX */   branch if not atomic; test "?"; test quote
/* APPLY (RE-RUN) MODE */      template or instance?
/* RUN A NEW ACTIVATION */     create activation, SELF <- *
```

Two debug hooks are wired into the loop itself: `JSRII .-2` enables tracing and
`JSRII .-1` triggers a keyboard interrupt (comment at the top of the loop). Any faithful
port needs those two behaviours or the system is undebuggable.

![Evaluator and CODE dispatch](img/eval-loop.svg)

Naming convention that carries meaning across the tree: `<NAME>` is the zero-page
external, `<NAME>C` is the code label (`EQ1: EQ1C`), `F<NAME>` is related plumbing.
`st72_prims.py` in the Python port follows it (`Mirrors EQ1C in CODE.SR`), which is what
makes the mechanical cross-map in `CODE_TABLE.md` possible.

---

## 7. Primitive dispatch — the CODE table

`COMM.SR` holds the one table that answers "what is implemented where" for primitives:

```
CODESC: JSR @.APC        ; step PC
        JSR @.IVAL       ; get CODE number
        LDA 1,CMAX ; SLEU 0,1 ; JMP X1C   ; out of range -> "INVALID CODE ESCAPE."
        ADD 0,3          ; index into table
        LDA 3,CODE0-SET3,3
        JMP @0,3         ; dispatch
CODE0:  X1 ;CODE 0   RPT1 ;CODE 1   READ1 ;CODE 2   STRVE ;CODE 3   NUM1 ;CODE 4 ...
```

56 entries, CODE 0–55. The full resolved table (handler → defining file → Python mirror)
is in `CODE_TABLE.md`. Shape of it:

- **CODE.SR** owns the language primitives — 1 `RPT1`, 4 `NUM1`, 5 `ISNEW`, 6 `AGAIN`,
  9 `QUOT1`, 11 `EMPT1`, 12 `PUT1`, 13 `APRET`, 15 `EQ1`, 17 `MAT1`, 18 `FET1`, 19 `TO1`,
  25 `DONE1`, 26 `MEM1`, 28 `GET1`, 29 `ATOM1`, 36 `QFET`, 37 `NULL`, 39 `PEEKR`.
- **CODE2.SR** owns the later/larger ones — 3 `STRVE`, 10 `APLY1`, 20 `KYBD`, 24 `FOR1`,
  27 `LEECH`, 30 `XEQ`.
- **CRUTCH.SR** owns boot I/O until Smalltalk takes over — 2 `READ1`, 7 `USERL`, 8 `STOP`,
  16 `FILIN`.
- **READ.SR** — 14 `RDSCAN`, 22 `SEQNC`. **SSCAN.SR** — 40 `SSCOD` (substring package).
- **TURTL.SR** — 21; **FLOAT/FPCLAS** — 42 `FPCOD`; **SSCAN/BLAST/ALTINIT** — 31–35, 38
  are hardware (`JUNTA`, `VFLUSH`, `ONEWAY`/`TWOWAY` ethernet, `MOUSE`, `XPAND`).
- **SMFCODE.SR** — 50 `FCODE` (file system), **DSPCH/CLEAR/BLKMV** — 51–55 display/editor.
- **X1** (`COMM.SR`) fills unused numbers 0, 23, 41, 44–49 with the error stub.

`COMM.SR` also defines `LOCS`, the pointer block the rest of the system reads:

```
LOCS: 0 ;unused
      0 ;unused
      MEMBITS    ;ORIGIN OF VMEM
      XYBITS     ;ORIGIN OF DISPLAY BITS (MAY BE +1)
      MEMSIZE    ;SIZE OF ORIGINAL VMEM
      CODE0S     ;LOC OF CODE0 ESCAPE
      STAT60     ;LOC OF 60HZ STATISTICS
```

That is the hardware/software contract in seven words: where the object memory starts,
where the bitmap starts, how big the memory was before expansion, where the CODE table
lives, and where the clock counters live.

---

## 8. Support libraries

| File | Role | Key exports |
|---|---|---|
| `MEM.SR` | VMEM paging/access: virtual↔core (`VM2CR`, `CR2VM`), field get/put, activation fetch/step (`AXPC`, `XPK`), small-int decode (`LSI`, `SRLSI`), memcpy (`MOVE`, `LNST`, `SNST`) | 39 symbols — **the most depended-on file in the tree (39 dependents)** |
| `FUNCS.SR` | value plumbing: `.IVAL`/`.SVAL` set the interpreter's VALUE, `.SVLI`, `.SRET`, `.PUT`/`.GETT`, `.FIND` (global lookup), `.INTN`, `.ISIT`, `.INDX`; `GADDR`, `CACTS`, error reporting (`NERR`, `NQERR`) | 20 symbols |
| `ALLOC.SR` | reference counting and allocation (`.REFD`, `.REFI`, `.LALO`, `.LAL4`), `OVINIT` overflow init | 5 |
| `PAGE1.SR` | relocation support so `CODE.SR`/`FUNCS.SR` can be moved when VMEM expands; the size constants (`MEM 0421 _ 010400 TO ENABLE SWAT KEY`) | `NEWPG1` |
| `SSCAN.SR` | the "strector" (string-or-vector) package — create/init/search/copy substrings, argument gathering (`.GARG`) | 11; the target of `substr` in ALLDEFS |
| `READ.SR` | tokenizer/scanner feeding `MESS`: `RDSCAN`, `MKATOM` (intern atom), `SEQNC` (sequence), `SVALO`, `SQNX`, `SSTB`, `ARGS`, `ISTRG` | 9 |
| `SCAN.SR`, `OPEN.SR`, `DSPCH.SR`, `FNDMS.SR`, `CLEAR.SR`, `BLKMV.SR`, `SCROL.SR`, `LNOUT.SR`, `PSTRG.SR`, `SETXY.SR`, `GTINS.SR`, `INSEC.SR`, `CLREM.SR`, `CLRWF.SR`, `CKPAR.SR`, `CKSTF.SR`, `DOMOD.SR`, `MAZUR.SR`, `NEWLN.SR`, `BKSPC.SR`, `SETUP.SR`, `UPDAT.SR` | the display editor: scan conversion, font width (`OPEN` — proportional font width lookup), block moves, scrolling, line output, caret/selection, justification | 0 externally — they communicate through `SMDISP.SYMS` (missing) |
| `FLOAT.SR` | BCPL floating point, "R. Sproull 6/73" — 10 accumulators, `FLD/FST/FAD/FSB/FML/FDV/FCM/FNG/FSN` | 11 |
| `FPCLAS.SR` | the floating-point *class*, wiring float ops into the object system (CODE 42) | `FPCOD` |
| `TURTL.SR` | turtle graphics on the bitmap (CODE 21) | `TURTL`, `DPLOT` |
| `ALTINIT.SR` | Alto hardware start: `.MUL`/`.DIV`, `JUNTA` (VMEM jump/expand), keyboard (`KBCK`, `KBINT`), `MOUSE`, `PARITY`, 50/60 Hz (`I50HZ`/`I60HZ`), `VFLUSH`, `XPAND`, `PRTON`, `TTG1` | 14 |
| `CRUTCH.SR` | bootstrap I/O + read-eval-print until Smalltalk takes over — `SMALLTALK`, `READ1`, `FILIN`, `STOP`, `TRACE`, `USERL`, `PRIN1` | 11 |
| `SMDSK/SMFILES/SMFCODE/SMFSET/SMLOOK/SMALLOC` | disk file system (CODE 50) | 0 externally (own table) |
| `GCHAR.SR` | typewriter-keyboard → character translation tables | `GCHAR` |
| `BLAST.SR` | Ethernet packet blast ("john shoch, august 20, 1974") — `ONEWAY`/`TWOWAY`, CODE 33/34 | 2 |
| `UPDATETIMER.SR` | "O.S. code for updating timers, P. Deutsch 31-DEC-74" | 1 |
| `FIRST.SR`, `LAST.SR` | link-order sentinels around the resident image (`FIRST` ensures page-0 addresses, `LAST` reserves VMEM with `.BLK MSIZE`) | 1 |

`CRUTCH.SR` documents its own disappearance at the top: *"AFTER JUNTA HAS BEEN EXECUTED,
THIS ROUTINE WILL SELF-DESTRUCT / I.E. SMALLTALK WILL HANDLE I/O AND WILL EXPAND VMEM OVER
THIS CODE"*. Boot order is therefore: `FIRST` → CRUTCH (minimal I/O, `READ1`) → `JUNTA` →
VMEM expanded over CRUTCH → CODE table live → Smalltalk reads `ALLDEFS` from disk/paper
tape → `LAST` terminates the image.

---

## 9. Dependency shape

Derived from symbol use (`DEPENDENCIES.md`), not from include lines:

```
MEM (39 dependents)  <- every module: VMEM access is the floor
  PAGE0 (32)         <- every module: SELF/VALUE/class addresses
    FUNCS (28)       <- EVAL, CODE, CODE2, READ, SSCAN, TURTL, FPCLAS
      EVAL (25)      <- EVAL is called back into by every primitive
        CODE (10) / CODE2 (8)   <- primitive bodies
        CRUTCH (16)             <- boot + CODE table consumer
        SSCAN (14)              <- string/vector args
        READ (7) / DISPLAY (9, missing)
```

![Module layering](img/modules.svg)

Two structural facts fall out:

- **Everything depends on MEM and PAGE0.** Any port has to get VMEM access and the
  zero-page state right first, or nothing above can be faithful.
- **EVAL is bidirectional.** Primitives call back into `.EVAL`/`.ERET` (`.FALS`
  = `RFALSE` in `CODE.SR` jumps into EVAL), so the eval loop and the primitives cannot be
  implemented as separate layers with a clean interface — the Python ports all discovered
  this (`_eret`/`_aret`/`_eval_loop` re-entry, and the redo/reread recursion guards).

---

## 10. What is implemented where — Nova → Python

The assembly-faithful Python model on this branch is `tools/st72/` (section 13).
The table below compares the other Python ports for reference.

| Nova source | Python `~/smalltalk72-python-nova-interp` | Note |
|---|---|---|
| `EVAL.SR` (eval/apply, `.EVAL`/`.ERET`/`.ARET`/`.FECH`) | `st72.py` — `_eval_loop`, `_eret`, `_aret`, `_fech` | translation is line-for-line; `EL1`/`EMODE`/`AMODE` comments are quoted in the code |
| `FUNCS.SR` (`.IVAL`, `.SVAL`, `.SVLI`, `.PUT`, `.GETT`, `.FIND`) | `st72.py` — `_ival`, `_sval`, `_svli`, `_put`, `_gett`, `_find` | |
| `MEM.SR` (VMEM, `VM2CR`, `AXPC`, `LSI`) | `st72.py` — `VMem`, `_apc`, `_peek`, `_next` | flat 32K-word address space, not paged |
| `CODE.SR` (CODE 1,4,5,6,9,11,12,13,15,17,18,19,25,26,28,29,36,37,39) | `st72_prims.py` — `prim_*` (docstrings say "Mirrors <NAME>C in CODE.SR") | see `CODE_TABLE.md` "Python" column |
| `CODE2.SR` (3,10,20,24,27,30) | **not ported.** The names (`STRVE`, `APLY1`, `KBCK`, `FOR1`, `LEECH`, `XEQ`) appear only in the ALLDEFS loader's skip set, `st72_bootstrap.py:8` | the 1972 control structures `for`/`done`/`repeat` are reimplemented in Python instead |
| `READ.SR` (tokenizer) | `st72_reader.py` — `Reader` | token stream semantics preserved |
| `COMM.SR` (CODE table + `LOCS`) | implicit — Python dispatches on an int code | the table itself is only documentation here |
| `SSCAN.SR` (`substr`) | **not ported** — `substr` is skipped by the loader (`st72_bootstrap.py:8`) | implemented in `smalltalk72-python-arec-interpreter/st72.py` and the full-ALLDEFS `smalltalk72-python-interp` |
| display editor (22 files), `TURTL.SR`, `GCHAR.SR`, `FONT.SR` | not ported | arec-interp has a turtle display plugin |
| `FLOAT.SR`/`FPCLAS.SR` | not ported | |
| `ALTINIT.SR`, `BLAST.SR`, disk file system | not ported | hardware |

The other Python trees map differently: `smalltalk72-python-interp` is the full-ALLDEFS
CLI effort with its own primitive decomposition; `smalltalk72-python-arec-interpreter` is a
clean-room activation-record redesign (token-stream semantics, not assembly-faithful);
`smalltalk72-minimal-python-interp` is the simplest-works reference. Only `nova-interp`
claims assembly fidelity, so only it can be diffed against this tree label-by-label.

---

![What we hold, and what can be rebuilt](img/coverage.svg)

## 11. Honest gaps

- **The image is complete where the sources are not.** `bkupmem.js` holds the
  display-editor and file-system code at named addresses (`RECOVERY.md`,
  `IMAGE_MAP.md`); symbol tables are not in an image, and CODE 43's cell is zero.
- **Missing from the tree:** four source files and nine include tables; only
  `FONT.SR` and `SPLINE.SR` are truly lost (`FILES.SR`/`DISPLAY.SR` are superseded
  by split files present here), and 4 of 23 core files cannot link
  (`MICRO.PARMS`, `PAGE1.PARMS`). Nothing was lost by cloning. See `MISSING.md`.
- **CODE 43 (`SPLOT`) has no implementation**; 14 declared externals are never
  referenced; 22 display-editor files export nothing through `SMALL.SYMS` (their
  interface is the missing `SMDISP.SYMS`).
- **`SMALL.SYMS` is hand-maintained**, so file attribution can drift;
  `sources_inventory.py` checks each claimed export against the file.

---

## 12. Regenerating and checking

Commands and generated-file ownership are listed in `README.md`. The tools parse
only their inputs, never guess, and write only under `docs/`; unresolved items
appear under Findings. `interpreter/` stays read-only.

---

## 13. Python model contract

Hand-written; the contract for `tools/st72/` and the checks that enforce it.
Phase history and deferred items are in `PLAN_model_architecture.md`; parity
evidence in `EVAL_PARITY.md`; implementation boundaries in `NEGATIVES.md`.

### 13.1 Module map

| File | Role |
|---|---|
| `tools/st72/constants.py` | shared image/screen-layout constants; leaf (no local imports) |
| `tools/st72/display.py` | synchronous `Display`: framebuffer, cursor, error frame, DSPCH frame cells, glyph/pixel writes, rectangle/turtle ops, layout/composition; imports `constants` and generated `st72_font` |
| `tools/st72/model.py` | `Interp`, typed records (`MouseInput`, `FileState`, `FileHandle`, `TurtleState`), tokenizer/EVAL, dispatch, all 47 transliterated handlers, `doit`/`keyboard_loop`; imports `st72.display` |
| `tools/st72/session.py` | `press` console transaction (host key mapping, `put_kb`/`keyboard_loop`, transcript/error-frame continuation, `compose`); imports `st72.model` |
| `tools/st72/__init__.py` | package marker (docstring only) |
| `tools/st72_handlers.py` | compatibility façade + `--verify` CLI; re-exports package objects, defines no type (`Interp is st72.model.Interp`) |
| `tools/st72_checks.py` | the 99 model checks (`run_all()`), one authoritative set for `--verify` and pytest |
| `tools/st72_font.py` | generated font `FONT` (94 glyphs) and `BANNER`; regenerate with `tools/extract_font.py` |
| `tools/st72_pygame.py` | real-pygame front end: event source + blitter over `display.framebuffer()` |
| `tools/eval_parity.py`, `tools/display_parity.py` | framebuffer parity against `nova_emulator` |
| `tools/baseline_manifest.py`, `tools/quality.py` | baseline pinning (manifest) and gate runner |
| `tests/` | pytest adapter for the 99 checks plus identity, display-ordering and typed-record tests (125 total) |

`tools/st72/ports.py` does not exist: `Display` and `MouseInput` are already the
narrow contracts. Generated model artifacts: `docs/review/manifest_model_baseline.json`,
`tools/st72_font.py`, six `docs/img/*.svg` (by `diagrams_handlers.py`).

### 13.2 Dependency and ownership rules

```
tools/st72/constants.py   leaf
tools/st72/display.py     -> constants, st72_font
tools/st72/model.py       -> display.Display, stdlib
tools/st72/session.py     -> model (put_kb, keyboard_loop, _tokenize, Frame, ST72Error)
tools/st72_handlers.py    -> constants, display, model, session (st72_checks only in main())
tools/st72_checks.py      -> façade, st72_font, Display queries
tests/                    -> package modules + façade (headless, no pygame)
tools/st72_pygame.py      -> pygame, façade (event source + blitter only)
tools/eval_parity.py      -> façade (model side); nova_emulator + pygame (emulator side)
tools/display_parity.py   -> st72_pygame, nova_emulator
tools/baseline_manifest.py -> façade, st72_font, parity tools
tools/quality.py          -> subprocesses + manifest (no model import)
```

1. **Core never imports a concrete renderer, GUI or emulator.** `model.py` may
   import `Display` and stdlib only; never `pygame`, `st72_pygame`, `nova_emulator`.
2. **Direction is UI → session → model → display → constants.** `press` (in
   `session.py`) is the typed-line console transaction; `doit` and `keyboard_loop`
   stay in `model.py`; the constructor `Interp(display=...)` plus
   `press`/`keyboard_loop`/`doit` is the session seam. Input enters through the
   keyboard queue, the model never imports `session`, and the model never calls a
   front end.
3. **`Display` owns the framebuffer.** Glyph/pixel writes, clear/move/scroll,
   composition and geometry live behind narrow synchronous methods; the model keeps
   handler decisions (`DSPCH` mode meaning, ordering, register/buffer effects) and
   asks specific queries. No mutable `DisplayState`, no output event queue: writes
   are visible to the next read/compose, so ordering inside a keypress is preserved.
   No core module outside `display.py` touches framebuffer words or retired screen fields.
4. **UI and parity use the same session.** `st72_pygame` owns no layout and writes no
   framebuffer words; parity tools read through `Display.framebuffer()`/`word()` and
   set mouse state through `MouseInput`.
5. **Headless construction needs no pygame shim.** Importing model/display/checks or
   constructing `Interp` never imports pygame; the emulator side imports real pygame
   explicitly and pygame checks run in their own process.
6. **One canonical identity.** The façade defines no types; no class is loaded under
   two module names.
7. **Provenance and evidence labels survive refactors.** Handler docstrings keep CODE
   number, entry address and Nova source lines. The 99 check descriptions are frozen
   (IDs are slugs of them): add checks by appending, never renumbering. Checks 98
   (MKINSC/Instance) and 99 (DSPCH modes 1–8) are source-based model checks, not image
   parity; image parity is only `eval_parity.py` and `display_parity.py`.
8. **Typing floor.** `mypy.ini` enables strict flags for `st72.constants`,
   `st72.display`, `st72.model`; `st72.session`, façade, checks and tools are typed
   at boundaries.

Supported entry points: `press(m, ch)` in `st72.session` is the typed-line console
transaction; `doit(m, line)` in `st72.model` is the image's do-it operation (assigns
`last_result` and draws the result at the existing point). `Interp(src="", display=None)`
intentionally constructs `Display()` when `display` is omitted — that constructor
dependency is documented, not hidden in a lazy import or facade lookalike.

**Ownership map — logical responsibility is not a slot move.** All 36 `Interp` slots
stay where they are in this cut:

| Responsibility | State today | Owner and contract |
|---|---|---|
| Machine/evaluator state | `a0`–`a3`, `value`, `src`, `pos`, `msg`, `frames`, `glob`, `self_val`, `inst`, `seqpos`, `atoms`, `mem`, `halted`, `pc`, `xeq_next`, `cry`, `skip`, `trace` | `model.Interp`; keep with `model.py`, including display-related uses |
| Model-visible device state and result | `kbq`/`kbpr`/`kbpw`, `buf`, `waiting`, `tget`, `mouse`, `dhite`, `last_result` | `model.Interp`; host supplies input/samples, machine owns queue/input semantics (`dhite` is read/written by `XPAND`, not live geometry); `last_result` is assigned in `doit` before result display |
| Console transcript | `lines`, `cur` | `model.Interp` today, written by `session.press`; presentation policy lives in `session.py` |
| Model output | `out` | `model.Interp`; console consumer, but append/slice/clear/rebind semantics are preserved — not an event queue |
| Synchronous display | framebuffer words, output cursor/window, `ErrFrame`, `DspFrame`, glyph/pixel writes, snapshots/aliases | `display.Display`; `Interp` holds only the `display` handle |
| Modeled storage | `files` (`FileState`), `file_in` | `model.Interp`; machine storage/input selection, not host I/O or session services |

`tools/quality.py` enforces rules 1, 2 (import edges), 3, 5, the facade
identities/types and the retired screen-slot guard in fresh processes (AST
import/attribute checks including function-body imports, subprocess import/API/identity
probes, `Interp` slot probe) plus lint/type checks.

### 13.3 Data flow and observation timing

```
put_kb(ch)                  queue at 0o60, modulo 0o100
  -> keyboard_loop -> KYBD  TTGETC/KBCKC, returns char
     -> DSPCH(echo=True)    typed character via Display.draw_text; visible now
     -> do-it (10) -> doit  EVAL/NUM1..handler..ERET; result in VALUE
        -> DSPCH()          draw result / open error frame
           -> Display.compose  rebuild 512x684 framebuffer from banner + window
              -> front end     pygame blits display.framebuffer(); parity hashes it
```

The framebuffer is current at `press` (after `keyboard_loop`), at `Display.compose`,
and at the end of a do-it burst. There is no flush step: every `Display` write
(`draw_text`, `draw_glyph`, `set_pixel`, `fill_rect`, `move_rect`, `turtle_line`,
`clear`) is visible to the next `word()`/`pixel()`/`framebuffer()` read. Echo is
drawn before the result; the error frame opens after the input row's do-it bar is
drawn, preserving the image's partially visible output.
`tests/test_display_ordering.py` fixes these seam facts with an injected recording
`Display`.

### 13.4 Provenance and documentation rules

- **Generated outputs are never hand-edited:** the manifest
  (`baseline_manifest.py --write`), `tools/st72_font.py` (`extract_font.py`) and the
  10 SVGs (`diagrams.py`, `diagrams_handlers.py`). Regeneration commands for the
  other generated docs are in `README.md`.
- **Hand-written docs** say `Hand-written` and are the only place interpretation and
  parity wording live.
- **Generator changes are separate:** if a path, count or module name is embedded,
  edit the generator, regenerate, and review the text-only/data-only diff.
- **Manifest as backstop:** ordered check IDs/descriptions/results, slot map,
  code-table/font/banner digests and all 35 framebuffer points are pinned, so silent
  provenance or output drift fails even when gates pass.

### 13.5 Gates

```bash
python3 tools/quality.py --verify        # all 11 gates, GREEN ~100 s; exit 1 on failure
python3 tools/quality.py --verify --fast # skips eval_parity
python3 tools/st72_handlers.py --verify  # 99/99 model checks (~1.3 s)
python3 -m pytest tests/ -q              # 125 passed
python3 tools/st72_pygame.py --verify    # 6/6 (real pygame)
python3 tools/display_parity.py          # 0 differing words
python3 tools/eval_parity.py             # 35/35 (29 lines + 6 sessions)
python3 tools/recovery_closure.py --verify  # 7/7
```

`quality.py` also runs ruff and mypy (zero floor; strict on the core modules),
`compileall`, the fresh-process architecture probe, SVG parse (10 files) and the
manifest drift check. `--strict-lint` is accepted and equivalent.

### 13.6 Baseline manifest

`docs/review/manifest_model_baseline.json` is generated by
`python3 tools/baseline_manifest.py --write` (~95 s; `--no-framebuffer` ~3 s) and
pins: 99 check IDs/order/results/`source_evidence`, the 56-slot handler map and
`SPLOT`, digests of `code_table.json`/`FONT`/`BANNER`, the 35 framebuffer digests
(21,888 words each) plus the display-parity point, and input hashes/versions.
`--check` exits 1 on drift; `quality.py` runs the cheap comparison. The artifact
records `repo.head` at generation time, so a full `--check` at a later commit
reports only `repo.head changed` — that is the parent-of-commit effect, not drift;
the gate compares digests and check IDs.

### 13.7 How to add a parity case

1. Add the line to `PARITY` or a session tuple to `PARITY_SESSIONS` in
   `tools/eval_parity.py`. Input goes through `put_kb` + do-it 10 on the emulator;
   the model uses `press`. No pygame stub on the model side.
2. Run `python3 tools/eval_parity.py` (or `--verify`); it must print `0 differing
   words` and `<N>/<N> parity cases match word for word`. If it differs, fix the
   model when it is a model bug; if genuinely divergent, record it in `DIVERGENT`
   and `EVAL_PARITY.md` — never silently pass.
3. Add the row to `EVAL_PARITY.md` (line/session, `0` differing words, short note)
   and update counts from tool output.
4. Regenerate the baseline: `python3 tools/baseline_manifest.py --write`. Expect one
   new `framebuffer.cases` entry and `cases_recorded` +1; existing digests and check
   IDs must not change.
5. Run `python3 tools/quality.py --verify` (full, not `--fast`) — GREEN 11/11.

