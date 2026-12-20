# Design review: separating the Python Smalltalk-72 UI/session from the evaluation engine

We want your advice on the next architecture step for a Python model of the
Smalltalk-72/Nova image in `/home/alain/smalltalk72-nova-sources` (branch
`docs/image-recovery`, clean HEAD `5079eb3`). Please reason in prose, not a patch.

## What the model is

The upstream `interpreter/` tree is read-only source; `docs/` + `tools/` + `tests/`
are local additions. The Python model transliterates handlers from the recovered
running image (`bkupmem.js`), with `nova_emulator` framebuffer as the parity oracle:
35/35 typed-line/session parity cases match word for word (21,888 screen words each),
separate display parity matches, 99/99 model checks pass, 117 pytest tests pass,
recovery closure 7/7, `tools/quality.py --verify` is GREEN 11/11 (ruff 0, strict mypy
on the three core modules, fresh-process architecture checks, manifest drift check).
`docs/PLAN_model_architecture.md` records seven completed phases and its stop line.
That plan deliberately stopped at a synchronous display boundary, not a full UI
separation. Its prior external review (in `docs/review/advice_model_architecture.md`)
said: prefer a synchronous narrow display object over an output event queue; keep
handler decisions (DSPCH mode meaning, output timing, register/buffer effects) in the
model; move framebuffer ownership/glyph writes/presentation geometry behind the
display interface; refuse a keyboard-loop rewrite, event bus, or general renderer
abstraction; keep `press`/`doit` entry points; acceptance should be 35/35 parity at
the same observation points and no core handler importing the concrete renderer.

## Current state (measured at `5079eb3`)

Package `tools/st72/`:
- `constants.py` 26 lines, leaf.
- `display.py` 613 lines: `ErrFrame`, `DspFrame`, `Display` (framebuffer 512x684,
  cursor, glyph/pixel writes, glyph/char widths, text/out-text, rect fill/move,
  turtle line, DSPCH frame cells/window, `compose(lines, cur)`, error-frame
  open/add/close + snapshots, geometry queries; wrappers for old module functions).
- `model.py` 3389 lines: `Interp`, typed records (`MouseInput`, `FileState`,
  `FileHandle`, `TurtleState`, `Atom`, `Template`, `Instance`, `Msg`, `Frame`),
  tokenizer/EVAL, dispatch tables, all 47 transliterated CODE handlers (55 linked
  slots; `SPLOT` is the only stub), and `press`, `doit`, `keyboard_loop`.
- `__init__.py` 14 lines; `tools/st72_handlers.py` 249-line compatibility façade +
  CLI (`--verify`); `tools/st72_checks.py` 1663 lines (the 99 checks, run in order
  with shared state, descriptions frozen because manifest IDs are slugs);
  `tools/st72_font.py` generated font/banner.
- `tools/st72_pygame.py` 286 lines: real pygame event source + blitter over
  `display.framebuffer()`; `tools/eval_parity.py` 140 lines; `tools/display_parity.py`
  77 lines; `tools/baseline_manifest.py` 714 lines (pins check IDs/descriptions/
  order/results, slot map, code_table/font/banner digests, 35 framebuffer digests,
  display-parity point); `tools/quality.py` 569 lines.
- `mypy.ini`: strict flags for `st72.constants`, `st72.display`, `st72.model`.
- Headless import of model/display/checks loads no pygame. `quality.py`'s fresh-process
  architecture step currently enforces forbidden imports, retired `Interp` screen
  fields, facade identity/no facade types, and headless import.

Dependency direction now: `constants <- display <- model`; façade imports all three;
checks import façade; pygame imports façade; parity tools import façade/st72_pygame;
baseline_manifest imports façade/st72_font/parity tools; quality spawns subprocesses.
`model.py` imports `display.Display` directly at runtime. Display references
`Interp` only under `TYPE_CHECKING`.

`Interp.__slots__` (exact):
```
("a0","a1","a2","a3","value","src","pos","out","trace",
 "kbq","kbpr","kbpw","buf","waiting","cry","skip",
 "frames","glob","self_val","inst","seqpos","last_result","mem",
 "halted","tget","file_in","display","mouse",
 "lines","cur","dhite","files","pc","xeq_next","msg","atoms")
```
`Interp.__init__(src="", display=None)` creates `Display()` if absent; fields include
both VM state and UI/session state: `display`, `mouse`, `lines` (completed line
history `(kind, text, bar)`), `cur` (input line being typed), `buf` (typed line),
`waiting`, `kbq/kbpr/kbpw` (keyboard queue/pointers), `dhite` (display height for
XEQ), `last_result` (value of last do-it, "display"), `tget` (TTGET/FGET).

