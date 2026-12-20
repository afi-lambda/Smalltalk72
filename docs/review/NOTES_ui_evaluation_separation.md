# Notes on the UI/evaluation separation review

Prompt: `docs/review/prompt_ui_evaluation_separation.md` (sent verbatim).
Answer: `docs/review/advice_ui_evaluation_separation.md` (openai/gpt-6.2-sol,
high effort, 2026-12-20; 3,311 prompt / 6,828 completion / 3,138 reasoning tokens,
104.7 s, $0.076556).

## Verdict

**Do not make `Interp` UI-free.** The reviewer rejects the proposed
`ports.py`/`Session`/three-adapter refactor as over-engineering with no named
consumer. The one step worth taking now is narrower: move `press` into
`tools/st72/session.py` as an ordinary function — the console transaction that owns
host character mapping, the output checkpoint, the exception catch scope, transcript
and error-continuation policy, and composition at the current points. Keep `doit`,
`keyboard_loop`, all CODE handlers and the current `Interp` slots in `model.py`;
keep one synchronous `Display`. Describe the result as **console orchestration
separated from image execution**, not a standalone evaluation engine. Stop there.

If a second display implementation or renderer-free machine import becomes a real
requirement, do **display-construction inversion** as its own slice (one structural
display protocol over the operations handlers actually call, constructor injection
traded explicitly against `Interp()`'s direct `Display()` construction). Neither
requirement justifies a general session framework.

## Corrections to the brief / my assumptions

- My tentative plan claimed engine must have no UI slots and proposed
  `KeyboardPort`/`MousePort`/`DisplayPort` + `Session` object. The reviewer struck
  "engine has no UI slots" from acceptance and said no `ports.py`, `Session` object,
  or keyboard/mouse adapters is justified in this cut.
- Field-access counts in the brief are line occurrences, not unique call sites or a
  migration estimate. The real audit is read/write order, survival across errors,
  and which objects keep identity — not sorting fields by UI-ish names.
- `tget`, `out`, `trace`, `skip`, `cry`, `mem`, `files`, `file_in` are also in the
  audit even though none should move now. `out` is model output with a console
  consumer (not an event queue). `dhite` is model-visible state read by `XEQ`; do
  not replace it with live display geometry. `last_result` is assigned after EVAL
  and before result display, not interchangeable with the exception-interrupted
  press return.
- Display's own live cursor/window/frame state and mutable snapshot/buffer aliases
  are not visible in the `m.display` grep count and need a source audit.
- `doit` stays the image's do-it operation (assigns `last_result`, runs `DSPCH`
  including numeric/boolean distinction and the `None` path), not a pure
  `evaluate(text)`. Moving result formatting out is not required for a clean
  boundary.
- `model.press` has a direct importer today: `tests/test_display_ordering.py` imports
  `press` from `st72.model`; `eval_parity.py`'s docstring also says
  `st72.model.press` (code uses `H.press` through the façade). Before removing the
  model binding, redirect these and check for other imports; keep `st72_handlers.press
  is st72.session.press`, `st72_handlers.doit is st72.model.doit`,
  `st72_handlers.Interp is st72.model.Interp`, and do not add a reverse import
  `model -> session`.
- The reviewer reviewed only the supplied snapshot and could not verify every
  read/write/reset detail; the first batch must verify the concrete behavior
  (especially the continuation branch's `out` checkpoint/rebind, the fresh-like
  `ST72Error` reset, `last_result`, XEQ/`dhite`, keyboard/mouse queue semantics and
  file state) against the source.
- Prior advice against a keyboard-editor rewrite or event bus stands unchanged.

## Recommended order if executed

1. **Characterization + move `press`.** Add/keep characterization tests against the
   current code (recording `Display` at the existing injection point: non-enter echo,
   successful line, evaluator error, handler-opened frame, already-open continuation;
   assert relative ordering/visibility, not every incidental call). Move `press` to
   `tools/st72/session.py`; update façade/exports/tests/docstring; keep all existing
   gates green (no deliberately failing phase).
2. **Wire exports and enforce direction.** Fresh-process import-edge checks (model
   does not import session/façade/pygame; session→model→display→constants;
   façade identities; no façade types; existing retired-screen-slot guard; this cut
   has no `Interp.__slots__` diff). Add ownership table and exact entry points to
   `ARCHITECTURE.md` §13 / handoff docs; regenerate manifest only for legitimate
   source-line drift, never to bless behavior changes.
3. **Stop.** Reopen only for a concrete need: independent display implementation or
   renderer-free machine import (display inversion), independently lived console
   state/replaceable console (read/write audit, extract only state with a single
   owner), or a demonstrated change that still forces presentation policy into
   handlers.

## Evidence the reviewer would accept

- Behavioral denominator: all 35 named typed-line/session cases at unchanged
  observation points, each matching all 21,888 words, plus the separate
  display-parity comparison with zero differing words at the existing point; keep
  ordered 99 checks, manifest semantics, recovery 7/7, pytest suite, quality GREEN.
  The 117 tests are a baseline, not a quota. Do not require zero UI-looking slots,
  fake implementations of every device, a second renderer, or target line counts.
- Transaction seam tests using the real keyboard queue and recording display double;
  failure-sensitivity demonstrations (moving compose before result DSPCH, checking
  frame status before keyboard execution, appending continuation to normal history,
  wholesale reset on caught error, clearing pending queue/wrong storage reset must
  fail the tests). Mutants need not be committed.
- A moved `press` can pass all framebuffer comparisons while leaving a reverse
  import through the façade; a correct import graph can coexist with wrong reset
  order or a batching port. Keep import/API, ordering/visibility, and parity as
  distinct evidence.

## Suggested publication sentence (reviewer's wording)

"The Python model separates typed-line console orchestration from the recovered
execution loop while retaining synchronous display effects and the existing
`press`/`doit` entry points. All 35 session framebuffer comparisons and the separate
display comparison remain word-for-word identical at the existing observation
points."

## Status

Review recorded; no code changes made. Plan written as
`docs/PLAN_ui_evaluation_separation.md` (status: not started). Awaiting decision on
execution.
