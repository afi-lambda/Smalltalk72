#!/usr/bin/env python3
"""Generate the SVGs for the Python handler model (tools/st72/model.py, st72_pygame.py).

Same primitives as tools/diagrams.py (imported from it).  Everything that is a count,
a name or a trace comes from the code at generation time:

  * docs/code_table.json + IMPLEMENTED (st72.model, re-exported by st72_handlers) ->
    implemented vs stub slots
  * st72.model.Interp() + keyboard_loop() on "3+4\\" -> the real call trace
  * st72_font.BANNER / FONT / screen layout constants of st72_pygame.py

Writes docs/img/handlers-loop.svg, num1-dispatch.svg, handler-status.svg,
screen-and-trace.svg, keyboard-wait-doit.svg, keyboard-echo.svg.

Usage: python3 tools/diagrams_handlers.py
"""
from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import diagrams as D                                    # noqa: E402
from diagrams import (                                  # noqa: E402
    INK, MUTED, FAINT, WHITE, BLUE, BLUE_F, AMBER, AMBER_F, GREEN, GREEN_F,
    GREY_F, GREY_S, FONT, MONO, rect, text, arrow, elbow, wrap, para, frame,
)
import st72_handlers as H                               # noqa: E402
import st72_font                                        # noqa: E402

OUT = os.path.join(ROOT, "docs", "img")


def boxes(b: list[str], x: int, y: int, w: int, h: int, fill: str, stroke: str,
          title: str, lines: list[str], size: float = 11.0) -> None:
    b.append(rect(x, y, w, h, fill, stroke))
    b.append(text(x + 12, y + 21, title, 12.5, INK, weight="bold", family=MONO))
    yy = y + 39
    for ln in lines:
        for wl in wrap(ln, size, w - 24, "mono"):
            b.append(text(x + 12, yy, wl, size, INK, family=MONO))
            yy += size + 3.2


def live_trace(feed: str = "3+4\\") -> tuple[list[str], H.Interp]:
    m = H.Interp()
    for ch in feed:
        H.put_kb(m, 10 if ch == "\\" else ord(ch))
    H.keyboard_loop(m)
    return list(m.trace), m


def load_codes() -> list[dict]:
    with open(os.path.join(ROOT, "docs", "code_table.json")) as fh:
        return json.load(fh)


def open_svg(path: str, svg: str) -> None:
    with open(path, "w") as fh:
        fh.write(svg)


