#!/usr/bin/env python3
"""Recover symbol bindings for source files by aligning them with the image instruction by
instruction.

Why this and not another cell-name vote: the missing files are the display group's, and the
missing include (`SMDISP.SYMS`) declares cells and labels the sources reference by name. The
image holds the numbers. An entry address from the CODE table anchors a file, so the source's
instruction stream can be walked against the image's words and every operand the source writes
as a symbol reads its value out of the word that ran there.

Rules that keep it honest:

  * a mnemonic whose encoding we know is matched strictly (function, carry, shift, skip,
    register, index mode); a pseudo-mnemonic we do not know (`SLE`, `SGT`, `SNE`, …) matches as
    "some ALU word" and is reported as a wildcard, never as proof;
  * a symbol is bound only from an instruction that aligned; the value is the effective address
    the image encodes;
  * an operand that is a symbol may be assembled PC-relative (this dialect does that for local
    labels), so the index mode is taken from the image rather than demanded of the source;
  * a symbol seen at two sites with two different values is a conflict and is reported, not
    averaged;
  * a binding confirmed by a second file, or matching `docs/cell_names.json`, is marked as such;
    a symbol no other file confirms is reported as single-file evidence only.

Writes docs/BINDINGS.md and docs/bindings.json with --all.

Usage:
    python3 tools/align_source.py --file DSPCH.SR --entry 0o15532 --label DSPCHC
    python3 tools/align_source.py --all --write
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("nd", os.path.join(HERE, "nova_disasm.py"))
nd = importlib.util.module_from_spec(spec)      # type: ignore[arg-type]
spec.loader.exec_module(nd)                     # type: ignore[union-attr]

ALU_BASE = ["COM", "NEG", "MOV", "INC", "ADC", "SUB", "ADD", "AND"]
CARRY = {"": 0, "Z": 1, "0": 2, "C": 3}
SHIFT = {"": 0, "L": 1, "R": 2, "S": 3}
SKIP = {"SKP": 1, "SZC": 2, "SNC": 3, "SZR": 4, "SNR": 5, "SEZ": 6, "SBN": 7}
PSEUDO = {"SLE", "SGT", "SGE", "SLT", "SNE", "SEV", "SOD", "SNN", "SNL", "SNS", "SMI", "SPL"}
ALU_RE = re.compile(r"^(COM|NEG|MOV|INC|ADC|SUB|ADD|AND)(Z|0|C)?(L|R|S)?(#)?"
                    r"(SKP|SZC|SNC|SZR|SNR|SEZ|SBN)?$")
MRI = {"LDA", "STA"}
JMPG = {"JMP": 0, "JSR": 1, "ISZ": 2, "DSZ": 3}
IO = {"JSRII", "EIR", "MUL", "DIV", "CONVERT", "BLT", "BLKS"}


def safe_decode(nv, addr: int) -> str:
    try:
        return nv.decode(addr).split(";")[0].strip()
    except IndexError:
        return f"<0o{addr:o} out of range>"


def parse_macros(*texts: str) -> dict[str, str]:
    """Return name -> "KIND expansion" for each macro the dialect defines.

    The kind matters: `.DALC SNL = INC# 0,0,SZR` substitutes the source's registers for the
    `0,0`, while `.DMR LDAF = LDA 0,@50` adds the source argument to the numeric field.
    """
    out: dict[str, str] = {}
    pat = re.compile(r"^\s*\.(DMR|DALC|DUSR|DSPC|DSKP|TXTM)\s+([A-Za-z0-9.#]+)\s*=\s*(.+)$")
    for text in texts:
        for line in text.splitlines():
            body = line.split(";")[0].rstrip()
            m = pat.match(body)
            if m:
                out[m.group(2).upper()] = f"{m.group(1).upper()} " + re.sub(r"\s+", " ",
                                                                           m.group(3).strip())
    return out


def expand(mnem: str, macros: dict[str, str], depth: int = 0) -> str:
    key = mnem.upper()
    if depth > 3 or key in ALU_BASE or key in MRI or key in JMPG or key in IO:
        return key
    if ALU_RE.match(key) or key in PSEUDO:
        return key
    if key in macros:
        return expand(macros[key].split()[1].upper(), macros, depth + 1)
    return key


def parse_source(text: str, macros: dict[str, str] | None = None) -> list[dict]:
    """Items in source order. Numbers are OCTAL unless a `.RDX n` directive changed the radix
    (the sources switch to 10 for small decimal tables and back to 8)."""
    macros = macros or {}
    items: list[dict] = []
    radix = 8
    for lineno, raw in enumerate(text.splitlines(), 1):
        body = raw.split(";")[0].strip()
        if not body:
            continue
        if body.startswith("."):
            m = re.match(r"^\.([A-Za-z]+)\b\s*(.*)$", body)
            name = (m.group(1) if m else "").upper()
            if name == "RDX":
                m = re.match(r"^\.RDX\s+(\d+)", body)
                if m:
                    radix = int(m.group(1))     # .RDX 10 = decimal, .RDX 8 = octal (default)
                items.append({"kind": "dir", "line": lineno, "text": body})
                continue
            if name in ("SREL", "NREL", "TITL", "GET", "GETNOLIST", "DMR", "DALC", "DUSR"):
                items.append({"kind": "dir", "line": lineno, "text": body})
                continue
            rest = body[1:]
            m2 = re.match(r"^(\.?[A-Za-z0-9_]+):(.*)$", rest)
            label = m2.group(1) if m2 else "." + name
            if not label.startswith("."):
                label = "." + label
            items.append({"kind": "data", "label": label,
                          "value": (m2.group(2) if m2 else rest).strip(), "line": lineno})
            continue
        label = None
        m = re.match(r"^(\.?[A-Za-z0-9_]+):\s*(.*)$", body)
        if m:
            label = m.group(1)
            body = m.group(2).strip()
            if not body:
                items.append({"kind": "label", "label": label, "line": lineno})
                continue
        parts = body.split(None, 1)
        mnem = parts[0].upper()
        ops = parts[1] if len(parts) > 1 else ""
        known_mnem = (mnem in ALU_BASE or mnem in MRI or mnem in JMPG or mnem in IO
                      or ALU_RE.match(mnem) or mnem in PSEUDO or mnem in macros)
        if known_mnem:
            items.append({"kind": "instr", "label": label, "mnem": mnem, "ops": ops,
                          "line": lineno, "radix": radix})
        else:
            items.append({"kind": "data", "label": label, "value": body, "line": lineno,
                          "radix": radix})
    return items


def parse_addr(rest: str, radix: int = 8) -> dict:
    s = rest.strip().strip(",")
    out = {"ind": 0, "ix": 0, "val": None, "sym": None}
    if s.startswith("@"):
        out["ind"] = 1
        s = s[1:]
    m = re.search(r",\s*([23])\s*$", s)
    if m:
        out["ix"] = int(m.group(1))
        s = s[:m.start()].strip()
    if s.startswith(".+") or s.startswith(".-"):
        out["ix"] = 1
        return out
    if s.isdigit():
        out["val"] = int(s, radix)
    elif s:
        out["sym"] = s
    return out


def split_operands(mnem: str, ops: str) -> dict:
    r = {"ac": None, "src": None, "dst": None, "skip": None, "addr": ""}
    parts = [p.strip() for p in ops.split(",")] if ops.strip() else []
    if mnem in MRI:
        if parts and parts[0].isdigit():
            r["ac"] = int(parts[0]) & 3
            r["addr"] = ",".join(parts[1:])
        else:
            r["addr"] = ops
    elif mnem in JMPG or mnem in IO:
        r["addr"] = ops
    elif parts:
        if parts[0].isdigit():
            r["src"] = int(parts[0]) & 3
        if len(parts) >= 2:
            if parts[1] in SKIP:
                r["skip"] = parts[1]
            else:
                t = parts[1].replace("AC", "")
                if t.isdigit():
                    r["dst"] = int(t) & 3
        if len(parts) >= 3 and parts[2] in SKIP:
            r["skip"] = parts[2]
    return r


def align(mem, nv, text: str, macros: dict[str, str], entry: int, label: str,
          limit: int = 400, end: int | None = None) -> dict:
    items = parse_source(text, macros)
    start = next((i for i, it in enumerate(items) if it.get("label") == label), None)
    if start is None:
        return {"error": f"label {label} not found", "aligns": [], "bindings": {},
                "mismatch": [], "wildcards": [], "walked": 0}
    addr = entry
    bindings: dict[str, list[dict]] = {}
    aligns, mismatch, wildcards = [], [], []
    walked = 0
    streak = 0
    if end is not None:
        limit = min(limit, max(1, end - entry))
    for it in items[start:]:
        if walked >= limit:
            break
        if it["kind"] in ("dir", "label"):
            continue
        if it["kind"] == "data":
            if it.get("label"):
                bindings.setdefault(it["label"], []).append(
                    {"value": addr, "at": addr, "line": it["line"], "kind": "label"})
            addr += 1
            walked += 1
            continue

        mnem, ops = it["mnem"], it["ops"]
        macro_sym, macro_base = None, 0
        if mnem in macros:
            kind, rest = macros[mnem].split(" ", 1)
            toks = rest.split()
            mnem2, ops2 = toks[0].upper(), " ".join(toks[1:])
            arg = ops.strip()
            mnum = re.search(r"(\d+)$", ops2)
            if mnum:
                mnum_val = int(mnum.group(1), 8)          # SMALL.OPS numbers are octal
            if kind == "DALC" and arg and "0,0" in ops2:
                ops2 = ops2.replace("0,0", arg, 1)       # register substitution
            elif mnum and arg and not arg.isdigit() and kind in ("DMR", "DSPC", "DSKP"):
                macro_sym, macro_base = arg, mnum_val
                ops2 = ops2[:mnum.start()] + "0"          # disp checked loosely below
            elif mnum and arg and arg.isdigit():
                ops2 = ops2[:mnum.start()] + str((mnum_val + int(arg, it.get("radix", 8))) & 0o377)
            mnem, ops = mnem2, ops2
        base = expand(mnem, macros)
        w, t = mem[addr], mem[addr] >> 13
        sp = split_operands(mnem, ops)
        pa = parse_addr(sp["addr"], it.get("radix", 8))
        ok, wild = False, False
        am = ALU_RE.match(mnem)
        if (base in ALU_BASE or am or mnem in PSEUDO) and mnem not in MRI:
            if am:
                f, cy, sh, nol, skx = (am.group(1), am.group(2) or "", am.group(3) or "",
                                       am.group(4), am.group(5) or "")
                skipv = SKIP.get(sp["skip"] or skx, 0)
                exp = (ALU_BASE.index(f), CARRY[cy], SHIFT[sh], 1 if nol else 0, skipv)
                got = ((w >> 8) & 7, (w >> 4) & 3, (w >> 6) & 3, (w >> 3) & 1, w & 7)
                ok = t >= 4 and exp == got
                if ok and sp["src"] is not None:
                    ok = ((w >> 13) & 3) == sp["src"] and ((w >> 11) & 3) == (sp["dst"] or 0)
            else:
                ok, wild = t >= 4, True
        elif mnem in MRI:
            ok = (t == (1 if mnem == "LDA" else 2) and ((w >> 11) & 3) == sp["ac"]
                  and ((w >> 10) & 1) == pa["ind"])
            if ok and macro_sym is None and pa["val"] is not None:
                ok = ((w >> 8) & 3) == pa["ix"] and (w & 0xFF) == pa["val"]
        elif mnem in JMPG:
            ok = (t == 0 and ((w >> 11) & 3) == JMPG[mnem] and ((w >> 10) & 1) == pa["ind"])
            if ok and pa["val"] is not None:
                ok = ((w >> 8) & 3) == pa["ix"] and (w & 0xFF) == pa["val"]
        elif mnem == "JSRII":
            ok = (w & 0o177400) == 0o64400
        elif mnem in IO:
            ok = {0o61001: "EIR", 0o61020: "MUL", 0o61021: "DIV", 0o67000: "CONVERT",
                  0o61005: "BLT", 0o61006: "BLKS"}.get(w) == mnem

        if not ok:
            mismatch.append({"at": addr, "line": it["line"], "src": f"{mnem} {ops}".strip(),
                             "image": safe_decode(nv, addr)})
            addr += 1
            walked += 1
            streak += 1
            if streak >= 4:        # we are no longer in this routine: stop, do not drift
                break
            continue
        streak = 0

        disp = w & 0xFF
        d = disp - 256 if disp >= 128 else disp
        ix = (w >> 8) & 3
        if macro_sym:
            bindings.setdefault(macro_sym, []).append(
                {"value": disp - macro_base, "at": addr, "line": it["line"],
                 "kind": "macro arg"})
        if pa["sym"] and ix in (0, 1):
            ea = disp if ix == 0 else (addr + d) & 0xFFFF
            bindings.setdefault(pa["sym"], []).append(
                {"value": ea, "at": addr, "line": it["line"], "kind": "operand"})
        e = {"at": addr, "line": it["line"], "src": f"{mnem} {ops}".strip(),
             "image": safe_decode(nv, addr), "wild": wild}
        aligns.append(e)
        if wild:
            wildcards.append(e)
        addr += 1
        walked += 1
    return {"aligns": aligns, "bindings": bindings, "mismatch": mismatch,
            "wildcards": wildcards, "walked": walked, "end": addr}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.dirname(HERE))
    ap.add_argument("--image", default=os.path.expanduser("~/nova-emulator-st72/bkupmem.js"))
    ap.add_argument("--file")
    ap.add_argument("--entry")
    ap.add_argument("--label")
    ap.add_argument("--limit", type=int, default=400)
    ap.add_argument("--all", action="store_true", help="every CODE entry whose source we hold")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()

    root = args.root
    idir = os.path.join(root, "interpreter")
    mem = nd.load_image(args.image)
    nv = nd.Nova(mem)
    small_ops = open(os.path.join(idir, "SMALL.OPS"), encoding="latin-1").read()

    known = {}
    cn = os.path.join(root, "docs", "cell_names.json")
    if os.path.exists(cn):
        with open(cn) as fh:
            for name, info in json.load(fh)["names"].items():
                known[info["cell"]] = name

    if not args.all:
        text = open(os.path.join(idir, args.file), encoding="latin-1").read()
        macros = parse_macros(small_ops, text)
        res = align(mem, nv, text, macros, int(args.entry, 0), args.label, args.limit)
        rows = []
        for sym, sites in sorted(res["bindings"].items()):
            vals = sorted({s["value"] for s in sites})
            if len(vals) == 1:
                rows.append({"symbol": sym, "value": vals[0], "sites": len(sites),
                             "file": args.file, "known": known.get(vals[0])})
        print(f"{args.file}: walked {res['walked']} words; {len(res['aligns'])} aligned, "
              f"{len(res['wildcards'])} wildcard, {len(res['mismatch'])} mismatches; "
              f"{len(rows)} bindings")
        for r in rows:
            print(f"   {r['symbol']:<10} = 0o{r['value']:<6o} sites={r['sites']}"
                  + (f"  (known .{r['known']})" if r["known"] else ""))
        for m in res["mismatch"][:12]:
            print(f"   mismatch 0o{m['at']:o} line {m['line']}: {m['src']}  vs  {m['image']}")
        return

    # ---- every CODE entry with a source we hold ----
    with open(os.path.join(root, "docs", "image_map.json")) as fh:
        entries = [e for e in json.load(fh)["entries"] if e.get("routine") and not e.get("is_stub")]
    files = {}
    for fn in sorted(os.listdir(idir)):
        if fn.lower().endswith(".sr"):
            files[fn] = open(os.path.join(idir, fn), encoding="latin-1").read()

    label_index: dict[str, tuple[str, str]] = {}
    for fn, text in files.items():
        for it in parse_source(text, parse_macros(small_ops, text)):
            lb = it.get("label")
            if lb:
                label_index.setdefault(lb, (fn, it["kind"]))

    per_file, per_symbol_raw = {}, {}
    for e in entries:
        label = e["name"] + "C"
        hit = label_index.get(label)
        if not hit:
            continue
        fn, _ = hit
        text = files[fn]
        macros = parse_macros(small_ops, text)
        nxt = [x["routine"] for x in entries if x["routine"] > e["routine"]]
        end = min(nxt) if nxt else None
        res = align(mem, nv, text, macros, e["routine"], label, args.limit, end=end)
        local = {it["label"] for it in parse_source(text, macros) if it.get("label")}
        per_file[fn] = {"entry": e["routine"], "label": label, "code": e["code"],
                        "aligned": len(res["aligns"]), "wildcard": len(res["wildcards"]),
                        "mismatch": len(res["mismatch"]), "walked": res["walked"]}
        for sym, sites in res["bindings"].items():
            if sym in local:        # defined in this file: its scope is this file, not an external
                continue
            for s in sites:
                per_symbol_raw.setdefault(sym, {}).setdefault(s["value"], set()).add(fn)

    # A walk is only credited when it mostly aligned: a file that stopped after 4 words has
    # not earned the right to name a symbol, and its offsets are what produced the conflicts.
    trusted = {fn for fn, d in per_file.items()
               if d["aligned"] >= 8 and d["mismatch"] <= max(1, d["aligned"] * 0.1)}
    per_symbol: dict[str, dict[int, set[str]]] = {}
    dropped = 0
    for sym, byval in per_symbol_raw.items():
        for v, fns in byval.items():
            good = fns & trusted
            if good:
                per_symbol.setdefault(sym, {})[v] = good
            else:
                dropped += 1

    rows, conflicts = [], []
    for sym, byval in sorted(per_symbol.items()):
        if len(byval) > 1:
            conflicts.append({"symbol": sym,
                              "values": [[v, sorted(f)] for v, f in sorted(byval.items())]})
            continue
        val, fns = next(iter(byval.items()))
        rows.append({"symbol": sym, "value": val, "files": sorted(fns),
                     "known": known.get(val), "cross": len(fns) > 1})

    print(f"{len(per_file)} files aligned; {len(rows)} consistent bindings "
          f"({sum(1 for r in rows if r['cross'])} cross-file), {len(conflicts)} conflicts")
    for r in rows:
        flag = "cross" if r["cross"] else "one  "
        print(f"   {flag} {r['symbol']:<10} = 0o{r['value']:<6o}"
              + (f" known .{r['known']}" if r["known"] else "") + f"  [{','.join(r['files'])}]")
    for c in conflicts:
        print(f"   CONFLICT {c['symbol']}: {c['values']}")

    if args.write:
        L = ["# Symbol bindings recovered from the image",
             "", "Generated by `tools/align_source.py --all`. Regenerate; do not hand-edit.", "",
             "Each row is a symbol the source writes in an instruction operand whose value was read",
             "out of the word the image holds at that address. `cross` means two or more files",
             "agreed independently; `known` means it matches a name in `CELL_NAMES.md`.",
             "", f"- files aligned: **{len(per_file)}**",
             f"- bindings: **{len(rows)}** ({sum(1 for r in rows if r['cross'])} cross-file), "
             f"conflicts: **{len(conflicts)}**", "",
             f"- files trusted (aligned >= 8, mismatches <= 10%): **{len(trusted)}** of "
             f"{len(per_file)}; bindings dropped from untrusted files: {dropped}",
             "",
             "| symbol | value | files | cross | known |", "|---|---|---|---|---|"]
        for r in sorted(rows, key=lambda r: (r["value"], r["symbol"])):
            L.append(f"| `{r['symbol']}` | 0o{r['value']:o} | {', '.join(r['files'])} | "
                     f"{'yes' if r['cross'] else ''} | "
                     f"{'`.' + r['known'] + '`' if r['known'] else ''} |")
        if conflicts:
            L += ["", "## Conflicts (excluded from the table)", ""]
            for c in conflicts:
                L.append(f"- `{c['symbol']}`: "
                         + ", ".join(f"0o{v:o} ({', '.join(fs)})" for v, fs in c["values"]))
        L += ["", "## Per-file alignment", "",
              "| file | CODE | entry | aligned | wildcard | mismatch |",
              "|---|---|---|---|---|---|"]
        for fn, d in sorted(per_file.items(), key=lambda kv: kv[1]["entry"]):
            L.append(f"| {fn} | {d['code']} | 0o{d['entry']:o} | {d['aligned']} | "
                     f"{d['wildcard']} | {d['mismatch']} |")
        with open(os.path.join(root, "docs", "BINDINGS.md"), "w") as fh:
            fh.write("\n".join(L) + "\n")
        with open(os.path.join(root, "docs", "bindings.json"), "w") as fh:
            json.dump({"bindings": rows, "conflicts": conflicts, "files": per_file}, fh, indent=1)
        print("wrote docs/BINDINGS.md, docs/bindings.json")


if __name__ == "__main__":
    main()
