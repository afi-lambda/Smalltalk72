#!/usr/bin/env python3
"""Generate the architecture SVGs for the Smalltalk-72 Nova sources.

Everything drawn comes from the sources or from the generated JSON:
  * interpreter/SMALL.PARMS  -> VMEM geometry (radix-aware, so 4000 octal is 2048)
  * interpreter/PAGE0.SR     -> class block addresses, zero-page state block
  * interpreter/SMALL.OPS    -> activation-record field offsets and VMEM macros
  * interpreter/COMM.SR      -> CODE table (via docs/code_table.json)
  * docs/sources_inventory.json -> build groups, dependency counts, findings

Writes docs/img/*.svg. No external fonts, no CSS, no scripts: plain SVG that renders
in a browser, a markdown preview, or rsvg-convert.

Usage: python3 tools/diagrams.py [--root DIR]
"""
from __future__ import annotations

import argparse
import json
import os
import re

INK = "#1b1b1b"
MUTED = "#5b5b5b"
FAINT = "#8a8a8a"
BG = "#fbfbfa"
WHITE = "#ffffff"
BLUE = "#2f6f9f"
BLUE_F = "#e8f0f6"
AMBER = "#8f6210"
AMBER_F = "#f7efdd"
GREEN = "#2f7d4f"
GREEN_F = "#e6f2ea"
RED = "#a33b2e"
RED_F = "#f8e7e4"
GREY_F = "#eeeeea"
GREY_S = "#b9b9b2"
FONT = "DejaVu Sans, Helvetica, Arial, sans-serif"
MONO = "DejaVu Sans Mono, Consolas, monospace"

CHAR_W = {"normal": 0.535, "bold": 0.575, "mono": 0.60}


def read(path: str) -> str:
    with open(path, encoding="latin-1") as fh:
        return fh.read()


# ---------------------------------------------------------------- source constants
def parse_consts(path: str, seed: dict[str, int] | None = None) -> dict[str, int]:
    """NAME= <expr> or NAME: <expr>, radix-tracked (.RDX n), octal by default.

    PAGE0.SR defines block addresses with label syntax (MASTER: 5210) and some are
    expressions over SMALL.PARMS values (MXATM: NATMS-1), so a seed dict is passed in.
    """
    out: dict[str, int] = dict(seed or {})
    radix = 8
    for line in read(path).splitlines():
        code = line.split(";")[0]
        m = re.match(r"^\s*\.RDX\s+(\d+)", code, re.I)
        if m:
            radix = int(m.group(1))
            continue
        m = re.match(r"^\s*([A-Za-z.][A-Za-z0-9._]*)\s*=\s*(.+)$", code) or \
            re.match(r"^\s*([A-Za-z.][A-Za-z0-9._]*):\s*(\S+)\s*$", code)
        if not m:
            continue
        name, expr = m.group(1), m.group(2).strip()

        def sub(mm: re.Match) -> str:
            try:
                return str(int(mm.group(0), radix))
            except ValueError:
                return mm.group(0)

        expr = re.sub(r"\b[0-9]+\b", sub, expr).replace("/", "//")
        try:
            out[name] = int(eval(expr, {"__builtins__": {}}, dict(out)))  # noqa: S307
        except Exception:
            continue
    return out


# ---------------------------------------------------------------- svg primitives
def esc(s: str) -> str:
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
             .replace('"', "&quot;"))


def rect(x, y, w, h, fill, stroke, rx=6, sw=1.4, dash=None):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>')


def text(x, y, s, size=13, fill=INK, anchor="start", weight="normal", family=FONT):
    return (f'<text x="{x}" y="{y}" font-family="{family}" font-size="{size}" '
            f'fill="{fill}" text-anchor="{anchor}" font-weight="{weight}">{esc(s)}</text>')


def arrow(x1, y1, x2, y2, stroke=INK, sw=1.5):
    return (f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{stroke}" '
            f'stroke-width="{sw}" marker-end="url(#ah)"/>')


