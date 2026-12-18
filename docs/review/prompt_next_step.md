# Advice wanted: which next step, for recovering a 1972 system from its binary

I am reconstructing what is missing from the published Smalltalk-72 / Nova source archive by
reading the one thing that is complete: the running 65024-word memory image (`bkupmem.js`,
from Dan Ingalls' Lively-Web Alto emulator). I want advice on the next bounded step. Prose,
not code — I need a ranking and the failure modes, not a patch.

## What the material is

- `~/smalltalk72-nova-sources`: read-only clone of `github.com/pablomarx/Smalltalk72`
  (HEAD a1efa79, 2019). 69 `.SR` files (67 Nova assembly, 2 BCPL), 22,438 lines, plus
  `SMALL.SYMS` (226 externals), `SMALL.PARMS`, `SMALL.OPS`, and `system/ALLDEFS` (real
  glyphs). My additions live only in untracked `docs/` and `tools/`.
- `~/nova-emulator-st72/nova_emulator.py`: a working Python re-implementation of the Data
  General Nova subset that runs the image (JS original by Dan Ingalls ported to Python;
  pygame used only for drawing). `bkupmem.js` is the memory dump it loads.
- Build groups: core-1972 (23 files, 8652 lines), display-editor (22), animation-1975 (18),
  files-disk (6). Files include a private symbol table and some of those tables are gone.

## What is missing (measured, not estimated)

- 9 include tables absent from the tree and from the upstream history, the local kb, 42
  sibling repos and the CHM zoo: `SMDISP.SYMS` (blocks 23 files), `PAGE1.PARMS` (17),
  `ANIM.SYMS` (16), `ANIM.PARMS` (16), `ANIM.OPS`/`ASMALL.PARMS` (15),
  `SMFILES.SYMS`/`SMFILES.OPS` (6), `MICRO.PARMS` (1).
- **49 of 69 files cannot be assembled** because a required table is absent (core 4/23,
  display-editor 22/22, files-disk 6/6, animation 17/18). Only 19 of 23 core files resolve
  all includes.
- `FONT.SR` (`.FONT`, referenced by 6 files) and `SPLINE.SR` (`SPLOT`, CODE 43) are lost —
  absent everywhere searched.
- `FILES.SR` and `DISPLAY.SR` look superseded rather than lost: every symbol they export
  resolves to a file that is present (labelled an inference, not proven).

## What is recovered so far (all from the image, all gated)

- **CODE table**: `COMM.SR` dispatches by number through a table. Located at 0o13416 by the
  `CODESC` padding signature (indices 0, 23, 41, 44–49 share a stub), corroborated by two
  independent pointers (0o006657, 0o043744). All 56 entries resolved: two levels — table
  holds a *cell*, the cell holds the routine (e.g. CODE 51 → 0o6645 → 0o15532 = DSPCH).
  47 distinct routines; **CODE 43 (`SPLOT`) resolves to 0 — the missing SPLINE.SR is visible
  as an unlinked entry in the working binary.**
- **Disassembler** (`tools/nova_disasm.py`) with a 6-check ground-truth gate against
  `CODE.SR`/`COMM.SR` label-anchored routines (RPT1C, RPTX, AGAINC, DONE1C, POPRP, X1C);
  6/6 pass. Example: `NUM1C` disassembles instruction-for-instruction identically to
  `CODE.SR` (LDAF INST → `LDA 0,@56`, JSR @.PEEK → `JSR @143`, …).
- **28 page-zero cell names** (`tools/derive_cell_names.py`): align the ordered `@.NAME`
  refs of a routine's source with the ordered page-zero cells in its disassembly; seed the
  independently known names (`SMALL.OPS` macros, emulator symbols, `COMM.SR`'s
  `X1C: JSR @.QERR`); reject any routine whose alignment would rename a seed; publish only
  names every voting routine agrees on. 19/46 routines aligned, 28 names, 0 ambiguous,
  1 routine rejected. 111 page-zero cells hold plausible code addresses, 101 distinct
  targets, so **28 of 111 named** — the rest are the unknown external surface.
- **Code/data map** (`tools/cfg.py`): skip-aware recursive descent (skips matter: `SNN 0,0`
  can leave at loc+1 or loc+2). 528 words proved to be instructions; 3 regions proved to be
  data (two error messages, `TAB1`); **10 computed AC-indexed jumps** (`JMP @0,2` / `@0,3`)
  end a walk mid-routine, so `DSPCH` walks as 2 words.
- **Messages** (`tools/text_blocks.py`): 12 length-prefixed message blocks (`\x14` + 20
  chars = "INVALID CODE ESCAPE."), each attributed to the `JSR` that prints it (the `.TXT`
  follows the call; the callee reads the address off the return). Both source-known ones
  gated.
- **Execution trace** (`tools/trace.py`, pygame stubbed, steps the real emulator): CODE
  dispatch at 0o3400 confirmed against the static map, 8 dispatches, 0 disagreements;
  `DSPCH`'s table at 0o7106 recovered — 8 targets held **directly** (not cells), all
  handlers inside `DSPCH` itself.

## Corrections I have already made to my own claims (so you can calibrate)

1. I claimed the image's error stub differed from `COMM.SR` because "INVALID CODE ESCAPE."
   was absent from the dump. It is present at 0o13510 right after the stub; my search
   compared word-aligned character pairs and the text starts in a low byte. Fixed; the gate
   now asserts both halves.
2. I claimed `DSPCH`'s dispatch table was impossible because entry 2 pointed into `DSPCH`'s
   own body. Execution showed the table holds targets directly. Fixed.
3. I tried using the walk's reached-word sets as routine extents; alignment dropped from 19
   routines / 28 names to 12 / 19. Reverted; extents stay range-based.

## Known limits of the current approach

- The image is a **different configuration build** from `PAGE0.SR`'s literals: 64K Alto,
  bitmap at 0o124200, AREC at 0o124137, whereas `PAGE0.SR` gives class blocks 0o5210–0o5610.
- The trace starts from a saved mid-run snapshot and waits for input: 8 of 56 CODE
  primitives and 1 of 8 display handlers exercised. Five input patterns (`3+4\r`,
  `disp clear.`, `disp_version.`, `3+4`+ESC, 1.5M instructions of continuous typing) raised
  dispatch counts 20→61 and distinct addresses 1639→1734 but did not widen the set.
- Six display/file routines have no source (CODE 50–55: FCODE, DSPCH, STCLR, STCMP, STBLT,
  STBCL); we have their addresses, one exercised handler, and the messages they print.
- Routine extents remain range-based (next known entry) because of the 10 computed jumps.

## What I think the options are

1. **Build an assembler and prove source↔image correspondence by reassembly**: write a Nova
   assembler for the `.SR` dialect (it uses macros from `SMALL.OPS`, `.GET` includes,
   `.TXT`), reassemble the 19 aligning core routines at their known addresses, and compare
   words against the image. Where bytes match we have a machine-checked proof the archive
   describes this binary; where they differ we learn exactly what the build changed.
2. **Rebuild the missing tables from callers**: use the 28 named cells and the per-routine
   import surface (`ZERO_PAGE.md`) to draft `SMDISP.SYMS` / `SMFILES.SYMS` (which display
   files import which externals), so the 22 display files become assemblable in principle.
3. **Widen dynamic coverage** by constructing the UI state the snapshot waits for, so more
   primitives and the other 7 display handlers execute and can be named by behaviour.
4. **Prioritise the missing tables by payoff**: reconstruct only the tables that unblock the
   most files/lines, and record the rest as out of reach.

## Questions

1. Rank options 1–4 (or name a better one) for a project whose goal is *recovering the
   missing pieces* rather than running the system. Say which single one you would do next
   and why, and what you would deliberately not do.
2. Check my arithmetic and claims: 69 files / 22438 lines / 226 externals / 49 of 69
   blocked; 28 of 111 cells named; 47 distinct CODE routines out of 56 entries. Is the
   "CODE 43 = 0 means SPLOT was unlinked at link time" inference sound, or could a zero
   entry mean something else?
3. What failure mode have I not listed? I have already been wrong twice by trusting a
   structural analogy and once by trusting a text search. What would you expect to go
   wrong in the option you rank first?
4. What statistic or evidence would convince you the recovery work is done — a number I can
   compute cheaply, with a denominator taken from the sources rather than from my own
   successful trace?
5. Here is the summary sentence I intend to publish: "The working 1972 image yields the
   complete CODE dispatch table (47 routines), 28 cross-validated page-zero names, 12
   system messages with their printers, and a code/data map; the missing sources cannot be
   reassembled without nine absent include tables, and CODE 43's zero entry shows one
   routine was already absent at link time." Is it defensible as written, and if not, give
   me the narrower sentence you would sign.