Key orchestration code in `model.py`:
```python
def press(m, ch):
    code = 10 if ch in ("\\", "\n") else ord(ch)
    before = len(m.out); err = None
    put_kb(m, code)
    try: keyboard_loop(m)
    except ST72Error as e: err = e
    new = "".join(m.out[before:])
    if code == 10:
        typed = m.cur
        if m.display.error_frame() is not None:
            ... m.display.add_error_line("in"/"out", ...) ...
            m.buf = ""; m.cur = ""; m.out = []; m.msg = None
            m.display.compose(m.lines, m.cur); return m
        m.lines.append(("in", typed, True))
        if err is not None:
            m.display.open_error_frame(str(err), " ".join(_tokenize(typed)))
            ...
        ...
def doit(m, line):
    m.src = line; m.pos = 0; m.msg = None; m.a0 = 0; m.value = 0
    EVAL(m)
    m.last_result = m.value
    if m.value is None: return None
    m.a0 = m.value if isinstance(m.value, (int,float)) and not isinstance(m.value,bool) else 0
    DSPCH(m); return m.value
def keyboard_loop(m):
    while True:
        m.value = 0
        r = KYBD(m)
        if r is None: return m
        if r == 10: doit(m, m.buf); m.buf = ""
        else: m.buf += chr(r); m.a0 = r; DSPCH(m, echo=True)
```
UI/session-related CODE handlers in `model.py`: `KYBD` (queue read/TTGETC/KBCKC),
`DSPCH` (number formatting, echo, DSPCH modes 0-8, error frame open), `TURTL`,
`MOUSE`, `XPAND`, `STCLR`/`STCMP`/`STBLT`/`STBCL` (display rectangle/turtle ops);
they call `m.display.*` methods directly. `FCODE` uses `m.files` (`FileState`);
`FILIN` sets `m.file_in`; `XEQ` uses `m.dhite`/`m.display`.

Checks couple to UI fields directly (occurrence-line counts from grep at HEAD):
`display` 48 lines in `st72_checks.py` / 52 in `model.py`; `lines` 11/8;
`cur` 3/8; `buf` 1/6; `waiting` 2/4; `mouse` 3/8; `kbpr` 2/4; `kbpw` 4/4;
`dhite` 4/3; `files` 11/3. `press` is used by many checks and by eval_parity;
`doit` is used by checks. `docs/EVAL_PARITY.md`, `docs/ARCHITECTURE.md` §13 and
`tests/test_display_ordering.py` document observation timing:
`press` → `keyboard_loop` → echo via `DSPCH` → do-it `doit` → `DSPCH` result →
`Display.compose`; error frame opens after input bar, continuation lines append
via `Display.add_error_line`; no flush step; writes visible to next read/compose.
`Display.compose(lines, cur)` rebuilds framebuffer from banner + line history; line
history bounded at 200 in `press`; `ST72Error` resets evaluator state to idle like a
fresh Interp (per press docstring).

Constraints for any change:
- Upstream `interpreter/` read-only; only `docs/`, `tools/`, `tests/` change.
- Every gate stays green and manifest check IDs/descriptions/order/results must not
  change (check descriptions frozen; `tools/baseline_manifest.py --write` regenerates
  digests/source lines only; generated docs/JSON/SVG never hand-edited).
- Do not implement `docs/NEGATIVES.md` items (device IO, exact DSPCH scan conversion,
  allocator overflow table, CFG holes, `SPLOT`, etc).
- No pygame in headless import; keep 35/35 + display parity at same observation
  points; preserve handler provenance docstrings/source citations.
- `press`/`doit` currently are module-level entry points used by checks/parity; a
  façade is allowed to keep public commands stable.
- The user values minimalist architecture and future-agent handoff docs; stop line
  from prior plan: stop when dispatch/provenance are easy to follow, checks outside
  production code, headless parity without a GUI shim, and display changes don't edit
  evaluator internals; do not keep refactoring monolithic-looking historical handler
  code merely because it is monolithic.