# ------------------------------------------------------------ 1 · handlers loop
def handlers_loop(trace: list[str], m: H.Interp) -> None:
    W, Hh = 1180, 880
    b: list[str] = []
    codes = load_codes()
    n_impl = sum(1 for c in codes if c["handler"] in H.IMPLEMENTED)

    # ---- left column: the loop
    boxes(b, 40, 100, 620, 66, BLUE_F, BLUE, "H.put_kb(m, ch)  — the keyboard queue",
          ["code = 10 if ch in ('\\\\', '\\n') else ord(ch)",
           "m.kbq[m.kbpw] = code;  m.kbpw = (m.kbpw + 1) mod 0o100  (ring 0o60..0o100)"])
    arrow(350, 166, 350, 180)
    boxes(b, 40, 182, 620, 58, BLUE_F, BLUE, "keyboard_loop(m)  — the while True loop",
          ["m.value = 0;  r = KYBD(m)   # CODE 20: TTGETC → KBCKC pops the queue",
           "r is the character code, or None when KBPR == KBPW"])
    arrow(350, 240, 350, 254)
    boxes(b, 40, 256, 620, 42, AMBER_F, AMBER, "KBCKC: KBPR == KBPW  (queue empty?)",
          ["yes → return m  (m.waiting = True: idle in the TTGETC wait loop)"])
    text(60, 320, "no → r = character  (this is the only place the model waits for input)",
         10.5, MUTED)
    arrow(350, 298, 350, 358)
    boxes(b, 40, 360, 620, 44, BLUE_F, BLUE, "r == 10  ?   (do-it character: '\\' or Return)",
          ["no → echo path     yes → do-it path"])
    arrow(180, 404, 180, 420)
    arrow(510, 404, 510, 420)
    boxes(b, 40, 420, 300, 100, WHITE, BLUE, "echo (any other key)",
          ["m.buf += chr(r)", "m.a0 = r", "DSPCH(m)  — CODE 51",
           "m.out += chr(48 + digit) or chr(code)", "→ one character on the input line"])
    boxes(b, 360, 420, 300, 100, BLUE_F, BLUE, "do-it  (r == 10)",
          ["doit(m, m.buf)", "NUM1 → OPS[OPIX] → INTNR → ERET",
           "m.last_result = m.value", "DSPCH(m) → result line", "m.buf = ''"])
    arrow(190, 520, 190, 536)
    arrow(510, 520, 510, 536)
    boxes(b, 40, 538, 620, 42, GREEN_F, GREEN, "back to KYBD  (while True)",
          ["the loop only returns when the queue is empty"])
    b.append(f'<path d="M 40 559 L 22 559 L 22 211 L 40 211" fill="none" stroke="{MUTED}" '
             f'stroke-width="1.4" marker-end="url(#ah)"/>')
    b.append(text(8, 390, "loop", 10, FAINT))

    # ---- live trace
    b.append(text(40, 612, "trace of one line — put_kb('3','+','4','\\\\') then keyboard_loop(m)"
                           "  (names appended by each handler):", 11, MUTED, weight="bold"))
    b.append(rect(40, 622, 620, 150, GREY_F, GREY_S))
    tr = " → ".join(trace)
    yy = 646
    for ln in wrap(tr, 10.5, 594, "mono"):
        b.append(text(52, yy, ln, 10.5, INK, family=MONO))
        yy += 15
    b.append(text(52, yy + 12, f"m.out = {m.out}   m.last_result = {m.last_result}   "
                              f"m.waiting = {m.waiting}   m.buf = {m.buf!r}",
                  10.5, MUTED, family=MONO))

    # ---- right column: dispatch + state
    b.append(text(700, 112, "dispatch(code, m) — the image's JMP @0,3", 12.5, MUTED, weight="bold"))
    boxes(b, 700, 122, 440, 84, GREEN_F, GREEN, "HANDLERS[code](m)",
          ["56 slot functions, names from docs/code_table.json",
           f"{n_impl} implemented (green) · {56 - n_impl} stubs "
           "(grey, NotImplementedError)",
           "build_registry() fills one entry per CODE slot"], size=10.5)
    names = ", ".join(sorted(H.IMPLEMENTED))
    b.append(rect(700, 212, 440, 122, WHITE, GREEN))
    b.append(text(712, 233, f"implemented slots ({n_impl})", 12.5, GREEN,
                  weight="bold", family=MONO))
    yy = 252
    for ln in wrap(names, 10.5, 416, "mono"):
        b.append(text(712, yy, ln, 10.5, INK, family=MONO))
        yy += 15
    b.append(rect(700, 348, 440, 150, WHITE, BLUE))
    b.append(text(712, 369, "m : Interp — state the handlers share", 12.5, BLUE,
                  weight="bold", family=MONO))
    fields = ["a0 a1 a2 a3 — the four ACs",
              "value — VALUE cell (SVAL / SVLI store it)",
              "src, pos — message text + token pointer",
              "buf — typed line   out — display chars",
              "trace — names of the handlers called",
              "kbq, kbpr, kbpw — keyboard queue",
              "glob, frames, inst, self_val, seqpos, last_result"]
    yy = 389
    for f in fields:
        b.append(text(712, yy, f, 10.5, INK, family=MONO))
        yy += 15.5
    boxes(b, 700, 512, 440, 96, AMBER_F, AMBER, "what this loop is (and is not)",
          ["No Nova CPU runs here: keyboard_loop() calls the Python",
           "handlers directly; each docstring cites its CODE.SR routine",
           "and source lines. trace records the same call order as the",
           "image's own 3+4 burst (KYBD → DSPCH ×3 → NUM1 → NUM20 → INTNR →",
           "ERET → DSPCH → KYBD)."])
    boxes(b, 700, 622, 440, 74, WHITE, BLUE, "next diagram: NUM1 → num1-dispatch.svg",
          ["the number class looks the next token up in TAB1 and jumps",
           "through the 16-entry operator table (OPS[OPIX])."])
    boxes(b, 700, 710, 440, 62, WHITE, GREY_S, "next diagram: status → handler-status.svg",
          ["all 56 CODE slots, which are implemented and which are stubs."])
    boxes(b, 40, 790, 1100, 56, WHITE, GREY_S, "gates",
          [f"st72_handlers.py --verify {n_impl} slots implemented · 99/99 checks · "
           "st72_pygame.py --verify 6/6 · display_parity.py 0 differing words"])

    open_svg(os.path.join(OUT, "handlers-loop.svg"), frame(
        "The Python handler model: the keyboard loop and the dispatch table",
        "tools/st72/model.py (CLI facade: tools/st72_handlers.py). A key goes into a "
        "queue, keyboard_loop() calls the CODE handlers by number, doit() runs NUM1. "
        "Counts and the trace are read from the "
        "code when this SVG is generated.",
        W, Hh, b))


