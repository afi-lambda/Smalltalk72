# docs/ — Smalltalk-72 Nova source documentation

The upstream `interpreter/` tree is a read-only clone of
`github.com/pablomarx/Smalltalk72`; these docs explain it. Nothing here is upstream
content: `docs/` and `tools/` are local additions, tracked on this branch.

| File | Kind | Answers |
|---|---|---|
| `ARCHITECTURE.md` | hand-written | How the system is built: memory model, activation record, eval loop, CODE dispatch, modules, boot order, Nova→Python map, honest gaps; **§13 is the Python model contract** — module map, dependency/data-flow/provenance rules, gates and the how-to-add-a-parity-case recipe |
| `PLAN_model_architecture.md` | hand-written | the seven-phase plan (baseline → checks → lint/typing → package split → display boundary → typed records → docs), with a done block per phase, the deferred items and the stop line; **all phases complete** |
| `review/manifest_model_baseline.json` | generated | the pinned Python-model baseline: 99 check IDs/order/results, slot→handler map, code-table/font/banner digests, all 35 framebuffer comparison points, pinned inputs; regenerate with `python3 tools/baseline_manifest.py --write`, never hand-edit |
| `SOURCES_INVENTORY.md` | generated | Per file: title, build group, LOC, includes, exports, cross-file references, findings |
| `DEPENDENCIES.md` | generated | Mermaid graph, file A → file B when A uses a B-owned external |
| `CODE_TABLE.md` | generated | CODE 0–55: handler routine, defining file, Python mirror |
| `sources_inventory.json` | generated | The inventory as data (`files`, `externals`, `findings`, `depended_on`) |
| `code_table.json` | generated | The CODE table as data |
| `img/memory-map.svg` | generated | VMEM regions + activation record + MODE + macros |
| `img/eval-loop.svg` | generated | token stream → EVAL → CODE table → handler |
| `img/modules.svg` | generated | module stack with in-degree counts |
| `img/coverage.svg` | generated | the four builds, linkable vs missing |
| `img/handlers-loop.svg` | generated | Python handler model: `put_kb` → `keyboard_loop` → `KYBD`/`DSPCH`/do-it, live `3+4\` trace, `dispatch(code, m)` table |
| `img/num1-dispatch.svg` | generated | `NUM1`: TAB1 lookup, the 16-slot operator jump table (`OPS[OPIX]`), `INTNR`/`RSELFC`/`RFALSE`, verified results |
| `img/handler-status.svg` | generated | all 56 CODE slots: 55 implemented (47 functions; `X1` covers the 9 unlinked slots) vs 1 stub (`SPLOT` not linked), owner file per slot |
| `img/screen-and-trace.svg` | generated | key → model `press()`/`Display.compose()` → dirty-word blit → Termux:X11, with the 512×684 screen layout and the parity proof |
| `img/keyboard-wait-doit.svg` | generated | keyboard queue, `KBCKC`/`TTGETC` wait loop, model `keyboard_loop()`, and the do-it path of `3+4\` |
| `img/keyboard-echo.svg` | generated | what `keyboard_loop` does for an ordinary character (`r != 10`): queue pop, `m.buf += chr(r)`, `DSPCH(echo=True)` → glyph at the display cursor, `m.cur`, `display.compose`, loop |
| `MISSING.md` | hand-written | what is absent, what it blocks, what is recoverable |
| `RECOVERY.md` | hand-written | what the working memory image can and cannot give back, with a cost ladder |
| `IMAGE_MAP.md` | generated | CODE 0–55 → cell → routine address in `bkupmem.js` |
| `CELL_NAMES.md` | generated | 28 zero-page cell names derived by aligning source with disassembly, with voters and rejections |
| `ZERO_PAGE.md` | generated | the build's real external surface: 111 page-zero cells, targets, aliases, per-routine imports |
| `DISASM.md` | hand-written | validated disassembly, the six ground-truth checks, and one mistake worth not repeating |
| `CFG.md` | generated | recursive-descent walk: what is proved to be code, what is proved to be data, and the computed-jump holes |
| `TEXT_BLOCKS.md` | generated | the system's messages, with the code that prints each — length-prefixed, two gated against the sources |
| `TRACE.md` | generated | execution trace: the CODE dispatch confirmed against the static map, and the display table read off a real run |
| `KEYBOARD_WAIT.md` | hand-written | what the CPU runs while waiting for a keystroke (`TTGETC`/`KBCKC` in `ALTINIT.SR`), gated by `tools/kb_wait.py --verify` |
| `TYPING_3PLUS4.md` | hand-written | the CODE handlers run per typed character and on do-it, ending in the `7` on screen; `tools/typing_trace.py --verify` |
| `BOOT.md` | hand-written | reset stub to keyboard loop: 51,813 instructions, 20 CODE dispatches, `LOADE` 1954 times; `tools/boot_trace.py --verify` |
| `GLYPH_RENDER.md` | hand-written | how a typed `3` reaches the framebuffer: font glyph at `0o73123` copied to scratch, two `CONVERT` blits; `tools/glyph_trace.py --verify` |
| `NUM1_ASM.md` | hand-written | the `NUM1` 3+4 path as a Nova assembly listing assembled in Python; 22/22 words equal the image, run gives 7; `tools/num1_nova.py --verify` |
| `PYTHON_HANDLERS.md` | hand-written | one Python function per CODE handler (55/56 slots; `SPLOT` not linked), atom interning (`Atom`, `chars`), string/vector instances (`STRVE` new/subscript/list eval), EVAL with a mutable `Msg` stream (bind/quote/`%` match/`?` splice/`!`/`@DO` activations), keyboard wait loop + do-it through EVAL (3+4 -> 7, `4 = 5` -> `false`, unbound names error "symbol has no value.", `:"x _ 5` binds an atom), model-composed screen (negative numbers with the image's 7-px bar layout) and pygame front-end (bit-identical to nova_emulator's screen); model code in the `tools/st72/` package (`constants`/`model`/`display`, Phase 3; the synchronous `Display` owns the framebuffer, Phase 4) behind the `tools/st72_handlers.py` facade + CLI; `tools/st72_handlers.py --verify` 99/99, `tools/st72_pygame.py --verify` 6/6, `tools/extract_font.py --verify` 4/4, `tools/display_parity.py`, `tools/eval_parity.py` |
| `EVAL_PARITY.md` | hand-written | typed-line differential check against nova_emulator: 35/35 parity cases match word for word (29 lines incl. `x _ 5`/`x` error frame and 14 float lines + 6 multi-line sessions incl. the 12-slot scroll window and error-frame continuation); no open divergences; `tools/eval_parity.py --verify` |
| `NEGATIVES.md` | hand-written | explicit boundary of the model: device/IO negatives (`FCODE` 20 FPAGE, `JUNTA` relocation, `VFLUSH`, `XEQ` device I/O, `ONEWAY/TWOWAY`), display subsets, recovery negatives (`FONT`/`DWIDE`), CFG computed-jump holes, `SPLOT` slot |
| `BINDINGS.md` | generated | symbol bindings recovered by aligning source instructions with image words; cross-file and known-column flags |
| `review/REASSEMBLY_TEST.md` | hand-written | frozen-bindings reassembly test: 49/50 words exact, 0 mismatches, 1 unsupported |
| `EXTERNAL_SITES.md` | generated | census of external-reference sites in the 22 display-editor files (289 sites, 103 names) |
| `review/SMDISP.SYMS.draft` | generated | 18 recovered equates for the display include, with provenance |
| `review/DISPOSITION.md` | generated | ledger of all 25 display externals: recovered value or explicit unresolved status (23 recovered, 2 closed) |
| `review/RECOVERY_CLOSURE.md` | generated | closure of the last 7 unresolved display externals: 5 values with evidence, 2 negative dispositions; `tools/recovery_closure.py --verify` 7/7 |
| `review/REASSEMBLY_INDEXC.md` | generated | reassembly of `CLEAR.SR` INDEXC with the closed draft: 3/8 exact, 0 mismatch, 5 unsupported; `.MUL` (closure equate 0o174) verifies |