## My tentative plan (which I ask you to critique, not accept)

Target: `frontend/parity -> Session/Console -> evaluation engine -> ports`.
Keep all CODE handlers in the engine (their decisions are image semantics), but make
engine hold no UI/session state and import only `ports.py` + stdlib. Add
`tools/st72/ports.py` with `KeyboardPort`, `MousePort`, `DisplayPort`; `Display`/
`Keyboard`/`MouseInput` implement them; `Interp` receives ports. Extract `Session`/
`Console` owning `lines`, `cur`, `buf`, `waiting`, `last_result`, keyboard queue,
mouse, display, error-continuation orchestration (`press`/`keyboard_loop`/`doit`
wrapper); engine exposes evaluation entry point(s) returning value/error, output via
ports. Move `dhite` to UI/display side. Remove concrete display import from engine.
Thin `st72_pygame`/parity drivers to Session + snapshot; enforce engine slots/imports
in `quality.py`. Phase order: contract + failing gates; device ports; extract Session;
invert display import; thin frontends; tests/docs/manifest. Acceptance: checks 99/99,
tests 117+, parity 35/35, display parity 0, recovery 7/7, quality GREEN 11/11, engine
has no UI slots, import direction enforced, ordering tests preserved.

## Questions

1. Is this full UI/evaluator separation the right next step after the completed plan,
   or is it over-refactoring? What is the smallest architecturally honest cut? If you
   would stop at a different boundary (or refuse part of the target), say exactly
   which and why, including whether `ports.py` is worth adding versus only extracting
   Session or only removing concrete `Display` from the engine.
2. Where should the CODE handlers `KYBD`, `DSPCH`, `TURTL`, `MOUSE`, `STCLR`/`STCMP`/
   `STBLT`/`STBCL` live? Keep them in the evaluation engine calling narrow ports, or
   move device-heavy handlers to a UI/device module while preserving dispatch and
   provenance? Give an ownership table for every current `Interp` slot listed above
   (`engine`, `session`, `display`, `port`, `storage`, etc.) and for `ErrFrame`/error
   continuation.
3. Propose the concrete module/API contract (module names, responsibilities, exact
   methods/protocols, which object owns `press`/`doit`/`compose` and observation
   points) with minimal surface area. Address whether `Display` stays one object or
   splits into `DisplayPort`/render vs Session state, and how `compose(lines, cur)`
   / `error_frame` continuation work when Session owns line history but Display owns
   the frame. In particular: does `doit` returning value/error require moving
   `DSPCH` result formatting out of the engine, or can evaluation call a display port
   and still be "clean"? What is the boundary that preserves image semantics without
   a leaky port?
4. What order of batches/commits do you recommend, and which single item has the best
   maintainability/risk ratio to do first? What should be explicitly rejected or
   deferred (event queue, keyboard-editor rewrite, enums, coverage threshold, etc.)?
5. What failure modes/hidden coupling have I missed? Consider observation timing and
   parity, error-frame continuation split between model handlers and Display,
   `last_result`/`dhite`/`XEQ`, `ST72Error` reset semantics, mouse/input queue
   pointers, `FCODE` file state, checks that inspect `m.display`/`m.lines`/`m.cur`
   directly, frozen check descriptions/manifest, façade compatibility, headless
   import, and any circular-dependency trap in a `ports.py`/`Display`/Session split.
6. What evidence beyond pass counts would convince you the separation is real and not
   merely moved code? Name exact architecture/import/slot tests, seam tests (with
   fake ports), mutation/failure checks, and what a wrong implementation would still
   pass. What statistic/check should be the acceptance denominator, and what should
   NOT be required?
7. Paste-check my tentative acceptance wording and propose a narrower defensible
   publication sentence. Also give your stop line and revisit trigger for this
   separation work: when would you stop and declare it done, and what condition
   should reopen it?
8. Check my assumptions/prices: is my list of UI-coupled state complete (did I miss
   `tget`, `out`, `trace`, `skip`, `cry`, `mem`, `files`, `file_in` or something in
   Display)? Are the measured field-coupling counts and dependency claims consistent
   with the design you propose? Explicitly state if any part of the prior review's
   "refuse keyboard-loop rewrite/event bus" advice should be revised now that a
   Session layer is the target.