# ------------------------------------------------------------ 2 · NUM1 dispatch
def num1_dispatch() -> None:
    W, Hh = 1180, 880
    b: list[str] = []

    boxes(b, 30, 100, 250, 66, BLUE_F, BLUE, "NUM1(m) — CODE 4, entry 0o1154",
          ["tok = _next_token(m): must be digits",
           "m.a0 = int(tok)  (left operand, AC0)"], size=10)
    arrow(155, 166, 155, 180)
    boxes(b, 30, 182, 250, 52, BLUE_F, BLUE, "peek the next token",
          ["op = _peek_token(m)  (no advance)"], size=10.5)
    arrow(155, 234, 155, 248)
    b.append(rect(30, 250, 250, 180, GREEN_F, GREEN))
    b.append(text(42, 271, "TAB1 — CODE.SR lines 81-93", 12.5, GREEN, weight="bold", family=MONO))
    tab = ["&", "+", "*", "-", "/", "=", "#", "<", "<=", ">=", ">", "mod"]
    for i, tok in enumerate(tab):
        col, row = i // 6, i % 6
        xx = 42 + col * 122
        yy = 292 + row * 20
        b.append(text(xx, yy, f"{i:2d}", 10.5, FAINT, family=MONO))
        b.append(text(xx + 22, yy, tok, 11.5, INK, family=MONO, weight="bold"))
    b.append(text(42, 411, "slot 0 is the '&' prefix; the next 11 are", 9.5, MUTED))
    b.append(text(42, 424, "the operators (their index = OPIX).", 9.5, MUTED))

    # decision: in TAB1?
    boxes(b, 310, 296, 250, 58, AMBER_F, AMBER, "op in TAB1 ?",
          ["no → RSELFC;  yes → OPIX = index"], size=10.5)
    elbow(280, 322, 310, 312)
    arrow(435, 296, 435, 174)
    boxes(b, 310, 108, 250, 64, AMBER_F, AMBER, "RSELFC(m) — not an operator",
          ["m.value = m.a0; ERET",
           "the number itself is the value"], size=10.5)
    arrow(435, 354, 435, 370)
    boxes(b, 310, 372, 250, 54, BLUE_F, BLUE, "OPIX = TAB1.index(op)",
          ["consume operator; m.a2 = OPIX"], size=10.5)
    arrow(435, 426, 435, 440)
    boxes(b, 310, 442, 250, 50, BLUE_F, BLUE, "OPIX == 0  ('&' prefix) ?",
          ["yes → 2nd token looked up in X8"], size=10.5)
    arrow(310, 467, 250, 487)
    boxes(b, 30, 446, 220, 78, BLUE_F, BLUE, "X8 = ['/', '+', '*', '-']",
          ["m.a2 = 12 + X8.index(op2)", "bad token → CHOKE error"], size=10)
    arrow(435, 492, 435, 560)
    text(444, 530, "no", 10.5, MUTED)
    boxes(b, 310, 560, 250, 64, BLUE_F, BLUE, "read the operand",
          ["operand = _next_token(m) (digits)",
           "m.a1 = int(operand)  (VAL1, AC1)"], size=10)
    arrow(140, 524, 140, 592)
    arrow(140, 592, 310, 592)
    elbow(560, 592, 610, 200)

    # ---- the 16 slot boxes
    b.append(text(610, 112, "OPS[OPIX] — image jump table 0o1261..0o1300", 12.5, MUTED,
                  weight="bold"))
    cells = [
        ("0", "CHOKE", "slot 0 only → JMP @.ERR"),
        ("1", "NUM20  +", "ADD 1,0 → INTNR"),
        ("2", "NUM21  *", "MUL → INTNR"),
        ("3", "NUM22  -", "SUB 1,0 → INTNR"),
        ("4", "NUM23  /", "sign + DIV → INTNR"),
        ("5", "NUM25  =", "equal → RSELFC else FALS"),
        ("6", "NUM25A #", "unequal → RSELFC else FALS"),
        ("7", "NUM24  <", "AC1 > AC0 → RSELFC else RFALSE"),
        ("8", "NUM24A <=", "equal → RSELFC else NUM24"),
        ("9", "NUM26A >=", "equal → RSELFC else NUM26"),
        ("10", "NUM26  >", "signed compare → RSELFC else RFALSE"),
        ("11", "NUM27  mod", "MODC → INTNR (a mod |b|, ≥0)"),
        ("12", "NUM30  &/", "shift count AC1 (≥0 left, <0 right)"),
        ("13", "NUM31  &+", "OR → INTNR"),
        ("14", "NUM32  &*", "AND → INTNR"),
        ("15", "NUM33  &-", "XOR → INTNR"),
    ]
    for i, (slot, name, desc) in enumerate(cells):
        col, row = i // 8, i % 8
        xx = 610 + col * 272
        yy = 122 + row * 54
        fill, stroke = (GREEN_F, GREEN) if i > 0 else (AMBER_F, AMBER)
        b.append(rect(xx, yy, 262, 46, fill, stroke, rx=4, sw=1.1))
        b.append(text(xx + 8, yy + 18, f"{slot:>2}  {name}", 11.5, INK, weight="bold",
                      family=MONO))
        b.append(text(xx + 8, yy + 35, desc, 9.8, MUTED, family=MONO))
    boxes(b, 610, 566, 262, 58, GREEN_F, GREEN, "INTNR — arithmetic / mod / logical",
          ["INTN → SVLI → ERET; m.value = result"], size=10)
    boxes(b, 882, 566, 270, 58, GREEN_F, GREEN, "RSELFC / FALS / RFALSE",
          ["true → left value; false → −1 (FALS)",
           "RFALSE peeks '?' and consumes it"], size=10)

    # ---- verified table
    b.append(text(30, 648, "verified results — the model (--verify) and, where ✓, the image's "
                           "own result line decoded from the emulator", 11, MUTED, weight="bold"))
    b.append(rect(30, 658, 1120, 190, WHITE, GREY_S))
    results = [
        ("3+4", "7", True), ("3-4", "65535 (−1)", False), ("6*7", "42", False),
        ("9/2", "4", False), ("7 mod 3", "1", True), ("1 &/ 3", "8", True),
        ("2 &/ 3", "16", True), ("6 &+ 1", "7", True), ("6 &* 3", "2", True),
        ("6 &- 3", "5", True), ("3 < 4", "3", True), ("4 < 3", "false (−1)", True),
        ("4 = 4", "4", True), ("4 = 5", "false (−1)", True), ("5 > 4", "5", True),
        ("4 > 5", "false (−1)", True), ("4 <= 5", "4", False), ("5 >= 5", "5", False),
        ("65529 mod 3", "2  (−7 mod 3)", False), ("8 &/ 65535", "4  (>>1)", False),
    ]
    for i, (expr, res, emu) in enumerate(results):
        col, row = i // 10, i % 10
        xx = 46 + col * 552
        yy = 682 + row * 16.5
        b.append(text(xx, yy, f"{expr:12s} = {res}", 10.5, INK, family=MONO))
        if emu:
            b.append(text(xx + 330, yy, "✓ image", 10, GREEN, family=MONO))

    open_svg(os.path.join(OUT, "num1-dispatch.svg"), frame(
        "NUM1 — the number class: TAB1 lookup and the 16-entry operator jump table",
        "tools/st72/model.py NUM1 with NUM20..NUM33 and RFALSE, transliterated from "
        "CODE.SR; results checked by --verify and, for the ✓ rows, against the running "
        "image in nova_emulator.",
        W, Hh, b))


