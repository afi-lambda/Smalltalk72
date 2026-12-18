# Notes on the advice round: `prompt_next_step.md` / `advice_next_step.md`

Model: `openai/gpt-6.2-sol`, reasoning effort `high` (honoured: 2027 reasoning tokens),
2026-12-18 20:56. Prompt 2370 tokens, completion 3370, cost $0.0396, ~2 min wall.

## What the brief got wrong (verified against the image before accepting)

1. **"47 distinct routines"** conflates entries with targets. The 56 slots resolve to 47
   distinct nonzero addresses, and one of those is the shared stub (0o13507) used by the
   nine `CODESC`-padded slots. So it is 46 routines + the stub, not 47 primitives. The
   reviewer called this out in item 2 of the ranking-end section.
2. **"CODE 43 resolves to 0"** was imprecise. Measured: the slot at 0o13471 holds 0o6655,
   which is a present cell, and *that cell* holds 0. So the table is intact and the cell is
   empty. Item 2 asked which quantity was zero; the answer is the cell's content.
3. **"CODE 43's zero shows SPLOT was absent at link time"** was an over-claim. The snapshot
   shows the slot is unreachable-through-zero; it cannot distinguish an unresolved link
   reference from a deliberate unused slot, a configuration with the feature omitted, or a
   cell cleared at runtime. Since `SPLINE.SR` is missing everywhere, link-time absence is
   plausible but not proved.
4. **"cross-validated"** in the summary sentence over-states the method. The actual method
   is source-to-image alignment of ordered cell references, seeded with independently known
   names, with conflicting routines rejected. Adopted the reviewer's narrower sentence.
5. **"49 of 69 blocked"** is true of the nine absent tables, but the complement (20 files)
   is "not blocked by these includes", not "demonstrated to assemble" — 19 of 23 core files
   resolve all includes, plus 1 of 18 animation files.

## What the answer could not know

- The image is a different configuration build from `PAGE0.SR`'s literals (64K, bitmap
  0o124200, AREC 0o124137 against class blocks 0o5210–0o5610), so any binding fitted to
  this snapshot is a binding for this build, not necessarily the printed source's.
- The emulator's own symbol table disagrees with the alignment method at 0o23756 (it calls
  the routine `MATCHTOKEN`; the aligned cell name is `.PEEK`), so "the emulator's symbols"
  is a weaker seed than `SMALL.OPS` or `COMM.SR`.
- The 9 missing-table names and the 2 lost files (`FONT.SR`, `SPLINE.SR`) were searched for
  in the upstream history, the local kb, 42 sibling repos and the CHM zoo; nothing there.

## Disposition of the ranked levers

1. **Accepted as the next step**: a pilot slice of `SMDISP.SYMS` — pick two independently
   locatable callers of the same missing external, fit the binding on one anchored fragment,
   freeze it, and predict the held-out use. Not started yet.
2. **Deferred**: general assembler — only after the pilot shows what dialect/relocation
   support is actually needed.
3. **Used to choose the pilot**: rank missing tables by files *newly* unblocked after their
   other missing includes, not by raw file counts.
4. **Parked** except for specific questions: do not build UI state just to raise the count of
   exercised primitives.

## Publication wording

Adopted the reviewer's sentence verbatim for future summaries: it drops "cross-validated",
qualifies the code/data map as partial, and drops the link-time conclusion about CODE 43.
