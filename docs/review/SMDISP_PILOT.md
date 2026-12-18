# SMDISP.SYMS pilot: binding recovery by instruction-level alignment

Following the advice in `docs/review/advice_next_step.md` (ranked item 1): recover a small,
testable slice of the missing display include by fitting symbol bindings on anchored fragments
and checking them at held-out uses, rather than building an assembler or widening the trace.

## Method and tooling

`tools/align_source.py` walks a source file against the image from an entry address the CODE
table fixes (e.g. `DSPCHC` at 0o15532), instruction by instruction. The mnemonic and operand
shape must match the image word; when the source writes a symbol in an operand, the effective
address the image encodes is the binding.

Safeguards against the failure mode the reviewer named (a binding that fits because we made it
fit):

- unknown pseudo-mnemonics (`SLE`, `SGT`, …) match only as "some ALU word" and are reported as
  wildcards;
- a walk that misses four instructions in a row stops rather than drifting into the next
  routine;
- a file is credited only if it aligned (≥ 8 instructions, ≤ 10 % mismatches);
- symbols defined inside a file are treated as file-local scope, not as externals;
- a symbol reaching two different values is a conflict, not an average — none remain after the
  two scope rules above (three apparent ones were per-file locals of the same spelling).

## Result

11 files were walked; 6 are trusted: DSPCH.SR (193 instructions aligned, 0 mismatches),
SMFCODE.SR (154, 0), FPCLAS.SR (91, 0), SSCAN.SR (241, 4), CODE2.SR (18, 0), ALTINIT.SR (10, 0).
TURTL.SR (42, 5) and the short walks (CODE.SR, CLEAR.SR, BLKMV.SR, CRUTCH.SR) were rejected and
their bindings dropped.

- **100 external bindings** consistent, **24 cross-file**, **0 conflicts** (`docs/BINDINGS.md`).
- The denominator is taken from the sources, as asked: the 22 display-editor files reference
  **24 external names**; **17 of 24 are now bound**.
- Not bound (7): `CLEAR` and `SMF` (declared in files that exist, so not lost), `SVALO`
  (declared once in DSPCH.SR, so file-scoped), `FONT` (belongs to the lost `FONT.SR`),
  `MEMBITS`, `SCLAS`, `SRLSI` — these three remain open.

## Validation

- **14 of the 14 cross-file names that `CELL_NAMES.md` already named agree exactly** (`.AMPC`,
  `.ARET`, `.ERET`, `.EVAL`, `.FALS`, `.FECH`, `.INTN`, `.ISIT`, `.IVAL`, `.LARG`, `.PEEK`,
  `.PNT`, `.SVAL`, `.SVLI`) — two independent methods, zero disagreements.
- **New bindings** (not previously named): `.ERR` = 0o144 (CODE2.SR, SMFCODE.SR),
  `.QPER` = 0o126 (CODE2.SR, FPCLAS.SR), `C2` = 0o130, `C3` = 0o131, `C4` = 0o132 (the
  operator/escape constants), `SELF` = 0o100, `VALUE` = 0o101.
- **Held-out within a file**: DSPCH.SR binds `.LAST` at 8 sites, `.INLB`/`.INRB` at 6 each,
  `.SLEN` at 5 — all agreeing — from one fitted alignment.

## What this does not establish

Bindings are for this snapshot's build, not necessarily the printed source's; names that only
one file uses are single-file evidence; and the 5 untrusted files need their early stop
diagnosed before their symbols can be credited.