def elbow(x1, y1, x2, y2, mid=None, stroke=INK, sw=1.4):
    mx = mid if mid is not None else (x1 + x2) / 2
    return (f'<path d="M {x1} {y1} L {mx} {y1} L {mx} {y2} L {x2} {y2}" fill="none" '
            f'stroke="{stroke}" stroke-width="{sw}" marker-end="url(#ah)"/>')


def wrap(s: str, size: float, max_w: float, kind: str = "normal") -> list[str]:
    """Greedy wrap using an approximate per-character width for the chosen font."""
    per = size * CHAR_W[kind]
    limit = max(8, int(max_w / per))
    words, lines, cur = s.split(), [], ""
    for wd in words:
        trial = f"{cur} {wd}".strip()
        if len(trial) <= limit:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    return lines


def para(x, y, s, size=11.5, fill=MUTED, max_w=800, lh=None, kind="normal"):
    lh = lh or size * 1.35
    return [text(x, y + i * lh, ln, size, fill, family=MONO if kind == "mono" else FONT)
            for i, ln in enumerate(wrap(s, size, max_w, kind))]


def frame(title: str, subtitle: str, w: int, h: int, body: list[str]) -> str:
    head = [text(30, 40, title, 21, weight="bold")]
    head += para(30, 63, subtitle, 12.5, MUTED, max_w=w - 70)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}"
     viewBox="0 0 {w} {h}" role="img" aria-label="{esc(title)}">
<title>{esc(title)}</title>
<desc>{esc(subtitle)}</desc>
<defs>
  <marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7"
          orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="{INK}"/></marker>
