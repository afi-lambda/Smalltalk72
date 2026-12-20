# Plan — UI/session separation: extract the `press` console transaction

Hand-written; **Phase 0**, **Phase 1** and **Phase 2** done (2026-12-20): the
transaction is audited below and pinned by 8 characterization tests; `press` now lives
unchanged in `tools/st72/session.py` as an ordinary function, `tools/st72/model.py` no
longer binds it, and no behaviour changed. Phase 2 added fresh-process/AST import-edge
and façade checks to `tools/quality.py`, the §13 ownership table/entry points and
stale-doc reconciliation. Source:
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

## Phase 0 — pin the transaction (no behaviour change) — **done**

Audited 2026-12-20 against `tools/st72/model.py` (`press` 1529-1583, `doit` 3269-3284,
`keyboard_loop` 3287-3303, `put_kb`/`KBCKC`/`TTGETC` 408-434, `KYBD` 2985-3003, `DSPCH`
3006-3050, `XPAND` 2025-2041, `FILIN` 2204-2235, `Interp.__slots__`/`__init__` 285-326)
and `tools/st72/display.py` (`Display` 119-563). No code moved, nothing changed; the
findings below are the contract Phase 1 must preserve verbatim.

- [x] normal line path, caught evaluator error, handler-raised error text, already-open
      continuation (incl. the continuation branch's `out` checkpoint/rebind, the
      200-line history cap and its point of application);
- [x] `ST72Error` reset: exact slots cleared vs kept;
- [x] keyboard `kbq`/`kbpr`/`kbpw`, `buf`/`waiting`/`tget`, mouse read semantics,
      `files`/`FileState`/`file_in`, `last_result`, `dhite`/`XEQ`;
- [x] Display-owned `ErrFrame`, `DspFrame`, cursor/window/frame state, snapshot and
      buffer aliasing;
- [x] characterization tests at the existing `RecordingDisplay` injection point.

### `press` — the exact transaction

1. `code = 10 if ch in ("\\", "\n") else ord(ch)`; `before = len(m.out)` — an **index
   checkpoint into the live list**, not a copy.
2. `put_kb(m, code)` — writes `kbq[kbpw]`, `kbpw = (kbpw + 1) % 0o100`. The key is enqueued
   *before* the `try`, so the catch cannot swallow it.
3. `keyboard_loop(m)` inside `try/except ST72Error`. The loop drains the whole queue:
   `m.value = 0` → `KYBD` → `TTGETC` = `KBCKC` (reads `kbq[kbpr]`, advances `kbpr`); `None`
   ⇒ `m.waiting = True` and return; `10` ⇒ `doit(m, m.buf)` then `m.buf = ""` (the clear
   runs only if `doit` returns); anything else ⇒ `m.buf += chr(r)`, `m.a0 = r`,
   `DSPCH(m, echo=True)`.
4. `except ST72Error as e: err = e` — nothing is undone here.
5. `new = "".join(m.out[before:])` — exactly the text this one press added (echoes and/or
   the result line).

Then, for `code == 10` (`typed = m.cur`):

- **already-open frame** (`m.display.error_frame() is not None`, queried *after* the
  loop): `add_error_line("in", typed, True)` and
  `add_error_line("out", str(err) if err else new, False)` on the **display's** record;
  then clear `buf`, `cur`, `out` (rebind) and `msg`; `compose`; return. Left untouched:
  `lines`, `value`, `last_result`, `frames`, `src`, `pos`, `waiting`, the queue, `tget`,
  `files`, `file_in`, `mem`, `glob`, `dhite`, `mouse`.
- **otherwise** append `("in", typed, True)` to `m.lines` first, then:
  - `err`: `open_error_frame(str(err), " ".join(_tokenize(typed)))` — content is the
    token-normalized line; then reset exactly `buf`, `cur`, `value=None`,
    `last_result=None`, `frames=[Frame("eval")]` (a **new list**, nested frames dropped),
    `pos=0`, `src=""`, `waiting=False`, `out=[]` (rebind), `msg=None`.
  - no err: `close_error_frame()` (a no-op — the guard above proved none is open), then
    append `("out", new, False)`. `m.out` is **not** cleared on this path.
  - `m.cur = ""` again; then the history cap `if len(m.lines) > 200: del m.lines[:-200]`
    — applied *after* both appends, only on this non-continuation do-it path.
- **non-enter**: `m.cur += new or ch`.

One `m.display.compose(m.lines, m.cur)` closes every path.

Behaviour that is easy to lose in a move (all pinned by the new tests):

