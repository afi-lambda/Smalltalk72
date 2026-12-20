# Known negatives and out-of-scope items

Hand-written; evidence cited per row. These are the things the model does **not**
implement (or implements as a documented simplification), grouped so the boundary
of the recovered model is explicit. Every item is either a device/IO dependency
with no model device, a display-mode subset, or a permanent computed-jump hole in
the image.

## Device / IO negatives (not modelled)

| item | evidence | model behaviour |
|---|---|---|
| `FCODE` command 20 `FPAGE` | `SMFCODE.SR`: `FPAGE: JSRII .PAGIO` — page I/O through the external page device routine | raises `ST72Error("FCODE: command 20 (FPAGE page I/O) not modelled")`; all other 19 commands are modelled on `m.files` |
| `JUNTA` VMEM relocation / page-1 install | `ALTINIT.SR JUNTAC`: expand VMEM to fill the Alto / allocate + clear display; the relocation of kernel page 1 is not present in the surviving source set | clears `m.screen` only (code 31); relocation not modelled |
| `VFLUSH` paging | `ALTINIT.SR FLUSHC`: `JMP @.EVAL` dummy, paging not present in this build | no-op (code 32), value untouched |
| `XEQ` I/O words beyond the implemented set | `nova_emulator.py exec_io`: only JSRII, MUL, DIV, BLT, BLKS, CONVERT, EIR are implemented; anything else prints "Unimplemented IO instruction" | model implements the same set (plus the same skip/overflow rules) and raises `ST72Error("XEQ: I/O instruction 0o… not modelled")` otherwise |
| `ONEWAY` / `TWOWAY` Ethernet | `BLAST.SR ONEC/TWOC`; the model has no Ethernet device | return post code 0 (codes 33/34) |

## Display / evaluator subsets

| item | evidence | model behaviour |
|---|---|---|
| Error frame persistence across a following do-it | `nova_emulator`: after `x _ 5`, typing another line continues inside the frame / scrolls; the model keeps one error frame per do-it and clears it on the next do-it | single-error screens are word-for-word parity; error-then-next-line sessions are not claimed |
| DSPCH window modes 1–8 (`FCLER`, `WCLER`, `FIND TOKEN/WORD/CHAR`) | `DSPCH.SR` header comment: modes 1..8; the model's `DSPCH` covers the append/clear/scroll path used by the REPL | not modelled |
| Full instance / template memory beyond `Template` / dict | `ISNEW` model: instance slot is a Python dict; the image allocates instance words in VMEM with reference counts | model uses `Template` + dict instances |
| Floating-point class beyond `FPCOD` | `FPCLAS.SR`, `FLOAT.SR` (`FTR` routine) | `FPCOD` covers isnew?/operator/IPART/FPART; the rest of the float class is not transcribed |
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
python3 tools/st72_handlers.py --verify      # 95/95; FPAGE and XEQ I/O raise as above
python3 tools/eval_parity.py --verify        # 18/18 parity cases
```
