#!/usr/bin/env python3
"""Held-out reassembly test: freeze bindings from one file, predict the words of another.

The pilot (`align_source.py`) read values off the image at the sites where the source used
them — good for recovery, weak as evidence, because the thing measured and the thing
predicted were the same words. This tool is the test the review asked for:

  1. freeze a binding map from ONE source file;
  2. pick a fragment in ANOTHER file whose start is fixed by the CODE table, so locating it
     needs none of the bindings under test;
  3. assemble that fragment from its source text — encodings, addressing modes, macros,
     location-counter labels — and compare word by word with the image.

Outcomes are counted separately, as the reviewer required: exact matches, mismatches, and
words that could not be assembled (unsupported: a pseudo-mnemonic with no established
expansion, an unresolved symbol, a displacement out of range, a data word, a directive).
A mismatch is reported, never used to re-anchor or revise a binding inside the same run.

Usage:
    python3 tools/reassemble.py --freeze-file DSPCH.SR --entry 0o15532 --label DSPCHC \
        --out docs/review/frozen_fit_dspch.json
    python3 tools/reassemble.py --frozen docs/review/frozen_fit_dspch.json \
        --file FPCLAS.SR --entry 0o13150 --label FPCODC --words 20 \
        --out docs/review/REASSEMBLY.md
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("als", os.path.join(HERE, "align_source.py"))
als = importlib.util.module_from_spec(spec)      # type: ignore[arg-type]
spec.loader.exec_module(als)                     # type: ignore[union-attr]

MRI = {"LDA": 1, "STA": 2}
JMPG = {"JMP": 0, "JSR": 1, "ISZ": 2, "DSZ": 3}
IO = {0o61001: "EIR", 0o61020: "MUL", 0o61021: "DIV", 0o61005: "BLT", 0o61006: "BLKS"}


class Unsupported(Exception):
    pass


def reg(tok: str) -> int:
    t = tok.strip().upper().replace("AC", "")
    if t.isdigit() and 0 <= int(t) <= 3:
        return int(t)
    raise Unsupported(f"register expected, got {tok!r}")


def value_of(name: str, labels: dict[str, int], frozen: dict[str, int]) -> int:
    if name in labels:
        return labels[name]
    if name in frozen:
        return frozen[name]
    for table in (labels, frozen):
        for k, v in table.items():
            if k.lstrip(".").upper() == name.lstrip(".").upper():
                return v
    raise Unsupported(f"unresolved symbol {name}")


def encode_addr(tok: str, loc: int, labels: dict[str, int], frozen: dict[str, int],
                radix: int = 8) -> tuple[int, int, int]:
    """Return (ind, ix, disp) for an address field. Numbers are octal unless .RDX changed it."""
    s = tok.strip().rstrip(",")
    ind = 0
    if s.startswith("@"):
        ind = 1
        s = s[1:]
    m = re.match(r"^(-?\d+),([23])$", s)
    if m:
        return ind, int(m.group(2)), int(m.group(1)) & 0xFF
    m = re.match(r"^\.\+(\d+)$", s)
    if m:
        return ind, 1, int(m.group(1), radix) & 0xFF
    m = re.match(r"^\.-(\d+)$", s)
    if m:
        return ind, 1, (-int(m.group(1), radix)) & 0xFF
    if s.isdigit():
        v = int(s, radix)
        if v > 0o377:
            raise Unsupported(f"literal {s} does not fit a page-zero address")
        return ind, 0, v
    addr = value_of(s, labels, frozen)
    if addr < 0o400:
        return ind, 0, addr
    d = addr - loc
    if not -128 <= d <= 127:
        raise Unsupported(f"displacement {d} out of PC-relative range for {s}")
    return ind, 1, d & 0xFF


def encode_alu(mnem: str, ops: str) -> int:
    m = als.ALU_RE.match(mnem)
    if not m:
        raise Unsupported(f"not an ALU mnemonic: {mnem}")
    func, cy, sh, nol, skx = (m.group(1), m.group(2) or "", m.group(3) or "",
                              m.group(4), m.group(5) or "")
    parts = [p.strip() for p in ops.split(",") if p.strip()]
    if len(parts) < 2:
        raise Unsupported("ALU needs src,dst")
    src, dst = reg(parts[0]), reg(parts[1])
    skip = 0
    if len(parts) >= 3:
        skip = als.SKIP.get(parts[2].upper(), -1)
        if skip < 0:
            raise Unsupported(f"unknown skip {parts[2]}")
    if skx:
        skip = als.SKIP.get(skx, 0)
    w = 0o100000 | (src << 13) | (dst << 11) | (als.ALU_BASE.index(func) << 8)
    w |= (als.SHIFT[sh] << 6) | (als.CARRY[cy] << 4) | ((1 if nol else 0) << 3) | skip
    return w


def encode(mnem: str, ops: str, loc: int, labels: dict[str, int], frozen: dict[str, int],
           macros: dict[str, str], radix: int = 8) -> int:
    """Encode one source instruction line into a 16-bit word."""
    # macro from SMALL.OPS. The directive kind decides what the source argument means:
    #   .DALC  SNL = INC# 0,0,SZR   the source registers replace the 0,0 placeholder
    #   .DMR   LDAF = LDA 0,@50     the source argument is added to the numeric field
    #   .DUSR  LOAD = JSR @65       no argument; the expansion is the whole instruction
    if mnem in macros and mnem not in als.ALU_BASE:
        kind, rest = macros[mnem].split(" ", 1)
        exp = rest.split()
        base, eops = exp[0].upper(), " ".join(exp[1:])
        arg = ops.strip()
        if kind == "DALC" and arg and "0,0" in eops:
            eops = eops.replace("0,0", arg, 1)
        elif arg and re.search(r"(\d+)$", eops):
            add = value_of(arg, labels, frozen) if not arg.isdigit() else int(arg, radix)
            # expansion numbers are octal text, so the summed displacement goes back in octal
            eops = re.sub(r"(\d+)$",
                          lambda mm: format((int(mm.group(1), 8) + add) & 0o377, "o"), eops)
        elif arg:
            raise Unsupported(f"macro {mnem} has no numeric field for argument {arg!r}")
        return encode(base, eops, loc, labels, frozen, macros, radix)

    if mnem in MRI:
        parts = [p.strip() for p in ops.split(",")]
        if len(parts) < 2:
            raise Unsupported("LDA/STA need ac,address")
        ac = reg(parts[0])
        ind, ix, disp = encode_addr(",".join(parts[1:]), loc, labels, frozen, radix)
        return (MRI[mnem] << 13) | (ac << 11) | (ind << 10) | (ix << 8) | disp

    if mnem in JMPG:
        ind, ix, disp = encode_addr(ops, loc, labels, frozen, radix)
        return (JMPG[mnem] << 11) | (ind << 10) | (ix << 8) | disp

    if mnem == "JSRII":
        ind, ix, disp = encode_addr(ops, loc, labels, frozen, radix)
        if ix != 1:
            raise Unsupported("JSRII is PC-relative only")
        return 0o64400 | disp

    if mnem in ("EIR", "MUL", "DIV", "BLT", "BLKS"):
        return {v: k for k, v in IO.items()}[mnem]

    if mnem in als.PSEUDO:
        raise Unsupported(f"pseudo-mnemonic {mnem} has no established expansion")

    if als.ALU_RE.match(mnem):
        return encode_alu(mnem, ops)

    raise Unsupported(f"unknown mnemonic {mnem}")


def build_labels(items: list[dict], start: int, entry: int) -> dict[str, int]:
    """Assign every label after the entry an address from the location counter alone — the
    image is not consulted, so forward references in the fragment are still honest."""
    labels: dict[str, int] = {}
    loc = entry
    for it in items[start:]:
        if it["kind"] == "dir":
            continue
        if it["kind"] == "label":
            labels[it["label"]] = loc
            continue
        if it.get("label"):
            labels[it["label"]] = loc
        loc += 1
    return labels


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.dirname(HERE))
    ap.add_argument("--image", default=os.path.expanduser("~/nova-emulator-st72/bkupmem.js"))
    ap.add_argument("--freeze-file")
    ap.add_argument("--out")
    ap.add_argument("--frozen")
    ap.add_argument("--symms", help="read equates from a .SYMS draft instead of a frozen JSON")
    ap.add_argument("--file")
    ap.add_argument("--entry")
    ap.add_argument("--label")
    ap.add_argument("--words", type=int, default=20)
    args = ap.parse_args()

    root = args.root
    idir = os.path.join(root, "interpreter")
    mem = als.nd.load_image(args.image)
    nv = als.nd.Nova(mem)
    small_ops = open(os.path.join(idir, "SMALL.OPS"), encoding="latin-1").read()

    if args.freeze_file:
        text = open(os.path.join(idir, args.freeze_file), encoding="latin-1").read()
        macros = als.parse_macros(small_ops, text)
        res = als.align(mem, nv, text, macros, int(args.entry, 0), args.label, limit=600)
        local = {it["label"] for it in als.parse_source(text) if it.get("label")}
        frozen, conflicts = {}, []
        for sym, sites in res["bindings"].items():
            if sym in local:
                continue
            vals = sorted({s["value"] for s in sites})
            if len(vals) == 1:
                frozen[sym] = vals[0]
            else:
                conflicts.append(sym)
        payload = {"fit_file": args.freeze_file, "entry": int(args.entry, 0), "label": args.label,
                   "bindings": frozen, "conflicts": conflicts}
        with open(args.out, "w") as fh:
            json.dump(payload, fh, indent=1)
        print(f"froze {len(frozen)} external bindings from {args.freeze_file}; "
              f"conflicts inside the fit file: {conflicts}")
        return

    if args.symms:
        frozen = {}
        for line in open(args.symms, encoding="latin-1"):
            body = line.split(";//")[0].strip()
            m = re.match(r"^([.A-Za-z][A-Za-z0-9_.]*)\s*=\s*([0-7]+)$", body)
            if m:
                frozen[m.group(1)] = int(m.group(2), 8)
        frozen_doc = {"fit_file": os.path.basename(args.symms), "bindings": frozen}
    else:
        frozen_doc = json.load(open(args.frozen))
        frozen = {k: v for k, v in frozen_doc["bindings"].items()}
    include_keys = set(frozen)      # only these count as "asked the include for a value"
    # constants declared in the SURVIVING source (SMALL.OPS equates: CLAS=0 … ARG0=7) are not
    # image bindings; they are known from the file, so they may fill a gap the fit unit leaves
    for m in re.finditer(r"^\s*([A-Z][A-Za-z0-9]*)=\s*(\d+)\s*(?:;|$)",
                         small_ops, re.M):
        frozen.setdefault(m.group(1), int(m.group(2)))
    text = open(os.path.join(idir, args.file), encoding="latin-1").read()
    macros = als.parse_macros(small_ops, text)
    items = als.parse_source(text, macros)
    start = next((i for i, it in enumerate(items) if it.get("label") == args.label), None)
    if start is None:
        raise SystemExit(f"label {args.label} not found in {args.file}")
    entry = int(args.entry, 0)
    labels = build_labels(items, start, entry)

    rows = []
    loc = entry
    counts = {"match": 0, "mismatch": 0, "unsupported": 0, "data": 0}
    for it in items[start:]:
        if loc >= entry + args.words:
            break
        if it["kind"] in ("dir", "label"):
            continue
        if it["kind"] == "data":
            counts["data"] += 1
            rows.append({"at": loc, "line": it["line"], "src": it.get("value") or "(datum)",
                         "status": "data", "note": "data word — not scored"})
            loc += 1
            continue
        src = f"{it['mnem']} {it['ops']}".strip()
        actual = mem[loc]
        # does this line ask the include for a value? (a symbol resolved from the frozen/draft map)
        ext_used = [t for t in re.findall(r"[.@]?[A-Za-z][A-Za-z0-9_.]*", it["ops"])
                    if t.lstrip("@") in include_keys or ("." + t.lstrip("@")) in include_keys]
        try:
            exp = encode(it["mnem"], it["ops"], loc, labels, frozen, macros,
                         it.get("radix", 8))
            if exp == actual:
                counts["match"] += 1
                rows.append({"at": loc, "line": it["line"], "src": src, "status": "match",
                             "word": exp, "ext": bool(ext_used)})
            else:
                counts["mismatch"] += 1
                rows.append({"at": loc, "line": it["line"], "src": src, "status": "mismatch",
                             "word": exp, "actual": actual,
                             "image": nv.decode(loc).split(";")[0].strip()})
        except Unsupported as exc:
            counts["unsupported"] += 1
            rows.append({"at": loc, "line": it["line"], "src": src, "status": "unsupported",
                         "note": str(exc), "actual": actual})
        loc += 1

    total = counts["match"] + counts["mismatch"] + counts["unsupported"]
    ext_ok = sum(1 for r in rows if r.get("ext") and r["status"] == "match")
    ext_bad = sum(1 for r in rows if r.get("ext") and r["status"] != "match")
    print(f"{args.file} from {args.label} @0o{entry:o}: "
          f"{counts['match']} match, {counts['mismatch']} mismatch, "
          f"{counts['unsupported']} unsupported, {counts['data']} data "
          f"(scored words: {total}); external uses verified {ext_ok}, not verified {ext_bad}")
    for r in rows:
        if r["status"] != "match":
            print(f"   0o{r['at']:o} line {r['line']} {r['status']}: {r['src']}"
                  + (f" — {r.get('note', '')}" if r.get("note") else
                     f" — expected 0o{r['word']:o}, image 0o{r['actual']:o} [{r['image']}]"))

    if args.out:
        L = ["# Held-out reassembly test",
             "", "Generated by `tools/reassemble.py`. Regenerate; do not hand-edit.", "",
             f"- fit unit: `{frozen_doc['fit_file']}` ({len(frozen)} frozen external bindings)",
             f"- test fragment: `{args.file}` from `{args.label}` at 0o{entry:o}, "
             f"{args.words} words",
             f"- scored words: **{total}** — **{counts['match']} exact**, "
             f"**{counts['mismatch']} mismatch**, **{counts['unsupported']} unsupported**; "
             f"{counts['data']} data words not scored", "",
             f"- external uses (symbols taken from the include): **{ext_ok} verified**, "
             f"{ext_bad} not verified", "",
             "Note: this fragment was inspected during the pilot's tuning, so this is a",
             "retrospective prediction check rather than a clean hold-out — the binding map was",
             "frozen before the assembly, but the fragment itself is not new.", "",
             "| address | line | source | status | word | image |",
             "|---|---|---|---|---|---|"]
        for r in rows:
            w = f"0o{r['word']:o}" if "word" in r else ""
            img = f"0o{r['actual']:o}" if "actual" in r else ""
            note = f" ({r['note']})" if r.get("note") else ""
            L.append(f"| 0o{r['at']:o} | {r['line']} | `{r['src']}` | "
                     f"{r['status']}{note} | {w} | {img} |")
        with open(args.out, "w") as fh:
            fh.write("\n".join(L) + "\n")
        print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
