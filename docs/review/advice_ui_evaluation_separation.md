<!-- openai/gpt-6.2-sol, 2026-12-20 20:21, effort high, usage {'prompt_tokens': 3311, 'completion_tokens': 6828, 'total_tokens': 10139, 'cost': 0.076556, 'is_byok': False, 'prompt_tokens_details': {'cached_tokens': 0, 'cache_write_tokens': 3308, 'audio_tokens': 0, 'video_tokens': 0, 'cache_write_tokens_details': {'ttl_12h_tokens': 0, 'ttl_30m_tokens': 3308}}, 'cost_details': {'upstream_inference_cost': 0.076556, 'upstream_inference_prompt_cost': 0.008276, 'upstream_inference_completions_cost': 0.06828}, 'completion_tokens_details': {'reasoning_tokens': 3138, 'image_tokens': 0, 'audio_tokens': 0}} -->

## Recommendation

**Do not make `Interp` UI-free. If you take another step, extract `press` as the console transaction, then stop.** Keep `doit`, `keyboard_loop`, and all CODE handlers in `model.py`. Keep one synchronous `Display`, and leave the state on `Interp` for this cut. Call the result *console orchestration separated from image execution*, not a standalone evaluation engine.

The key distinction is between **what the image does in response to input** and **how the Python console presents a completed interaction**. `KYBD` reading a queue, `DSPCH` echoing before evaluation, and `XEQ` using a display-related value are image behavior. Managing the transcript, deciding how a caught error appears in it, and composing the screen at the established observation point are console orchestration. The narrow cut separates those responsibilities without pretending their state is independent.

I would not add `ports.py`, a `Session` instance, or keyboard and mouse adapters in that batch. If the actual requirement is “I need to run the machine with a second display implementation without importing the default renderer,” then **invert display construction instead**. Moving `press` does not solve that problem, and three device protocols are not needed to solve it. With neither a concrete maintenance problem nor a new consumer, stopping at the completed plan is also defensible.

This review is based on the supplied snapshot and excerpts; the first batch should verify the read/write and reset details against the source rather than infer them from grep counts.

## Ownership: keep CODE together

Keep `KYBD`, `DSPCH`, `TURTL`, `MOUSE`, `XPAND`, `STCLR`, `STCMP`, `STBLT`, and `STBCL` in `model.py`, along with `XEQ`, `FCODE`, and `FILIN`. Their operands, mode decisions, register effects, dispatch slots, and timing belong next to their image provenance. Move neither dispatch nor handler bodies just to make the module look smaller. The handlers can issue synchronous device operations without owning the implementation of those operations.

Here is the ownership I would document. **Logical responsibility is not a proposal to move the slot.** For the recommended cut, all 36 slots stay where they are.

| Current slot(s) | Logical responsibility and disposition |
|---|---|
| `a0`, `a1`, `a2`, `a3`, `value` | Machine registers/value. Keep in the model. |
| `src`, `pos`, `msg` | Evaluation input, cursor, and pending message state. Keep in the model; `src` is not the editor buffer. |
| `frames`, `glob`, `self_val`, `inst`, `seqpos`, `atoms` | Evaluation state and object/atom environment. Keep in the model. |
| `mem`, `halted`, `pc`, `xeq_next` | Machine memory and execution/control state. Keep in the model, including any display-related uses. |
| `cry`, `skip` | Model flags. Audit readers and reset behavior; neither belongs to the console merely because it affects an interactive path. |
| `trace` | Machine diagnostics. A consumer can present it without owning it. |
| `out` | Model-produced output with a console consumer. Preserve append, slice, and clear/rebind behavior; this is not a UI event queue. |
| `kbq`, `kbpr`, `kbpw` | Emulated input queue and pointers. The host supplies input; the machine owns queue semantics. |
| `buf`, `waiting` | Typed-line accumulation and input-control state on the recovered keyboard path. Keep with `keyboard_loop`/`KYBD`; preserve any console-side resets. |
| `tget` | TTGET/FGET state. Keep with the model input semantics, not a frontend or host keyboard adapter. |
| `lines`, `cur` | Presentation history and live echo text. `lines` is the first candidate for later separate ownership; verify its writers. `cur` is shared with the echo path to the extent the source shows. Do not force either behind forwarding properties now. |
| `last_result` | Last do-it observation. Keep the assignment at its existing point in `doit`; reconsider ownership only after auditing all readers and error paths. |
| `dhite` | Model-visible state used by `XEQ`. Do not replace it with a renderer geometry query or relocate it based on its name. Display owns actual presentation geometry. |
| `display` | Handle to the synchronous display object. For this cut, `Interp` still holds it and provides the existing default construction. The object owns framebuffer and rendering state. |
| `mouse` | Machine-facing input sample/state. The frontend can supply samples; `MOUSE` still interprets them. No mouse protocol for a record of input data. |
| `files`, `file_in` | Modeled storage and machine-visible input selection/state. Keep their current objects and lifetimes; do not turn them into host I/O or session services. |