# ------------------------------------------------------------ 3 · handler status
def handler_status() -> None:
    codes = load_codes()
    W, Hh = 1180, 880
    b: list[str] = []
    n = len(codes)
    n_impl = sum(1 for c in codes if c["handler"] in H.IMPLEMENTED)
    n_stub = n - n_impl

    b.append(rect(880, 86, 18, 18, GREEN_F, GREEN, rx=3))
    b.append(text(904, 100, f"implemented ({n_impl})", 11, INK, family=MONO))
    b.append(rect(1030, 86, 18, 18, GREY_F, GREY_S, rx=3))
    b.append(text(1054, 100, f"stub ({n_stub})", 11, INK, family=MONO))

    for c in codes:
        code, name, owner = c["code"], c["handler"], (c.get("defined_in") or ["—"])[0]
        col, row = code % 8, code // 8
        x = 30 + col * 140
        y = 110 + row * 66
        impl = name in H.IMPLEMENTED
        fill, stroke = (GREEN_F, GREEN) if impl else (GREY_F, GREY_S)
        b.append(rect(x, y, 133, 58, fill, stroke))
        b.append(text(x + 8, y + 17, f"{code:2d}", 10.5, FAINT, family=MONO))
        b.append(text(x + 30, y + 18, name, 11.5, INK if impl else MUTED,
                      weight="bold" if impl else "normal", family=MONO))
        if impl:
            b.append(text(x + 8, y + 34, "implemented", 9.2, GREEN, family=MONO))
        else:
            b.append(text(x + 8, y + 34, "NotImplementedError", 8.8, MUTED, family=MONO))
        b.append(text(x + 8, y + 49, owner, 8.8, FAINT, family=MONO))

    y0 = 110 + 7 * 66 + 22
    stubs = [c for c in codes if c["handler"] not in H.IMPLEMENTED]
    b.append(rect(30, y0, 1120, 150, WHITE, GREY_S))
    b.append(text(44, y0 + 22, f"what remains — {n_stub} stub slots", 12.5,
                  MUTED, weight="bold"))
    stub_txt = ", ".join(f"{c['handler']}({c['code']})" for c in stubs)
    yy = y0 + 42
    for ln in wrap(stub_txt, 10.5, 1086, "mono"):
        b.append(text(44, yy, ln, 10.5, INK, family=MONO))
        yy += 15
    b.append(text(44, yy + 10, "model gaps inside the implemented part:", 10.5,
                  MUTED, weight="bold"))
    b.append(text(44, yy + 25, "EVAL: mutable Msg stream, :bind/quote/#, % match, ? splice, ! FARET, Template @DO activations;",
                  10, MUTED, family=MONO))
    b.append(text(44, yy + 40, "still model-level: RDSCAN reads m.src text; EVAL '.' sets nil; templates/instances are dicts.",
                  10, MUTED, family=MONO))
    y1 = y0 + 166
    boxes(b, 30, y1, 1120, 46, BLUE_F, BLUE, "gates",
          [f"st72_handlers.py --verify 99/99 · st72_pygame.py --verify 6/6 · "
           "display_parity.py: 0 differing words · extract_font.py --verify 4/4"])
    open_svg(os.path.join(OUT, "handler-status.svg"), frame(
        "The 56 CODE slots: which handlers exist in the Python model",
        "One cell per CODE slot (number, handler name, owning source file). Green = a "
        "transliterated function in tools/st72/model.py; grey = the stub that raises "
        "NotImplementedError. Read from docs/code_table.json + IMPLEMENTED at generation.",
        W, int(y1 + 80), b))