- `m.value` read after `press` is **0**, not the result: the loop's next iteration sets
  `m.value = 0` for `KYBD` and returns on the empty queue. The observation is
  `last_result` / `lines` / `out`; `doit`'s own return value is visible only to a direct
  caller.
- `last_result` is assigned in `doit` after `EVAL` and before result `DSPCH`; a raising
  `EVAL` leaves the previous value in place; only `press`'s caught-error branch sets it
  `None`. The continuation branch never resets it (an error inside an open frame keeps
  the previous observation).
- `close_error_frame()` on the success path is unreachable in effect: that branch is
  guarded by `error_frame() is None`, and no handler opens or closes a frame. Once
  opened, the model never closes it. Pinned as-is; **not** changed in this slice.
- `typed = m.cur` is the console echo text (written only by `press`); the machine's line
  is `m.buf` (written only by `keyboard_loop`/`doit`). One key per press keeps them equal;
  with a queue that already holds characters they diverge and the in line/frame content
  are built from `cur` (possibly empty) — verified and pinned.
- `waiting` is set `True` by `KYBD` on the empty queue and set `False` only by the
  caught-error branch, so it is `True` after a successful line and `False` after an error
  until the next press.
- The evaluator reset is a fresh-**evaluator** reset on the same `Interp`: kept are
  `kbq`/`kbpr`/`kbpw` (pending input is never flushed), `tget`, `files`, `file_in`, `mem`,
  `glob`, `atoms`, `lines`, `trace`, `cry`, `skip`, `halted`, `pc`, `xeq_next`, `dhite`,
  `display`, `mouse`, `self_val`, `inst`, `seqpos`.

### Input, storage, results, geometry

- **Queue**: `kbq` is a dict of `0o100` cells, `kbpr`/`kbpw` start at `0o60` and wrap mod
  `0o100`; `KBCKC` compares pointers only and reads `kbq.get(pr, 0)` — cells are never
  cleared; `put_kb` only writes and bumps `kbpw`. `press` touches the queue only through
  `put_kb`.
- **Mouse**: `MOUSE` (CODE 35) owns the 0-9 range check and its QERR text;
  `MouseInput.read` does the read (args 0-7 `(~btn) & arg`, 8 `x - _mouse_x_adjust(tab)`
  = 32 with the default DCB word `0o1040`, 9 `y`) and mutates nothing.
- **Storage**: `FCODE` owns `m.files` (name → `FileState(words, pos, ro)`); `FILIN` owns
  `file_in` and `tget` (`"FGET"` on success, `"TTGET"` restored on either failure).
  `tget` and `file_in` are written only — no model reader exists (checks/tests read
  them). `press` touches neither.
- **`dhite`**: 684 at boot, written *and* read only by `XPAND` (`max(56, dhite - arg)`).
- **`out`**: model output with a console consumer; the normal path accumulates across
  lines, which is why the transaction uses an index checkpoint instead of a copy.

### Display-owned state and aliasing

- `_words` is the 512x684 word bitmap; `compose` and `clear` **replace** the list,
  `framebuffer()` returns a **copy**, `word()`/`pixel()` read live. Writes are visible to
  the next read with no flush.
- `_cur_x`/`_cur_y` (16, 543) are the model output cursor; `draw_text` at the cursor
  advances it (so echoes consume output-row space), `draw_out_text` does not.
- `_error: ErrFrame | None` is the open-frame record; `error_frame()` returns a
  **snapshot** (`ErrFrame(err, content, list(lines))`), `add_error_line` only appends
  while open, `open_error_frame` replaces, `close_error_frame` drops it.
- `_dsp: DspFrame(buf, last, frame, window, mood)` is reachable only through the frame
  cell queries; `compose` reads `_error` but never the model.
- `compose` items are `[None] + lines` while a frame is open (no live input line — the
  frame draws `cur` itself at `y_input+28`) and `[None] + lines + [("in", cur, False)]`
  otherwise; `items[-WINDOW_SLOTS:]` scrolls the banner off after 12 slots; the frame is
  anchored at the last visible slot.
- `Interp.lines`/`cur` are passed by reference and only read; `m.out` is checkpointed by
  index, so anything `EVAL` appends during a transaction is inside that transaction's
  `new`.

### Discrepancies between the brief/advice and the source

1. *"a handler-opened error frame"* — no handler opens a frame; only `press` calls
   `Display.open_error_frame`. A handler's QERR text reaches `press` as `ST72Error`.
   The reachable equivalent is `FILIN` with no file argument (`@CODE 16` →
   `"filin choked!"`), covered through the normal handler path.