`ErrFrame`, `DspFrame`, cursor/window state, frame cells, glyph and pixel writes, and snapshots remain Display-owned. **Error continuation is a policy split, not a second frame state:** the console decides what input/output lines to add and when to compose; Display owns whether the frame exists and how it changes. A CODE handler that opens a frame still does so at the historical point. The console should query the display at the same point it does now, not cache a second `error_active` flag or infer frame status from whether evaluation raised.

## Concrete contract

For the recommended slice the API is deliberately small:

- **`st72.model`** keeps `Interp(src="", display=None)`, `put_kb`, `keyboard_loop(m) -> Interp`, `doit(m, line)`, `ST72Error`, and dispatch. `doit` returns the current result or `None` and retains its existing exception behavior. It assigns `last_result` and performs result `DSPCH` at the existing points. If `press` needs the tokenizer for the error diagnostic, share the existing tokenizer; do not implement a console tokenizer.
- **`st72.session`** exports **`press(m: Interp, ch: str) -> Interp`**, an ordinary function, not a new object. It owns the host character mapping, the output checkpoint, the existing exception catch scope, the transcript and continuation transaction, and the calls to compose at the current points. The original branches and early returns are part of that contract.
- **`st72.display`** keeps **`compose(lines, cur)`**, **`error_frame()`**, **`open_error_frame(...)`**, **`add_error_line(...)`**, **`close_error_frame(...)`**, and the existing synchronous drawing, geometry, and snapshot methods. The console passes the authoritative history and live echo text to `compose`; Display does not take over transcript policy. Keep `framebuffer()` as the driver/oracle observation API with its current snapshot or aliasing behavior.
- **`st72_handlers` and existing package exports** re-export the real objects: `press` from `session`, `Interp` and `doit` from `model`. Keep CLI commands and documented callers stable. Check whether anyone imports `st72.model.press` directly before removing that binding. Migrate internal callers through the new module or façade; do not add a reverse import from `model` to `session` to preserve an accidental internal path.

The runtime direction is `session → model → display → constants`, with the façade importing the layers it exposes. That is a real boundary for **control**, not yet for **state** or **construction**. Frontends and parity drivers can keep using the façade; changing every driver to advertise a new abstraction would add churn without improving this dependency direction.

`doit` returning a value does **not** imply moving result formatting out of the model. In the current contract, `doit` is the image’s do-it operation, not a pure `evaluate(text)` function. Preserve the result assignment and the `DSPCH` call, including the numeric/boolean distinction, the `None` path, and the state visible if drawing raises. Evaluation can produce synchronous device effects and still have a clean boundary. The port would be leaky if it had to interpret DSPCH modes, inspect `Interp`, format values based on machine state, or defer writes until a flush.

If display inversion later earns its keep, use **one structural display protocol for the operations recovered handlers actually call**, with their existing signatures and synchronous read-after-write behavior. Inventory those call sites before naming the protocol methods; the excerpt is not a complete inventory. Leave transcript `compose`, framebuffer export, and any continuation operations that only `press` uses off the *machine-facing* protocol. `Display` can satisfy both views without splitting into two objects. Use primitive or leaf types in the protocol, not concrete display frame types or `Interp`; keep old display wrappers’ model references type-only. A package `__init__` that eagerly imports the composition root can defeat a clean submodule import, so test both paths in fresh processes.

There is a constructor tradeoff in that later slice: the exact `model.Interp()` class cannot both directly construct `Display()` and be independent of default display construction. Either retain and document the construction dependency, or deliberately move construction to an assembly function and make the low-level constructor take a display. Do not hide the dependency in a lazy import, mutable default factory registration, or a façade lookalike class and then claim it is gone.

## Batches, and where the risk is

1. **Pin the transaction, then move `press` in one reviewable batch.** This is the best maintainability/risk tradeoff: give the console policy a named home without moving a queue pointer, changing a handler, or adding an object. Add characterization tests against the current code first where the ordering tests do not already cover the contract. Keep committed gates green rather than landing a phase of deliberately failing gates.
2. **Wire exports and enforce the direction.** Update the handoff docs with the ownership table, supported entry points, and intentional constructor dependency. Keep direct check access to `m.display`, `m.lines`, and `m.cur` for this slice. Run the existing generator only for legitimate manifest/source-location drift and review the generated diff. Do not use regeneration to bless changed behavior.
3. **Stop.** If a second consumer later needs machine construction without the concrete display, do display inversion as a separate batch. If a second console needs independent transcripts or the same machine must survive console replacement, do a read/write audit and extract only the presentation state that can actually have a single owner.

The most important audit is not “which fields have UI-ish names?” It is **which values and objects are read or written across each interaction, in what order, and which survive an error?** In particular:

