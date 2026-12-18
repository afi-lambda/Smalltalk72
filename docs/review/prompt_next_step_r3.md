# Advice wanted (round 3): after the reassembly test

Recap of the two earlier rounds, so you have the thread without re-reading them. Your round-1
ranking: (1) recover bindings and test them by held-out use, (2) general assembler only after a
pilot, (3) prioritise tables by newly unblocked files, (4) dynamic coverage only for specific
questions. After round 1 I ran the binding pilot. Your round-2 verdict: do item (C) as a
**held-out reassembly test, not a general assembler project** — fit on one trusted unit, freeze,
assemble a fragment in another unit located by its CODE entry, count exact matches / mismatches
/ unsupported words separately, never let a mismatch re-anchor or revise a binding in the same
run; build only the dialect those fragments exercise; and you gave a finish line: 24/24
source-referenced external names dispositioned for the display build, then verified
external-reference sites over all sites in the 22 sources with untested sites in the
denominator.

I ran the reassembly test. Prose, not code.

## What happened

`tools/reassemble.py` freezes the external bindings from DSPCH.SR alone (14: `.ARET` 0o155,
`.EVAL` 0o156, `.FECH` 0o160, `.ISIT` 0o153, `.IVAL` 0o163, `.LINS` 0o175, `.PTB` 0o200,
`.SINS` 0o173, `.SNST` 0o176, `.SSCAN` 0o177, `.SVLI` 0o152, `C2` 0o130, `C4` 0o132,
`VALUE` 0o101), plus equates declared in the surviving `SMALL.OPS` (CLAS..ARG0 — surviving
source, not recovered bindings), then assembles a fragment from another file and compares
words:

- `FPCLAS.SR` from `FPCODC` @0o13150, 20 words: **20 exact, 0 mismatch, 0 unsupported.**
- `SMFCODE.SR` from `FCODEC` @0o20203, 30 words: **29 exact, 0 mismatch, 1 unsupported.**
  The unsupported word is `JSR @.ERR` — `.ERR` (0o144) is a real binding but DSPCH.SR never
  cites it, so the frozen map cannot supply it; it is counted apart, not pulled from the
  pooled table.

The FPCLAS fragment exercises `JSR .+1`, `JMP 2,3`, a three-word jump table with forward
labels, `LDAF INST`, `SNL`/`ZER` macros, `JSRII` through local cells, and `X1-.-1`.
It is a **retrospective prediction check**: FPCLAS.SR was one of the files I tuned alignment
rules on, though the bindings were frozen before the assembly.

## Dialect facts the mismatches taught (each a real defect, fixed as a rule)

1. Numbers default to **octal**; `.RDX n` switches radix (`.RDX 10`, `.RDX 8`, `.RDX 2` in the
   sources). Reading `JSR @65` as decimal 65 expected disp 0o101 instead of 0o65.
2. ALU words carry the class bit: `ADD 0,3` is 0o117000, not 0o17000.
3. Macros differ by directive: `.DALC SNL = INC# 0,0,SZR` substitutes the source registers for
   the `0,0`; `.DMR LDAF = LDA 0,@50` adds the source argument to the numeric field (and the
   sum must go back as octal text); `.DUSR LOAD = JSR @65` takes no argument.
4. Forward labels come from the location counter — the label table is built over the whole
   file, never from the image.
5. Macro lines are instructions, not data. Fixing that raised DSPCH.SR from 183 to 193 aligned
   instructions and the pooled map from 55 to 100 bindings (24 cross-file, 0 conflicts);
   SSCAN.SR became trusted (241 aligned, 4 mismatches) and TURTL.SR is still rejected (42
   aligned, 5 mismatches).

## Current state of the display include

- 24 external names referenced by the 22 display-editor files; **17 bound**, 7 not:
  `CLEAR`, `SMF`, `SVALO` (declared in files that exist), `FONT` (belongs to the lost
  `FONT.SR`), `MEMBITS`, `SCLAS`, `SRLSI` (open).
- No draft `SMDISP.SYMS` text has been written yet; the bindings live in `docs/BINDINGS.md`.

## What I think the next options are

A. Write the draft `SMDISP.SYMS` from the 17 bound names, then run the reassembly test over
   more fragments (all trusted files, whole routines, not 20-30 words) and report verified
   external-reference sites / all external-reference sites in the 22 sources.
B. Chase the three open names (`MEMBITS`, `SCLAS`, `SRLSI`) — possibly constants (not cells) —
   from the untrusted walks and the data blocks.
C. Diagnose TURTL.SR's 5 mismatches and the short walks (CODE.SR, CLEAR.SR, BLKMV.SR,
   CRUTCH.SR) to widen the trusted set.
D. Something else.

## Questions

1. Which of A–D next, and what exactly should the next bounded step produce so that I can tell
   whether it worked?
2. Which of your own earlier claims do these numbers refute or refine? In particular: is a
   retrospective prediction check of 49/50 words worth anything as evidence, and what would
   make the next fragment a clean hold-out given the 22 sources are only ~22k lines total?
3. What failure mode have I not listed for the option you rank first?
4. What is the exact statistic I should publish for "the include recovery is functionally
   complete", and what denominator would you take from the sources rather than from my
   artefacts?
5. Sentence I intend to publish: "Held-out reassembly with bindings frozen from one file
   reproduced 49 of 50 scored instruction words (0 mismatches, 1 unsupported) in two other
   files; the pooled map now has 100 external bindings (24 cross-file, 0 conflicts), covering
   17 of the 24 display-group externals." Is it defensible, and if not, give me the narrower
   sentence you would sign.
