# Follow-up design review — after extracting `press` (UI/eval separation, round 2)

You previously reviewed the Smalltalk-72 Python model in
`docs/review/prompt_ui_evaluation_separation.md`; your answer is
`docs/review/advice_ui_evaluation_separation.md` and our corrections/evidence are
`docs/review/NOTES_ui_evaluation_separation.md`. Your verdict was: do not make
`Interp` UI-free; extract `press` as the console transaction, then stop; keep
`doit`, `keyboard_loop`, handlers, and a synchronous `Display`.

We executed that three-phase plan (`docs/PLAN_ui_evaluation_separation.md`, commits
`0e91eff`, `c936944`, `eab0dc9`/`75ab291`, pushed on branch `docs/image-recovery`).
No code in this message is code you need to write; **give prose only, no patch**.

## Current state (all verified from source)

- `tools/st72/session.py` now holds `press(m: Interp, ch: str) -> Interp` as an
  ordinary function; it imports `Frame, Interp, ST72Error, _tokenize, keyboard_loop,
  put_kb` from `st72.model`. `press` retains host character mapping, `put_kb`,
  `keyboard_loop`, the output checkpoint, `ST72Error` handling, transcript/error
  continuation, and calls to `compose` at the existing points.
- `tools/st72/model.py` no longer defines or imports `press`/session. It imports
  `Display` from `st72.display` and has `Interp(src="", display=None)` constructing
  `Display()` when none is passed. `doit`, `keyboard_loop`, `EVAL`, dispatch, and all
  CODE handlers (`KYBD`, `DSPCH`, `TURTL`, `MOUSE`, `STCLR`/`STCMP`/`STBLT`/`STBCL`,
  `XEQ`, `FCODE`, `FILIN`, etc.) remain in `model.py`. Handlers call `m.display.*`
  directly. `Interp` still has the same 36 slots; no state moved.
- `tools/st72_handlers.py` is a type-free façade; it re-exports `press` from
  `st72.session`, and `doit`/`Interp` from `st72.model`; identities checked.
- Front end `tools/st72_pygame.py` and parity drivers import the façade; checks
  `tools/st72_checks.py` import the façade.
- `tools/quality.py` architecture gate now enforces in fresh processes and AST
  edges (including function-body imports): `st72.model` loads no
  session/façade/checks/pygame/front ends/parity tools; session/façade/checks load no
  pygame; façade identities and no façade types; retired screen-slot guard. Runtime
  direction is `session -> model -> display -> constants`.

Audit facts now pinned by 8 characterization tests in
`tests/test_display_ordering.py` (total 125 pytest tests): `press` resets only
evaluator state on `ST72Error` (files/glob/mem/atoms/tget/file_in/dhite/mouse/lines/
trace and queue pointers keep identity); continuation branch touches only the frame
record and clears `buf/cur/out/msg`; 200-line cap applies only on the normal do-it
path; no CODE handler opens an error frame (handler QERR reaches `press` as
`ST72Error`); `XEQ` never reads `dhite`/`display` (`dhite` only read/written by
`XPAND`); `m.value` ends at 0 after `press` because the next `KYBD` zeroes it.

Gates at HEAD `75ab291`: `quality.py --verify` GREEN 11/11 (~123 s): ruff/mypy 0 on
pinned scope, architecture gate, 99/99 checks, 125 pytest, pygame 6/6, display
parity, eval parity 35/35, recovery 7/7, 10 SVGs, manifest match. Manifest check
IDs/order/results/digests unchanged; only source hashes/head metadata drifted.

## Our questions (numbered; answer each explicitly)

1. Does the current code reach your previous stop line? If yes, say so plainly. If
   not, name the smallest concrete issue (not an abstract cleanup) that would justify
   another slice.
2. What is the strongest remaining dependency between UI and evaluator now? Is the
   concrete `model -> Display` import / `Interp` constructing `Display` the main
   one, or is shared state on `Interp` (36 slots including `lines`, `cur`, `out`,
   `buf`, `mouse`, `display`) the bigger practical risk? Rank them and say what
   failure or requirement would justify acting on the top item.
3. If a second display implementation or a renderer-free machine import became a
   real requirement tomorrow, what is the minimal display-construction inversion
   that would satisfy it without turning the model into a ports/Session framework?
   If you think even that should wait, say what evidence should trigger it.
4. We deliberately did not move `doit`, `keyboard_loop`, handlers or any `Interp`
   slot. Do you see a hidden coupling introduced by moving only `press` (for
   example imports, tokenizer sharing, error-frame ownership, test seam, façade
   compatibility) that our audit/tests would miss? Name the exact observation point
   or failure mode to test.
5. What statistic would convince you the separation goal is complete and not just
   "it ran clean"? We currently have 35 named parity cases × 21,888 words plus
   display parity 0 differing, 99 checks, 7/7 recovery, 125 tests, manifest pins,
   quality 11/11, plus import/AST probes. Propose a narrower/stronger denominator if
   ours is not the right one.
6. Is this publication sentence defensible, or should we narrow it?
   "The Python model separates typed-line console orchestration from the recovered
   execution loop while retaining synchronous display effects and the existing
   `press`/`doit` entry points. All 35 session framebuffer comparisons and the
   separate display comparison remain word-for-word identical at the existing
   observation points."

Be concise: verdict first, then corrections/risks, then only concrete next actions if
any. If the right answer is "stop", say so and state the revisit triggers.