- **Observation timing:** A final framebuffer can match even if a write was moved across a handler read or was erased by a later `compose`. Preserve echo before do-it, result DSPCH before final composition, the input bar before the console error-open path, and continuation appends in their existing order. Do not compose opportunistically in a renderer or add a flush.
- **Errors:** Inventory the normal line path, caught evaluator error, handler-opened frame, and already-open continuation separately. A fresh-like evaluator reset is not permission to replace `Interp` or reset every slot. Record what is cleared, what keeps its identity and contents, and what the next input observes. The continuation branch’s `out` checkpoint and rebind are particularly easy to change accidentally. Preserve the history cap and its point of application too.
- **Input and storage:** An empty poll, pending input, or newline after queued characters can distinguish a pointer-based queue from a convenient host queue. Keep TTGET/KBCKC/FGET relationships and mouse coordinate/sample semantics as implemented. Check `files`, handles, `file_in`, `tget`, and pending input before and after errors rather than guessing what a console reset may discard.
- **Results and geometry:** `last_result` is assigned after `EVAL` and before result display. It is not interchangeable with the return observed by `press` when an exception interrupts the transaction. `dhite` is not necessarily the current pixel height. Include a read-after-write `XEQ` case that would catch substituting live geometry for the existing value.
- **Compatibility:** The checks run in order on shared state. Do not rewrite them as isolated fixture tests or change frozen descriptions to accommodate the new module. Verify façade identities, both existing launch/import styles, and the headless path. No root config change is needed for this cut.

The supplied counts are consistent with this recommendation: they show shared access, not ownership, and occurrence lines are neither unique call sites nor a migration estimate. `tget`, `out`, `trace`, `skip`, `cry`, `mem`, `files`, and `file_in` belong in the audit even though none should move to Session on that evidence. Also audit **Display’s** live cursor/window/frame state and mutable snapshot or buffer aliases; `m.display` grep counts cannot show those. The runtime `model → Display` import is a construction dependency today, even though handlers use `m.display`. Conversely, a `TYPE_CHECKING` reference in Display is not a runtime back-edge.

I would **not revise** the prior advice against a keyboard-loop rewrite or event bus. A session layer makes neither necessary. Also defer result envelopes, broad renderer abstractions, new enums unrelated to the cut, field-forwarding shims, coverage thresholds, and all listed negatives.

## Evidence beyond green counts

I would ask for three kinds of evidence:

| Evidence | Concrete check and what it catches |
|---|---|
| **Import and API boundary** | In fresh subprocesses, importing `st72.model` does not load `st72.session`, the façade, pygame, or a frontend. Importing the session, façade, and checks on the headless path does not load pygame. Check the direct import edges as well, including imports hidden in function bodies. Assert `st72_handlers.press is st72.session.press`, `st72_handlers.doit is st72.model.doit`, and `st72_handlers.Interp is st72.model.Interp`. Preserve the existing retired-screen-slot and no-façade-types guards. For this batch the supplied slot list should have **no diff**; that is a review check, not a permanent freeze on all model state. |
| **Transaction seam** | Drive real `press`/`keyboard_loop`/`doit` with a recording display double at the existing injection point. Cover a non-enter echo, a successful line, an evaluator error, a handler-opened frame, and an already-open continuation. Record display calls and their relevant arguments, including the history/echo at composition. Assert the important relative ordering and immediate visibility, not every incidental call. Keep the real keyboard queue and feed mouse samples through the existing record; fake keyboard/mouse protocols would bypass precisely the semantics at risk. Also exercise direct `doit` without importing Session. |
| **Failure sensitivity** | Demonstrate locally that the seam tests fail if you move compose before result DSPCH, inspect frame status before keyboard execution, append continuation output to normal history, or reset the machine wholesale on a caught error. A focused input/reset case should fail if you clear pending queue state or replace retained storage on the wrong path. These need not be committed mutants. If display inversion is later done, add an independent fake satisfying the machine protocol and prove in a fresh process that importing and exercising the low-level machine does not load `st72.display`. |

A moved `press` could pass every framebuffer comparison while leaving a reverse import through the façade. A correct import graph could coexist with a wrong reset or a port that silently batches writes. And a final image could match despite a wrong intermediate display state. Those are distinct failure modes; no one gate substitutes for the others.

The behavioral denominator is **all 35 named typed-line/session cases at the unchanged observation points, each matching all 21,888 words**, plus the separate display-parity comparison with **zero differing words**. Keep the ordered 99 checks and manifest semantics, recovery closure, pytest suite, and the existing quality gate green. The 117 tests are a baseline, not an acceptance quota. Do not require zero UI-looking slots, fake implementations for every device, a second renderer, or any target line count. Those requirements would reward larger changes with no corresponding evidence of parity.

## Acceptance, stop line, and revisit trigger

I would strike **“engine has no UI slots”** and replace the broad import claim with the exact edges tested. I would also replace **“display parity 0”** with **“zero differing words at the existing display-parity point.”** A defensible publication sentence is:

> The Python model separates typed-line console orchestration from the recovered execution loop while retaining synchronous display effects and the existing `press`/`doit` entry points. All 35 session framebuffer comparisons and the separate display comparison remain word-for-word identical at the existing observation points.

**Stop** once `press` has one home, execution does not depend on that home, handler provenance and compatibility are intact, and the seam tests show that ordering and continuation behavior have not moved. If the extraction does not make the code easier to follow without compatibility shims, keep the original boundary.

**Reopen** for a concrete requirement: an independent display implementation or renderer-free machine import, independently lived console state, or a demonstrated change that still forces presentation policy into recovered handlers. Each justifies a different cut. None, by itself, justifies a general session framework.
