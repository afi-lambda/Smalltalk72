<!-- openai/gpt-6.2-sol, 2026-12-22 21:26, effort high, usage {'prompt_tokens': 1352, 'completion_tokens': 4254, 'total_tokens': 5606, 'cost': 0.0459185, 'is_byok': False, 'prompt_tokens_details': {'cached_tokens': 0, 'cache_write_tokens': 1349, 'audio_tokens': 0, 'video_tokens': 0, 'cache_write_tokens_details': {'ttl_12h_tokens': 0, 'ttl_30m_tokens': 1349}}, 'cost_details': {'upstream_inference_cost': 0.0459185, 'upstream_inference_prompt_cost': 0.0033785, 'upstream_inference_completions_cost': 0.04254}, 'completion_tokens_details': {'reasoning_tokens': 2383, 'image_tokens': 0, 'audio_tokens': 0}} -->

**Verdict: do nothing to `Display` yet.** The evaluator already runs headlessly: the default `Display` is a synchronous, in-memory Python renderer, not a window or a pygame dependency. If “console only” means typing Smalltalk at a terminal and seeing text, add a thin terminal adapter only if one is needed. Change the display dependency when there is a concrete requirement to import `st72.model` without loading `st72.display`, run without allocating a framebuffer, or prohibit the model from choosing a concrete backend. Those are three different requirements.

### 1. What “console only” should mean

For programmatic evaluation, use `doit` with the existing `Interp` and read `last_result` after successful evaluation. For an interactive typed-line console, drive `session.press` and present its logical transcript and errors. Neither requires removing `Display`. A terminal frontend is a presentation choice; framebuffer-free execution is a resource and backend choice.

I would not implement “remove Display” by setting `m.display` to `None`, scattering display guards through the handlers, or bypassing `DSPCH`. Those changes can alter evaluator behavior, not just presentation.

### 2. Ranked options and dependency direction

**First, (d): keep the current backend.** If a terminal adapter is needed, it should sit outside `tools/st72/model.py`, call `tools/st72/session.py` for typed lines, and own terminal I/O. `session` continues to depend on `model`, not the reverse. Keep `display` and the existing interpreter state on `Interp`; there is no reason to move the transcript, cursor, queues, or evaluator state into a new session object.

**For an import-only requirement, choose (a).** Move the concrete import into the `display is None` branch of `Interp.__init__`. Importing `st72.model` and constructing an interpreter with an injected backend then need not load `st72.display`. Default `Interp()` construction still imports and creates a fresh `Display`. This removes the *eager import*, not the model’s concrete dependency.

**For a no-framebuffer requirement, choose (c).** Inject a stateful, pixel-free backend through the existing argument. For example, `tools/st72/console_display.py` could implement the required behavior without importing the concrete renderer; the terminal entry point chooses it, and `model` does not import it. Pair this with (a) only if that path must also avoid loading `st72.display`. I would avoid the name `NullDisplay` if the backend has to maintain real state.

**Choose (b) only if the model must never select or import a concrete renderer.** Move default construction to callers or a factory at the existing façade/composition boundary. The pygame frontend and reference parity tools can choose `Display`; a terminal entry point can choose the pixel-free backend. `model` retains `m.display` but no longer constructs it. A protocol can document that dependency, but a protocol is not what removes it. Audit and migrate existing default-construction callers before changing the constructor contract.

### 3. What a pixel-free backend must preserve

The boundary is **observable behavior versus pixel writes**, not “queries versus commands.” `char_cell`, `char_width`, `screen_rect`, `window_rect`, and `rect_intersection` need compatible answers wherever handlers use them for arithmetic or branching. Audit `frame_layout`, `frame_rect`, and `frame_text` at their call sites rather than classifying them by name. Preserve any frame text, selection, or position state that a later operation reads, including effects of `set_frame_last` and `set_frame_text`. Preserve logical cursor behavior, but don’t duplicate `Interp.cur` or retain renderer-private cursor pixels just for parity.