</defs>
<rect x="0" y="0" width="{w}" height="{h}" fill="{BG}"/>
{chr(10).join(head + body)}
</svg>
'''


# ---------------------------------------------------------------- 1 · memory map
def memory_map(S: dict[str, int], out: str) -> None:
    NATMS, MSAVE, FREE = S["NATMS"], S["MSAVE"], S["FREE"]
    TOPLEV, SINTB, MXNUM, EMPTY = S["TOPLEV"], S["SINTB"], S["MXNUM"], S["EMPTY"]
    classes = [("MASTER", "class-of-class", S["MASTER"]), ("NCLAS", "number", S["NCLAS"]),
               ("LSCLA", "vector", S["LSCLA"]), ("ATCLS", "atom", S["ATCLS"]),
               ("SCLAS", "string", S["SCLAS"]), ("ARCLS", "arec", S["ARCLS"]),
               ("FPCLAS", "float", S["FPCLAS"])]

    b: list[str] = []
    x, w = 34, 236
    rows = [
        ("atoms", f"0 – {NATMS-1:o}", f"{NATMS} atoms · recognised by address", BLUE_F, BLUE, 66),
        ("save area", f"{MSAVE:o}", "4 words · MSAVE", GREY_F, GREY_S, 44),
        ("free list", f"{FREE:o}", "6 words · free-list head", GREY_F, GREY_S, 44),
        ("top-level", f"{TOPLEV:o}", "2 words · user top-level table", GREY_F, GREY_S, 44),
        ("small ints", f"{SINTB:o} – {MXNUM:o}",
         f"{MXNUM-SINTB+1} words · SINT1 = -200 octal", GREEN_F, GREEN, 52),
        ("unused", f"{MXNUM+1:o} – {EMPTY-1:o}", "", BG, GREY_S, 32),
        ("false / EMPTY", f"{EMPTY:o}", "the false object", AMBER_F, AMBER, 44),
        ("class blocks", f"{S['MASTER']:o} – {S['FPCLAS']:o}", "one block per class, fixed", AMBER_F, AMBER, 64),
    ]
    cy = 96
    for label, addr, note, fill, stroke, h in rows:
        b.append(rect(x, cy, w, h, fill, stroke))
        b.append(text(x + 10, cy + 19, label, 12.5, INK, weight="bold"))
        b.append(text(x + w - 10, cy + 19, addr, 11.5, MUTED, anchor="end", family=MONO))
        if note:
            b.append(text(x + 10, cy + h - 10, note, 10.5, FAINT))
        cy += h + 4
    b.append(text(x, cy + 15, "… 32768 words total · not to scale", 10.5, FAINT))
    bar_end = cy

    # ---- AREC column
    ax = 320
    b.append(text(ax, 112, "Activation record — 8 words", 14, weight="bold"))
    b += para(ax, 130, "One per message send. Every module reaches it through LDAF / STAF "
                       "(LDA 0,@50, STA 0,@50), never by direct addressing.", 11, MUTED, 430)
    fields = [("CLAS", 0, "class of this activation — the template being run"),
              ("PC", 1, "program counter: index into the message stream"),
              ("MODE", 2, "2 = eval, 3 = apply, >3 = Nova return"),
              ("MESS", 3, "the message stream being consumed"),
              ("GLOB", 4, "global table used for name lookup"),
              ("RETN", 5, "caller activation; NIL ends the return chain"),
              ("INST", 6, "instance the message is applied to"),
              ("ARG0", 7, "first argument slot")]
    fy = 158
    for name, off, desc in fields:
        b.append(rect(ax, fy, 92, 28, BLUE_F, BLUE, rx=4, sw=1.1))
        b.append(text(ax + 46, fy + 19, name, 12.5, BLUE, anchor="middle", weight="bold", family=MONO))
        b.append(text(ax + 100, fy + 19, f"+{off}", 11.5, FAINT, family=MONO))
        b.append(text(ax + 140, fy + 19, desc, 11.5, INK))
        fy += 32

    # ---- modes
    my = fy + 26
    b.append(text(ax, my, "MODE selects the loop's job", 13.5, weight="bold"))
    modes = [("2", "EVAL", "consume tokens of MESS", GREEN_F, GREEN),
             ("3", "APPLY", "apply VALUE to INST", BLUE_F, BLUE),
             (">3", "RETURN", "leave for Nova code", AMBER_F, AMBER)]
    for i, (val, name, desc, fill, stroke) in enumerate(modes):
        mx = ax + i * 168
        b.append(rect(mx, my + 12, 158, 54, fill, stroke))
        b.append(text(mx + 10, my + 34, val, 14, stroke, weight="bold", family=MONO))
        b.append(text(mx + 42, my + 34, name, 11.5, INK, weight="bold"))
        b.append(text(mx + 10, my + 55, desc, 10.5, MUTED))
    my += 86

    # ---- macros
    b.append(text(ax, my, "VMEM is never addressed directly", 13.5, weight="bold"))
    b += para(ax, my + 18, "SMALL.OPS defines five indirections; MEM.SR owns the page-0 slots "
                           ".LOAD / .DLOAD / .STOR.", 11, MUTED, 620)
    macros = [("LOAD", "JSR @65", "AC0 ← VMEM[AC1]"),
              ("DLOAD", "JSR @66", "AC0, AC1 ← VMEM[AC1]"),
              ("STOR", "JSR @67", "VMEM[AC1] ← AC0"),
              ("LDAF", "LDA 0,@50", "AC0 ← activation field"),
              ("STAF", "STA 0,@50", "activation field ← AC0")]
    yy = my + 38
    for name, impl, desc in macros:
        b.append(rect(ax, yy, 104, 25, GREY_F, GREY_S, rx=4, sw=1.1))
        b.append(text(ax + 52, yy + 17, name, 11.5, INK, anchor="middle", weight="bold", family=MONO))
        b.append(text(ax + 114, yy + 17, impl, 11.5, BLUE, family=MONO))
        b.append(text(ax + 224, yy + 17, desc, 11, INK))
        yy += 30

    # ---- class block detail
    tx = 772
    b.append(text(tx, 112, "class block addresses", 12.5, weight="bold"))
    b.append(text(tx, 128, "literals in PAGE0.SR, octal", 10.5, MUTED))
    yy = 142
    for name, label, addr in classes:
        b.append(text(tx, yy, name, 11, BLUE, weight="bold", family=MONO))
        b.append(text(tx + 82, yy, f"{addr:o}", 11, MUTED, family=MONO))
        b.append(text(tx + 126, yy, label, 10.5, FAINT))
        yy += 20
    b.append(text(tx, yy + 4, f"EMPTY {EMPTY:o} = false", 10.5, AMBER, family=MONO))

    h = max(bar_end + 40, yy + 30, my + 176)
    svg = frame("Smalltalk-72 VMEM layout and activation record",
                "Data General Nova, 16-bit, 32K words. Addresses are octal: SMALL.PARMS is "
                "radix 8 unless a .RDX switches it, so NATMS 4000 is 2048 words.",
                1000, int(h), b)
    open(out, "w").write(svg)


# ---------------------------------------------------------------- 2 · eval loop
def eval_loop(codes: list[dict], out: str) -> None:
    n = len(codes)
    by_owner: dict[str, int] = {}
    for r in codes:
        if r["handler"] == "X1":
            continue
        for o in r["defined_in"] or ["—"]:
            by_owner[o] = by_owner.get(o, 0) + 1
    n_stub = sum(1 for r in codes if r["handler"] == "X1")

    b: list[str] = []
    # column heads
    for cx, label in ((30, "1 · token source"), (262, "2 · EVAL.SR — the loop"),
                      (624, "3 · COMM.SR — CODE dispatch")):
        b.append(text(cx, 100, label, 12.5, MUTED, weight="bold"))

    # --- col 1
    x1 = 30
    b.append(rect(x1, 112, 196, 50, GREY_F, GREY_S))
    b.append(text(x1 + 10, 132, "READ.SR", 12.5, INK, weight="bold", family=MONO))
    b.append(text(x1 + 10, 150, "RDSCAN · MKATOM · SEQNC", 10.5, MUTED, family=MONO))
    b.append(rect(x1, 174, 196, 46, GREY_F, GREY_S))
    b.append(text(x1 + 10, 194, "MESS stream", 12, INK, family=MONO))
    b.append(text(x1 + 10, 210, "consumed token by token", 10.5, MUTED))
    b.append(arrow(x1 + 98, 162, x1 + 98, 174))
    b.append(elbow(x1 + 196, 197, 262, 132, mid=230))

    # --- col 2
    x2, w2 = 262, 320
    b.append(rect(x2, 112, w2, 40, BLUE_F, BLUE))
    b.append(text(x2 + 12, 138, "EL1: dispatch on MODE", 13, INK, weight="bold", family=MONO))
    ty = 162
    for tag, desc, fill, stroke in [("MODE 2", "EVAL — scan one token", GREEN_F, GREEN),
                                    ("MODE 3", "APPLY — VALUE to INST", BLUE_F, BLUE),
                                    ("MODE >3", "Nova return", AMBER_F, AMBER)]:
        b.append(rect(x2, ty, w2, 30, fill, stroke, rx=4, sw=1.1))
        b.append(text(x2 + 10, ty + 20, tag, 11.5, stroke, weight="bold", family=MONO))
        b.append(text(x2 + 84, ty + 20, desc, 11.5, INK))
        ty += 35
    b.append(rect(x2, ty + 6, w2, 98, WHITE, BLUE, dash="4 3"))
    b.append(text(x2 + 10, ty + 26, "EVAL mode tests, in source order", 11, BLUE, weight="bold"))
    grid = [('"."', "self / fetch"), ('"@CODE"', "code escape"), ('":"', "bind"),
            ('"%"', "match"), ('"!"', "store"), ("NIL", "fall-through")]
    for i, (tok, meaning) in enumerate(grid):
        col, row = i % 2, i // 2
        gx, gy = x2 + 16 + col * 152, ty + 48 + row * 19
        b.append(text(gx, gy, tok, 11, INK, family=MONO))
        b.append(text(gx + 58, gy, meaning, 10.5, MUTED))
    ty += 114
    b.append(rect(x2, ty, w2, 42, GREY_F, GREY_S))
    b.append(text(x2 + 10, ty + 18, "look the token up in GLOBX", 11.5, INK, family=MONO))
    b.append(text(x2 + 10, ty + 34, "not found → unbound atom", 10.5, MUTED))
    b.append(arrow(x2 + 160, ty - 2, x2 + 160, ty))
    ty += 50
    b.append(rect(x2, ty, w2, 48, AMBER_F, AMBER))
    b.append(text(x2 + 10, ty + 20, "RUN A NEW ACTIVATION", 11.5, AMBER, weight="bold", family=MONO))
    b.append(text(x2 + 10, ty + 37, "SELF ← new arec, MODE ← 2", 10.5, INK))
    b.append(arrow(x2 + 160, ty - 8, x2 + 160, ty))
    ty += 56
    b.append(rect(x2, ty, w2, 48, BLUE_F, BLUE))
    b.append(text(x2 + 10, ty + 20, "ERET / ARET", 11.5, BLUE, weight="bold", family=MONO))
    b.append(text(x2 + 10, ty + 37, "VALUE to RETN; NIL RETN → stop", 10.5, INK))
    b.append(arrow(x2 + 160, ty - 8, x2 + 160, ty))
    loop_y = ty + 24
    # loop-back path on the left of the column
    b.append(f'<path d="M {x2} {loop_y} L {x2-26} {loop_y} L {x2-26} 132 L {x2-4} 132" '
             f'fill="none" stroke="{MUTED}" stroke-width="1.4" marker-end="url(#ah)"/>')
    b.append(text(x2 - 58, loop_y - 8, "loop", 10, FAINT))

    # --- col 3
    x3, w3 = 624, 346
    b.append(rect(x3, 112, w3, 40, AMBER_F, AMBER))
    b.append(text(x3 + 12, 138, "CODESC: step PC, read CODE no.", 12.5, INK, weight="bold", family=MONO))
    steps = [("bounds check", 'SLEU 0,1 vs CMAX, else X1'),
             ("index", "ADD 0,3; LDA 3,CODE0-SET3,3"),
             ("dispatch", "JMP @0,3 → handler")]
    sy = 162
    for name, desc in steps:
        b.append(rect(x3, sy, w3, 38, WHITE, AMBER, rx=4, sw=1.1))
        b.append(text(x3 + 10, sy + 16, name, 11.5, AMBER, weight="bold"))
        b.append(text(x3 + 10, sy + 32, desc, 10.5, INK, family=MONO))
        sy += 44
    b.append(arrow(x3 + 173, sy - 6, x3 + 173, sy))
    b.append(rect(x3, sy, w3, 34, GREEN_F, GREEN))
    b.append(text(x3 + 12, sy + 22, f"CODE 0 … {n-1} — {n} entries", 12.5, GREEN,
                  weight="bold", family=MONO))
    sy += 48
    b.append(text(x3, sy, "handlers by owning file", 11, MUTED, weight="bold"))
    b.append(text(x3, sy + 15, f"X1 is the error stub, used by {n_stub} unused numbers", 10, FAINT))
    sy += 30
    for owner, cnt in sorted(by_owner.items(), key=lambda kv: (-kv[1], kv[0]))[:7]:
        bw = int(190 * cnt / max(by_owner.values()))
        b.append(rect(x3, sy, max(bw, 3), 14, BLUE_F, BLUE, rx=3, sw=1))
        b.append(text(x3 + bw + 8, sy + 11, f"{owner} {cnt}", 10.5, INK, family=MONO))
        sy += 19
    b.append(rect(x3, sy + 8, w3, 44, BLUE_F, BLUE))
    b.append(text(x3 + 10, sy + 26, "handler jumps back into EVAL", 11.5, BLUE, weight="bold"))
    b.append(text(x3 + 10, sy + 42, "JMP @.EVAL / @.ERET — not a call/return", 10.5, INK))
    sy += 60

    # --- bottom note
    by = max(ty + 70, sy + 10, 560)
    b.append(rect(30, by, 940, 74, AMBER_F, AMBER, dash="5 4"))
    b.append(text(44, by + 22, "Why the Python ports fight this shape", 11.5, AMBER, weight="bold"))
    b += para(44, by + 42, "EVAL is bidirectional: a primitive jumps back into the loop instead "
                           "of returning to a caller, so the loop and the primitives cannot be "
                           "separated by a clean interface. Re-entrant _eval_loop, ReturnSignal "
                           "handling and the redo recursion guard are consequences of this "
                           "design, not of the port.", 10.5, INK, max_w=910)

    svg = frame("The evaluator: one loop, one dispatch table",
                "EVAL.SR consumes the token stream; COMM.SR turns @CODE into a call through a "
                f"{n}-entry table. Column order is data flow, not call order.",
                1000, int(by + 100), b)
    open(out, "w").write(svg)


# ---------------------------------------------------------------- 3 · modules
def modules(inv: dict, out: str) -> None:
    dep = inv["depended_on"]
    bands = [
        ("boot & I/O", BLUE, BLUE_F, [
            ("CRUTCH", "READ1 FILIN SMALLTALK — self-destructs after JUNTA"),
            ("FIRST / LAST", "link sentinels around the resident image"),
            ("ALTINIT", "JUNTA, keyboard, mouse, MUL/DIV"),
            ("BLAST · GCHAR · UPDATETIMER", "ethernet, key tables, timers"),
        ]),
        ("reader", GREEN, GREEN_F, [
            ("READ", "RDSCAN MKATOM SEQNC — tokenises into MESS"),
            ("SSCAN", "strector package — substr over strings/vectors"),
        ]),
        ("primitives", AMBER, AMBER_F, [
            ("CODE", "19 CODEs: NUM1 EQ1 QUOT1 PUT1 GET1 MAT1 FET1 TO1 …"),
            ("CODE2", "6 CODEs: STRVE APLY1 KYBD FOR1 LEECH XEQ"),
            ("FLOAT / FPCLAS", "BCPL float, R. Sproull 6/73 — CODE 42"),
            ("TURTL", "turtle graphics — CODE 21"),
        ]),
        ("evaluator", BLUE, BLUE_F, [
            ("EVAL", "EL1 / EMODE / AMODE — .EVAL .ERET .ARET .FECH"),
            ("FUNCS", ".IVAL .SVAL .SVLI .SRET .PUT .GETT .FIND"),
        ]),
        ("object memory", GREEN, GREEN_F, [
            ("MEM", "VM2CR CR2VM AXPC LSI — VMEM access"),
            ("PAGE0", "SELF VALUE, memory bounds, class addresses"),
            ("ALLOC", "ref counts .REFD .REFI, low allocator .LALO"),
            ("PAGE1", "relocation so CODE/FUNCS can be moved"),
        ]),
        ("separate builds — not a layer above, and not linkable here", RED, RED_F, [
            ("display editor · 22 files", "SMDISP.SYMS missing"),
            ("disk files · 6 files", "SMFILES.OPS / SYMS missing"),
            ("animation 1975 · 18 files", "ANIM.* · ASMALL.PARMS missing"),
        ]),
    ]

    b: list[str] = []
    x0, w = 34, 636
    y = 96
    # stacked with the object memory at the base: foundations first, overlays on top
    for label, stroke, fill, mods in reversed(bands):
        h = 26 + 26 * len(mods)
        b.append(rect(x0, y, w, h, fill, stroke, rx=8, sw=1.3))
        b.append(text(x0 + 12, y + 19, label, 11.5, stroke, weight="bold"))
        for i, (name, note) in enumerate(mods):
            yy = y + 34 + i * 26
            b.append(text(x0 + 20, yy + 12, name, 12, INK, weight="bold", family=MONO))
            b.append(text(x0 + 258, yy + 12, note, 10.5, MUTED))
        y += h + 8
    bottom = y

    rx = 700
    b.append(text(rx, 108, "in-degree", 11.5, MUTED, weight="bold"))
    b.append(text(rx, 124, "files referencing that module", 10.5, FAINT))
    yy = 142
    top = sorted(dep.items(), key=lambda kv: -kv[1])[:10]
    maxn = max(v for _, v in top)
    for name, cnt in top:
        bw = int(140 * cnt / maxn)
        b.append(rect(rx, yy, bw, 14, BLUE_F, BLUE, rx=3, sw=1))
        b.append(text(rx + bw + 8, yy + 11, f"{name.replace('.SR','')} {cnt}", 10.5, INK, family=MONO))
        yy += 20
    yy += 12
    b.append(rect(rx, yy, 266, 118, GREY_F, GREY_S, rx=6, sw=1.1))
    b.append(text(rx + 12, yy + 22, "read in this order", 11.5, INK, weight="bold"))
    for i, s in enumerate(["SMALL.OPS — AREC offsets, VMEM macros",
                           "SMALL.PARMS — geometry, class addresses",
                           "PAGE0 — SELF, VALUE, bounds, classes",
                           "COMM — the CODE table and LOCS"]):
        b.append(text(rx + 12, yy + 44 + i * 17, s, 10, MUTED, family=MONO))
    yy += 132
    b.append(rect(rx, yy, 266, 88, AMBER_F, AMBER, rx=6, sw=1.1, dash="4 3"))
    b.append(text(rx + 12, yy + 22, "every port starts here", 11.5, AMBER, weight="bold"))
    b += para(rx + 12, yy + 42, "Get VMEM access and the zero page right first — 39 of 67 "
                                "files depend on MEM, 32 on PAGE0. Nothing above them can be "
                                "faithful until they are.", 10, INK, max_w=242)
    svg = frame("Module layering and what depends on what",
                "The object memory sits at the base; the bands above it are the code that "
                "reaches into it. In-degree counts the files that reference a symbol owned by "
                "that module. The red band is other builds, not a call layer.", 1000,
                int(max(bottom, yy + 110)), b)
    open(out, "w").write(svg)


# ---------------------------------------------------------------- 4 · coverage
def coverage(inv: dict, codes: list[dict], out: str) -> None:
    groups = inv["by_group"]
    files = {f["file"]: f for f in inv["files"]}
    find = inv["findings"]
    tone = {"core-1972": (GREEN, GREEN_F), "display-editor": (AMBER, AMBER_F),
            "files-disk": (BLUE, BLUE_F), "animation-1975": (RED, RED_F)}
    table = {"core-1972": "SMALL.SYMS / SMALL.PARMS / SMALL.OPS — present",
             "display-editor": "SMDISP.SYMS — missing",
             "files-disk": "SMFILES.OPS, SMFILES.SYMS — missing",
             "animation-1975": "ANIM.OPS/PARMS/SYMS, ASMALL.PARMS — missing"}

    b: list[str] = []
    x, y = 34, 96
    total = sum(len(v) for v in groups.values())
    for grp in ["core-1972", "display-editor", "files-disk", "animation-1975"]:
        fs = groups.get(grp, [])
        stroke, fill = tone[grp]
        h = 94
        b.append(rect(x, y, 566, h, fill, stroke, rx=8, sw=1.3))
        b.append(text(x + 14, y + 24, grp, 13, stroke, weight="bold"))
        b.append(text(x + 14, y + 44, f"{len(fs)} files · "
                                     f"{sum(files[f]['loc'] for f in fs)} lines · "
                                     f"{100*len(fs)/total:.0f}% of the tree", 11.5, INK))
        bw = max(6, int(360 * len(fs) / total))
        b.append(rect(x + 14, y + 54, 360, 10, WHITE, stroke, rx=2, sw=1))
        b.append(rect(x + 14, y + 54, bw, 10, stroke, stroke, rx=2, sw=0))
        b.append(rect(x + 14, y + 70, 538, 16, WHITE, stroke, rx=3, sw=1))
        b.append(text(x + 20, y + 82, table[grp], 10, MUTED, family=MONO))
        y += h + 10

    rx = 628
    b.append(text(rx, 108, "findings the parser proved", 12.5, weight="bold"))
    yy = 122
    items = [("absent sources", ", ".join(find["absent_but_referenced"])),
             ("unowned CODE", "43 SPLOT — SPLINE.SR is absent"),
             ("declared, never used", f"{len(find['externals_never_used'])} externals: hardware "
                                      f"and disk callers are not in the tree"),
             ("not assembly", "CRANK.SR is BCPL; luserSyms.sr is a BCPL manifest"),
             ("CODE with Python mirror",
              f"{sum(1 for r in codes if r['python'])} of {len(codes)} resolved to a "
              f"function in the nova-interp port")]
    for name, desc in items:
        lines = wrap(desc, 10.5, 288, "mono")
        h = 26 + 13 * len(lines)
        b.append(rect(rx, yy, 336, h, WHITE, GREY_S, rx=5, sw=1.1))
        b.append(text(rx + 10, yy + 16, name, 10.5, MUTED, weight="bold"))
        for i, ln in enumerate(lines):
            b.append(text(rx + 10, yy + 30 + i * 13, ln, 10, INK, family=MONO))
        yy += h + 8

    by = max(y, yy) + 6
    b.append(rect(34, by, 930, 66, GREY_F, GREY_S, rx=6, sw=1.1))
    b.append(text(48, by + 22, "Consequence", 11.5, INK, weight="bold"))
    b += para(48, by + 42, "The display editor, the disk file system and the 1975 animation "
                           "overlay are readable but not linkable: their entry points can be "
                           "described, not resolved. Even the 1972 core has 4 files that cannot "
                           "link (ALLOC needs MICRO.PARMS; ALTINIT, PAGE1, TURTL need "
                           "PAGE1.PARMS). Only 19 of 69 files resolve every include.", 10.5,
             INK, max_w=900)
    svg = frame("What we hold, and what can actually be rebuilt",
                "69 files, 22,438 lines. Only the 1972 core still has its symbol tables, and "
                "even there 4 of 23 files are missing an include. Details: MISSING.md.",
                1000, int(by + 92), b)
    open(out, "w").write(svg)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    args = ap.parse_args()
    root = args.root
    idir = os.path.join(root, "interpreter")
    out = os.path.join(root, "docs", "img")
    os.makedirs(out, exist_ok=True)

    parms = parse_consts(os.path.join(idir, "SMALL.PARMS"))
    page0 = parse_consts(os.path.join(idir, "PAGE0.SR"), seed=parms)
    need = ["NATMS", "MSAVE", "FREE", "TOPLEV", "SINTB", "MXNUM",
            "EMPTY", "MASTER", "NCLAS", "LSCLA", "ATCLS", "SCLAS", "ARCLS", "FPCLAS"]
    missing = [k for k in need if k not in parms and k not in page0]
    if missing:
        raise SystemExit(f"constants not found: {missing} — refusing to draw from guesswork")
    S = {k: parms.get(k, page0.get(k)) for k in need}

    with open(os.path.join(root, "docs", "sources_inventory.json")) as fh:
        inv = json.load(fh)
    with open(os.path.join(root, "docs", "code_table.json")) as fh:
        codes = json.load(fh)

    memory_map(S, os.path.join(out, "memory-map.svg"))
    eval_loop(codes, os.path.join(out, "eval-loop.svg"))
    modules(inv, os.path.join(out, "modules.svg"))
    coverage(inv, codes, os.path.join(out, "coverage.svg"))
    for f in sorted(os.listdir(out)):
        print(f"docs/img/{f}  {os.path.getsize(os.path.join(out, f))} bytes")


if __name__ == "__main__":
    main()
