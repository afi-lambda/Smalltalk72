# Design review — removing the concrete Display from the evaluator / console-only use

## Background (verified from source at HEAD 4a8a8d6, code at 75ab291)

Smalltalk-72 Python model in `/home/alain/smalltalk72-nova-sources`, branch
`docs/image-recovery`. Read `docs/PLAN_ui_evaluation_separation.md` and
`docs/review/NOTES_ui_evaluation_separation_r2.md` for the previous cut: `press`
(the typed-line console transaction) lives in `tools/st72/session.py`; `doit`,
`keyboard_loop`, `EVAL`, and all CODE handlers remain in `tools/st72/model.py`;
façade is `tools/st72_handlers.py`; synchronous renderer is `tools/st72/display.py`.
Gates at code HEAD: quality `--verify` GREEN 11/11, 99/99 checks, 125 pytest, eval
parity 35/35, display parity 0 differing, recovery 7/7, manifest clean.

Current dependency facts:
- `tools/st72/model.py` imports `from st72.display import Display` at module level
  and `Interp.__init__(self, src="", display=None)` executes
  `self.display = display if display is not None else Display()`.
- `Display` is pure Python (no pygame): 512x684 framebuffer, glyph/drawing/error
  frame/compose methods; `tools/st72_pygame.py` is an optional front end using the
  façade; parity tools drive the model headlessly.
- `Interp` has 36 slots including `display`, `lines`, `cur`, `out`, `buf`, `waiting`,
  `kbq/kbpr/kbpw`, `mouse`, `dhite`, `last_result`, etc. `press` uses
  `m.display.add_error_line/close_error_frame/compose/error_frame/open_error_frame`;
  `model` handlers use `m.display.char_cell, char_width, clear, clear_rect_clipped,
  cursor, draw_glyph, draw_out_text, draw_text, fill_rect, frame_layout, frame_rect,
  frame_text, move_rect, rect_intersection, screen_rect, set_frame_last,
  set_frame_text, turtle_line, window_rect`.
- `doit(m, line)` runs `EVAL`, assigns `last_result`, and calls `DSPCH` to display
  the result; `DSPCH`/`TURTL`/`MOUSE`/`STCLR` etc. query display geometry/state and
  some return values depend on those queries. `press` catches `ST72Error`, manages
  echo/transcript/error continuation, and composes at existing points.
- Previous round-2 advice said: stop after `press`; use the existing
  `Interp(display=...)` injection point first; move the runtime import into the
  no-display constructor branch only if importing `st72.model` must work without
  loading `st72.display`; only move default construction to composition if a real
  backend/import constraint appears. It warned not to add ports/Session framework.
- `tools/quality.py` currently has fresh-process/AST checks that `st72.model` loads
  no session/façade/checks/pygame/front ends, but it DOES allow `st72.display`
  today; session/façade/checks must load no pygame.

The user now asks: **“can we use evaluator in console only?”** and then **“explain
how to remove Display”**. We need advice on whether and how to remove the concrete
`Display` dependency without breaking the model's synchronous display semantics,
and whether a console-only or no-display backend is a real, bounded next slice.

## Questions (answer each; prose only, no patch)

1. Does “console only” / “remove Display” require code changes at all, given that
   `Display` is pure Python and headless, or is the real requirement missing: a
   terminal backend, renderer-free import, or no-framebuffer evaluator? State the
   minimal interpretation you would implement, and what you would refuse.
2. If a bounded slice is justified, choose and rank concrete options:
   (a) lazy-import `Display` inside the `display is None` branch only;
   (b) move `Display`/`ErrFrame`/`DspFrame` behind a small protocol in a neutral
   module and inject the display from the composition site, removing default
   `Display()` from `model.py`;
   (c) add a `ConsoleDisplay`/`NullDisplay` backend implementing the queried
   methods and let callers pass it;
   (d) something smaller or larger. Name the exact module/dependency direction and
   what stays on `Interp`.
3. Which display methods/queries are semantically load-bearing for evaluation
   versus pure rendering? Is a no-op display safe for `doit("3+4")` and general
   handlers, or must the backend preserve geometry/frame/error-frame/cursor state?
   Identify the exact handler/query risks and the smallest console backend contract
   you would require.
4. If a protocol is added, where should `ErrFrame`/`DspFrame` live to get a true
   renderer-free `model` import? Should `session.press` keep calling
   `m.display.compose/error_frame` directly or use a narrower interface? Keep `press`
   as a console transaction; do not propose a general ports/Session framework unless
   strictly necessary.
5. What should `doit`/`DSPCH` and `press` do in a console-only configuration:
   still update `last_result`/lines, print text via the backend, skip drawing
   silently, or something else? How do we preserve the 35 parity cases and 99 checks
   while testing the no-display path without pretending parity covers it?
6. Give the acceptance evidence and failure sensitivity you would require: imports/
   AST in fresh processes, injection identity, behavior of every display-querying
   handler, error-frame continuation, manifest drift rules, and a statistic that
   would convince you the separation is real. Also give a publication sentence and an
   explicit stop line/revisit trigger.

Verdict first. If the right call is “do nothing yet, current Display is fine”, say so
plainly and name the concrete requirement that should trigger action.
