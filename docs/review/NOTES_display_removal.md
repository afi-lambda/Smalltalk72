# Notes — display removal / console-only review

Hand-written. Brief: `docs/review/prompt_display_removal.md` (5,509 bytes, sent
verbatim). Answer: `docs/review/advice_display_removal.md` —
`openai/gpt-6.2-sol`, effort high, 80.2 s, prompt 1,352 / completion 4,254 /
reasoning 2,383 tokens, cost $0.0459185. Status: advice taken, **no code
changes**; current `Display` stays.

## Verdict adopted

**Do nothing to `Display` yet.** The evaluator already runs headlessly: `Display`
is a synchronous in-memory Python renderer, not a window or a pygame dependency.
“Console only” needs to be stated as one of three distinct requirements, each with
a different slice:

- terminal frontend (presentation): a thin adapter outside `model.py` calling
  `session.press` and presenting transcript/errors; no model change;
- import-only: move `from st72.display import Display` into the
  `display is None` branch (option a); `Interp()` still imports/creates Display;
- no framebuffer: inject a stateful pixel-free backend through
  `Interp(display=...)` (option c), chosen at the terminal entry point; avoid
  `NullDisplay` naming if it must keep state;
- prohibit the model from selecting any concrete renderer: option (b), move
  default construction to callers/factory at the composition boundary and migrate
  all default-construction callers; a protocol documents the dependency but does not
  remove it.

Do not implement removal by setting `m.display = None`, scattering guards through
handlers, or bypassing `DSPCH`; those can alter evaluator behavior.

## Corrections / details from the answer

- A pixel-free backend must preserve **observable behavior**, not just omit pixel
  writes: reference-compatible `char_cell`, `char_width`, `screen_rect`,
  `window_rect`, `rect_intersection`; audit `frame_layout`, `frame_rect`,
  `frame_text` at call sites; preserve logical frame text/selection/position,
  `set_frame_last`/`set_frame_text` effects, and logical cursor behavior without
  duplicating `Interp.cur`. Keep the model's geometry (not terminal rows/cols);
  pixel storage/rasterization can go.
- Audit `DSPCH` placement/advancement/frame behavior, `TURTL` coordinate/bounds
  and returns, `MOUSE` geometry decisions, and `STCLR` state left for the next
  operation. An all-no-op backend is not supported even for `doit("3+4")`: EVAL can
  set `7`/`last_result` before `DSPCH` fails on result display.
- If a shared protocol is warranted, put it in a neutral
  `tools/st72/display_contract.py` importing no `st72.display`; move
  `ErrFrame`/`DspFrame` only if shared, keep renderer-private records in
  `display.py`, re-export public names. Keep `press` calling `m.display.compose`,
  `error_frame`, and error-frame lifecycle directly in the existing order; a
  separate session interface buys nothing.
- Keep `doit`/`DSPCH` on the existing path; preserve `last_result` timing, lines
  updates, and error behavior. Neither evaluator nor backend prints to stdout;
  terminal adapter formats output and avoids stale `last_result` after an error.
- Keep 35 evaluation parity cases and 99 checks on the reference path; test the
  pixel-free path separately against reference logical results/transcript/error
  state/geometry returns/follow-on behavior. Display parity does not evidence the
  alternate backend.
- Acceptance for (a): fresh-process block of `st72.display` while importing
  `st72.model` with injected backend; default-construction test proves import and
  fresh display per instance; identity check including a falsey backend; AST allows
  concrete import only in that branch. For (b): prohibit it anywhere in `model` and
  exercise renderer-free entry point in fresh process. For pixel-free backend:
  inventory every display-querying handler and consumed return/later state; exercise
  normal/boundary, typed-line error opening/continuing/closing frame and compose
  ordering; prove failure sensitivity to wrong metric/off-by-one/dropped frame
  update. Statistic: 100% of audited querying handlers exercised on alternate
  backend, zero concrete `Display` constructions and zero framebuffer allocations on
  that path; zero `st72.display` imports only if required.

## Publication sentence adopted

“The Smalltalk-72 evaluator already runs headlessly without pygame or a window; it
retains an in-memory display to preserve synchronous evaluation semantics.”

## Stop line / revisit triggers

No protocol, backend, or constructor migration for “console only” alone. Revisit
only when a caller needs a terminal frontend, needs `st72.model` to import without
the renderer, cannot allocate the framebuffer, or must own backend selection;
implement only the slice meeting that requirement and stop at the existing
injection point.
