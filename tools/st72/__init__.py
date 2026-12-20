"""The Smalltalk-72 Python model package (Phase 3, docs/PLAN_model_architecture.md).

`tools/st72_handlers.py` stays the compatibility facade and CLI; the code itself lives in
these modules:

  st72.constants  image/layout constants shared by the model and the renderer
  st72.display    framebuffer, glyph/pixel writes, presentation geometry
  st72.model      Interp, data types, tokenizer/EVAL, CODE dispatch, handlers

Importing `st72` alone does not import a submodule; import the one you need. The facade
re-exports every name these modules define, so `import st72_handlers` and
`python3 tools/st72_handlers.py --verify` keep working with the same objects.
"""
