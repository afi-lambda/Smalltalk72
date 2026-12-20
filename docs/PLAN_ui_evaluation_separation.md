# Plan — UI/session separation: extract the `press` console transaction

Hand-written; **not started** (2026-12-20). Source:
`docs/review/advice_ui_evaluation_separation.md` (openai/gpt-6.2-sol, high
effort) and corrections/evidence in
`docs/review/NOTES_ui_evaluation_separation.md`; brief:
`docs/review/prompt_ui_evaluation_separation.md`.

## Goal and scope

Give console orchestration one named home without pretending evaluator state and
console state are independent. Move `press` out of `tools/st72/model.py` into an
ordinary function `press(m: Interp, ch: str) -> Interp` in
`tools/st72/session.py`.

`press` owns the host character mapping, the output checkpoint, the existing
`ST72Error` catch scope, transcript/error-continuation policy, and the calls to
`compose` at the current observation points. It is a **console transaction**, not a
`Session` object.

Keep in `model.py`: `Interp` and its current slots, `put_kb`, `doit`,
`keyboard_loop`, `EVAL`, dispatch, and every CODE handler (`KYBD`, `DSPCH`, `TURTL`,
`MOUSE`, `XPAND`, `STCLR`/`STCMP`/`STBLT`/`STBCL`, `XEQ`, `FCODE`, `FILIN`, ...).
Keep one synchronous `Display`; keep `Interp(src="", display=None)` and its direct
`Display()` construction dependency. Runtime direction becomes
`session -> model -> display -> constants`; the façade imports what it re-exports.
No `ports.py`, no device adapters, no reverse `model -> session` import.

Explicitly not in this plan: extracting keyboard/mouse/display protocols or a
`Session`/`Console` object; removing UI-looking slots from `Interp`; moving result
formatting out of `doit`; moving CODE handlers; rewriting the keyboard-editor loop;
an output event queue; enums; coverage thresholds; a second renderer; any
`docs/NEGATIVES.md` item. Display-construction inversion is a separate slice only
if a second display implementation or renderer-free machine import becomes a real
requirement; independent console state is separate only if a second console must
live independently.

## Phase 0 — pin the transaction (no behaviour change)

Before moving code, audit the read/write/reset details against `tools/st72/model.py`
and `tools/st72/display.py` and record them (tests and/or plan notes):

- normal line path, caught evaluator error, handler-opened error frame, and
  already-open continuation branch of `press` (including the continuation branch's
  `out` checkpoint/rebind, history cap and its point of application);
- `ST72Error` reset: what is cleared, what keeps identity/content, and what the next
  input observes (fresh-like reset is not permission to replace `Interp` or reset
  every slot);
- keyboard queue `kbq`/`kbpr`/`kbpw`, `buf`/`waiting`/`tget`, mouse read semantics,
  `files`/`FileState`/`file_in`, `last_result`, `dhite`/`XEQ`;
- Display-owned `ErrFrame`, `DspFrame`, cursor/window/frame state and snapshot or
  buffer aliasing.

Extend `tests/test_display_ordering.py` (recording `Display`, existing injection
point) to cover: non-enter echo, successful line, evaluator error, handler-opened
frame, already-open continuation, direct `doit` without importing Session. Assert
relative ordering and immediate visibility, not every incidental renderer call.
Keep the real keyboard queue and mouse record; do not introduce fake protocols.

Gate: existing 117 tests plus new characterization tests pass; quality GREEN 11/11.

## Phase 1 — move `press`

1. Create `tools/st72/session.py` with the moved `press` body unchanged apart from
   imports. Import from `model.py` only what `press` actually calls (`put_kb`,
   `keyboard_loop`, `ST72Error`, and the existing tokenizer helper for the error
   diagnostic); do not import `doit` (press does not call it), implement a console
   tokenizer, or import a front end.
2. Remove the `press` binding from `tools/st72/model.py`. Update every direct
   importer: `tests/test_display_ordering.py` currently imports `press` from
   `st72.model`; `tools/eval_parity.py` docstring says `st72.model.press` (code uses
   the façade); `tools/st72_handlers.py` re-exports `press` from `st72.session`.
   Keep `st72_checks.py` and `st72_pygame.py` through the façade or direct
   `st72.session` as appropriate; never add `model -> session`.
