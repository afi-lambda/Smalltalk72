# Notes: round 2 advice (`prompt_next_step_r2.md` / `advice_next_step_r2.md`)

Model `openai/gpt-6.2-sol`, effort `high` (1638 reasoning tokens honoured), 2026-12-18 21:13.
Prompt 1370 tokens, completion 2736, cost $0.0308.

## What the brief got wrong (corrected before adopting)

- **"five untrusted walks"** → it is **six**: TURTL.SR plus the five short ones (CODE.SR,
  CLEAR.SR, BLKMV.SR, SSCAN.SR, CRUTCH.SR). The reviewer caught the arithmetic.
- **"confirmed by two or more files"** and "0 conflicts" over-claim: "confirmed" should be
  "yielded the same value", and zero conflicts describes the observations left after
  filtering and scoping, not all observations. Also "independent" was dropped.
- **"14 bindings agreed with an earlier independent derivation"** — "independent" is only
  defensible if the two methods did not share the same source-to-word correspondences; the
  reviewer's narrower sentence says "for which an earlier derivation was available".
- The reviewer's **"done" criterion** is sharper than mine: 24/24 source-referenced external
  names *resolved and dispositioned* for the stated display build (supplied by surviving
  source / recovered include / another dependency), then **verified external-reference sites
  / all external-reference sites** in the 22 sources, with untested sites visible in the
  denominator.

## Its own claims after seeing the numbers

- The pilot's 21 cross-file agreements are stronger than a same-site fit, but the filter only
  limits evidence from misaligned walks; it does not make retained files independent, and the
  pooled map was built from the files now cited in support of it. **A leave-one-file-out rerun
  is only a "retrospective prediction check"** because all sites were inspected during tuning.
  The clean test is a **previously unexamined fragment** with rules and bindings frozen before
  comparison.
- The failure mode to watch: **the right word can come from the wrong kind of definition** —
  exact reassembly of a reference to a page-zero cell establishes the address used at that
  site, not whether the missing include equated a name to an existing cell, allocated it, or
  set its initial contents. Mark these as **recovered operand bindings**, not recovered
  storage declarations.

## Disposition of the ranked options

- **Accepted: C, but as a held-out reassembly test, not a general assembler project.** Fit
  bindings on one trusted unit, freeze, assemble a fragment in another unit whose start is
  locatable without the bindings under test; deliver a word-by-word comparison with **exact
  matches / mismatches / unsupported words counted separately**; no mismatch may trigger a new
  anchor or revised binding in the same test. Build only the dialect those fragments exercise;
  exact expansions for `SLE`/`SGT`/`SLT` established outside the fragment or left unscored;
  no general macro processor or linker yet.
- **Deferred: B** until the use sites say whether `MEMBITS`, `SCLAS`, `SRLSI` are addresses,
  immediates or something else.
- **Bounded fallback: one A investigation** on `CLEAR.SR` or `BLKMV.SR` (whichever has the
  better independently supported entry point) producing a first-divergence record; "still
  unexplained" is acceptable; no resynchronization chosen to improve the score.

## Publication wording (adopted, verbatim)

> Instruction-level alignment of five surviving source files to the running Smalltalk-72
> image inferred 55 external symbol bindings, covering 17 of the 24 external names referenced
> by the 22 display-editor source files. Of the 55, 21 yielded the same value in more than
> one file, and no conflicting values remained after alignment filtering and file-local
> scoping. All 14 cross-file bindings for which an earlier derivation was available agreed
> with it.