# ------------------------------------------------------------ 4 · screen & trace
def screen_and_trace(trace: list[str]) -> None:
    W, Hh = 1180, 880
    b: list[str] = []
    S = 0.72                                     # screen scale: 512x684 -> 369x492
    sx0, sy0 = 60, 104
    sw, sh = int(512 * S), int(684 * S)
    b.append(rect(sx0, sy0, sw, sh, WHITE, INK, rx=2, sw=1.2))
    bx0 = sx0 + int(14 * S)
    bx1 = sx0 + int(497 * S)
    by0 = sy0 + int(512 * S)
    by1 = sy0 + int(683 * S)
    b.append(rect(bx0, by0, bx1 - bx0, by1 - by0, WHITE, INK, rx=0, sw=1.0))
    b.append(text(bx0 + 3, by0 + 11, "Welcome to SMALLTALK [May 30]", 8.2, INK, family=MONO))
    ly = by0 + int((528 - 512) * S)
    b.append(rect(bx0 + int(2 * S), ly, int(14 * S), int(13 * S), WHITE, INK, rx=1, sw=1.0))
    b.append(text(bx0 + int(20 * S), ly + 8, "3+4", 9, INK, family=MONO))
    b.append(rect(bx0 + int(47 * S), ly + 1, 2, int(11 * S), INK, INK, rx=0))
    b.append(text(bx0 + int(4 * S), ly + int(14 * S) + 8, "7", 9, INK, family=MONO))
    b.append(rect(bx0 + int(2 * S), ly + int(28 * S), int(14 * S), int(13 * S),
                  WHITE, INK, rx=1, sw=1.0))

    # annotation list under the schematic
    b.append(rect(30, 606, 424, 158, WHITE, GREY_S))
    b.append(text(42, 628, "what the schematic shows (512 x 684 pixels)", 11.5, MUTED,
                  weight="bold", family=MONO))
    ann = [
        "rows 0-511: blank (the window is mostly white)",
        "rows 512-683: box border (cols 14-15 / 496-497)",
        "rows 512-527: border top + banner 'Welcome to SMALLTALK [May 30]'",
        "row 528: prompt box 16 px at x=16; chars from x=32, +8 px per glyph",
        "do-it bar: 3 px wide at next-cell + 2 (rows base+1..8, +10..12)",
        "row 542: result line at x=16   -   row 556: next prompt line",
    ]
    yy = 650
    for a in ann:
        b.append(text(42, yy, a, 9.8, INK, family=MONO))
        yy += 18

    # right column: the front-end pipeline
    rx, rw = 470, 680
    boxes(b, rx, 104, rw, 58, BLUE_F, BLUE, "press(ch) — tools/st72_pygame.py",
          ["code = 10 if ch in ('\\', '\n') else ord(ch); put_kb(m, code); keyboard_loop(m)"],
          size=10.5)
    arrow(rx + rw // 2, 162, rx + rw // 2, 174)
    boxes(b, rx, 174, rw, 58, BLUE_F, BLUE, "ModelDisplay keeps the screen lines",
          ["lines = [('in', '3+4', bar=True), ('out', '7', False)] + current input line 'cur'"],
          size=10.5)
    arrow(rx + rw // 2, 232, rx + rw // 2, 244)
    boxes(b, rx, 244, rw, 74, BLUE_F, BLUE, "display.compose() — the model composes the bitmap",
          ["display framebuffer: banner rows from st72_font.BANNER; box border; m.lines + m.cur;",
           "each line: prompt box glyph at x=16, glyphs via CONVERT (st72_font.FONT rows),",
           "result line at x=16, do-it bar; press(m, ch) does put_kb + loop + compose"], size=10.5)
    arrow(rx + rw // 2, 318, rx + rw // 2, 330)
    boxes(b, rx, 330, rw, 58, BLUE_F, BLUE, "render_screen() — dirty-word blit",
          ["compare 32×684 words with prior_bits → screen.set_at only changed pixels",
           "flip on key, on Expose-like events, and every REFRESH_S = 2 s"], size=10.5)
    arrow(rx + rw // 2, 388, rx + rw // 2, 400)
    boxes(b, rx, 400, rw, 58, WHITE, GREY_S, "Termux:X11 on the phone",
          ["DISPLAY=<phone tailscale ip>:0  SDL_VIDEODRIVER=x11  python3 tools/st72_pygame.py"],
          size=10.5)
    boxes(b, rx, 470, rw, 78, GREEN_F, GREEN, "tools/display_parity.py — proof",
          ["boots nova_emulator(), types 3+4 + do-it, compares its framebuffer at 0o124200",
           "word for word with st72_pygame.bitmap.words: 0 differing words of 21888",
           "(512 × 684 pixels; identical picture to nova_emulator.py)"], size=10.5)
    boxes(b, rx, 560, rw, 112, WHITE, BLUE, "call trace for typing 3+4\\ (live)",
          wrap(" → ".join(trace), 10.5, rw - 24, "mono"), size=10.5)
    boxes(b, 30, 790, 1120, 66, BLUE_F, BLUE, "where the glyphs and the banner come from",
          ["tools/extract_font.py: display routine at 0o13720 → offset table VMEM 0o41224 → "
           "glyph block [xh rows, width word];",
           "banner = image framebuffer rows 512..527 (0o124200) → tools/st72_font.py "
           "(generated: 94 glyphs + 16 banner rows)."], size=10.5)
    open_svg(os.path.join(OUT, "screen-and-trace.svg"), frame(
        "From a key to the screen: the model's display path",
        "tools/st72_pygame.py mirrors nova_emulator.py's AltoDisplay: the same 512×684 "
        "bitmap, the same line layout, drawn with the image's own glyph bitmaps. "
        "The bitmap is word-for-word identical to the emulator's framebuffer.",
        W, Hh, b))




# ------------------------------------------------------------ 5 · keyboard wait + do-it
def keyboard_doit(trace: list[str], m: H.Interp) -> None:
    W, Hh = 1180, 1010
    b: list[str] = []

    # ---- the keyboard queue
    b.append(rect(30, 100, 600, 152, WHITE, BLUE))
    b.append(text(42, 121, "The keyboard queue — ALTINIT.SR / page zero (same in nova_emulator put_kb)",
                  12.5, BLUE, weight="bold", family=MONO))
    b.append(text(42, 141, "PR 0o26133   PW 0o26134   KBMODP 0o26135 (= 0o100)   KBQ 0o26136 → base 0o7326",
                  10.5, INK, family=MONO))
    qx, qy = 46, 156
    cells = ["3", "+", "4", "10", "", "", "", ""]
    for i, lab in enumerate(cells):
        xx = qx + i * 66
        b.append(rect(xx, qy, 60, 34, GREEN_F if i < 4 else GREY_F, GREEN if i < 4 else GREY_S,
                      rx=4, sw=1.1))
        b.append(text(xx + 30, qy + 22, lab, 10.5, INK, anchor="middle", family=MONO))
        b.append(text(xx + 30, qy + 48, f"0o{0o60 + i:o}", 9.5, FAINT, anchor="middle", family=MONO))
    b.append(arrow(qx, qy + 62, qx + 6, qy + 62, BLUE))
    b.append(text(qx, qy + 76, "PR (read pointer)", 9.8, BLUE, family=MONO))
    b.append(arrow(qx + 262, qy + 62, qx + 268, qy + 62, GREEN))
    b.append(text(qx + 190, qy + 76, "PW (write pointer, after the last key)", 9.8, GREEN, family=MONO))
    b.append(text(42, 246, "empty ⟺ PR == PW  →  KBCKC returns no-skip  →  the wait loop spins",
                  10, MUTED, family=MONO))

    # ---- KBCKC
    boxes(b, 30, 268, 290, 200, GREY_F, GREY_S, "KBCKC — 0o25772",
          ["LDA 0,.+141     ; PR",
           "LDA 1,.+141     ; PW",
           "SUBN 0,1,SNR    ; PR == PW ?",
           "JMP 0,3         ; equal -> empty (no skip)",
           "LDA 2,@.+140    ; base 0o7326",
           "ADD 0,2",
           "LDA 0,0,2       ; AC0 = queue[PR]",
           "JMP 1,3         ; non-empty -> skip",
           "GETC 0o26001: dequeue,",
           "PR = (PR + 1) mod 0o100"], size=10)

    # ---- TTGETC wait loop
    boxes(b, 332, 268, 300, 200, AMBER_F, AMBER, "TTGETC — 0o26040 CKI: the wait loop",
          ["0o26040 LDA 0,@156   ; @.EVAL",
           "0o26041 LDA 1,.+7    ; .TRAP",
           "0o26042 SUBN 0,1,SNR ; trap set?",
           "0o26043 JMP .-25     ; -> KBINTC 0o26016",
           "0o26044 JSR .-52     ; -> KBCKC",
           "0o26045 JMP .-5      ; -> 0o26040 (spin)",
           "0o26046 JSR .-44     ; -> GETC",
           "0o26047 JMP @.-135   ; -> JMP @ALRET",
           "",
           "kb_wait.py: 100% of the idle phase",
           "(548,187 of 600,000 steps) is in",
           "KBCKC + TTGETC."], size=9.8)
    arrow(320, 300, 332, 300)
    arrow(482, 468, 482, 498)
    text(494, 488, "key in queue → return AC0 = char", 10, MUTED, family=MONO)

    # ---- special keys
    boxes(b, 30, 498, 602, 72, AMBER_F, AMBER,
          "special keys (emulator put_kb)",
          ["ESC (27) is not queued: put_kb writes .ATRAP into .EVAL; the 0o26042 test",
           "branches to KBINTC 0o26016, which clears the trap and pops to top level."],
          size=10)

    # ---- model column
    rx, rw = 650, 500
    boxes(b, rx, 100, rw, 60, BLUE_F, BLUE, "Python model — tools/st72/model.py",
          ["put_kb(m, ch): m.kbq[m.kbpw] = code; m.kbpw = (m.kbpw + 1) mod 0o100"], size=10)
    arrow(rx + rw // 2, 160, rx + rw // 2, 174)
    boxes(b, rx, 174, rw, 66, BLUE_F, BLUE, "keyboard_loop(m):  r = KYBD(m)  — CODE 20",
          ["KYBD → TTGETC → KBCKC: pop m.kbq[m.kbpr] or None when PR == PW",
           "empty → return m  (m.waiting = True)"], size=10)
    arrow(rx + rw // 2, 240, rx + rw // 2, 254)
    boxes(b, rx, 254, rw, 40, BLUE_F, BLUE, "r == 10 ?   (do-it: '\\' or Return)", [])
    arrow(rx + 130, 294, rx + 130, 308)
    arrow(rx + 370, 294, rx + 370, 308)
    text(rx + 136, 304, "no", 10, MUTED, family=MONO)
    text(rx + 376, 304, "yes", 10, MUTED, family=MONO)
    boxes(b, rx, 308, 240, 96, WHITE, BLUE, "echo (any other key)",
          ["m.buf += chr(r)", "m.a0 = r", "DSPCH(m, echo=True)", "out += chr(r)"], size=10)
    boxes(b, rx + 260, 308, 240, 96, BLUE_F, BLUE, "do-it (r == 10)",
          ["doit(m, m.buf)", "NUM1 → NUM20 → INTNR", "→ ERET → DSPCH", "m.buf = ''"], size=10)
    arrow(rx + 120, 404, rx + 120, 420)
    arrow(rx + 380, 404, rx + 380, 420)
    boxes(b, rx, 420, rw, 36, GREEN_F, GREEN, "back to KYBD  (while True)", [])
    boxes(b, rx, 470, rw, 124, WHITE, BLUE, "live trace: typing 3+4\\",
          wrap(" → ".join(trace), 10, rw - 24, "mono"), size=10)

    # ---- do-it pipeline
    py = 660
    b.append(text(30, py - 8, "do-it — the path of 3 + 4 then '\\' (image addresses in grey)", 11.5,
                  MUTED, weight="bold"))
    steps = [
        ("keys", "put_kb('3','+','4', 10)", "PR/PW ring", GREEN_F, GREEN),
        ("echo", "KYBD → DSPCH ×3", "input line base 528: prompt, 3, +, 4", GREEN_F, GREEN),
        ("do-it", "r == 10 / char 10", "'\\' (Return) in the window", BLUE_F, BLUE),
        ("evaluate", "doit → NUM1", "TAB1: '+' → NUM20 ADD 1,0", BLUE_F, BLUE),
        ("intern", "INTNR", "INTN; SVLI; ERET → 7", BLUE_F, BLUE),
        ("result", "DSPCH", "result line base 542: '7'", GREEN_F, GREEN),
        ("next", "new prompt", "line base 556; buf = ''", GREY_F, GREY_S),
    ]
    sx, sw2, gap = 30, 148, 10
    for i, (name, l1, l2, fill, stroke) in enumerate(steps):
        xx = sx + i * (sw2 + gap)
        b.append(rect(xx, py, sw2, 86, fill, stroke))
        b.append(text(xx + 8, py + 20, name, 11.5, INK, weight="bold", family=MONO))
        for j, ln in enumerate(wrap(l1, 9.5, sw2 - 14, "mono")):
            b.append(text(xx + 8, py + 38 + j * 12, ln, 9.5, INK, family=MONO))
        yy = py + 38 + len(wrap(l1, 9.5, sw2 - 14, "mono")) * 12 + 2
        for ln in wrap(l2, 8.8, sw2 - 14, "mono"):
            b.append(text(xx + 8, yy, ln, 8.8, MUTED, family=MONO))
            yy += 11
        if i < len(steps) - 1:
            arrow(xx + sw2, py + 43, xx + sw2 + gap, py + 43)

    # ---- notes
    boxes(b, 30, 780, 1120, 62, WHITE, GREY_S, "the same loop in the real image (docs/KEYBOARD_WAIT.md)",
          ["While no key is typed the CPU executes only 0o25772..0o26001 (KBCKC) and "
           "0o26040..0o26047 (TTGETC): 100 % of the waiting phase.",
           "kb_wait.py --verify 4/4 (wait loop, PR == PW at idle, GETC dequeues, ESC -> KBINTC); "
           "model: st72_handlers.py --verify 99/99."], size=10)
    boxes(b, 30, 856, 1120, 84, BLUE_F, BLUE, "what the do-it character is",
          ["The Alto keyboard code for do-it is 10; in the emulator UI and in st72_pygame "
           "the '\\' key (and Return) is pushed as 10.",
           "The model's doit(m, line) evaluates the line with NUM1 (number, TAB1 operator, "
           "OPS jump table), stores m.last_result, and DSPCH appends the",
           "result to m.out; the model composes its own 512×684 bitmap in its display, and "
           "display_parity.py compares it with nova_emulator: 0 differing words."], size=10)

    open_svg(os.path.join(OUT, "keyboard-wait-doit.svg"), frame(
        "Keyboard wait loop and do-it",
        "Left: the running image's wait loop (TTGETC / KBCKC, ALTINIT.SR) and the "
        "keyboard queue. Right: the Python model's keyboard_loop(). Bottom: what happens "
        "when 3+4 is followed by the do-it character. Addresses from docs/KEYBOARD_WAIT.md.",
        W, Hh, b))


# ------------------------------------------------------- 6 · ordinary key echo
def keyboard_echo() -> None:
    """What the keyboard loop does when a character other than \\ (do-it) is typed:
    KYBD -> DSPCH(echo=True) -> CONVERT -> m.buf/m.cur -> compose_screen -> loop."""
    W, Hh = 1180, 840
    b: list[str] = []

    b.append(text(30, 112, "keyboard_loop: ordinary character (r != 10, i.e. anything except '\\')",
                  13, BLUE, weight="bold", family=MONO))

    # ---- main pipeline, left to right, two rows
    y1 = 142
    boxes(b, 30, y1, 200, 128, GREEN_F, GREEN, "1 · KYBD — CODE 20 (0o2743)",
          ["m.value = 0  (wait mode)",
           "r = KYBD(m)  (KYBDC)",
           "TTGETC: JSR @.TGET",
           "reads the keyboard queue",
           "empty queue: returns None,",
           "m.waiting = True (idle in",
           "the 0o26040 wait loop)"], size=9.6)
    b.append(arrow(230, y1 + 64, 254, y1 + 64))

    boxes(b, 254, y1, 200, 128, BLUE_F, BLUE, "2 · queue pop / intern",
          ["KBCKC: PR == PW ?",
           "  equal -> empty (no skip)",
           "  else AC0 = kbq[PR],",
           "  PR = (PR + 1) mod 0o100",
           "INRET: JSR @.INTN",
           "returns r = character code",
           "r != 10 (not do-it)"], size=9.6)
    b.append(arrow(454, y1 + 64, 478, y1 + 64))

    boxes(b, 478, y1, 230, 128, GREEN_F, GREEN, "3 · keyboard_loop: append",
          ["r != 10 branch:",
           "m.buf += chr(r)",
           "m.a0 = r",
           "DSPCH(m, echo=True)",
           "echo=True: show the key",
           "as its character, NOT as",
           "the number r (A stays A)"], size=9.6)
    b.append(arrow(708, y1 + 64, 732, y1 + 64))

    boxes(b, 732, y1, 358, 128, WHITE, BLUE, "4 · DSPCH(echo=True) -> CONVERT",
          ["text = chr(v)              (v = m.a0 & 0xFFFF)",
           "m.display.draw_text(text):",
           "  for ch in text:",
           "    m.display.convert(ord(ch), x, y)",
           "    x += m.display.glyph_width(ord(ch))",
           "m.out += text",
           "blit uses st72_font.FONT glyph rows"], size=9.6)

    # ---- second row: screen composition and loop back
    y2 = 310
    b.append(arrow(911, y1 + 128, 911, y2 - 16))
    text(925, y2 - 26, "next keystroke in the same loop", 9.8, MUTED, family=MONO)

    boxes(b, 478, y2, 612, 126, BLUE_F, BLUE, "5 · press(m, ch) after keyboard_loop()",
          ["code != 10  ->  m.cur += new or ch   (the typed line text)",
           "display.compose(m.lines, m.cur): draws the prompt box at x=16 and the typed",
           "text from x=32 on the current input row (y = 528, 542, ...),",
           "then rebuilds the whole 512x684 display framebuffer",
           "nothing is evaluated: the line is evaluated only on r == 10 (do-it)"], size=9.8)

    boxes(b, 30, y2, 420, 126, GREY_F, GREY_S, "6 · loop",
          ["while True:",
           "  m.value = 0; r = KYBD(m)",
           "  if r is None: return m  (queue empty)",
           "  if r == 10: doit(m, m.buf); m.buf = ''",
           "  else: append + echo  (this diagram)"], size=9.8)
    b.append(arrow(478, y2 + 63, 450, y2 + 63))

    # ---- the no-key path: what happens while nothing is typed
    y3 = 462
    b.append(text(30, y3 - 8, "no key pressed — where the loop spends its time when the queue is empty",
                  11.5, AMBER, weight="bold", family=MONO))
    boxes(b, 30, y3, 250, 150, AMBER_F, AMBER, "A · queue empty (PR == PW)",
          ["at idle: no key typed",
           "KBCKC: SUBN 0,1,SNR",
           "  equal -> JMP 0,3 (no skip)",
           "TTGETC returns no char",
           "model: KYBD returns None",
           "  m.waiting = True"], size=9.6)
    b.append(arrow(280, y3 + 59, 306, y3 + 59))

    boxes(b, 310, y3, 420, 150, AMBER_F, AMBER, "B · TTGETC wait loop (0o26040–0o26047) — spins here",
          ["0o26040 LDA 0,@156   ; @.EVAL",
           "0o26041 LDA 1,.+7    ; .TRAP",
           "0o26042 SUBN 0,1,SNR ; trap set?",
           "0o26043 JMP .-25     ; -> KBINTC 0o26016",
           "0o26044 JSR .-52     ; -> KBCKC",
           "0o26045 JMP .-5      ; -> 0o26040  (spin)",
           "0o26046 JSR .-44     ; -> GETC",
           "0o26047 JMP @.-135   ; -> ALRET"], size=9.3)
    # self-loop: while still empty, back to 0o26040
    b.append(arrow(730, y3 + 100, 764, y3 + 100))
    b.append(arrow(764, y3 + 100, 764, y3 + 34))
    b.append(arrow(764, y3 + 34, 731, y3 + 34))
    b.append(text(772, y3 + 60, "still empty", 9.0, AMBER, family=MONO))
    b.append(text(772, y3 + 72, "(no key)", 9.0, AMBER, family=MONO))

    boxes(b, 855, y3, 295, 150, GREEN_F, GREEN, "C · key arrives -> loop resumes",
          ["KBINTC 0o26016: clears .TRAP",
           "GETC 0o26001: dequeue key",
           "  PR = (PR + 1) mod 0o100",
           "TTGETC returns AC0 = char",
           "-> back to step 1 KYBD, step 2",
           "queue pop, step 3 echo",
           "model: next put_kb/key press",
           "resumes keyboard_loop at step 1"], size=9.3)
    b.append(arrow(730, y3 + 126, 853, y3 + 126))
    b.append(text(786, y3 + 116, "key ready", 9.0, GREEN, family=MONO))

    # ---- example strip
    ey = 642
    b.append(text(30, ey, "example: typing 3 , + , 4 (no do-it yet) — three ordinary-key passes",
                  11.5, MUTED, weight="bold"))
    ex = 30
    for ch, code in (("3", 51), ("+", 43), ("4", 52)):
        b.append(rect(ex, ey + 16, 170, 64, WHITE, GREEN, rx=5))
        b.append(text(ex + 12, ey + 37, f"key chr({code}) = {ch!r}", 10.5, INK, family=MONO))
        b.append(text(ex + 12, ey + 53, f"m.buf += {ch!r}", 10, INK, family=MONO))
        b.append(text(ex + 12, ey + 68, f"DSPCH echo -> glyph {ch!r}", 10, MUTED, family=MONO))
        arrow(ex + 170, ey + 48, ex + 210, ey + 48)
        ex += 210
    b.append(rect(ex, ey + 16, 340, 64, GREEN_F, GREEN, rx=5))
    b.append(text(ex + 12, ey + 37, "screen: prompt + \"3+4\" from x=32", 10.5, INK, family=MONO))
    b.append(text(ex + 12, ey + 53, "m.cur = \"3+4\"   (m.out = ['3','+','4'])", 10, INK, family=MONO))

    # ---- notes
    boxes(b, 30, 742, 1120, 56, WHITE, GREY_S,
          "contrast: do-it key r == 10 ('\\' or Return)",
          ["r == 10 -> doit(m, m.buf): EVAL -> NUM1 (number, TAB1 operator, OPS jump table) -> "
           "DSPCH result line -> m.buf = ''."], size=10)

    open_svg(os.path.join(OUT, "keyboard-echo.svg"), frame(
        "Keyboard loop: ordinary character (r != 10)",
        "What keyboard_loop does when a character other than the do-it key is typed: "
        "KYBD pops the code, m.buf appends chr(r), DSPCH(echo=True) blits the glyph via "
        "the display cursor, press adds it to m.cur and display.compose rebuilds the "
        "bitmap; the loop returns to KYBD. Model: tools/st72/model.py "
        "keyboard_loop/DSPCH/press; trace in keyboard-wait-doit.svg.",
        W, Hh, b))


def main() -> None:
    os.makedirs(OUT, exist_ok=True)
    trace, m = live_trace()
    handlers_loop(trace, m)
    num1_dispatch()
    handler_status()
    screen_and_trace(trace)
    keyboard_doit(trace, m)
    keyboard_echo()
    for f in ("handlers-loop.svg", "num1-dispatch.svg", "handler-status.svg",
              "screen-and-trace.svg", "keyboard-wait-doit.svg", "keyboard-echo.svg"):
        p = os.path.join(OUT, f)
        print(f"docs/img/{f}  {os.path.getsize(p)} bytes")


if __name__ == "__main__":
    main()