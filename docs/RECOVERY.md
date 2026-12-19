# Can the missing pieces be recovered from the working image?

The premise is right and worth taking seriously: `~/nova-emulator-st72/bkupmem.js` is a
memory dump of the system actually running, so nothing is missing *at run time*. That is
exactly why it is a good source — and also why it cannot give back everything.

Two different kinds of "complete":

| | linked image | source tree |
|---|---|---|
| code | complete — every routine the build used | 69 files, some absent |
| symbol tables | **never present** (assembler input) | 9 of them absent |
| names, comments, labels, macros | gone | present in the files we have |
| configuration constants | resolved into the layout | present as source (per-build) |

An image is the *output* of the assembler. Recovering source from it is disassembly and
renaming, not extraction.

---

## 1. What the image provably contains

Verified with `tools/analyse_image.py` (writes `IMAGE_MAP.md`), no hardcoded addresses:

- **65,024 words**, 64K address space, densely populated to 0o037xxx and beyond;
  the Alto bitmap sits at 0o124200 (`BITMAP_ADDR` in the emulator).
- **The CODE dispatch table is present, at 0o013416.** Found by its signature rather than
  by address: `COMM.SR` gives `X1` to CODE 0, 23, 41 and 44–49, so the table is the 56-word
  window whose words at exactly those nine offsets are one and the same cell. It is unique.
  That cell is 0o006660 and it holds 0o013507 — the `X1C` error stub.
- **47 distinct primitive routines are reachable** through the remaining entries. The
  complete map, with names taken from `COMM.SR`, is `IMAGE_MAP.md`.
- **The same code lineage as the sources.** `CODE.SR` ends `RPT1`'s code with
  `.TXT "I couldn't find an enclosing repeat"`; that string is at 0o001141 in the image,
  immediately after `RPT1` (CODE 1) at 0o001101. RPT1's body decodes as
  `LDA 0,@57 / JSR @.SVAL / JMP @.ERET` — a primitive that sets VALUE and returns, exactly
  as the source says.
- **The zero-page ABI matches `SMALL.OPS`.** Cells 0o50–0o57 hold eight consecutive
  addresses (0o124137…0o124146): the `LDA 0,@50` … `@57` pointer block into the current
  activation record, so the AREC was at 0o124137 when the dump was taken. Cells 0o65–0o67
  hold 0o023623 / 0o023635 / 0o023630 — `LOAD`, `DLOAD`, `STOR`, matching
  `LOAD = JSR @65` / `DLOAD = JSR @66` / `STOR = JSR @67` in `SMALL.OPS` (the emulator's own
  symbol table independently names 0o023623 as `LOAD`).
- **The "missing" display and file-system code is in the image**, as machine code, at known
  addresses: `DSPCH` 0o015532, `STCLR` 0o014110, `STCMP` 0o014103, `STBLT` 0o014462,
  `STBCL` 0o014461, `FCODE` 0o020203, `TURTL` 0o024416, `JUNTA` 0o025604, `MOUSE` 0o026233,
  `READ1` 0o036067, `FILIN` 0o035460.

So the 22 display-editor files and the 6 disk-file files that are missing *as source* are
present *as code*. That is the honest answer to "the binary must be complete": it is
complete as a running system, and their behaviour is recoverable; their text is not sitting
in it waiting to be extracted.

---

## 2. What the image does not contain, at all

- **The nine symbol tables** (`SMDISP.SYMS`, `SMFILES.SYMS`, `SMFILES.OPS`, `ANIM.SYMS`,
  `ANIM.PARMS`, `ANIM.OPS`, `ASMALL.PARMS`, `PAGE1.PARMS`, `MICRO.PARMS`). These are inputs
  to the assembler; a linked image has already consumed them. No amount of disassembly
  returns them — but they are the *most* reconstructible item, because a `.SYMS` file is
  nothing but `NAME: <address>` lines, and the addresses are exactly what the image and a
  disassembler give you.
- **`SPLINE.SR`.** CODE 43's cell (0o006655) holds **zero** in this image, so `SPLOT` was
  not linked. The one genuinely lost routine — it needs another image or the CHM printout.
- **`FONT.SR` as source**, but `.FONT` is *data* (font bitmaps) and data is in the image.
  `OPEN` looks widths up through a pointer, so the table is findable from the code that
  uses it. This one is extractable rather than reconstructible.
- **The tree's memory configuration.** `PAGE0.SR` states `MXATM = NATMS-1`, class blocks at
  0o5210–0o5610 (MASTER…FPCLAS) and `MSAVE = NATMS = 0o4000`. Those are *not* this image's
  layout: the image's AREC was at 0o124137 and its class blocks are elsewhere. `PAGE0.SR`
  even says of itself "VMEM CONFIGURATION … THESE SHOULD BE .SREL PROBABLY" — it is a
  per-build configuration block, and the image is a different build (64K Alto, not 32K
  Nova). Recovered addresses therefore do not satisfy the source's constants; the
  configuration has to be regenerated along with the tables.

---

## 3. Recovery ladder, cheapest first

