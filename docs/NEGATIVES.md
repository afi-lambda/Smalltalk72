# Known negatives and out-of-scope items

Hand-written; evidence cited per row. These are the things the model does **not**
implement (or implements as a documented simplification), grouped so the boundary
of the recovered model is explicit. Every item is either a device/IO dependency
with no model device, a display-mode subset, or a permanent computed-jump hole in
the image.

## Device / IO negatives (not modelled)

| item | evidence | model behaviour |
|---|---|---|
| `FCODE` command 20 `FPAGE` | `SMFCODE.SR`: `FPAGE: JSRII .PAGIO` — page I/O through the external page device routine | raises `ST72Error("FCODE: command 20 (FPAGE page I/O) not modelled")`; all other 23 commands are modelled on `m.files` |
| `JUNTA` VMEM relocation / page-1 install | `ALTINIT.SR JUNTAC`: expand VMEM to fill the Alto / allocate + clear display; the relocation of kernel page 1 is not present in the surviving source set | clears the display framebuffer only (code 31); relocation not modelled |
| `VFLUSH` paging | `ALTINIT.SR FLUSHC`: `JMP @.EVAL` dummy, paging not present in this build | no-op (code 32), value untouched |
| `XEQ` I/O words beyond the implemented set | `nova_emulator.py exec_io`: only JSRII, MUL, DIV, BLT, BLKS, CONVERT, EIR are implemented; anything else prints "Unimplemented IO instruction" | model implements the same set (plus the same skip/overflow rules) and raises `ST72Error("XEQ: I/O instruction 0o… not modelled")` otherwise |
| `ONEWAY` / `TWOWAY` Ethernet | `BLAST.SR ONEC/TWOC`; the model has no Ethernet device | return post code 0 (codes 33/34) |

## Display / evaluator subsets

| item | evidence | model behaviour |
|---|---|---|
| DSPCH window modes 1–8 scan-conversion internals | `DSPCH.SR` (`DOTC`/`DOCHR`, `BUF`/`BFLN`/`LAST` byte buffer, `PSTG`/`UPDT` scan conversion, `GTIN`/`CKPAR` frame parameters) | modes 1–8 are now transcribed at the model level (`DspFrame`, `CLEARS`/`SCROL`/`SHOW`/`FCLER`/`WCLER`/`FDTOK`/`FDCHR`/`FDWRD`, `dspch_dispatch` replies and four-word find vectors) and covered by test 99; the image's exact buffer byte-pointer/scan-conversion implementation is not reproduced and there is no typed-line parity path |
| Instance/template allocator internals | `ALLOC.SR` `LALO`/`LAL8`/`RCMSK`/`REFCT` and the `OVBASE` 3-bit refcount overflow table | `Instance`/`MKINSC` now lay out SIZE words (word 0 class, rest nil) and track `refs`; allocator boundary rounding and the overflow table are not modelled. No typed-line parity path |
| Floating-point class beyond literals/operators/ipart/fpart/FPCOD | `FPCLAS.SR`, `FLOAT.SR` (`FTR` routine) | now modelled and parity-checked: decimal literals, `+ - * / < = <= > # >=` with mixed int operands, 9-significant-digit display, `ipart`/`fpart` words, `FPCOD` isnew?/operator/IPART/FPART. Not transcribed: the remaining `FLOAT.SR` helpers (e.g. `FTR` internals beyond IPART/FPART) |
| Nested sublist printing in list eval | model `_eval_body` evaluates nested sublists recursively; the image's evaluator has its own token words | recursion implemented; printing of nested list words is not modelled |

## Recovery negatives (closed with evidence)

| name | evidence | outcome |
|---|---|---|
| `FONT` pointer cell | no word in the image equals the font table base `0o41224`; `tools/recovery_closure.py --verify` search over all 65536 words | closed negative — the font DATA is recovered at VMEM `0o41224` by `tools/extract_font.py` |
| `DWIDE` | declared only in surviving `PAGE0.SR` (`.DWIDE: DWIDE+1000`); no image operand anchors it | closed negative |

## CFG computed-jump holes (permanent)

`docs/CFG.md` lists the 10 computed-jump sites where the walk stops
(`JMP`/`JSR` through AC2/AC3 at 01106, 013154, 015537, 020215, 026301, 02664,
035430, 035460, 036076, 036177). They are dispatch sites (class/method jumps,
`JSRII` vectors), not decoding failures; five walks (`TURTL.SR`, `CRUTCH.SR`,
`BLKMV.SR`, `CLEAR.SR`, `CODE.SR`) remain untrusted because of them. They stay as
documented holes; re-walking would need a dispatch table the image resolves at
run time.

## CODE slot

| slot | evidence | outcome |
|---|---|---|
| `SPLOT` (CODE 43) | CODE table cell at `0o13416+43` is 0 in this image (slot not linked) | permanent stub; cannot be transliterated from this build |

## Reproduce

```bash
python3 tools/recovery_closure.py --verify   # 7/7; FONT/DWIDE negatives cited
python3 tools/st72_handlers.py --verify      # 99/99; FPAGE and XEQ I/O raise as above
python3 tools/eval_parity.py --verify        # 35/35 parity cases
```
