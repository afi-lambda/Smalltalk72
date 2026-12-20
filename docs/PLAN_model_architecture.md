# Plan — quality and architecture of the Python Smalltalk-72 model

Hand-written; source: `docs/review/advice_model_architecture.md`
(openai/gpt-6.2-sol, high effort) and corrections in
`docs/review/NOTES_model_architecture.md`. **All seven phases are complete**
(code through `190e224`; Phase 6 docs in `8fc6873`). The current dependency
contract, module map, rules and gate commands live in `ARCHITECTURE.md` §13;
this file records the plan, decisions and history. The plan was written against
`7eb2d49` (tag `st72-model-v1.0` is `bdf4ec3`).

## Ground rules

- The image / `nova_emulator` framebuffer is the parity target and never changes.
- Every phase keeps all gates green; the upstream `interpreter/` tree is read-only
  (`docs/`, `tools/`, `tests/` only); generated docs are regenerated, never hand-edited.
- No implementation of `docs/NEGATIVES.md` items.
- Adopted order from the review: baseline/quality scaffolding → extract the 99
  checks → fix lint/typing → split production code → synchronous display boundary →
  typed records → finish docs. No full mechanical display split before the display
  phase; check extraction does not depend on pytest.

## Phases (all done)

| Phase | What landed | Commit |
|---|---|---|
| 0 baseline | `tools/baseline_manifest.py`, `docs/review/manifest_model_baseline.json`, `tools/quality.py`, `ARCHITECTURE.md` §13 | `21977b1` (manifest pinned `52a76d2`) |
| 1 checks | 99 checks in `tools/st72_checks.py` (same order/setup/messages), thin `--verify` runner, pytest adapter under `tests/` | `caf0b70` |
| 2 lint/typing | 5 ruff and 61 mypy findings fixed; `quality.py --verify` GREEN with a zero lint/type floor | `62486c9` |
| 3 package | `tools/st72/{constants,model,display}.py` + `tools/st72_handlers.py` compatibility façade/CLI; generators and manifest updated | `c663f5b` (+ manifest `283204d`) |
| 4 display | synchronous `Display` owns framebuffer/cursor/error frame/geometry; `Interp` drops screen fields; headless parity needs no pygame stub; architecture check + ordering tests | `1f5d09c` (+ manifest `8879dad`) |
| 5 records | typed `ErrFrame`/`DspFrame`/`FileState`/`FileHandle`/`TurtleState`; strict mypy on the three core modules (`mypy.ini`) | `6c7b5f3` (+ manifest `190e224`) |
| 6 docs | architecture contract, README/PYTHON_HANDLERS/EVAL_PARITY/NEGATIVES reconciliation, regenerated diagrams | `8fc6873` |

Notes that outlived the phases:

- Checks 98 (DSPCH modes 1–8) and 99 (MKINSC/Instance) are **source-based model
  checks, not image parity**. Their description strings are frozen because manifest
  IDs are slugs of them; the label lives in `st72_checks.SOURCE_BASED_CHECKS` and the
  manifest flags.
- `_not_yet` stays: `SPLOT` (CODE 43) is the only unlinked slot and needs its
  `NotImplementedError` message/docstring.
- Manifest check IDs, descriptions, order, results, slot map, code-table/font/banner
  digests and all 35 framebuffer digests did not change across Phases 1–5; only
  `source_line`, file hashes, `repo.head` and timings moved.

## Decisions, deferred and rejected

- Display is a **synchronous object**, not an output event queue: ordering within a
  keypress and reads-after-write are observable.
- Rejected: mandatory aggregate coverage threshold; a second comprehensive screenshot
  suite; a full mechanical display split before Phase 4.
- Deferred: enum conversions; `tools/st72/ports.py` (`Display` and `MouseInput` are
  the contracts); splitting the 99-check sequential suite into independent fixtures;
  rewriting the keyboard editor as a renderer loop.
- Out of scope: every item in `docs/NEGATIVES.md` (device IO, exact DSPCH scan
  conversion, allocator overflow table, CFG holes, `SPLOT`).
- The model remains a large `model.py` on purpose: historical handler code and source
  citations stay together.

## Evidence / publication wording

Use the reviewer's narrower sentence for the parity/evidence claim: *"The Python
Smalltalk-72 model transliterates handlers from the recovered running image and matches
the image's framebuffer word for word in all 35 tested typed-line cases and in the
separate display-parity check. It passes 99 model checks and 7 recovery-closure checks;
the DSPCH mode and MKINSC/Instance additions have source-based model checks, not image
parity."* Drop the reviewer's closing clause about the implementation being monolithic
and mixing display state — that described `bdf4ec3`; the model now lives in
`tools/st72/{constants,model,display}.py` behind the façade, `Display` owns the
framebuffer, and `Interp` holds no screen fields.

## Stop line

Stop when historical dispatch and provenance are easy to follow, checks are outside
production code, headless parity needs no GUI shim, and a display change can be made
without editing evaluator internals. Revisit if a second consumer needs to drive
sessions, changes repeatedly cross the same boundary, or parity failures become hard to
localize because output ownership/timing is unclear. Monolithic-looking historical
handler code alone is not a reason to keep refactoring: preserving source
correspondence is part of the model's job.

The follow-up console-orchestration cut (`press` moved to `st72.session`, `Interp`
slots and synchronous `Display` kept) is `PLAN_ui_evaluation_separation.md`.