The Python model has its own verification surface, outside the generated tables above:
`tools/st72_checks.py` holds the 99 authoritative model checks, `tests/` is the pytest
adapter plus the façade-identity, display-ordering and typed-record tests (117 passed at
the Phase 6 tree), and `tools/quality.py --verify` runs ruff, mypy (strict on
`tools/st72/constants.py`, `display.py` and `model.py` via `mypy.ini`), `compileall`, the
fresh-process architecture probe, the 99/99 checks, pygame 6/6, display parity, eval
parity 35/35, recovery closure 7/7, SVG parse and manifest drift — 11/11 GREEN. Model code
lives in `tools/st72/` (`constants` / `model` / `display`) behind the
`tools/st72_handlers.py` façade; the contract is `ARCHITECTURE.md` §13.

Regenerate the generated ones (they must never be hand-edited):

```bash
cd ~/smalltalk72-nova-sources
python3 tools/sources_inventory.py --print-summary
python3 tools/code_table.py          # add --python-repo DIR to change the cross-map target
python3 tools/diagrams.py            # rewrites docs/img/*.svg (the 4 source/image diagrams)
python3 tools/diagrams_handlers.py   # rewrites the 6 model SVGs (incl. keyboard-echo.svg)
python3 tools/eval_parity.py          # typed-line differential check against nova_emulator (35/35: 29 lines + 6 sessions)
python3 tools/baseline_manifest.py --write   # regenerates docs/review/manifest_model_baseline.json (~95 s; --check reports drift)
python3 tools/quality.py --verify    # all 11 gates at once (~100 s; GREEN exits 0)
python3 tools/analyse_image.py       # reads bkupmem.js, rewrites docs/IMAGE_MAP.md
python3 tools/cfg.py                 # code/data map; run before derive_cell_names
python3 tools/derive_cell_names.py   # aligns sources with disassembly -> docs/CELL_NAMES.md
python3 tools/zero_page_map.py       # needs CELL_NAMES; rewrites docs/ZERO_PAGE.md
python3 tools/text_blocks.py --verify    # messages + attribution; 2 gated checks
python3 tools/nova_disasm.py --verify   # 6 ground-truth checks; exits non-zero on failure
python3 tools/trace.py --verify         # runs the emulator; fails if it contradicts the map
python3 tools/align_source.py --all --write   # source/image instruction alignment -> docs/BINDINGS.md
python3 tools/reassemble.py --freeze-file DSPCH.SR --entry 0o15532 --label DSPCHC --out docs/review/frozen_fit_dspch.json
python3 tools/reassemble.py --frozen docs/review/frozen_fit_dspch.json --file FPCLAS.SR --entry 0o13150 --label FPCODC --words 20 --out docs/review/REASSEMBLY.md
python3 tools/extref_census.py --write        # external-reference census -> docs/EXTERNAL_SITES.md
python3 tools/recovery_closure.py --write    # closure evidence -> docs/review/RECOVERY_CLOSURE.md
python3 tools/make_draft_symms.py             # draft include + ledger -> docs/review/
python3 tools/reassemble.py --symms docs/review/SMDISP.SYMS.draft --file CODE2.SR --entry 0o3233 --label XEQC --words 25 --out docs/review/REASSEMBLY_XEQC.md
python3 tools/reassemble.py --symms docs/review/SMDISP.SYMS.draft --file CLEAR.SR --entry 0o14412 --label INDEXC --words 8 --out docs/review/REASSEMBLY_INDEXC.md
```

