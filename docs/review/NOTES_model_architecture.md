# Model architecture review — notes

Provenance: `docs/review/prompt_model_architecture.md` (sent verbatim; not edited after sending) and `docs/review/advice_model_architecture.md` (model text + provenance header, verbatim).

## Corrections / things the answer could not know

- Brief typo: the prompt says `st72_model-v1.0` in one place and `st72-model-v1.0` in another; the actual git tag is `st72-model-v1.0` (reviewer caught this).
- The reviewer reasons from the brief's measured numbers at `bdf4ec3`; it did not inspect the repo, the image, or `nova_emulator`. Its claims about parity/gates are only as accurate as the brief.
- The reviewer's reordered plan (A-lite + F-lite → C-lite extract checks → B production split → D display object → E targeted typing → F docs) differs from our proposed A→B→C→D→E→F order and is the main correction to adopt.
- It recommends a synchronous narrow display object, not an event queue; and rejecting a mandatory aggregate coverage threshold and a second screenshot suite as not proving image exercise.

## Disposition (none executed yet at time of writing)

- Adopted as plan: extract the 99 checks first (C-lite) with names/order/setup preserved; gate script that records current lint/type failures rather than claiming green; keep `st72_handlers.py --verify` and a pytest adapter over one authoritative check module; preserve provenance docstrings and dispatch/font baselines; no pygame shim in fresh headless process; zero-core-imports-of-renderer checks.
- Parked/deferred: full display decoupling (D) until a concrete display-ownership problem appears or after C extraction; event queue rejected in favor of synchronous display object; aggregate coverage threshold dropped; enum conversion deferred.
- Publication wording: adopt the reviewer's narrower sentence (advice §7) instead of our original summary.
