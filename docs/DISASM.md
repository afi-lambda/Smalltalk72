# Disassembly, validated against the sources

`tools/nova_disasm.py` decodes the running image and annotates it with names that come from
the tree. The interesting question is not whether it produces plausible text — it is
whether the text is *right*. That is answered by comparing it with source we already have.

## The gate: six checks, all passing

```bash
python3 tools/nova_disasm.py --verify
```

| check | source | image |
|---|---|---|
| `RPT1C` @ 0o1101 | `LDAF ARG0` / `JSRII .EVTK` | `LDA 0,@57` / `JSRII .+2` |
| `RPTX` @ 0o1103 | `JMP RPT1C` | `JMP .-2` → 0o1101 |
| `AGAINC` @ 0o1105 | `JSR POPRP` / `JMP 0,2` | `JSR .+6` → 0o1113 / `JMP 0,2` |
| `DONE1C` @ 0o1107 | `LDAF ARG0` / `JSR @.SVAL` / `JSR POPRP` / `JMP @.ERET` | `LDA 0,@57` / `JSR @151` / `JSR .+2` / `JMP @157` |
| `POPRP` @ 0o1113 | `STA 3,RTRET` | `STA 3,.+40` |
| `X1C` @ 0o13507 | `JSR @.QERR` then `.TXT "INVALID CODE ESCAPE."` | `JSR @145` then the message at 0o13510 |

`LDAF ARG0` expands to `LDA 0,@57` because `SMALL.OPS` sets `ARG0 = 7` and the macro is
`LDA 0,@50` — and the image's cells 0o50–0o57 hold the current AREC plus its offsets.
`JMP 0,2` in `AGAINC` returns through AC2 to the enclosing repeat or for. Every instruction
matches, so the image at these addresses is the same code the files describe.

## What the annotation looks like

`NUM1C` is the sharpest demonstration, because its source is short and unusual — it reads a
token, calls `PEEK`, gives up to `RSELFC` if it is not a number, and otherwise searches the
operator table:

```bash
python3 tools/nova_disasm.py --at 0o001154 -n 7
```

```
  01154: 022056   LDA 0,@56; 0124145          NUM1C:
  01155: 101415   INC 0,0SNR
  01156: 002156   JMP @156; 07667 =.EVAL
  01157: 020126   LDA 0,126; 0126
  01160: 006143   JSR @143; 023756 =.PEEK
  01161: 000554   JMP .+154; 01335
  01162: 006172   JSR @172; 05502 =.INDX
```

versus `CODE.SR`:

```
NUM1C:  LDAF INST
        SNN 0,0
        JMP @.EVAL
        LDA 0,.QPER
        JSR @.PEEK
        JMP RSELFC
        JSR @.INDX
```

Every operand corresponds: `@56` is `INST` (offset 6), `@156` is `.EVAL`, `0,126` is the
direct page-zero cell for `.QPER`, `@143` is `.PEEK`, `@172` is `.INDX`. That is how the
cell names in `ZERO_PAGE.md` were derived — not guessed, aligned.

## One finding that cost a wrong conclusion

I first reported that the image's error stub did not match `COMM.SR`, because the string
"INVALID CODE ESCAPE." was not found in the dump. It is there — at 0o13510, immediately
after the stub — and the reason it was missed is worth recording: `.TXT` data need not
start on a word boundary, and a search over word-aligned character pairs misses text that
begins in the low byte of a word. Concatenate the byte stream first, then search it. The
check in `--verify` now asserts both halves of `X1C` (`JSR @145` and the message) so the
mistake cannot recur silently.

That stub match also fixes `cell 0o145 = .QERR` from `COMM.SR`'s `JSR @.QERR`, which is now
one of the seeds in `CELL_NAMES.md`.

## Where the image still disagrees: `EVAL.SR`'s `.FECH`

Cell 0o160 is derived as `.FECH` and points at 0o10242, nowhere near `EVAL` at 0o7667. Either
`FETCH` is assembled into a separate relocatable block — the sources do warn that these
modules get moved, `ALL STATICS … MUST BE REFERRED TO IN PAGE1.SR` — or this build moved it.
Not resolved; flagged rather than explained away.

## Using it

```bash
python3 tools/nova_disasm.py --routine 25        # DONE1 — by CODE number
python3 tools/nova_disasm.py --at 0o013507 -n 8  # any range, octal
python3 tools/nova_disasm.py --verify            # the ground-truth gate
```

The disassembler decodes only; it does not guess routine boundaries, so keep windows short
near data tables — `NUM1C`'s window goes off the rails at 0o1163, which is the start of
`TAB1`, the operator table, and that is data by design.