The handler audit should cover `DSPCH`’s character placement, advancement, and frame/output behavior; `TURTL`’s coordinate and bounds handling and any returned values; `MOUSE`’s geometry-dependent coordinate or hit decisions; and what `STCLR` leaves for the next operation to read. The supplied inventory does not establish the exact query-to-handler mapping, so I would require that mapping from the call sites before approving the backend. For glyph, text, line, fill, move, and clear operations, omit the raster work only after checking whether the caller consumes a return value or a later call observes a state change. Clipping, text advancement, and clearing logical frame state are not necessarily pixel-only work.

An all-no-op object is not a supported backend even for `doit("3+4")`: `EVAL` can produce `7` and assign `last_result` before result display fails in `DSPCH`. The smallest general console contract is reference-compatible metrics and geometry, the logical frame and cursor behavior callers observe, and the error-frame lifecycle used by `press`. Keep the model’s geometry; do not substitute terminal rows and columns. Pixel storage and rasterization can go.

### 4. Where the contract and frame types belong

If a shared protocol is warranted, put it in a neutral module such as `tools/st72/display_contract.py`. Both consumers and backends may depend on it; it must not import `st72.display`. Move `ErrFrame` or `DspFrame` there only if the type is part of the shared contract. Keep renderer-private records in `display.py`. If a record mixes shared logical state and renderer internals, expose only the logical fields consumers actually need. Preserve existing public imports with re-exports where necessary.

Keep `press` calling `m.display.compose`, `error_frame`, and the error-frame lifecycle methods directly. Those calls are already part of the synchronous console transaction. Retain their ordering and compose points. A pixel-free `compose` may do no raster work, but it must still preserve any logical effects its callers observe. A separate session interface buys nothing here.

### 5. Evaluation, terminal output, and parity

Keep `doit` and `DSPCH` on the existing path. Preserve when `last_result` is assigned, the current updates to `lines` and other state where they occur, and existing error behavior. Keep `press` responsible for echo, transcript, and error continuation. Neither the evaluator nor the backend should start printing to stdout: the terminal adapter should present the transcript and logical error text, or explicitly format a successful direct result. That avoids duplicate output and avoids displaying a stale `last_result` after an error.

Run the 35 evaluation parity cases and the 99 checks unchanged on the reference path. Test the pixel-free path separately: compare logical results, transcript and error state, geometry-dependent returns, and follow-on behavior against the reference backend. The reference display-parity result still matters, but it is not evidence that the alternate backend works or that it should produce matching pixels.

### 6. Acceptance evidence and stop line

For **(a)**, use fresh-process tests that block `st72.display` imports while importing `st72.model` and constructing with an injected backend. A separate default-construction test should prove that the import still occurs there and that each default instance gets a fresh display. Verify injection by identity, including with a falsey backend, so fallback remains an explicit `None` decision. Use AST checks to allow the concrete import only in that branch. For **(b)**, prohibit it anywhere in `model`, and exercise the intended renderer-free entry point in a fresh process to catch indirect imports. Retain the existing dependency and no-pygame checks.

For a pixel-free backend, inventory **every display-querying handler and every display operation whose return or later state is consumed**. Exercise normal and boundary cases, including a typed-line error that opens a frame, continues across lines, closes, and recovers, with compose ordering checked. Show failure sensitivity: a wrong metric, an off-by-one clipping result, or a dropped error-frame update should fail a focused test. The convincing statistic is **100% of the audited display-querying handlers exercised on the alternate backend, with zero concrete `Display` constructions and zero framebuffer allocations on that path**. Add zero `st72.display` imports only if renderer-free import is also a requirement.

Keep all baseline gates green: quality `--verify` 11/11, the existing 99 checks and 125 pytest cases, evaluation parity 35/35, zero display differences, and recovery 7/7. New tests can increase totals. Require a clean manifest after any reviewed, narrowly scoped update for intentionally changed files; do not refresh golden outputs to hide semantic drift.

**Publication sentence:** “The Smalltalk-72 evaluator already runs headlessly without pygame or a window; it retains an in-memory display to preserve synchronous evaluation semantics.”

**Stop line:** No protocol, backend, or constructor migration for “console only” by itself. Revisit when a caller needs a terminal frontend, needs `st72.model` to import without the renderer, cannot allocate the framebuffer, or must own backend selection. Implement only the slice that meets that requirement and stop at the existing injection point.
