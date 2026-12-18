#!/usr/bin/env python3
"""Inventory the Smalltalk-72 Nova assembly sources (upstream pablomarx/Smalltalk72).

Mechanical facts derived from the text itself:
  * per-file: title, LOC, .GET includes, relocation sections, labels defined locally,
    and the leading "FILE MAINTENANCE" provenance comment block when present
  * global interface: SMALL.SYMS declares which file owns each external symbol
    (.BEXT = relocatable, .BEXTZ = zero-page)
  * cross-file references: a file references a foreign symbol only when that symbol
    is in the SMALL.SYMS table — local labels are invisible outside their file
  * dependency edges: file A depends on file B when A references a B-owned external
  * language classification: Nova assembly vs BCPL vs Smalltalk-72 source
  * findings: claimed exports not found in the claimed file, includes that do not
    exist, tree files absent from SMALL.SYMS, externals never referenced

Writes docs/SOURCES_INVENTORY.md, docs/DEPENDENCIES.md, docs/sources_inventory.json.
Read-only with respect to the sources.

Usage: python3 tools/sources_inventory.py [--root DIR] [--print-summary]
"""
from __future__ import annotations

import argparse
import json
import os
import re
from collections import Counter, defaultdict

MNEMONICS = set(
    """LDA STA JMP JSR ISZ ADD SUB MOV MOVL MOVR MOVS INC DEC NEG COM AND ADC DSZ
    SKP SKPDN SKPDZ SZC SZR SNC IOR XOR DOB DOA DIB DIA DIC DOC DOAS NIO NIOS NIOF
    INTEN INTDS INTR HALT MUL DIV TITL GETNOLIST GET SREL NREL ZREL BLK BEXT BEXTZ
    BEXTN TXT END LAST INSC RDX DMR DUSR LOC EQU ENT EXP NOP WRL WRT""".split()
)

LABEL_RE = re.compile(r"^([A-Za-z.][A-Za-z0-9._]*):", re.M)
EQUATE_RE = re.compile(r"^([A-Za-z.][A-Za-z0-9._]*)\s*=\s*\S", re.M)
# leading '.' matters: the sources reference externals as ".ARET", "@.SVLI", "JSR @.PUT"
TOKEN_RE = re.compile(r"(\.?[A-Za-z][A-Za-z0-9._]{1,})")
DIRECTIVE_RE = re.compile(r"^\s*\.([A-Za-z]{2,10})\b", re.M)
TITL_RE = re.compile(r'^\s*\.titl\s+"?([^";\n]+)', re.M | re.I)
SYMS_GROUP_RE = re.compile(r"^;//\s*([A-Za-z0-9]+\.SR)\s*$")
SYMS_EXT_RE = re.compile(r"^\s*\.(BEXTZ?)\s+(.+)$")


def strip_comments(text: str) -> str:
    return "\n".join(line.split(";")[0] for line in text.splitlines())


def read(path: str) -> str:
    with open(path, encoding="latin-1") as fh:   # scans carry ^Z / high bytes
        return fh.read()


def parse_syms(path: str) -> dict[str, dict]:
    """SMALL.SYMS -> {symbol: {owner, kind}} using the ;// FILE.SR group headers."""
    owner: dict[str, dict] = {}
    cur = None
    for line in read(path).splitlines():
        g = SYMS_GROUP_RE.match(line.strip())
        if g:
            cur = g.group(1)
            continue
        m = SYMS_EXT_RE.match(line.split(";")[0])
        if m and cur:
            for sym in (s.strip() for s in m.group(2).split(",")):
                if sym:
                    owner[sym] = {"owner": cur, "kind": m.group(1)}
    return owner


def provenance(raw: str) -> str | None:
    """The '!!!!FILE MAINTENANCE' block some Alto-era files carry."""
    lines = []
    for line in raw.splitlines()[:12]:
        s = line.strip()
        if s.startswith(";!!!!"):
            lines.append(s.lstrip(";! ").strip())
        elif lines and not s:
            continue
        elif lines:
            break
    return " / ".join(lines) if lines else None


