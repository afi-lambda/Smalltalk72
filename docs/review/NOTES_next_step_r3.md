# Notes: round 3 advice (`prompt_next_step_r3.md` / `advice_next_step_r3.md`)

Model `openai/gpt-6.2-sol`, effort `high` (1960 reasoning tokens honoured), 2026-12-18 21:27.
Prompt 1505 tokens, completion 3138, cost $0.0351.

## Verdict

Do A next — but stop after three artefacts: a **draft `SMDISP.SYMS`** holding the 17 supported
bindings, a **source-derived census** of external-reference sites across all 22 display files,
and **one preselected whole-routine test** that reads the draft include itself (not a parallel
copy of the table inside `BINDINGS.md`). Do not expand to every trusted file yet — the census
ranks whether chasing an open name (B) or repairing a rejected walk (C) buys more coverage.

Details it required:

- A separate **disposition ledger for all 24 names** with provenance for each value and an
  explicit status for the seven unresolved ones. "A surviving declaration is a lead, not
  necessarily a recovered value." No placeholders in the include that an assembler could
  accept as real values.
- Census: count one site per external-symbol occurrence in a value-requiring expression after
  active macro expansion (instruction operand, data initializer, assembly-time expression);
  an expanded use counts at each invocation; comments, unused macro bodies and bare
  declarations do not; a reference inside an equate counts once at its defining expression;
  unresolved names and unalignable files stay in the denominator; if which conditional
  branches belong to the build can't be determined independently of the recovered values, say
  the census is provisional rather than shrink it silently. Sortable by name and file.
- The whole-routine test: routine with several uses of at least two draft bindings, start
  fixed by a CODE entry or by source-derived layout from one; freeze draft, assembler rules,
  comparison span and unsupported policy **before** looking at the target words; report both
  word counts and external-site counts; pass = predeclared external uses verified and no
  supported word mismatches; unsupported words elsewhere stay visible; a run that skips the
  external uses it was chosen to test is inconclusive, not a pass.

## What the pilot established (its correction)

- Correct framing: **49 exact out of 49 supported words, with 49 of 50 supported** — not
  "49/50 exact". And this is stronger evidence for the *combined encoding and layout
  machinery* than for the include: a local jump tests a forward label without testing any
  external binding, and repeated calls through one cell don't independently corroborate its
  address.
- It refines its own word "held-out": freezing bindings gives a **cross-file transfer check**;
  FPCLAS.SR informed the alignment rules, so it is not a clean hold-out. Separate **24/24
  dispositioned** from **functionally complete** — you can disposition a name as unresolved;
  that closes a ledger entry, not a build dependency.
- Clean hold-out criterion: a target whose image words and alignment results informed neither
  the rules nor the bindings tested; reading its source as assembler input is fine; using its
  image to tune rules, choose a span, or recover a binding is not. If nothing suitable
  remains, report a **leave-one-unit-out binding test** under the developed dialect — still
  useful, but not a clean hold-out of the whole method.

## Failure mode named

- **An exact word can fail to distinguish the right binding from a wrong one**: if an operand
  emits only part of a value, two candidates produce the same bits; matching `JSR @name`
  verifies the encoded reference to a local cell without verifying the cell's contents.
  Record what each comparison actually constrains; don't promote an operand match into proof
  of a full symbol value or an indirect target.

## Statistic to publish

**`V / N external-reference sites verified`**, remainder broken out as **mismatched,
unsupported, untested**. `N` from the 22 sources for the declared display-build configuration.
A site counts in `V` only when the draft supplies the value and an independently anchored
comparison checks the emitted field or assembly-time effect. Separately report how many
verified sites were genuinely held out. "Functionally complete for this display include" only
at `V = N` with no unresolved required names and no mismatched/unsupported/untested sites.

## Wording adopted (verbatim)

> With external bindings frozen from `DSPCH.SR` and equates taken from the surviving
> `SMALL.OPS`, cross-file reassembly matched 49 of 50 instruction words exactly; one word was
> unsupported (`JSR @.ERR`), and none mismatched. The `FPCLAS.SR` fragment had previously
> informed alignment-rule development, so the combined result is not a clean hold-out.
> Separately, the pooled map records 100 bindings, 24 supported across files, with no
> conflicts observed in the accepted evidence. It supplies candidate values for 17 of the 24
> external names referenced by the display sources.