| Step | What you get | Cost | Status |
|---|---|---|---|
| L0 | CODE number → routine address, from the table's own signature | minutes | **done** (`IMAGE_MAP.md`) |
| L1 | cell names → addresses, by aligning source text with disassembly (`tools/derive_cell_names.py`): **28 names**, cross-checked, nothing ambiguous | hours | **done** (`CELL_NAMES.md`, `ZERO_PAGE.md`) |
| L2 | disassembler with source-derived annotation, gated by 6 instruction-for-instruction checks against `CODE.SR` | days, mechanical | **base done** (`DISASM.md`) — `tools/nova_disasm.py` |
| L2b | routine boundaries by recursive descent (`tools/cfg.py`): skip-aware walk, 528 words proved to be instructions, 10 computed-dispatch holes, and the two error messages plus `TAB1` proved to be data | days | **attempted — partial, and it did not help L1** (see below) |
| L2c | dynamic ground truth (`tools/trace.py`): step the real emulator with pygame stubbed, confirm the CODE dispatch against the static map, and read the computed-dispatch tables off a live run | hours | **done** (`TRACE.md`) — 8 CODE dispatches, 0 disagreements; `DSPCH`'s 8-entry table recovered |
| L2d | widen trace coverage with typed input (`put_kb`): 5 patterns tried, including an eval trap and 1.5M instructions of continuous typing | hours | **attempted — coverage did not move** (8/56 primitives, 1/8 display handlers); needs real UI state, see `TRACE.md` |
| L3 | a rebuilt `SMDISP.SYMS` / `SMFILES.SYMS`: name the display routines by call-graph matching | weeks, interpretive | **pilot done** (`review/SMDISP_PILOT.md`, `BINDINGS.md`) — 100 external bindings, 24 cross-file, 0 conflicts; **closure done** (`review/RECOVERY_CLOSURE.md`, `tools/recovery_closure.py --verify` 7/7): 23 of 25 display externals bound, 2 closed as negative dispositions (`FONT` data recovered at VMEM 0o41224; `DWIDE` is a config constant) |
| L3b | held-out reassembly test (`tools/reassemble.py`): freeze bindings from one file, assemble another file's fragment word by word | hours | **done** (`review/REASSEMBLY_TEST.md`) — 49/50 words exact, 0 mismatch, 1 unsupported |
| L3c | draft include + disposition ledger + census + whole-routine test reading the draft (`tools/make_draft_symms.py`, `tools/extref_census.py`) | hours | **done** (`review/DRAFT_INCLUDE_STEP.md`) — 23 equates (18 alignment + 5 closure), 25 names dispositioned, 289 sites, `XEQC` 15/18 exact / 0 mismatch / 3 unsupported, `INDEXC` 3/8 exact / 0 mismatch / 5 unsupported (`review/REASSEMBLY_INDEXC.md`, `.MUL` verified through the closure equate) |
| L3a | behaviour without names: the system's messages extracted and attributed to the code that prints them (12 length-prefixed blocks, both source-known ones gated) | hours | **done** (`TEXT_BLOCKS.md`) |
| L4 | `.FONT` bitmap tables as data | days | not started |
| — | `SPLINE.SR` | — | **not in this image** |

What L2 and L3 produce is *working assembly*: no comments, no original labels, no macro
usage, no `.TXT` ordering. It can be reassembled and it will run; it will not be the
1972 text. Any claim of "recovered the missing sources" beyond that would be false.

---

### The negative result from L2b

The walk proves 528 words are instructions and proves three regions are data, but it does
**not** yield better routine extents: a computed jump (`JMP @0,2`, the AC-indexed dispatch
used for CODE and display escapes) ends a walk mid-routine, so `DSPCH` is walked as 2 words
and 63 of `STRVE`'s neighbours stay unwalked. Using the walked set as the extent dropped the
alignment from 19 routines to 12 and the derived names from 28 to 19, because the walk sees
fewer references than the source has. The address-range heuristic is therefore still the
better basis for naming, filtered by the walked sets of *other* routines (which leaves the
28 names untouched but costs nothing).

Ten computed jumps stand between this and a full call graph; they are listed in `CFG.md`.
Static reading could not resolve them, so they were settled by execution instead
(`tools/trace.py`, which steps the real emulator with pygame stubbed out) — see `TRACE.md`.

That trace also corrected an error I had published here. I had read `DSPCH`'s table at
0o7106 as a list of cells, two levels deep like `CODE0`, and called entry 2 impossible
because 0o15542 is inside `DSPCH` itself. It is not impossible: the table holds **targets
directly**, and 0o15542 is a handler in `DSPCH`'s own body. Observed: `JMP @0,2` at 0o15537
with AC2=0o7110 jumped to 0o15542. The lesson is the same one the `.TXT` search taught: a
plausible-looking structural analogy (`CODE0` is two-level) is not evidence, and one run
beats an afternoon of reading.

## 4. The pragmatic alternative

The image is already being used for what it is best at: a **behavioural oracle**. The ST-72
project's differential conformance corpus and the Python ports compare outputs against the
running system rather than against a reconstruction. For a port, an oracle is worth more
than reconstructed assembly — it tells you *what* the display editor did, which is what a
re-implementation needs, without pretending to recover how Ingalls formatted the source.

If the goal is instead archival (publish the missing `.SR` text), then L2 + L3 is the only
route, `FONT` comes out of L4, and `SPLINE` stays open.

---

## 5. Reproduce

```bash
cd ~/smalltalk72-nova-sources
python3 tools/analyse_image.py            # finds the CODE table, writes docs/IMAGE_MAP.md
```

The tool locates the table by signature (never by a hardcoded address), takes the CODE
names from `interpreter/COMM.SR`, resolves each entry through its cell, and flags cells
that hold zero — which is how CODE 43 shows up as unlinked rather than as a guess.