2. *"`XEQ` uses a display-related value" / `dhite` read by `XEQ`* — not in this source:
   `XEQ`/`_nova_exec` never read `m.dhite` or `m.display`; `dhite` is read and written
   only by `XPAND`. There is no read-after-write `XEQ`/`dhite` coupling to pin.
3. *"checking frame status before keyboard execution" as a failure-sensitivity target* —
   behaviour-equivalent here: nothing inside `keyboard_loop` opens or closes a frame
   (only `press`, after the loop), so hoisting the `error_frame()` query above `put_kb`
   leaves the whole suite green (verified locally, not committed). The ordering that
   does bite: in line before the frame opens and before the compose, result `DSPCH`
   before the final compose, continuation lines before that compose, resets only on the
   paths above, cap after the appends.
4. *the history cap's "point of application"* — present, and applied only on the do-it
   non-continuation path; the continuation branch returns before it and never appends to
   `lines`, so its position relative to that branch is unobservable.
5. The docstring's *"reset to idle (like a fresh Interp)"* is true for the evaluator slots
   only, not for the queue, storage, `tget`, `dhite` or the `Interp` object itself.

### Characterization tests and local failure sensitivity

`tests/test_display_ordering.py` gains 8 cases at the existing `RecordingDisplay`
injection point, with the real queue (`put_kb`/`KBCKC`) and the real mouse record — no
fake protocols, no module globals patched: non-enter echo; successful line; caught
evaluator error (reset vs kept identity, including `files`/`file_in`/`tget`/`mem`/`glob`/
mouse/`dhite`); a handler's QERR text; the already-open continuation (frame record only,
main history/frames/`last_result` untouched, error-in-frame keeps the observation);
pending input across a caught error plus `cur` vs `buf`; the 200-line cap; direct `doit`
without any console module. 117 → **125 tests**.

Local mutants (not committed) that the new tests catch: `m.out` reset removed from the
error branch, removed from the continuation branch, continuation resetting the
evaluator, `compose` moved before the in line, the cap removed, the error branch
flushing the queue, wholesale storage reset. The one mutant that survives is the
unobservable hoist in discrepancy 3.

Gate: `st72_handlers.py --verify` 99/99, `pytest tests/` 125 passed, `quality.py
--verify` GREEN (full run; `--fast` skips only eval_parity).


## Phase 1 — move `press` — **done**

Moved 2026-12-20 without behaviour change: `tools/st72/session.py` defines `press`
verbatim apart from its imports (`Frame`, `Interp`, `ST72Error`, `_tokenize`,
`keyboard_loop`, `put_kb` from `st72.model`; it does not import `doit`, a front end or
the façade). `model.py` no longer defines `press`; the façade re-exports
`press` from `st72.session` (`st72_handlers.press is st72.session.press`,
`st72_handlers.doit is st72.model.doit`, `st72_handlers.Interp is
st72.model.Interp`). Direct importers updated (`tests/test_display_ordering.py`
imports `press` from `st72.session`; `test_st72_package.py` includes `st72.session` in
the façade-identity package tuple; `tools/eval_parity.py` docstring points at
`st72.session.press`). The direct-`doit` characterization test checks the no-console
import in a fresh subprocess because the test module itself now imports `press`.
`tools/quality.py` scope includes `tools/st72/session.py` (zero ruff/mypy findings);
`baseline_manifest.py` already globs `st72/*.py`, and the manifest was regenerated.
`docs/ARCHITECTURE.md` §13 module map/dependency direction and the explicit `press`
location in `docs/PYTHON_HANDLERS.md` were updated; `docs/README.md` plan row now says
Phase 0 and Phase 1 done. Gates: compileall OK, ruff/mypy 0, 99/99 handlers, pytest
125 passed, pygame 6/6, quality full GREEN 11/11 (35/35 eval parity), full
manifest `--check` clean (only source hashes/size/lines and the new `st72/session.py`
input entry changed; check IDs/order/results and all digests identical).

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

## Phase 2 — enforce direction and document ownership — **done**

Done 2026-12-20 without behaviour change: `tools/quality.py`'s architecture step now
runs AST import-edge checks (including function-body imports) plus fresh-process
import/API probes (model alone loads no `st72.session`/façade/pygame/front ends;
session, façade and checks load no pygame; façade identities and no façade types;
retired-slot guard unchanged). `docs/ARCHITECTURE.md` §13 records the module map,
dependency direction, entry points `press`/`doit`, constructor dependency and
ownership table; stale 117-test counts and `press` references were reconciled
(`ARCHITECTURE.md`, `PYTHON_HANDLERS.md`, `README.md`, `EVAL_PARITY.md`), and the
baseline manifest was regenerated. `Interp.__slots__` has no diff vs pre-Phase-1.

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