3. Keep compatible identities: `st72_handlers.press is st72.session.press`,
   `st72_handlers.doit is st72.model.doit`, `st72_handlers.Interp is
   st72.model.Interp`; existing CLI and import styles unchanged.
4. Update `tools/quality.py` lint/type pinned scope and `mypy.ini`/architecture
   expectations for `st72.session` as needed (strictness for session can match the
   façade/default mode; zero ruff/mypy findings). Include `session.py` in
   `baseline_manifest.py` model inputs if it enumerates files explicitly.
5. Gates: compileall, ruff/mypy zero, 99/99 `st72_handlers.py --verify`, pytest
   (117+), pygame 6/6, display parity, eval parity 35/35, recovery 7/7, quality
   GREEN 11/11. Regenerate manifest; expect only source lines/hashes/`repo.head`
   drift, same check IDs/order/results/digests.

## Phase 2 — enforce direction and document ownership

Add fresh-process import/API checks to `tools/quality.py`'s architecture step:

- importing `st72.model` does not load `st72.session`, the façade, pygame, or a
  front end (include function-body imports via AST edges, not only module-level);
- importing `st72.session`, the façade, and checks on the headless path loads no
  pygame;
- façade identities above; no type defined in the façade;
- existing retired-screen-slot guard stays; this slice introduces **no
  `Interp.__slots__` diff** (review check, not a permanent freeze).

Add to `docs/ARCHITECTURE.md` §13: `session.py` in the module map, dependency line
`session -> model -> display -> constants`, supported entry points `press` (session)
/ `doit` (model), and a compact ownership table recording that logical
responsibility is not a slot move (engine/evaluator state, model-visible device
state, console transcript `lines`/`cur`, display state, storage state). Update
`docs/README.md` and `docs/PYTHON_HANDLERS.md` references as needed; update
`docs/PLAN_model_architecture.md` only to point to this follow-up if it mentions the
stop line. Regenerate manifest only for legitimate drift; review the diff.

## Evidence and acceptance

- Behavioral denominator: all 35 named typed-line/session cases at unchanged
  observation points, each matching all 21,888 words, plus the separate
  display-parity comparison with zero differing words at the existing point. Keep
  the ordered 99 checks, manifest semantics, recovery closure 7/7, pytest suite, and
  quality GREEN 11/11. The 117 tests are a baseline, not a quota.
- Seam evidence: transaction tests with the recording `Display` at the existing
  injection point; failure sensitivity demonstrated locally (not committed):
  moving compose before result `DSPCH`, inspecting frame status before keyboard
  execution, appending continuation output to normal history, wholesale reset on a
  caught error, or clearing pending queue/storage on the wrong path must each fail
  the seam tests. Include a read-after-write `XEQ`/`dhite` case.
- Boundary evidence: fresh subprocess import edges, façade identities, no
  façade types, headless no-pygame import; `Interp.__slots__` unchanged in this
  slice. Do not require zero UI-looking slots, fake implementations for every
  device, a second renderer, or target line counts.
- Publication sentence (reviewer wording): “The Python model separates typed-line
  console orchestration from the recovered execution loop while retaining
  synchronous display effects and the existing `press`/`doit` entry points. All 35
  session framebuffer comparisons and the separate display comparison remain
  word-for-word identical at the existing observation points.”

## Stop line and revisit trigger

Stop once `press` has one home, `model.py` does not depend on that home, handler
provenance and compatibility are intact, seam tests show ordering and continuation
did not move, and the ownership table/documentation matches the code. If the
extraction does not make the code easier to follow without compatibility shims, keep
the original boundary.

Reopen only for a concrete need: an independent display implementation or
renderer-free machine import (display-construction inversion), independently lived
console state/replaceable console (read/write audit; extract only state with a
single owner), or a demonstrated change that still forces presentation policy into
recovered handlers. None alone justifies a general session framework.
