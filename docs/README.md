# docs/ — Smalltalk-72 Nova source documentation

The upstream `interpreter/` tree is a read-only clone of
`github.com/pablomarx/Smalltalk72`; `docs/` and `tools/` are local additions.
Start with `ARCHITECTURE.md` (the source system, plus §13 for the Python model
contract) and `MISSING.md` (what the archive lacks).

## Hand-written

| File | Answers |
|---|---|
| `ARCHITECTURE.md` | memory, activation record, evaluator, CODE dispatch, support libraries, Nova→Python map, gaps; §13 = Python model module map, rules, data flow, gates, parity-case recipe |
| `PLAN_model_architecture.md` | the completed seven-phase architecture plan, decisions, deferred items, stop line |
| `PLAN_ui_evaluation_separation.md` | Phase 0 and Phase 1 done (`press` moved to `tools/st72/session.py`, no behaviour change); Phase 2 pending: import-edge enforcement and ownership table; stop line |
| `PYTHON_HANDLERS.md` | how the CODE handlers are transliterated in `tools/st72/model.py` and how to verify them |
| `EVAL_PARITY.md` | 35/35 typed-line/session parity cases against `nova_emulator`, word for word; error frame geometry |
| `NEGATIVES.md` | what the model deliberately does not implement or simplifies, with evidence |
| `RECOVERY.md` | what the running image can recover (and at what cost) |
| `MISSING.md` | absent source files and include tables, what they block, why cloning lost nothing |
| `DISASM.md` | validated disassembly and its six source-matched checks |
| `BOOT.md`, `KEYBOARD_WAIT.md`, `TYPING_3PLUS4.md`, `GLYPH_RENDER.md`, `NUM1_ASM.md` | measured walkthroughs: reset→wait loop, the idle loop, `3+4`, one glyph, and `NUM1` as Nova assembly |

`docs/review/` is the provenance archive: design-review prompts/advice/notes,
reassembly tests, the display-include recovery pilot and closure evidence.

## Generated — never hand-edit

| File | Contents | Generator |
|---|---|---|
| `SOURCES_INVENTORY.md`, `sources_inventory.json` | per-file inventory, externals, dependency edges, findings | `tools/sources_inventory.py` |
| `DEPENDENCIES.md` | dependency graph (Mermaid) | `tools/sources_inventory.py --print-summary` |
| `CODE_TABLE.md`, `code_table.json` | CODE 0–55 → routine, file, Python mirror | `tools/code_table.py` |
| `IMAGE_MAP.md`, `image_map.json` | CODE slots → cell → address in `bkupmem.js` | `tools/analyse_image.py` |
| `CFG.md`, `CELL_NAMES.md`, `cell_names.json`, `ZERO_PAGE.md`, `zero_page.json` | code/data map, zero-page names and addresses | `tools/cfg.py`, `derive_cell_names.py`, `zero_page_map.py` |
| `TEXT_BLOCKS.md`, `text_blocks.json`, `TRACE.md` | printed messages; execution trace | `tools/text_blocks.py`, `tools/trace.py` |
| `BINDINGS.md`, `bindings.json`, `EXTERNAL_SITES.md`, `external_sites.json` | source/image alignment and external-reference census | `tools/align_source.py`, `tools/extref_census.py` |
| `review/SMDISP.SYMS.draft`, `DISPOSITION.md`, `RECOVERY_CLOSURE.md`, `frozen_fit_dspch.json`, reassembly outputs (`REASSEMBLY_*.md` except the hand-written `REASSEMBLY_TEST.md`) | recovery closure and reassembly tests | `tools/make_draft_symms.py`, `reassemble.py`, `recovery_closure.py` |
| `review/manifest_model_baseline.json` | pinned model baseline: 99 check IDs, slot map, digests, 35 framebuffer points | `tools/baseline_manifest.py --write` |
| `img/*.svg` (10) | source/image diagrams (4) and model diagrams (6) | `tools/diagrams.py`, `tools/diagrams_handlers.py` |

Generated Markdown/JSON/SVG files are outputs: edit the generator and regenerate,
never the artifact. Hand-written files say `Hand-written` near the top.

## Verify the Python model

`tools/quality.py --verify` runs everything (~100 s; exits 1 on failure):
ruff and mypy over the pinned scope, `compileall`, fresh-process architecture rules,
99/99 model checks (`tools/st72_handlers.py --verify`), pytest 117 passed
(`python3 -m pytest tests/ -q`), pygame 6/6, display parity, eval parity 35/35,
recovery closure 7/7, SVG parse and manifest drift — **GREEN 11/11**.
Use `--fast` to skip `eval_parity`. `--strict-lint` is accepted and equivalent
(the lint/type floor is zero). Model layout and rules: `ARCHITECTURE.md` §13.

## Regenerate

```bash
cd ~/smalltalk72-nova-sources
python3 tools/sources_inventory.py --print-summary
python3 tools/code_table.py
python3 tools/diagrams.py
python3 tools/diagrams_handlers.py
python3 tools/analyse_image.py
python3 tools/cfg.py && python3 tools/derive_cell_names.py && python3 tools/zero_page_map.py
python3 tools/align_source.py --all --write
python3 tools/extref_census.py --write
python3 tools/make_draft_symms.py
python3 tools/recovery_closure.py --write
python3 tools/baseline_manifest.py --write   # ~95 s; --check reports drift
python3 tools/quality.py --verify            # all 11 gates
```

The tools parse only what is in their inputs and never guess: unresolved symbols,
missing includes and unowned handlers appear under Findings (counted in `MISSING.md`).