def classify(raw: str, labels: set[str]) -> str:
    head = raw[:4000]
    if re.search(r"^\s*manifest\[", head, re.M):
        return "bcpl-manifest"
    if re.search(r"^\s*let\s+\w+\(\)\s+be\s*\[", head, re.M) or "external[" in head:
        return "bcpl"
    if TITL_RE.search(raw) or len(labels) >= 5:
        if re.match(r"\s*to\s+\w+\s", raw) or "☛" in raw:
            return "smalltalk"
        return "nova-asm"
    return "unknown"


GROUP_TABLES = ("SMDISP", "SMFILES", "ANIM", "ASMALL", "PAGE1", "MICRO")


def build_group(name: str, includes: list[str]) -> str:
    """Which build of the system a file belongs to, from its name and private symbol table.

    The 1972 core assembles against SMALL.SYMS/SMALL.PARMS/SMALL.OPS. Everything else is a
    later overlay with its own tables: the display editor (SMDISP.SYMS), the disk file
    system (SMFILES.OPS/SYMS), and the 8/75 Alto animation sources (lowercase a*.sr,
    ANIM.*/ASMALL.PARMS). PAGE1.* is the paging/relocation table, not a group marker.
    """
    bases = {inc.split(".")[0].upper() for inc in includes}
    if name[:1] == "a" and name.endswith(".sr") or bases & {"ANIM", "ASMALL"}:
        return "animation-1975"
    if "SMFILES" in bases:
        return "files-disk"
    if "SMDISP" in bases:
        return "display-editor"
    return "core-1972"


