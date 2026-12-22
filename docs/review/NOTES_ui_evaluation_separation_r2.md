# Notes — UI/evaluation separation, round 2 (after `press` extraction)

Hand-written. Brief: `docs/review/prompt_ui_evaluation_separation_r2.md` (5,520 bytes,
sent verbatim). Answer: `docs/review/advice_ui_evaluation_separation_r2.md` —
`openai/gpt-6.2-sol`, effort high, 30.4 s, prompt 1,421 / completion 1,463 /
reasoning 841 tokens, cost $0.018181. Status: advice taken, **no code changes**;
the stop line stands. Commits before the review: `0e91eff`, `c936944`, `eab0dc9`,
`75ab291`.

## Verdict adopted

Item 1: **stop** — the extraction reached the intended boundary; `press` owns the
console transaction, `model` owns execution and synchronous effects, and the model
does not depend on the console layer. It was not meant to be UI-free.

Item 2 ranking: shared state/effect ordering first, concrete `Display`
construction second. Revisit only if a second console must suspend/resume
mid-transaction and demonstrably consumes input twice or loses output on error.
Default `Display()` construction is localized and already has an injection point.

Item 3: use the existing injection point first; a small structural protocol only if
typing blocks a second display; move the runtime import to the no-display branch only
if importing `st72.model` must work without loading `st72.display`; renderer-free
construction only if a real backend/import constraint appears.

Item 5: boundary paths (ordinary input, successful do-it, `ST72Error`, continuation)
with ordered observations at checkpoint, each applicable `compose`, and the next
`KYBD` transition are a stronger denominator than final framebuffer words; import/AST
gate is direct separation evidence, parity is preservation evidence. No extra gate
requested to close this review.

## Corrections / repo-specific findings

- Item 4 is true as a mechanism: `st72.session` imports `keyboard_loop` by name, so
  rebinding `st72.model.keyboard_loop` no longer changes what `press` calls. A grep
  over the repo found **no consumer or test that monkeypatches
  `st72.model.keyboard_loop`** (tests state no monkeypatching of imports/globals;
  `st72_pygame.py`, parity tools, and checks import/call through the façade or
  directly); no change made. If such a seam is ever needed, patch
  `st72.session.keyboard_loop` or test through the façade identity.
- Item 6 wording adopted, with the reviewer's narrowed sentence: "The Python model
  separates typed-line console orchestration from the recovered execution loop,
  retains synchronous display effects, and preserves the façade's `press` and
  `doit` entry points. Across all 35 session parity cases, no framebuffer words
  differed at the recorded comparison points. The separate display parity check
  also reported no differences." This replaces the earlier "word-for-word
  identical at the existing observation points" phrasing where that precision was
  not directly checked as ordered pre/post observations.

## Disposition

- `press` extraction, import/AST architecture gate, §13 ownership table, and tests
  remain as committed at `75ab291`; final full `quality.py --verify` GREEN 11/11,
  125 tests, 99/99 checks, parity 35/35, manifest clean.
- No further slice scheduled. Revisit triggers: a second console requiring
  independent mid-transaction state, a second display backend that cannot use the
  existing `Interp(display=...)` injection point, or a concrete requirement that
  `import st72.model` load no `st72.display`.
