# Reassembly test: frozen bindings predicting held-out words

Following the round-2 advice (ranked item C as a held-out reassembly test): fit a binding map
from one source file, freeze it, then assemble a fragment from another file — located by its
CODE entry, so nothing about the fragment helps fit the map — and compare word by word.

## Setup

    python3 tools/reassemble.py --freeze-file DSPCH.SR --entry 0o15532 --label DSPCHC \
        --out docs/review/frozen_fit_dspch.json

Freezes 14 external bindings from DSPCH.SR alone (`.ARET` 0o155, `.EVAL` 0o156, `.FECH` 0o160,
`.ISIT` 0o153, `.IVAL` 0o163, `.LINS` 0o175, `.PTB` 0o200, `.SINS` 0o173, `.SNST` 0o176,
`.SSCAN` 0o177, `.SVLI` 0o152, `C2` 0o130, `C4` 0o132, `VALUE` 0o101); no conflicts inside the
fit file. Equates declared in the surviving `SMALL.OPS` (`CLAS`..`ARG0`) are also available —
they are surviving source, not recovered bindings.

## Results

| fragment | words | exact | mismatch | unsupported |
|---|---:|---:|---:|---:|
| `FPCLAS.SR` from `FPCODC` @0o13150 | 20 | **20** | 0 | 0 |
| `SMFCODE.SR` from `FCODEC` @0o20203 | 30 | **29** | 0 | 1 |

The single unsupported word is `SMFCODE.SR` line 51 `JSR @.ERR`: `.ERR` (0o144) is a real
binding, but DSPCH.SR never references it, so the frozen map cannot supply it. It is counted
apart, as the review asked, rather than pulled from the pooled table.

The FPCLAS fragment exercises the awkward cases and they all reproduce: a `JSR .+1` literal, a
`JMP 2,3` through AC3, a three-word jump table with forward labels (`JMP ISNW/IPART/FPART` —
addresses come from the location counter, not the image), the `LDAF` macro with an argument,
`SNL`/`ZER` macros, `JSRII` through local cells, and the operator dispatch `X1-.-1`.

This is a **retrospective prediction check**, not a clean hold-out: FPCLAS.SR was one of the
files whose alignments I tuned. The bindings were frozen before the assembly, but the fragment
itself was not new.

## Dialect facts learned from the mismatches (each was a real defect, not a fudge)

1. **Numbers default to octal; `.RDX n` switches radix** (the sources switch to 10 for small
   decimal tables and back with `.RDX 8`; `.RDX 2` appears before binary digit rows). My first
   pass read `JSR @65` as decimal 65 and expected disp 0o101 instead of 0o65.
2. **ALU words carry the class bit** (bit 15): `ADD 0,3` is 0o117000, not 0o17000.
3. **Macros differ by directive**: `.DALC SNL = INC# 0,0,SZR` substitutes the source registers
   for the `0,0` placeholder; `.DMR LDAF = LDA 0,@50` adds the source argument to the numeric
   field; `.DUSR LOAD = JSR @65` takes no argument.
4. **Forward labels come from the location counter**, so the label table must be built over the
   whole file, not just the fragment window.
5. **Macro lines are instructions, not data** — the aligner previously consumed them without
   checking; making that explicit raised DSPCH.SR from 183 to 193 aligned instructions and the
   pooled map from 55 to 100 bindings (24 cross-file).

## What this establishes

With the dialect pinned, instruction encodings are predictable from the frozen bindings: 49 of
50 scored words exact, 0 mismatches, 1 unsupported for a symbol outside the fit unit. It does
not establish that the missing include text is recovered — only that the values it must
supply are sufficient to reproduce these instruction words. Per the review, these are
**recovered operand bindings**, not recovered storage declarations.