def analyse_file(path: str) -> dict:
    raw = read(path)
    body = strip_comments(raw)
    name = os.path.basename(path)
    t = TITL_RE.search(raw)
    labels = {m.group(1) for m in LABEL_RE.finditer(body)
              if m.group(1).upper() not in MNEMONICS}
    equates = {m.group(1) for m in EQUATE_RE.finditer(body)}
    lang = classify(raw, labels)
    return {
        "file": name,
        "title": t.group(1).strip() if t else None,
        "loc": raw.count("\n") + 1,
        "language": lang,
        "group": build_group(name, re.findall(r'\.GET(?:NOLIST)?\s+"([^"]+)"', raw)),
        "era_comment": provenance(raw),
        "includes": re.findall(r'\.GET(?:NOLIST)?\s+"([^"]+)"', raw),
        "sections": dict(Counter(d.upper() for d in DIRECTIVE_RE.findall(body))),
        "labels": sorted(labels),
        "equates": sorted(equates),
        # keep both spellings: SMALL.SYMS names symbols with a leading dot (".ARET")
        "tokens": {x for x in TOKEN_RE.findall(body)
                   if x.lstrip(".").upper() not in MNEMONICS} | {
                       x.lstrip(".") for x in TOKEN_RE.findall(body)
                       if x.lstrip(".").upper() not in MNEMONICS},
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument("--print-summary", action="store_true")
    args = ap.parse_args()

    idir = os.path.join(args.root, "interpreter")
    docdir = os.path.join(args.root, "docs")
    os.makedirs(docdir, exist_ok=True)

    names = sorted((f for f in os.listdir(idir) if f.lower().endswith(".sr")),
                   key=str.upper)
    files = [analyse_file(os.path.join(idir, n)) for n in names]
    by_name = {f["file"]: f for f in files}
    ext = parse_syms(os.path.join(idir, "SMALL.SYMS"))

    exports: dict[str, list[str]] = defaultdict(list)
    missing_export: dict[str, list[str]] = defaultdict(list)
    for sym, meta in ext.items():
        exports[meta["owner"]].append(sym)
        target = by_name.get(meta["owner"])
        if target is None or not (sym in target["labels"] or sym in target["equates"]):
            missing_export[meta["owner"]].append(sym)

    for f in files:
        local = set(f["labels"]) | set(f["equates"])
        refs: dict[str, list[str]] = {}
        for tok in sorted(f["tokens"]):
            meta = ext.get(tok)
            if not meta or tok in local:
                continue
            if meta["owner"] != f["file"]:
                refs[tok] = [meta["owner"]]
        f["refs"] = refs
        deps: dict[str, set[str]] = defaultdict(set)
        for tok, owners in refs.items():
            for o in owners:
                deps[o].add(tok)
        f["depends_on"] = {k: sorted(v) for k, v in sorted(deps.items())}

    all_refs = {t for f in files for t in f["refs"]}
    unused_exports = sorted(s for s in ext if s not in all_refs)

    missing_includes = sorted({(f["file"], inc) for f in files for inc in f["includes"]
                               if not os.path.exists(os.path.join(idir, inc))})
    absent_files = sorted({m["owner"] for m in ext.values()} - set(by_name))
    unlisted = sorted(set(by_name) - {m["owner"] for m in ext.values()})
    by_lang: dict[str, list[str]] = defaultdict(list)
    by_group: dict[str, list[str]] = defaultdict(list)
    for f in files:
        by_lang[f["language"]].append(f["file"])
        by_group[f["group"]].append(f["file"])

    indeg = Counter()
    for f in files:
        for d in f["depends_on"]:
            indeg[d] += 1

    # ---------------- SOURCES_INVENTORY.md ----------------
    L = [
        "# Smalltalk-72 Nova sources — mechanical inventory",
        "",
        "Generated by `tools/sources_inventory.py` from `interpreter/*.SR`",
        "(upstream `github.com/pablomarx/Smalltalk72`). Do not hand-edit; regenerate.",
        "",
        f"- files: **{len(files)}** · lines: **{sum(f['loc'] for f in files)}**",
        f"- global symbols declared in `SMALL.SYMS`: **{len(ext)}** "
        f"(`.BEXTZ` zero-page: {sum(1 for m in ext.values() if m['kind']=='BEXTZ')}, "
        f"`.BEXT` relocatable: {sum(1 for m in ext.values() if m['kind']=='BEXT')})",
        "",
        "## Files by language",
        "",
    ]
    for lang in sorted(by_lang):
        L.append(f"- **{lang}** ({len(by_lang[lang])}): "
                 + ", ".join(f"`{x}`" for x in by_lang[lang]))
    L += ["", "## Files by build group", "",
          "A group is set by the private symbol table a file assembles against. Only the",
          "1972 core tables (`SMALL.SYMS`, `SMALL.PARMS`, `SMALL.OPS`) are in this tree;",
          "every other group's tables are missing, so those files cannot be reassembled", ""]
    for grp in sorted(by_group):
        L.append(f"- **{grp}** ({len(by_group[grp])}, "
                 f"{sum(f['loc'] for f in files if f['group']==grp)} lines): "
                 + ", ".join(f"`{x}`" for x in by_group[grp]))
    L += ["", "## Per-file", "",
          "| File | Title | Group | LOC | Includes | Local labels | Exports | Consumes | Used by |",
          "|---|---|---|---:|---|---:|---:|---:|---:|"]
    for f in files:
        L.append("| `{}` | {} | {} | {} | {} | {} | {} | {} | {} |".format(
            f["file"], f["title"] or "—", f["group"], f["loc"],
            ", ".join(f"`{i}`" for i in f["includes"]) or "—",
            len(f["labels"]) + len(f["equates"]),
            len(exports.get(f["file"], [])), len(f["refs"]), indeg.get(f["file"], 0)))
    L += ["", "## Exported symbols by file (`SMALL.SYMS` interface)", ""]
    for owner in sorted(exports):
        L.append(f"- `{owner}` ({len(exports[owner])}): "
                 + ", ".join(f"`{s}`" for s in sorted(exports[owner])))
    L += ["", "## Dependency edges (file uses a symbol owned by another file)", ""]
    for f in files:
        if f["depends_on"]:
            L.append("- `{}` → {}".format(
                f["file"],
                ", ".join(f"`{d}` ({len(s)})" for d, s in sorted(f["depends_on"].items()))))
        else:
            L.append(f"- `{f['file']}` → (uses no foreign symbols)")
    L += ["", "## Most depended-on files", ""]
    for name, n in indeg.most_common(12):
        L.append(f"- `{name}`: {n} dependent files")
    L += ["", "## Provenance comments", ""]
    prov = [(f["file"], f["era_comment"]) for f in files if f["era_comment"]]
    if prov:
        for name, txt in prov:
            L.append(f"- `{name}`: {txt}")
    else:
        L.append("- none present")
    L += ["", "## Findings", ""]
    if absent_files:
        L += ["### Named by `SMALL.SYMS` but absent from the tree", ""]
        L += [f"- `{n}`" for n in absent_files]
    if unlisted:
        L += ["", "### Present in the tree but not in `SMALL.SYMS`", ""]
        L += [f"- `{n}`" for n in unlisted]
        L += ["", "These are either later additions, Alto-era variants (`a*.sr`), or files",
              "whose symbols reach other modules only through their own `.BEXT` lines."]
    if missing_includes:
        L += ["", "### Includes that do not resolve", ""]
        L += [f"- `{a}` includes `{b}` (missing)" for a, b in missing_includes]
    if missing_export:
        L += ["", "### Claimed exports with no matching label in the claimed file", ""]
        for owner in sorted(missing_export):
            L.append(f"- `{owner}`: " + ", ".join(f"`{s}`" for s in missing_export[owner]))
    if unused_exports:
        L += ["", "### Externals declared but never referenced", ""]
        L.append(", ".join(f"`{s}`" for s in unused_exports))
    with open(os.path.join(docdir, "SOURCES_INVENTORY.md"), "w") as fh:
        fh.write("\n".join(L) + "\n")

    # ---------------- DEPENDENCIES.md ----------------
    def nid(s: str) -> str:
        return re.sub(r"\W", "_", s)

    M = ["# Smalltalk-72 Nova source dependency graph", "",
         "Edge A → B = A references an external symbol that `SMALL.SYMS` assigns to B.",
         "Local labels are file-private and create no edges. `.GETNOLIST` includes are",
         "symbol-table pulls, not code dependencies, so they are not drawn.", "",
         "```mermaid", "graph LR"]
    for f in files:
        for d in f["depends_on"]:
            M.append(f'  {nid(f["file"])}["{f["file"]}"] --> {nid(d)}["{d}"]')
    M += ["```", ""]
    with open(os.path.join(docdir, "DEPENDENCIES.md"), "w") as fh:
        fh.write("\n".join(M) + "\n")

    # ---------------- JSON ----------------
    def clean(f):
        return {k: v for k, v in f.items() if k != "tokens"}
    with open(os.path.join(docdir, "sources_inventory.json"), "w") as fh:
        json.dump({
            "totals": {"files": len(files), "lines": sum(f["loc"] for f in files),
                       "externals": len(ext)},
            "files": [clean(f) for f in files],
            "externals": ext,
            "by_language": {k: v for k, v in by_lang.items()},
            "by_group": {k: v for k, v in by_group.items()},
            "findings": {
                "absent_but_referenced": absent_files,
                "present_but_unlisted": unlisted,
                "unresolved_includes": [list(x) for x in missing_includes],
                "claimed_exports_not_found": dict(missing_export),
                "externals_never_used": unused_exports,
            },
            "depended_on": dict(indeg.most_common()),
        }, fh, indent=1, sort_keys=True)

    if args.print_summary:
        print(f"{len(files)} files, {sum(f['loc'] for f in files)} lines, {len(ext)} externals")
        print("languages:", {k: len(v) for k, v in by_lang.items()})
        print("top depended-on:", indeg.most_common(8))
        print("absent but named:", absent_files)
        print("externals never used:", len(unused_exports), unused_exports[:10])
        print("written:", docdir)


if __name__ == "__main__":
    main()
