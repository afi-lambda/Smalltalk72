# Advice wanted (round 2): what next after the SMDISP bindings pilot

Earlier you ranked four options for recovering a 1972 system's missing includes from its
running binary. Your ranking was: (1) recover bindings and test them by local reassembly —
pick two independently locatable source fragments, fit a binding on one, predict the
held-out use; (2) a general assembler, only once a pilot shows the dialect needed; (3)
prioritise tables by files newly unblocked; (4) widen dynamic coverage only for specific
questions. You also corrected three of my claims (47 distinct routines was 46 plus a stub;
CODE 43's zero is in the cell its slot names, not a link-time verdict; "cross-validated"
over-stated the naming method).

I executed ranked item 1. Here is what came out, my own reading of it, and the next
decision. Prose, not code.

## What the pilot did

Wrote `tools/align_source.py`: it walks a source file against the image from an anchor the
CODE table fixes (e.g. `DSPCHC` at 0o15532), instruction by instruction. A source line must
match the image word's shape (function/carry/shift/skip/register/index mode); when the source
writes a symbol in an operand, the effective address the image encodes is the binding.
Guards: unknown pseudo-mnemonics (`SLE`, `SGT`, `SLT` — which turned out to encode as
SUBZL/ADCZL with skip) match only as "some ALU word" and are reported as wildcards; a walk
stops after 4 consecutive mismatches; a file is credited only at >= 8 aligned instructions
and <= 10 % mismatches; a symbol defined inside a file is file-local scope, not an external.

## Numbers

- 11 source files were walked from CODE entries. 5 trusted: DSPCH.SR 183 aligned / 0
  mismatch; SMFCODE.SR 147/0; FPCLAS.SR 78/0; CODE2.SR 14/0; ALTINIT.SR 9/0. Untrusted:
  TURTL.SR 40 aligned / 5 mismatch; then short walks — CODE.SR 3 aligned, CLEAR.SR 4,
  BLKMV.SR 1, SSCAN.SR 1 aligned / 4 mismatch, CRUTCH.SR 0 aligned / 4 mismatch.
- 55 external bindings consistent, 21 cross-file, 0 conflicts.
- First pass produced 205 "conflicts" and 641 bindings; after adding the stop-after-4 rule
  and the trusted-file filter it was 100/47 then 5, and after excluding file-local symbols it
  was 0. The 5 survivors were three per-file redefinitions (`.END`, `.LAST`, `.SVALO`) and two
  within CODE2.SR (`.VAR`, `PASRT`) that vanished with the scope rule.
- 14 of 14 cross-file names that an earlier independent method had already named agree
  exactly (`.ARET`=0o155, `.EVAL`=0o156, `.FECH`=0o160, `.IVAL`=0o163, `.SVAL`=0o151, …).
- New bindings: `.ERR`=0o144, `.QPER`=0o126, `C2`=0o130, `C3`=0o131, `C4`=0o132,
  `SELF`=0o100, `VALUE`=0o101. (The last five are constants/state cells in page 0.)
- Source-denominated denominator, as you asked: the 22 display-editor files reference 24
  external names; 17 of 24 are now bound. The unbound 7: `CLEAR`, `SMF`, `SVALO` (declared
  in files that exist on disk, so not lost); `FONT` (belongs to the lost `FONT.SR`);
  `MEMBITS`, `SCLAS`, `SRLSI` (open — possibly constants rather than cells).
- The bindings file is `docs/BINDINGS.md`; the pilot summary is `docs/review/SMDISP_PILOT.md`.

## What I think the next options are

A. Diagnose the five untrusted walks (TURTL.SR's 5 mismatches; the early stops in CODE.SR,
   CLEAR.SR, BLKMV.SR, SSCAN.SR, CRUTCH.SR) so their symbols can be credited — CLEAR.SR and
   BLKMV.SR are display-editor files that would add the most display coverage.
B. Chase the three open names (`MEMBITS`, `SCLAS`, `SRLSI`) by other means (constants in
   page 0, or operands in the untrusted files).
C. Assemble the recovered slice into a draft `SMDISP.SYMS` and test whether files assemble —
   which needs at least the dialect knowledge option 2 would build.
D. Something else you would do instead.

## Questions

1. Which of A–D next, and why? If C, what is the minimum assembler dialect to build first;
   if A or B, what exactly should the next bounded step produce?
2. Which of your own earlier claims do these numbers refute or refine? You warned that a
   binding could reassemble perfectly because it was fitted to do so, and that related callers
   can share a macro expansion. Did the cross-file agreement and the untrusted-file filter
   address that, or is there still an independence problem I have not seen?
3. What failure mode have I not listed for the option you rank first?
4. What statistic would convince you that the include recovery is done now — a denominator
   taken from the sources, not from my own successful trace?
5. Here is the sentence I intend to publish: "Instruction-level alignment of surviving
   sources against the running Smalltalk-72 image recovered 55 external symbol bindings
   (21 confirmed by two or more files, 0 conflicts), including 17 of the 24 external names
   the display group references; 14 bindings agreed with an earlier independent derivation."
   Is it defensible as written, and if not, give me the narrower sentence you would sign.
