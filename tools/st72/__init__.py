"""The Smalltalk-72 Python model package (Phase 3, docs/PLAN_model_architecture.md).

`tools/st72_handlers.py` stays the compatibility facade and CLI; the code itself lives in
these modules:

  st72.constants  image and screen-layout constants (read by the display; re-exported)
  st72.display    synchronous Display: framebuffer, glyph/pixel writes, presentation
                  geometry, error frame and DSPCH frame cells (Phase 4)
  st72.model      Interp, data types, tokenizer/EVAL, CODE dispatch, handlers
  st72.session    press: the typed-line console transaction (Phase 1 of the UI plan)

Importing `st72` alone does not import a submodule; import the one you need. The facade
re-exports every name these modules define, so `import st72_handlers` and
`python3 tools/st72_handlers.py --verify` keep working with the same objects.
"""
