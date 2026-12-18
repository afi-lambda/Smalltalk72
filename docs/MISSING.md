# What is missing from this source tree

Short answer: the archive is incomplete, and it was incomplete upstream — nothing was lost
by cloning. The clone is one branch (`master`), 13 commits, and
`git log --all --diff-filter=D --name-only` shows **no file was ever deleted**. Every gap
below is a gap in `pablomarx/Smalltalk72` itself.

> **Follow-up:** the working memory image (`~/nova-emulator-st72/bkupmem.js`) does contain
> the display-editor and disk-file code as machine code, at addresses we can now name —
> see [`RECOVERY.md`](RECOVERY.md) and [`IMAGE_MAP.md`](IMAGE_MAP.md). What it cannot
> contain is the assembler symbol tables, and it does not contain `SPLOT`.

Two different kinds of gap, often conflated:

- **missing tables** — the `.SYMS`/`.PARMS`/`.OPS` files the assembler needs to resolve
  symbols. Code is present, linkage is not.
- **missing sources** — the code itself, provably absent because a symbol is referenced
  and no file defines it.

---

## 1. Missing symbol tables and parameter files

Nine include files are named by `.GETNOLIST` and do not exist. Each one blocks the files
that pull it:

| Missing file | Blocks | Which group |
|---|---:|---|
| `SMDISP.SYMS` | 23 files | display-editor |
| `PAGE1.PARMS` | 17 files | 14 animation + ALTINIT, PAGE1, TURTL |
| `ANIM.SYMS`, `ANIM.PARMS` | 16 files each | animation-1975 |
| `ANIM.OPS`, `ASMALL.PARMS` | 15 files each | animation-1975 |
| `SMFILES.SYMS`, `SMFILES.OPS` | 6 files each | files-disk |
| `MICRO.PARMS` | 1 file (`ALLOC.SR`) | **core-1972** |

Totals: **49 of 69 files have at least one unresolved include.** Per group:

| Group | Files with an unresolved include |
|---|---|
| core-1972 | **4 of 23** — `ALLOC.SR` (`MICRO.PARMS`), `ALTINIT.SR`, `PAGE1.SR`, `TURTL.SR` (`PAGE1.PARMS`) |
| display-editor | 22 of 22 |
| files-disk | 6 of 6 |
| animation-1975 | 17 of 18 |

So even the core is not fully assemblable: 19 of 23 core files resolve every include, and
the four that do not are exactly the memory allocator, the Alto hardware init, the paging
module, and turtle graphics. An earlier line in `ARCHITECTURE.md` said "only the 1972 core
can be assembled" — this is the precise version.

---

## 2. Missing sources

`SMALL.SYMS` names four `.SR` files that are not in the tree. They are not equally missing:

| File | Symbol | Verdict |
|---|---|---|
| `SPLINE.SR` | `SPLOT` | **genuinely missing, and confirmed absent from the image** — CODE 43's cell (0o006655) holds zero. Only `COMM.SR` and `acomm.sr` reference it. Spline drawing is lost unless another image or the printout turns up. |
| `FONT.SR` | `.FONT` | **missing as source, present as data.** Referenced by 6 files that need the font table (`OPEN`, `GTINS`, `BLKMV`, `FIRST`, `aopen`, `afirst`); `OPEN` looks widths up through a pointer, so the bitmaps are in the image and extractable (see `RECOVERY.md`, step L4). |
| `FILES.SR` | `FCODE` | **superseded, not lost.** `SMFCODE.SR` defines `FCODE` and is in the tree. |
| `DISPLAY.SR` | `DSPCH`, `STCLR`, `STBLT`, `STBCL`, `CLEAR`, `STCMP` | **superseded, not lost.** The split files are present: `DSPCH.SR`, `CLEAR.SR` (`STCLR`, `STCMP`), `BLKMV.SR` (`STBLT`, `STBCL`). |

The last two rows are inference, stated as such: `SMALL.SYMS` attributes those symbols to
monolithic files that the tree instead carries as splits. The symbols all resolve; the
attribution is stale. `sources_inventory.py` flags this as
"claimed exports with no matching label in the claimed file".

---

## 3. Other holes that follow from the above

- **CODE 43 has no handler**: 55 of 56 CODE entries resolve to a defining file, 43 does not.
- **22 files export nothing through `SMALL.SYMS`** — they are the display-editor group,
  whose interface lives in the missing `SMDISP.SYMS`. Their entry points can only be read
  out of each file by hand.
- **14 externals are declared and never referenced**: `.DIV`, `.MUL`, `ARCLS`, `CPTAB`,
  `DPLOT`, `FNG`, `FSN`, `I50HZ`, `NPAGES`, `PBUFF`, `PINDEX`, `PLABEL`, `PRIN1`, `QINDX`.
  Each is a caller that is not in the tree — hardware (`.MUL`/`.DIV`, `I50HZ`), paging
  (`QINDX`, `PINDEX`, `PLABEL`, `PBUFF`, `NPAGES`, `CPTAB`), or boot (`PRIN1`).
- **`acomm.sr` is not the same system.** The 1975 animation sources import `ANIM.*` and
  `ASMALL.PARMS`, and `apage0.sr`/`apage1.sr` shadow `PAGE0.SR`/`PAGE1.SR`. They are a
  later, separate build, not a revision of the 1972 files.

---

## 4. What *is* complete

- The 1972 evaluation core: `EVAL`, `FUNCS`, `MEM`, `PAGE0`, `CODE`, `CODE2`, `READ`,
  `SSCAN`, `ALLOC` (minus one include), `CRUTCH`, `COMM`, `FLOAT`, `FPCLAS`, `BLAST`,
  `GCHAR`, `UPDATETIMER`, `FIRST`, `LAST`.
- All 226 externals are declared, and 55 of the 56 CODE entries resolve to a defining
  file in the tree.
- The run-time image is separately available: `~/nova-emulator-st72/bkupmem.js` is the
  actual 1972 memory dump, so the system can be *run* even where it cannot be *rebuilt*.
- The Smalltalk-level library source is present and complete for its 1962 lines
  (`system/ALLDEFS`), though in original glyphs, not the ASCII spelling our interpreters parse.

---

## 5. Could the missing pieces be found?

- Upstream: no. Single branch, 13 commits, no deletions, and the four `.SR` names appear
  nowhere in history.
- Local: no. `kb/raw` and `~/.hermes/sessions` mention `SMDISP.SYMS`, `PAGE1.PARMS`,
  `MICRO.PARMS`, `DISPLAY.SR`, `FONT.SR`, `SPLINE.SR` only inside quotes of the files we
  already hold — the includes and the `SMALL.SYMS` table — never their contents.
- Elsewhere: `smalltalkzoo.computerhistory.org/users/Dan/` hosts Smalltalk-72 *images*
  (`ALTO-Smalltalk-72.bkup.html` and variants) and Dan Ingalls' notes, not the assembler
  source archive. `pablomarx`'s other Smalltalk repositories are `AltoST80`,
  `salto_simulator`, `Smalltalk76` — none carries the Smalltalk-72 tables.

Recovering `SMDISP.SYMS`, `SMFILES.SYMS`, `ANIM.*` would require the original CHM printout
or a listing that includes those pages. Until then, the display editor, the disk file
system and the animation overlay stay readable-but-unlinkable, and `FONT.SR`/`SPLINE.SR`
would have to be reconstructed from their callers.

---

Regenerate the numbers behind this page:

```bash
cd ~/smalltalk72-nova-sources
python3 tools/sources_inventory.py --print-summary   # findings + unresolved includes
python3 tools/code_table.py                         # CODE 43 left unresolved
```