Order matters for the image tools: `analyse_image` → `derive_cell_names` → `zero_page_map`,
because each feeds the next one's names.

What the tools do and do not do:

- They parse only the text they are given: `.TITL`, `.GET`, section directives, col-0
  labels, `NAME=value` equates, and the `SMALL.SYMS` external table with its `;// FILE.SR`
  group headers.
- Ownership of a symbol comes from `SMALL.SYMS` (the assembler's real interface), which is
  why local labels do not create dependency edges. The tools cross-check each claimed
  export against the file that is supposed to define it and list mismatches.
- Nothing is inferred: anything unresolved (missing includes, absent files, unowned
  handlers) is printed in a Findings section instead of being papered over.

Known limits, counted precisely in `MISSING.md`: nine include tables and four sources
named by `SMALL.SYMS` are absent (`SMDISP.SYMS`, `SMFILES.OPS/SYMS`, `ANIM.*`,
`ASMALL.PARMS`, `PAGE1.PARMS`, `MICRO.PARMS`; `DISPLAY.SR`, `FILES.SR`, `FONT.SR`,
`SPLINE.SR`). 49 of 69 files have an unresolved include, so three of the four build groups
cannot be linked at all and their entry points are readable but not resolvable. Two of the
four sources are merely superseded by split files that are present; `FONT.SR` and
`SPLINE.SR` are genuinely lost.
