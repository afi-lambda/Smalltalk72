#!/usr/bin/env python3
"""The 99 model checks for the Python Smalltalk-72 handler model — one authoritative set.

Phase 1 of `docs/PLAN_model_architecture.md`: this module was extracted verbatim from
`main()` in `tools/st72_handlers.py` (source lines 3720-5237 at `21977b1`). The checks
keep their **order, setup, shared-`Interp` sequencing and failure messages**: several of
them depend on side effects of earlier ones, so they are deliberately *not* isolated into
independent fixtures yet.

Two front ends call the same code:

    python3 tools/st72_handlers.py --verify    # CLI, prints `99/99 st72-handlers checks passed`
    python3 -m pytest tests/ -q               # adapter: one pytest case per check

`run_all()` is the single entry point. It prints the same per-check `[PASS]`/`[FAIL]` lines
and the same summary line as the embedded block did, fills `RESULTS` (ordered
`(description, passed)` pairs) for the pytest adapter, and returns `ok`. `--verify` does not
depend on pytest.

Evidence status (`docs/ARCHITECTURE.md` §13.2 rule 8): every check here is a *model-level*
check — none boots `nova_emulator` or reads `docs/img`. Image parity lives in
`tools/eval_parity.py` (framebuffer words) and `tools/display_parity.py`. Checks 98
(MKINSC/`Instance` allocator) and 99 (DSPCH modes 1-8) are explicitly
**source-based model checks, not image-parity checks**: they assert the transliterated
source's behaviour for code paths the running image does not exercise
(`docs/NEGATIVES.md`: MKINSC/Instance allocator, exact DSPCH scan conversion).
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:                            # run from anywhere / imported by pytest
    sys.path.insert(0, HERE)

import st72_font                                    # noqa: E402  image glyph bitmaps
from st72_handlers import (  # noqa: E402  - the model under test
    AGAIN,
    APLY1,
    APRET,
    ATOM1,
    Atom,
    CONVERT,
    DONE1,
    DSPCH,
    EMPT1,
    EQ1,
    EVAL,
    FCODE,
    FET1,
    FILIN,
    FOR1,
    FPCOD,
    Frame,
    GET1,
    HANDLERS,
    IMPLEMENTED,
    ISNEW,
    Instance,
    Interp,
    JUNTA,
    KBCKC,
    LEECH,
    MAT1,
    MEM1,
    MKINSC,
    MOUSE,
    NULL,
    NUM1,
    ONEWAY,
    PEEKR,
    PUT1,
    QFET,
    QUOT1,
    RASTER,
    RDSCAN,
    READ1,
    RPT1,
    SEQNC,
    SSCOD,
    ST72Error,
    STBCL,
    STBLT,
    STCLR,
    STCMP,
    STOP,
    STRVE,
    TO1,
    TURTL,
    TWOWAY,
    Template,
    USERL,
    VFLUSH,
    XEQ,
    XPAND,
    _Again,
    _Done,
    _load_table,
    _mouse_x_adjust,
    _msg_from_text,
    _peek_token,
    compose_screen,
    dispatch,
    doit,
    dspch_dispatch,
    eval_number,
    keyboard_loop,
    press,
    put_kb,
)

#: Ordered `(description, passed)` pairs from the last `run_all()` call. The pytest
#: adapter in `tests/` reads this so it reports one case per check; `--verify` ignores it.
RESULTS: list[tuple[str, bool]] = []

#: Checks whose expected behaviour comes from the transliterated *source*, not from the
#: running image: 98 = MKINSC/`Instance` allocator, 99 = DSPCH modes 1-8. They are
#: **source-based model checks, not image-parity checks** -- `docs/NEGATIVES.md` lists the
#: allocator overflow table and exact DSPCH scan conversion as behaviour the image was
#: never observed to exercise, so no framebuffer comparison can confirm them. Image parity
#: is only what `eval_parity.py` and `display_parity.py` measure.
#: Their description strings are deliberately unchanged from `21977b1` so the baseline
#: manifest IDs stay stable; `tools/baseline_manifest.py` records the label per item
#: (`source_based_model_check` + `parity_note`).
SOURCE_BASED_CHECKS: dict[int, str] = {
    98: "MKINSC/Instance allocator: source-based model check, not image parity",
    99: "DSPCH modes 1-8: source-based model check, not image parity",
}


def run_all() -> bool:
    """Run the 99 checks in their original order; print and return the verdict."""
    checks: list[tuple[str, bool]] = []

    # 1. registry: 56 slots, names equal to the CODE table
    table = _load_table()
    ok1 = (len(HANDLERS) == 56 and len(table) == 56
           and all(HANDLERS[e["code"]].__name__ == e["handler"] for e in table))
    print(f"registry: {len(HANDLERS)} slots; names match code_table.json: {ok1}")
    checks.append(("56 handlers registered, named after the CODE table", ok1))

    # 2. every slot is a callable and the numeric family is implemented
    ok2 = all(callable(f) for f in HANDLERS.values()) and "NUM1" in IMPLEMENTED
    print(f"implemented ({len(IMPLEMENTED)}): {', '.join(sorted(IMPLEMENTED))}")
    checks.append(("each slot is a callable function; NUM1 implemented", ok2))

    # 3. 3+4 -> 7 through NUM1 -> NUM20 -> INTNR -> ERET
    v, m = eval_number("3+4")
    print(f"3+4 -> {v}  trace {' -> '.join(m.trace)}")
    ok3 = v == 7 and m.trace == ["NUM1", "NUM20", "INTNR", "ERET"]
    checks.append(("3+4 = 7 via NUM1 -> NUM20 -> INTNR -> ERET", ok3))

    # 4. 3-4 -> -1 (0o177777) through NUM22
    v4, m4 = eval_number("3-4")
    ok4 = v4 == 0o177777 and "NUM22" in m4.trace
    print(f"3-4 -> {v4:o}  trace {' -> '.join(m4.trace)}")
    checks.append(("3-4 = -1 (0o177777) via NUM22", ok4))

    # 5. 6*7 -> 42 via NUM21 and 9/2 -> 4 via NUM23
    v5, m5 = eval_number("6*7")
    v6, m6 = eval_number("9/2")
    print(f"6*7 -> {v5}; 9/2 -> {v6}")
    checks.append(("6*7 = 42 via NUM21 and 9/2 = 4 via NUM23",
                   v5 == 42 and "NUM21" in m5.trace and v6 == 4 and "NUM23" in m6.trace))

    # 6. a plain number returns self (RSELFC)
    v7, m7 = eval_number("42")
    print(f"42 -> {v7}  trace {' -> '.join(m7.trace)}")
    checks.append(("a bare number returns self via RSELFC", v7 == 42 and "RSELFC" in m7.trace))

    # 7. keyboard queue: pointers at 0o60, modulo 0o100, KBCKC pops in order
    mq = Interp()
    ok7 = mq.kbpr == 0o60 and mq.kbpw == 0o60 and KBCKC(mq) is None
    put_kb(mq, "3")
    put_kb(mq, "+")
    got = [KBCKC(mq), KBCKC(mq), KBCKC(mq)]
    ok7 = ok7 and got == [ord("3"), ord("+"), None] and mq.kbpr == mq.kbpw == 0o62
    mq2 = Interp()
    for i in range(0o100 - 0o60 + 2):
        put_kb(mq2, 65)
    ok7 = ok7 and mq2.kbpw == 0o2                 # wrapped past 0o100 (64-byte queue)
    print(f"keyboard queue: start PR=PW=0o60; pop -> {got}; "
          f"after {0o100 - 0o60 + 2} puts PW=0o{mq2.kbpw:o}")
    checks.append(("KBCKC pops from the 0o100-byte queue and PW wraps at 0o100", ok7))

    # 8. keyboard wait loop + do-it of "3+4": echo, evaluate, display 7, back to waiting
    mk = Interp()
    for ch in "3+4\n":
        put_kb(mk, ch)
    keyboard_loop(mk)
    plain = [t for t in mk.trace if not t.startswith("display:")]
    want = ["KYBD", "DSPCH"] * 3 + ["KYBD", "NUM1", "NUM20", "INTNR", "ERET", "DSPCH", "KYBD"]
    print(f"keyboard loop: out={mk.out!r} waiting={mk.waiting} trace={' -> '.join(plain)}")
    checks.append(("wait loop echoes 3 + 4, do-it computes 7 and displays it, back to waiting",
                   mk.out == ["3", "+", "4", "7"] and mk.waiting and mk.buf == ""))

    # 9. the dispatch trace of the loop is the expected KYBD/DSPCH/NUM1/NUM20/INTNR sequence
    checks.append(("loop trace is (KYBD,DSPCH)x3, KYBD, NUM1,NUM20,INTNR,ERET, DSPCH, KYBD",
                   plain == want))

    # 10. the display of a digit runs the same 48+digit '+' branch (48+7 = 55 = '7')
    md = Interp()
    md.a0 = 7
    DSPCH(md)
    ok10 = (md.out == ["7"] and [t for t in md.trace if not t.startswith("display:")] ==
            ["DSPCH"] and "display:NUM20" in md.trace)
    print(f"DSPCH(7): out={md.out}, trace={' -> '.join(md.trace)}")
    checks.append(("displaying a digit uses the 48+digit '+' branch (48+7 -> '7')", ok10))

    # ---- evaluator scaffolding: frames (ARECs), repeat marks, POPRP, signals
    # 11. NULL: ARG0 nil -> FALS; ARG0 value -> returned
    mn = Interp()
    mn.frames.append(Frame("eval", [None]))
    r_nil = NULL(mn)
    mn2 = Interp()
    mn2.frames.append(Frame("eval", [7]))
    r_val = NULL(mn2)
    print(f"NULL: arg None -> value={r_nil} (FALS marker -1); arg 7 -> value={r_val}")
    checks.append(("NULL returns FALS for a nil ARG0 and the value otherwise",
                   r_nil == -1 and r_val == 7 and "FALS" in mn.trace))

    # 12. DONE1: store ARG0, POPRP up to the repeat mark, leave with the value
    mdo = Interp()
    mdo.frames = [Frame("eval"), Frame("repeat"), Frame("eval", [42])]
    try:
        DONE1(mdo)
    except _Done as d:
        done_val = d.value
    print(f"DONE1: value={done_val}, frames left={[f.mode for f in mdo.frames]}")
    checks.append(("DONE1 unwinds to the repeat mark and leaves with ARG0 = 42",
                   done_val == 42 and len(mdo.frames) == 1 and mdo.frames[0].mode == "eval"))

    # 13. AGAIN: unwind to the repeat mark, stay there, raise the loop signal
    mag = Interp()
    mag.frames = [Frame("eval"), Frame("repeat"), Frame("eval")]
    again_raised = False
    try:
        AGAIN(mag)
    except _Again:
        again_raised = True
    print(f"AGAIN: raised={again_raised}, frames left={[f.mode for f in mag.frames]}")
    checks.append(("AGAIN unwinds to the repeat frame and signals the loop",
                   again_raised and [f.mode for f in mag.frames] == ["eval", "repeat"]))

    # 14. RPT1: body runs 3 times (AGAIN twice, DONE1 at 3) and returns 30
    calls: list[int] = []
    def body(m):
        calls.append(1)
        if len(calls) < 3:
            m.frames.append(Frame("eval"))
            AGAIN(m)
        m.frames.append(Frame("eval", [len(calls) * 10]))
        DONE1(m)
    mr = Interp()
    mr.frames = [Frame("eval", [body])]
    rv = RPT1(mr)
    print(f"RPT1: body ran {len(calls)} times, returned {rv}, frames left={len(mr.frames)}")
    checks.append(("RPT1 loops the body with AGAIN and leaves on DONE1 with the value",
                   len(calls) == 3 and rv == 30 and len(mr.frames) == 1))

    # 15. EMPT1: void message (end or '.') -> RSELF (INST); any other token -> out to EVAL
    me = Interp()
    me.inst = 42
    re1 = EMPT1(me)
    me2 = Interp()
    me2.pos = 0
    me2.src = "xyz"
    re2 = EMPT1(me2)
    print(f"EMPT1: void -> {re1} (RSELF/INST), token 'xyz' -> {re2} (falls out to EVAL)")
    checks.append(("EMPT1 returns INST on a void message and falls out otherwise",
                   re1 == 42 and "RSELF" in me.trace and re2 is None and "ERET" in me2.trace))

    # 16. EVAL: an unbound name errors "symbol has no value." (EVAL.SR EFIND, measured
    #     in the image); the atom is applied through a quote: :"x _ 3+4 -> GLOB[x] = 7
    ma = Interp("x _ 3+4")
    err16 = ""
    try:
        EVAL(ma)
    except ST72Error as e:
        err16 = str(e)
    mq = Interp(':"x _ 3+4')
    EVAL(mq)
    print(f"EVAL('x _ 3+4') -> {err16!r}; EVAL(':\"x _ 3+4'): "
          f"GLOB={mq.glob} value={mq.value}")
    checks.append(("EVAL errors on an unbound name; :\"x _ 3+4 assigns GLOB[x]=7 "
                   "through ATOM1 + NUM1 (value nil, as the image)",
                   "symbol has no value." in err16
                   and mq.glob.get("x") == 7 and mq.value is None))

    # 17. ATOM1 "=" compare branch
    mq1 = Interp("= 5")
    mq1.inst = 5
    q1 = ATOM1(mq1)
    mq2 = Interp("= 6")
    mq2.inst = 5
    q2 = ATOM1(mq2)
    print(f"ATOM1 '=': 5 = 5 -> {q1}; 5 = 6 -> {q2} (FALS -1)")
    checks.append(("ATOM1 '=' returns the value when equal, FALS otherwise",
                   q1 == 5 and q2 == -1))

    # 18. MAT1 matches the next message token against the read name
    mm1 = Interp("x x")
    mm1.inst = "x"
    r1 = MAT1(mm1)
    mm2 = Interp("x y")
    mm2.inst = "x"
    r2 = MAT1(mm2)
    print(f"MAT1: 'x x' -> {r1!r}; 'x y' -> {r2} (FALS -1)")
    checks.append(("MAT1 matches the next token and returns FALS otherwise",
                   r1 == "x" and r2 == -1))

    # 19. FET1 looks a name up in GLOB
    mf = Interp("total")
    mf.glob["total"] = 42
    rv_f = FET1(mf)
    mf2 = Interp("total #")
    mf2.glob["total"] = 42
    rv_f2 = FET1(mf2)
    print(f"FET1: 'total' -> {rv_f}; 'total #' (no-eval) -> {rv_f2}")
    checks.append(("FET1 fetches a name from GLOB (with and without the no-eval #)",
                   rv_f == 42 and rv_f2 == 42))

    # 20. STRVE: length, subscript load, subscript store
    ms = Interp("length")
    ms.inst = "hello"
    slen = STRVE(ms)
    ms2 = Interp("[1")
    ms2.inst = "hello"
    sch = STRVE(ms2)
    ms3 = Interp("[1 _ 90")
    ms3.inst = "hello"
    STRVE(ms3)
    print(f"STRVE: length={slen}; [1 -> {sch} (ord('e')={ord('e')}); "
          f"[1 _ 90 -> {ms3.inst!r}")
    checks.append(("STRVE length, subscript load and byte store",
                   slen == 5 and sch == ord("e") and ms3.inst == "hZllo"))

    # 21. STRVE passive return: no message token -> the string itself
    ms4 = Interp("")
    ms4.inst = "hello"
    sv = STRVE(ms4)
    print(f"STRVE passive: {sv!r}")
    checks.append(("STRVE returns the string (INST) on a void message", sv == "hello"))

    # 22. ISNEW: allocate the instance once, FALS when the instance field is filled
    mi = Interp()
    mi.inst = "box"
    mi.glob["box"] = Template("box", 3)
    inst1 = ISNEW(mi)
    inst2 = ISNEW(mi)
    tbox = mi.glob["box"]
    print(f"ISNEW: first -> {inst1} (words {len(inst1.words) if isinstance(inst1, Instance) else '?'}); "
          f"second -> {inst2}")
    checks.append(("ISNEW allocates SIZE=class size+1 via MKINSC (word 0 class, rest "
                   "nil) and returns FALS when the instance exists",
                   isinstance(inst1, Instance) and len(inst1.words) == 4
                   and inst1.words[0] is tbox and inst1.fields == [None] * 3
                   and inst1.refs == 1 and inst2 == -1))

    # 23. APRET: fetch value, unwind to the global frame, apply
    mp = Interp("3+4")
    mp.frames = [Frame("eval"), Frame("eval"), Frame("eval")]
    apv = APRET(mp)
    print(f"APRET: value={apv}, frames left={len(mp.frames)}")
    checks.append(("APRET fetches 3+4 = 7 and unwinds the frames to the global frame",
                   apv == 7 and len(mp.frames) == 1))

    # 24. FPCOD: isnew? load, operator dispatch with comparisons, IPART, FPART
    mf1 = Interp("3.5")
    mf1.value = 0
    mf1.inst = "f"
    r1 = FPCOD(mf1)
    mf2 = Interp("+ 2.5")
    mf2.value = 0
    mf2.inst = None
    mf2.self_val = 1.5
    r2 = FPCOD(mf2)
    mf3 = Interp("> 2.5")
    mf3.value = 0
    mf3.inst = None
    mf3.self_val = 1.5
    r3 = FPCOD(mf3)
    mf4 = Interp()
    mf4.value = 1
    mf4.self_val = 3.7
    r4 = FPCOD(mf4)
    mf5 = Interp()
    mf5.value = 2
    mf5.self_val = 3.7
    r5 = FPCOD(mf5)
    ok24 = (r1 == 3.5 and r2 == 4.0 and r3 == -1 and r4 == 3
            and abs(r5 - 0.7) < 1e-9)
    print(f"FPCOD: load {r1}; 1.5+2.5={r2}; 1.5>2.5 -> {r3}; IPART 3.7 -> {r4}; "
          f"FPART 3.7 -> {r5}")
    checks.append(("FPCOD: load, +, comparison -> FALS, IPART, FPART", ok24))

    # 25. SEQNC: % contents and % next, nil at the end
    mq = Interp("next")
    mq.inst = "abc"
    n1 = SEQNC(mq)
    mq.src = "next"
    mq.pos = 0
    n2 = SEQNC(mq)
    mq.src = "contents"
    mq.pos = 0
    cnt = SEQNC(mq)
    mq.src = "next"
    mq.pos = 0
    n3 = SEQNC(mq)
    mq.src = "next"
    mq.pos = 0
    n4 = SEQNC(mq)
    print(f"SEQNC: next {n1}, {n2}, contents {cnt!r}, then {n3}, end {n4}")
    checks.append(("SEQNC: % next walks the string, % contents returns it, nil at the end",
                   [n1, n2, n3] == [ord("a"), ord("b"), ord("c")]
                   and cnt == "abc" and n4 is None))

    # 26. FOR1: induction variable up and down
    up: list = []
    def body_up(m):
        up.append(m.glob["i"])
    mu = Interp()
    mu.frames = [Frame("eval", ("i", 1, 3, 1, body_up))]
    FOR1(mu)
    dn: list = []
    def body_dn(m):
        dn.append(m.glob["i"])
    md = Interp()
    md.frames = [Frame("eval", ("i", 3, 1, -1, body_dn))]
    FOR1(md)
    print(f"FOR1: up {up}; down {dn}")
    checks.append(("FOR1 loops the induction variable with step +1 and -1",
                   up == [1, 2, 3] and dn == [3, 2, 1]))

    # 27. burst coverage: all 17 handlers the 3+4 burst reaches are implemented
    burst = ["STRVE", "NUM1", "ATOM1", "MAT1", "SEQNC", "FPCOD", "EMPT1", "FET1",
             "ISNEW", "DSPCH", "RDSCAN", "DONE1", "APRET", "RPT1", "FOR1", "NULL", "KYBD"]
    done = [n for n in burst if n in IMPLEMENTED]
    left = [n for n in burst if n not in done]
    print(f"3+4 burst handlers implemented: {len(done)}/{len(burst)}; left: {left}")
    checks.append(("all 17 handlers of the 3+4 burst are implemented", not left))

    # 28. RDSCAN with the image's CTYP class table: digit mask, letter mask, mask 0, mask 3
    mr1 = Interp("2 3+4")
    r1 = RDSCAN(mr1)
    mr2 = Interp("4 abc!")
    r2 = RDSCAN(mr2)
    mr3 = Interp("0 xyz")
    r3 = RDSCAN(mr3)
    mr4 = Interp("3 3+4")
    r4 = RDSCAN(mr4)
    print(f"RDSCAN: mask 2 on '3+4' -> {r1!r}; mask 4 on 'abc!' -> {r2!r}; "
          f"mask 0 -> {r3!r}; mask 3 -> {r4!r}")
    checks.append(("RDSCAN reads a digit run, a letter run, one char for mask 0, digits+ops for mask 3",
                   r1 == "3" and r2 == "abc" and r3 == "x" and r4 == "3+4"))

    # 29. NUM1 comparison operators (= # < <= > >=), CODE.SR NUM25/NUM25A/NUM24/NUM24A/
    #     NUM26/NUM26A: true returns self (the left operand), false returns the FALS marker
    cmp_cases = [("4 = 4", 4), ("4 = 5", -1),
                 ("3 < 4", 3), ("4 < 3", -1), ("4 <= 4", 4), ("4 <= 5", 4),
                 ("5 <= 4", -1), ("5 > 4", 5), ("4 > 5", -1), ("5 >= 5", 5),
                 ("5 >= 4", 5), ("4 >= 5", -1)]
    cmp_got = [(e, NUM1(Interp(e))) for e, _ in cmp_cases]
    ok29 = all(got == want for (_, want), (_, got) in zip(cmp_cases, cmp_got))
    print("comparisons: " + ", ".join(f"{e}->{got}" for e, got in cmp_got))
    checks.append(("comparisons = # < <= > >= return self on true, FALS (-1) on false",
                   ok29))

    # 30. NUM27 mod: 7 mod 3 = 1, 9 mod 4 = 1; negative dividend 0-7 (65529) mod 3 = 2
    #     (MODC: modulus - residual); mod by zero gives 0 and divide by zero gives the
    #     numerator (Nova DIV overflow skip leaves AC1; measured in nova_emulator:
    #     9 mod 0 -> 0, 1 / 0 -> 1, 2 / 0 -> 2)
    mmod = Interp("7 mod 3")
    mod1 = NUM1(mmod)
    mod2 = NUM1(Interp("9 mod 4"))
    mod3 = NUM1(Interp("65529 mod 3"))
    mod0 = NUM1(Interp("7 mod 0"))
    div0a = NUM1(Interp("1 / 0"))
    div0b = NUM1(Interp("2 / 0"))
    print(f"mod: 7 mod 3 -> {mod1}; 9 mod 4 -> {mod2}; 65529(-7) mod 3 -> {mod3}; "
          f"7 mod 0 -> {mod0}; 1 / 0 -> {div0a}; 2 / 0 -> {div0b}; "
          f"trace {' -> '.join(mmod.trace)}")
    checks.append(("mod: 7 mod 3 = 1, 9 mod 4 = 1, -7 mod 3 = 2, mod 0 -> 0; "
                   "division by 0 -> numerator (image DIV overflow)",
                   mod1 == 1 and mod2 == 1 and mod3 == 2 and mod0 == 0
                   and div0a == 1 and div0b == 2
                   and "NUM27" in mmod.trace))

    # 31. logical ops &/ shift, &+ or, &* and, &- xor (CODE.SR NUM30..NUM33)
    log_cases = [("1 &/ 3", 8), ("2 &/ 3", 16), ("8 &/ 65535", 4), ("6 &+ 1", 7),
                 ("6 &* 3", 2), ("6 &- 3", 5)]
    log_got = [(e, NUM1(Interp(e))) for e, _ in log_cases]
    ok31 = all(got == want for (_, want), (_, got) in zip(log_cases, log_got))
    mlog = Interp("2 &/ 3")
    NUM1(mlog)
    print("logical: " + ", ".join(f"{e}->{got}" for e, got in log_got)
          + f"; trace {' -> '.join(mlog.trace)}")
    checks.append(("logical ops: &/ shift (left/right), &+ or, &* and, &- xor",
                   ok31 and "NUM30" in mlog.trace and "NUM1:&" in mlog.trace))

    # 32. "&" must be followed by one of / + * - (X8); anything else is the CHOKE error
    bad_amp = False
    try:
        NUM1(Interp("1 &x 2"))
    except ST72Error:
        bad_amp = True
    print(f"'1 &x 2' raises ST72Error: {bad_amp}")
    checks.append(("'&' followed by a bad token is the CHOKE error", bad_amp))

    # 33. QUOT1: the next token becomes the value (quote)
    mq1 = Interp("hello world")
    q1 = QUOT1(mq1)
    print(f"QUOT1: 'hello world' -> {q1!r}; pos={mq1.pos}")
    checks.append(("QUOT1 takes the next token as the value", q1 == "hello" and mq1.pos == 5))

    # 34. PEEKR: the next token without consuming it
    mpk = Interp("abc def")
    pk1 = PEEKR(mpk)
    pk2 = PEEKR(mpk)
    print(f"PEEKR: {pk1!r}, {pk2!r}; pos={mpk.pos}")
    checks.append(("PEEKR returns the next token and leaves the message pointer",
                   pk1 == "abc" and pk2 == "abc" and mpk.pos == 0))

    # 35. QFET: quoted fetch consumes the token; NIL (None) on an empty message
    mqf = Interp("one two")
    qf1 = QFET(mqf)
    qf2 = QFET(mqf)
    qf3 = QFET(mqf)
    print(f"QFET: {qf1!r}, {qf2!r}, then {qf3!r}")
    checks.append(("QFET consumes and returns the next token, NIL at the end",
                   qf1 == "one" and qf2 == "two" and qf3 is None))

    # 36. PUT1: store value (ARG2) under name (ARG1) in the table (ARG0)
    mput = Interp()
    tab: dict = {"a": 1}
    mput.frames.append(Frame("apply", [tab, "x", 42]))
    PUT1(mput)
    print(f"PUT1: table {tab}")
    checks.append(("PUT1 stores ARG2 under ARG1 in the ARG0 table",
                   tab.get("x") == 42 and tab.get("a") == 1))

    # 37. GET1: SGET the name (ARG1) from the table (ARG0); NIL when missing or not a table
    mget = Interp()
    mget.frames.append(Frame("apply", [{"x": 42}, "x"]))
    g1 = GET1(mget)
    mget2 = Interp()
    mget2.frames.append(Frame("apply", [{"x": 42}, "y"]))
    g2 = GET1(mget2)
    mget3 = Interp()
    mget3.frames.append(Frame("apply", [42, "x"]))
    g3 = GET1(mget3)
    print(f"GET1: x in table -> {g1}; missing y -> {g2}; non-table -> {g3}")
    checks.append(("GET1 returns the entry, NIL when absent or ARG0 is not a table",
                   g1 == 42 and g2 is None and g3 is None))

    # 38. DSPCH numeric display: decimal digits, leading '-' for negatives — the image's
    #     own result lines (decoded from the emulator framebuffer) for these expressions
    disp = {}
    for expr in ("7*7", "65", "48+7", "1-20", "7+7", "3+4"):
        mm = Interp()
        doit(mm, expr)
        disp[expr] = "".join(mm.out)
    print("DSPCH results: " + ", ".join(f"{e} -> {s!r}" for e, s in disp.items()))
    checks.append(("DSPCH numbers in decimal: 7*7->49, 65->65, 48+7->55, 1-20->-19",
                   disp["7*7"] == "49" and disp["65"] == "65" and disp["48+7"] == "55"
                   and disp["1-20"] == "-19" and disp["7+7"] == "14"
                   and disp["3+4"] == "7"))

    # 39. the echo path shows the typed character, not its code as a number
    mech = Interp()
    put_kb(mech, ord("A"))
    keyboard_loop(mech)
    mech2 = Interp()
    doit(mech2, "65")
    print(f"echo 'A' -> {mech.out}; result 65 -> {mech2.out}")
    checks.append(("echo of a typed key shows the character; result 65 shows '65'",
                   mech.out == ["A"] and mech2.out == ["65"]))

    # 40. MEM1 read: core[ARG0] -> interned value (absent word reads 0)
    mrd = Interp()
    mrd.frames.append(Frame("apply", [100]))
    mrd.mem[100] = 42
    rd1 = MEM1(mrd)
    mrd2 = Interp()
    mrd2.frames.append(Frame("apply", [200]))
    rd2 = MEM1(mrd2)
    print(f"MEM1 read: core[100]=42 -> {rd1}; core[200] (unset) -> {rd2}")
    checks.append(("MEM1 reads core[ARG0] and interning it; unset word reads 0",
                   rd1 == 42 and rd2 == 0 and "MEM1" in mrd.trace and "ERET" in mrd.trace))

    # 41. MEM1 store with "_": next token is the value (number or GLOB), ARG0 is the address
    mst = Interp("_ 42")
    mst.frames.append(Frame("apply", [100]))
    st1 = MEM1(mst)
    mst2 = Interp("_ v")
    mst2.glob["v"] = 7
    mst2.frames.append(Frame("apply", [101]))
    st2 = MEM1(mst2)
    print(f"MEM1 store: '_ 42' at 100 -> {st1} mem={mst.mem}; '_ v' at 101 -> {st2} "
          f"mem={mst2.mem}")
    checks.append(("MEM1 '_ value' stores the value at core[ARG0] (number or GLOB name)",
                   mst.mem.get(100) == 42 and st1 == 42 and mst2.mem.get(101) == 7
                   and st2 == 7))

    # 42. APLY1: apply ARG1 as the new message to receiver ARG0; NIL ARG1 = apply to
    #     list (MODE apply, MESS <- SELF)
    map1 = Interp()
    map1.frames.append(Frame("eval", ["receiver", "1 + 2"]))
    APLY1(map1)
    map2 = Interp()
    map2.self_val = "the-self-list"
    map2.frames.append(Frame("eval", ["receiver", None]))
    APLY1(map2)
    print(f"APLY1: message src={map1.src!r} pos={map1.pos} value={map1.value!r} "
          f"mode={map1.frames[-1].mode}; NIL -> mode={map2.frames[-1].mode} "
          f"inst={map2.inst!r}")
    checks.append(("APLY1 sets MESS to ARG1 and receiver as value; NIL -> apply to list",
                   map1.src == "1 + 2" and map1.pos == 0 and map1.value == "receiver"
                   and map1.frames[-1].mode == "apply" and "APLY1" in map1.trace
                   and map2.frames[-1].mode == "apply" and map2.inst == "the-self-list"
                   and map2.value == "receiver"))

    # 43. LEECH: subscript read/write on lists and dicts; missing ']' is the ERR1 text
    ml1 = Interp("[ 2 ]")
    ml1.frames.append(Frame("eval", [[10, 20, 30]]))
    e1 = LEECH(ml1)
    ml2 = Interp("[ a ]")
    ml2.frames.append(Frame("eval", [{"a": 5}]))
    e2 = LEECH(ml2)
    lst = [10, 20, 30]
    ml3 = Interp("[ 1 ] _ 99")
    ml3.frames.append(Frame("eval", [lst]))
    LEECH(ml3)
    bad_br = False
    try:
        ml4 = Interp("[ 2")
        ml4.frames.append(Frame("eval", [[1, 2]]))
        LEECH(ml4)
    except ST72Error as e:
        bad_br = "Missing right bracket" in str(e)
    print(f"LEECH: list[2] -> {e1}; dict['a'] -> {e2}; store -> {lst}; "
          f"missing ']' raises {bad_br}")
    checks.append(("LEECH reads list/dict subscripts, stores on '_ value', errors on ']'",
                   e1 == 30 and e2 == 5 and lst == [10, 99, 30] and bad_br))

    # 44. EQ1: pointer compare of the two FECH values; equal -> ERET, else FALS
    meq1 = Interp("5 5")
    eq1 = EQ1(meq1)
    meq2 = Interp("5 6")
    eq2 = EQ1(meq2)
    meq3 = Interp("v v")
    meq3.glob["v"] = "obj"
    eq3 = EQ1(meq3)
    print(f"EQ1: '5 5' -> {eq1}; '5 6' -> {eq2}; 'v v' -> {eq3}")
    checks.append(("EQ1 returns equal operands via ERET, FALS (-1) when different",
                   eq1 == 5 and eq2 == -1 and eq3 == "obj"
                   and "FALS" in meq2.trace and "FALS" not in meq1.trace))

    # 45. READ1: read a parenthesized list from the keyboard queue, nested sublists
    mrd1 = Interp()
    for ch in "a 1 (b 2)\\":
        put_kb(mrd1, 10 if ch == "\\" else ord(ch))
    rl1 = READ1(mrd1)
    mrd2 = Interp()
    for ch in "( x\n":
        put_kb(mrd2, 10 if ch == "\n" else ord(ch))
    rl2 = READ1(mrd2)
    print(f"READ1: 'a 1 (b 2)' -> {rl1}; '( x' -> {rl2}")
    checks.append(("READ1 reads a typed list from the queue with nested sublists",
                   rl1 == ["a", 1, ["b", 2]] and rl2 == [["x"]]
                   and mrd1.value == rl1 and "READ1" in mrd1.trace))

    # 46. TO1: class definition (name, sections separated by ':', atom table)
    mto = Interp("point a b : c d : e")
    vto = TO1(mto)
    tpl = mto.glob.get("point")
    ok46 = (vto == "point" and isinstance(tpl, dict)
            and tpl["@TITL"] == "point" and tpl["@SIZE"] == 2
            and tpl["act"] == ["a", "b"] and tpl["ins"] == ["c", "d"]
            and tpl["cls"] == ["e"]
            and tpl["table"] == {"a": "ARG0", "b": "ARG1", "c": 0, "d": 1, "e": None}
            and "TO1" in mto.trace)
    mto2 = Interp("pair x : y 5")
    TO1(mto2)
    tpl2 = mto2.glob.get("pair", {})
    print(f"TO1: point -> {tpl}; stops at non-atom: {_peek_token(mto2)!r}")
    checks.append(("TO1 builds the template table: act/ins/cls sections, offsets, @SIZE",
                   ok46 and tpl2.get("act") == ["x"] and tpl2.get("ins") == ["y"]
                   and _peek_token(mto2) == "5"))

    # 47. XEQ: execute a Nova ALU instruction word on AC0..AC2
    def alu_word(src, dst, func, shift=0, carry=0, noload=0, skip=0):
        return 0o100000 | (src << 13) | (dst << 11) | (func << 8) | (shift << 6) \
               | (carry << 4) | (noload << 3) | skip
    w_add = alu_word(1, 0, 6)            # ADD 1,0
    w_sub = alu_word(1, 0, 5)            # SUB 1,0
    w_neg = alu_word(0, 1, 1)            # NEG 0,1
    mx1 = Interp(str(w_add))
    mx1.frames.append(Frame("eval", [3, 4, 0]))
    x1 = XEQ(mx1)
    mx2 = Interp(str(w_sub))
    mx2.frames.append(Frame("eval", [3, 4, 0]))
    x2 = XEQ(mx2)
    mx3 = Interp(str(w_neg))
    mx3.frames.append(Frame("eval", [5, 4, 0]))
    x3 = XEQ(mx3)
    mx4 = Interp(str(alu_word(1, 0, 6, skip=4)))   # ADD 1,0,SZR with 0+0
    mx4.frames.append(Frame("eval", [0, 0, 0]))
    XEQ(mx4)
    print(f"XEQ: ADD 1,0 3+4 -> {x1}; SUB 1,0 3,4 -> {x2}; NEG 0,1 -> a1={mx3.a1}; "
          f"ADD 1,0,SZR 0+0 skip={mx4.skip}")
    checks.append(("XEQ executes Nova ALU words (ADD, SUB, NEG) and sets skip flags",
                   x1 == 7 and mx1.cry == 0 and x2 == 0xFFFF and mx3.a1 == 0xFFFB
                   and mx4.skip is True and x3 == 5))

    # 48. STOP: halt the interpreter (CRUTCH.SR STOPC returns to the host loop)
    mstop = Interp()
    mstop.value = 5
    sres = STOP(mstop)
    print(f"STOP: returns {sres}, halted={mstop.halted}, trace={mstop.trace}")
    checks.append(("STOP halts the model and returns the current value",
                   sres == 5 and mstop.halted is True and "STOP" in mstop.trace))

    # 49. USERL: print value + newline, read a list from the queue into ARG0, then
    #     evaluate its body through EVAL (USERLC: STAF PC ; JMP @.EVAL)
    mus = Interp()
    mus.value = 7
    mus.glob["x"] = 2
    for ch in "x + 5":
        put_kb(mus, ord(ch))
    put_kb(mus, 10)
    ur = USERL(mus)
    print(f"USERL: out={mus.out!r}, ARG0={mus.frames[-1].args[0]!r}, value={ur!r}")
    checks.append(("USERL prints the value, reads the typed list into ARG0 and "
                   "evaluates it through EVAL (x + 5 -> 7)",
                   mus.out[:2] == ["7", "\n"]
                   and mus.frames[-1].args[0] == ["x", "+", 5]
                   and ur == 7 and "USERL" in mus.trace))

    # 50. FILIN: open a file by name (ARG0 string or dict with chars/name); failure raises
    #     "filin choked!" and leaves the get-char source at TTGET
    import tempfile
    fd, fpath = tempfile.mkstemp(suffix=".st72")
    with os.fdopen(fd, "w") as fh:
        fh.write("hello\n")
    mfi = Interp()
    mfi.frames.append(Frame("eval", [fpath]))
    FILIN(mfi)
    ok_a = mfi.file_in == "hello\n" and mfi.tget == "FGET"
    os.unlink(fpath)
    mfi2 = Interp()
    mfi2.frames.append(Frame("eval", [fpath + ".missing"]))
    bad_open = False
    try:
        FILIN(mfi2)
    except ST72Error as e:
        bad_open = "filin choked!" in str(e)
    mfi3 = Interp()
    mfi3.frames.append(Frame("eval", [42]))
    bad_atom = False
    try:
        FILIN(mfi3)
    except ST72Error as e:
        bad_atom = "filin choked!" in str(e)
    print(f"FILIN: opened={ok_a}, missing raises {bad_open} (tget={mfi2.tget}), "
          f"non-atom raises {bad_atom}")
    checks.append(("FILIN opens a file (m.file_in, tget=FGET), else 'filin choked!'",
                   ok_a and bad_open and bad_atom and mfi2.tget == "TTGET"
                   and mfi3.tget == "TTGET" and "FILIN" in mfi.trace))

    # 51. STCLR / STCMP: fill and complement a rectangle on the model bitmap, clipped
    msc = Interp()
    msc.frames.append(Frame("eval", [0, 16, 0, 1, 0o177777]))   # x=0 w=16 y=0 h=1 black
    STCLR(msc)
    r1 = msc.display.word(0)
    msc.frames[-1].args = [0, 16, 0, 1]                        # complement same rect
    STCMP(msc)
    r2 = msc.display.word(0)
    msc.frames[-1].args = [-8, 16, 0, 1, 0o177777]             # x=-8: left half clipped
    STCLR(msc)
    r3 = msc.display.word(0)
    msc.frames[-1].args = [0, 16, 0, 1, 0]
    STCLR(msc)
    r4 = msc.display.word(0)
    print(f"STCLR/STCMP: fill=0o{r1:o}, complement=0o{r2:o}, clipped(-8,w=16)=0o{r3:o}, "
          f"clear=0o{r4:o}")
    checks.append(("STCLR fills (black) / clears, STCMP complements, clipped to display",
                   r1 == 0xFFFF and r2 == 0 and r3 == 0xFF00 and r4 == 0))

    # 52. STBLT / STBCL: move a block (mode 1 overlay), STBCL clears the source outside
    #     the destination overlap
    mmv = Interp()
    mmv.display.set_pixel(0, 0)                 # source pixels 0 and 2 set (x=0..7)
    mmv.display.set_pixel(2, 0)
    mmv.frames.append(Frame("eval", [0, 8, 0, 1, 16, 0, 1]))    # move to x=16 overlay
    STBLT(mmv)
    mv1 = mmv.display.word(1)
    mmv.frames[-1].args = [0, 8, 0, 1, 8, 0, 1]                # STBCL to x=8
    STBCL(mmv)
    mv2_src, mv2_dst = mmv.display.word(0), mmv.display.word(1)
    print(f"STBLT: dest word1=0o{mv1:o}; STBCL: src word0=0o{mv2_src:o}, "
          f"word1=0o{mv2_dst:o}")
    checks.append(("STBLT moves pixels (overlay), STBCL clears the source outside dest",
                   mv1 == 0b1010000000000000 and mv2_dst == 0b1010000000000000
                   and mv2_src == 0b0000000010100000))

    # 53. CONVERT: glyph from st72_font.FONT blitted into m.screen (word-aligned '3')
    mcv = Interp()
    CONVERT(mcv, ord("3"), 16, 529)
    f3 = st72_font.FONT[ord("3")]
    ok53 = all(mcv.display.word((529 + r) * 32 + 1) == f3[3][r] for r in range(f3[1]))
    print(f"CONVERT: '3' at (16,529) word1 row0=0o{mcv.display.word(529 * 32 + 1):o} "
          f"(FONT row0=0o{f3[3][0]:o}), rows match: {ok53}")
    checks.append(("CONVERT blits the image glyph rows into m.screen at (x, y)", ok53))

    # 54. DSPCH draws into m.screen through CONVERT and advances the cursor
    mdr = Interp()
    doit(mdr, "7*7")
    f4, f9 = st72_font.FONT[ord("4")], st72_font.FONT[ord("9")]
    ok54 = (mdr.out == ["49"] and mdr.display.cursor()[0] == 16 + 8 + 8
            and mdr.display.word(543 * 32 + 2) == 0
            and all(mdr.display.word((543 + r) * 32 + 1) == (f4[3][r] | (f9[3][r] >> 8))
                    for r in range(f4[1])))
    mde = Interp()
    put_kb(mde, ord("A"))
    keyboard_loop(mde)
    ok54 = (ok54 and mde.display.word(543 * 32 + 1) != 0
            and mde.display.cursor()[0] == 16 + 9)
    print(f"DSPCH: screen row 543 word1=0o{mdr.display.word(543 * 32 + 1):o} "
          f"word2=0o{mdr.display.word(543 * 32 + 2):o}, cursor x={mdr.display.cursor()[0]}; "
          f"echo 'A' word1=0o{mde.display.word(543 * 32 + 1):o} x={mde.display.cursor()[0]}")
    checks.append(("DSPCH draws its text into m.screen with CONVERT and advances x",
                   ok54))

    # 55. SSCOD: substrector ops — find first/last byte (str), fill, copy both ways
    ms1 = Interp()
    ms1.frames.append(Frame("eval", [1, ord("l"), "hello", 1, 5, None, 0, 0]))
    f_first = SSCOD(ms1)                              # find first 'l' in "hello"
    ms2 = Interp()
    ms2.frames.append(Frame("eval", [2, ord("l"), "hello", 1, 5, None, 0, 0]))
    f_last = SSCOD(ms2)                               # find last 'l'
    ms3 = Interp()
    ms3.frames.append(Frame("eval", [3, ord("e"), "hello", 1, 5, None, 0, 0]))
    f_nb = SSCOD(ms3)                                 # first non-'e' -> 1
    ms4 = Interp()
    ms4.frames.append(Frame("eval", [4, ord("a"), "aaa", 1, 3, None, 0, 0]))
    f_none = SSCOD(ms4)                               # last non-'a' -> 0
    vec = [0, 0, 0, 0]
    src = [1, 2, 3]
    ms5 = Interp()
    ms5.frames.append(Frame("eval", [5, 0, vec, 1, 4, src, 1, 3]))
    c1 = SSCOD(ms5)
    dst2 = [0, 0]
    ms6 = Interp()
    ms6.frames.append(Frame("eval", [6, 0, [7, 8], 1, 2, dst2, 1, 2]))
    c2 = SSCOD(ms6)
    fill = [0, 0, 0, 0]
    ms7 = Interp()
    ms7.frames.append(Frame("eval", [0, 9, fill, 2, 3, None, 0, 0]))
    fb = SSCOD(ms7)
    print(f"SSCOD: first l={f_first}, last l={f_last}, first non-e={f_nb}, "
          f"last non-a={f_none}; copy5 vec={vec} ret={c1}; copy6 dst2={dst2} "
          f"ret={c2}; fill={fill} byte={fb}")
    checks.append(("SSCOD find first/last byte and non-byte, fill, copy both ways",
                   f_first == 3 and f_last == 4 and f_nb == 1 and f_none == 0
                   and vec == [1, 2, 3, 0] and c1 is vec
                   and dst2 == [7, 8] and c2 is dst2
                   and fill == [0, 9, 9, 0] and fb == 9))

    # 56. the model composes its own 512x684 screen (press(): put_kb + keyboard_loop,
    #     lines bookkeeping, compose_screen) — same layout as the image (display_parity)
    mps = Interp()
    for ch in "3+4\\":
        press(mps, ch)
    w = mps.display.framebuffer()
    wr = lambda y, wx: w[y * RASTER + wx]            # noqa: E731
    f7 = st72_font.FONT[ord("7")]
    ok56 = (mps.lines == [("in", "3+4", True), ("out", "7", False)] and mps.cur == ""
            and wr(515, 0) == st72_font.BANNER[3][0]
            and wr(528, 1) == 0o7740
            and wr(529, 2) == 0o17400
            and wr(529, 3) == 0o1070
            and all(wr(543 + r, 1) == f7[3][r] for r in range(f7[1]))
            and wr(556, 1) == 0o7740)
    print(f"compose_screen: lines={mps.lines}, banner=0o{wr(515, 0):o} "
          f"prompt=0o{wr(528, 1):o} 3=0o{wr(529, 2):o} 4+bar=0o{wr(529, 3):o} "
          f"result7=0o{wr(543, 1):o} newprompt=0o{wr(556, 1):o}")
    checks.append(("the model composes its own screen (press: 3+4 + do-it -> layout)",
                   ok56))

    # 57. X1: INVALID CODE ESCAPE (codes 0, 23, 41, 44..49 and out-of-range)
    x1_msgs = []
    for code in (0, 23, 41, 44, 49):
        mx = Interp()
        try:
            dispatch(code, mx)
        except ST72Error as e:
            x1_msgs.append(str(e))
    print(f"X1: dispatch(0/23/41/44/49) -> {x1_msgs[:2]} ... ({len(x1_msgs)} raises)")
    checks.append(("X1 raises INVALID CODE ESCAPE for the unlinked CODE slots",
                   len(x1_msgs) == 5 and all("INVALID CODE ESCAPE" in s for s in x1_msgs)
                   and "X1" in IMPLEMENTED))

    # 58. VFLUSH: FLUSHC is a no-op dummy (no paging) — value untouched
    mv = Interp()
    mv.value = 12
    rv = VFLUSH(mv)
    print(f"VFLUSH: value -> {rv}, trace={mv.trace}")
    checks.append(("VFLUSH (FLUSHC dummy) leaves the value untouched",
                   rv == 12 and "VFLUSH" in mv.trace))

    # 59. JUNTA: clears the display (m.screen blank)
    mj = Interp()
    mj.display.set_pixel(0, 0)
    mj.display.set_pixel(0, 1)
    JUNTA(mj)
    print(f"JUNTA: screen set words after clear -> {sum(1 for w in mj.display.framebuffer() if w)}")
    checks.append(("JUNTA clears the model display (m.screen all zero)",
                   all(w == 0 for w in mj.display.framebuffer()) and "JUNTA" in mj.trace))

    # 60. XPAND: DHITE = max(MINHT 56, DHITE - arg)
    mh = Interp()
    h0 = mh.dhite
    mh.frames.append(Frame("eval", [100]))
    XPAND(mh)
    h1 = mh.dhite
    mh.frames[-1].args = [684]
    XPAND(mh)
    h2 = mh.dhite
    mh.frames[-1].args = [-84]
    XPAND(mh)
    h3 = mh.dhite
    print(f"XPAND: DHITE {h0} -> {h1} (arg 100) -> {h2} (clamped at 56) -> {h3} (arg -84)")
    checks.append(("XPAND clamps DHITE at MINHT=56 and reduces by the arg",
                   h0 == 684 and h1 == 584 and h2 == 56 and h3 == 140
                   and "XPAND" in mh.trace))

    # 61. MOUSE: arg 0..7 buttons (word 0o177030 active low), 8 = X, 9 = Y, else MERR
    mm1 = Interp()
    mm1.frames.append(Frame("eval", [2]))
    adj = _mouse_x_adjust(mm1.mouse.tab())
    b_up = MOUSE(mm1)                                 # no button down -> 0
    mm1.mouse.set_button(0o177776)                    # button 1 down (bit 0 low)
    mm1.frames[-1].args = [1]
    b1 = MOUSE(mm1)
    mm1.frames[-1].args = [2]
    b2 = MOUSE(mm1)
    mm1.mouse.set_position(123, 45)
    mm1.frames[-1].args = [8]
    mx = MOUSE(mm1)
    mm1.frames[-1].args = [9]
    my = MOUSE(mm1)
    bad_m = []
    for arg in (-1, 10):
        mm1.frames[-1].args = [arg]
        try:
            MOUSE(mm1)
        except ST72Error as e:
            bad_m.append("Mouse arg not in range 0-9." in str(e))
    print(f"MOUSE: buttons up->{b_up}, btn1(a=1)->{b1}, btn1(a=2)->{b2}; "
          f"X->{mx} (tab adj {adj}), Y->{my}; bad args raise {bad_m}")
    checks.append(("MOUSE: buttons active-low AND arg, X minus DCB tab adjust, "
                   "Y for 9, MERR for bad arg",
                   b_up == 0 and b1 == 1 and b2 == 0 and adj == 32
                   and mx == 123 - 32 and my == 45
                   and bad_m == [True, True] and "MOUSE" in mm1.trace))

    # 62. TURTL: go / turn / goto on the model display bitmap
    st = {"PENDN": 1, "COLOR": 1, "WIDTH": 1, "DIREC": 0, "X": 10, "FX": 0,
          "Y": 10, "FY": 0}
    mt = Interp("go 20 turn 90 go 10 goto 5 40 .")
    mt.inst = st
    tr = TURTL(mt)
    def px(mm, x, y):
        return mm.display.pixel(x, y)
    ok62 = (px(mt, 20, 10) and px(mt, 30, 10) and px(mt, 30, 15)
            and px(mt, 30, 20) and px(mt, 5, 40) and not px(mt, 20, 11)
            and st["DIREC"] == 90 and st["X"] == 5 and st["Y"] == 40
            and tr is st)
    st2 = {"PENDN": 0, "COLOR": 1, "WIDTH": 1, "DIREC": 0, "X": 10, "FX": 0,
           "Y": 10, "FY": 0}
    mt2 = Interp("go 20 .")
    mt2.inst = st2
    TURTL(mt2)
    ok62 = ok62 and not any(mt2.display.framebuffer()) and st2["X"] == 30
    print(f"TURTL: dir={st['DIREC']} pos=({st['X']},{st['Y']}); penup draws nothing={not any(mt2.display.framebuffer())}")
    checks.append(("TURTL go/turn/goto draw into m.screen; pen up only moves",
                   ok62 and "TURTL" in mt.trace))

    # 63. ONEWAY / TWOWAY (BLAST.SR ether): no device in the model -> post code 0
    me1 = Interp()
    me2 = Interp()
    e1, e2 = ONEWAY(me1), TWOWAY(me2)
    print(f"ONEWAY -> {e1}, TWOWAY -> {e2}")
    checks.append(("ONEWAY/TWOWAY return post code 0 (no Ethernet device in the model)",
                   e1 == 0 and e2 == 0 and "ONEWAY" in me1.trace
                   and "TWOWAY" in me2.trace))

    # 64. FCODE 1-3, 15, 23, 24: enter/lookup/lkent/exists/rename/delete
    def mkfile(mm, name):
        inst = {"__file__": True, "name": name}
        mm.inst = inst
        return inst
    mf = Interp()
    inst = mkfile(mf, "data")
    mf.value = 3
    r_enter = FCODE(mf)                              # ENTR: new file
    ent_ok = "data" in mf.files and r_enter is inst
    mf.value = 24
    r_ex1 = FCODE(mf)                                # FEXIST: yes
    mf.value = 3
    r_dup = FCODE(mf)                                # ENTR again: exists -> FALS
    mf.value = 2
    r_look = FCODE(mf)                               # LOOK: found
    mkfile(mf, "nope")
    mf.value = 2
    r_nolook = FCODE(mf)                             # LOOK: missing -> FALS
    mkfile(mf, "newfile")
    mf.value = 1
    FCODE(mf)                                        # LKENT: creates
    lk_ok = "newfile" in mf.files
    mkfile(mf, "data")
    mf.src, mf.pos = "b", 0
    mf.glob["b"] = "renamed"
    mf.value = 23
    FCODE(mf)                                        # RENM: data -> renamed
    ren_ok = ("renamed" in mf.files and "data" not in mf.files
              and isinstance(mf.inst, dict) and mf.inst.get("name") == "renamed")
    mf.value = 15
    FCODE(mf)                                        # FDEL
    mf.value = 24
    r_gone = FCODE(mf)                               # FEXIST: no -> FALS
    print(f"FCODE files: enter={ent_ok} ex1={r_ex1} dup={r_dup} look={r_look is inst} "
          f"nolook={r_nolook} lkent={lk_ok} ren={ren_ok} del+exists={r_gone}")
    checks.append(("FCODE 1/2/3/15/23/24: enter, lookup, lkent, rename, delete, exists",
                   ent_ok and r_ex1 != -1 and r_dup == -1 and r_look is inst
                   and r_nolook == -1 and lk_ok and ren_ok and r_gone == -1
                   and "FCODE" in mf.trace))

    # 65. FCODE 4-7, 10-14, 18: page,char positioning, GETW/PUTW, EOF, rewind,
    #     seteof, fshort, relset
    mw = Interp()
    mkfile(mw, "f1")
    mw.value = 3
    FCODE(mw)                                        # ENTR
    mw.src, mw.pos, mw.value = "0 2", 0, 5
    FCODE(mw)                                        # SETWB page 0 char 2 -> pos 2
    p1 = mw.files["f1"]["pos"]
    mw.src, mw.pos, mw.value = "4660", 0, 7
    FCODE(mw)                                       # PUTW 4660 at 2 -> pos 3
    words1 = list(mw.files["f1"]["words"])
    mw.src, mw.pos, mw.value = "0 2", 0, 4
    FCODE(mw)                                        # SETRB -> pos 2
    mw.value = 6
    r_get = FCODE(mw)                                # GETW -> 4660, pos 3
    mw.value = 10
    r_eof1 = FCODE(mw)                               # FEOF at pos 3 == len 3 -> INST
    mw.value = 11
    FCODE(mw)                                        # REWIND -> pos 0
    mw.value = 10
    r_eof0 = FCODE(mw)                               # FEOF -> FALS
    mw.src, mw.pos, mw.value = "2", 0, 18
    FCODE(mw)                                        # RELSET +2
    p2 = mw.files["f1"]["pos"]
    mw.value = 13
    FCODE(mw)                                        # SETEOF -> pos 3
    mw.src, mw.pos, mw.value = "0 1", 0, 14
    FCODE(mw)                                        # FSHORT page 0 char 1 -> 1 word
    words2 = list(mw.files["f1"]["words"])
    print(f"FCODE words: setwb pos={p1} put->{words1} pos={mw.files['f1']['pos']} get={r_get} "
          f"eof@3={r_eof1 is mw.inst} eof@0={r_eof0} relset pos={p2} short->{words2}")
    checks.append(("FCODE 4-7/10-14/18: SETWB/PUTW/GETW/FEOF/REWIND/RELSET/SETEOF/FSHORT",
                   p1 == 2 and words1 == [0, 0, 4660] and r_get == 4660
                   and r_eof1 is mw.inst and r_eof0 == -1 and p2 == 2
                   and words2 == [0]))

    # 66. FCODE 21/22: FRSEQ / FWSEQ between file words and m.mem; unmodelled 20
    mq = Interp()
    mkfile(mq, "f2")
    mq.value = 3
    FCODE(mq)                                        # ENTR
    mq.mem[100], mq.mem[101] = 0x1234, 0x5678
    mq.src, mq.pos, mq.value = "100 2", 0, 22
    FCODE(mq)                                        # FWSEQ mem 100.. -> file
    wq = list(mq.files["f2"]["words"])
    mq.value = 11
    FCODE(mq)                                        # REWIND
    mq.src, mq.pos, mq.value = "200 2", 0, 21
    FCODE(mq)                                        # FRSEQ file -> mem 200..
    seq_ok = (wq == [0x1234, 0x5678] and mq.mem.get(200) == 0x1234
              and mq.mem.get(201) == 0x5678)
    bad20 = False
    mq.value = 20
    try:
        FCODE(mq)
    except ST72Error as e:
        bad20 = "not modelled" in str(e)
    print(f"FCODE seq: words={[hex(w) for w in wq]}, mem200={hex(mq.mem.get(200, 0))} "
          f"mem201={hex(mq.mem.get(201, 0))}; cmd 20 raises {bad20}")
    checks.append(("FCODE 21/22 FRSEQ/FWSEQ copy words between m.mem and the file",
                   seq_ok and bad20))

    # 67. FCODE 8/9: FSAVM/FLODM snapshot of m.mem; cmd 20 FPAGE still raises
    ms = Interp()
    mkfile(ms, "snap")
    ms.value = 3
    FCODE(ms)                                        # ENTR
    ms.mem[100], ms.mem[200] = 0x1234, 0xABCD
    ms.value = 9
    FCODE(ms)                                        # FSAVM
    snap_w = list(ms.files["snap"]["words"])
    ms.mem.clear()
    ms.value = 8
    r_ld = FCODE(ms)                                 # FLODM -> FALS
    ok67 = (snap_w == [2, 100, 0x1234, 200, 0xABCD] and r_ld == -1
            and ms.mem.get(100) == 0x1234 and ms.mem.get(200) == 0xABCD
            and len(ms.mem) == 2)
    bad20b = False
    ms.value = 20
    try:
        FCODE(ms)
    except ST72Error as e:
        bad20b = "not modelled" in str(e)
    print(f"FCODE save/load: words={[hex(w) for w in snap_w]} load->{r_ld} "
          f"mem={ {k: hex(v) for k, v in ms.mem.items()} } cmd20 raises={bad20b}")
    checks.append(("FCODE 8/9 FSAVM/FLODM save and reload m.mem; 20 FPAGE still raises",
                   ok67 and bad20b))

    # 68. FCODE 16/17: GETS/PUTS char words with list and str destinations
    mz = Interp()
    mkfile(mz, "txt")
    mz.value = 3
    FCODE(mz)                                        # ENTR
    mz.glob["s"] = "Hello"
    mz.src, mz.pos, mz.value = "s", 0, 17
    FCODE(mz)                                        # PUTS "Hello"
    w68 = list(mz.files["txt"]["words"])
    mz.value = 11
    FCODE(mz)                                        # REWIND
    dest = [0, 0, 0, 0, 0]
    mz.glob["d"] = dest
    mz.src, mz.pos, mz.value = "d", 0, 16
    r_gl = FCODE(mz)                                 # GETS into list
    ok68a = w68 == [72, 101, 108, 108, 111] and dest == [72, 101, 108, 108, 111]         and r_gl is dest
    mz.value = 11
    FCODE(mz)                                        # REWIND
    mz.glob["e"] = "....."
    mz.src, mz.pos, mz.value = "e", 0, 16
    r_gs = FCODE(mz)                                 # GETS into str -> new string
    print(f"FCODE chars: PUTS words={w68}; GETS list->{dest}; GETS str->{r_gs!r}")
    checks.append(("FCODE 16/17 PUTS/GETS move char words to and from str/list",
                   ok68a and r_gs == "Hello"))

    # 69. XEQ-2 memory references: LDA/STA/ISZ/DSZ, PC-relative, indirect
    def xeq_t(args, word, pc=0, mem=None):
        mm = Interp(str(word))
        mm.frames.append(Frame("eval", list(args)))
        mm.pc = pc
        if mem:
            mm.mem.update(mem)
        XEQ(mm)
        return mm
    x_lda = xeq_t([0, 0, 0, 0], 0o20000 | 0o100, mem={0o100: 77})
    x_sta = xeq_t([0, 0x1234, 0, 0], 0o40000 | (1 << 11) | 0o101)
    x_isz = xeq_t([0, 0, 0, 0], (2 << 11) | 0o102, mem={0o102: 5})
    x_isz2 = xeq_t([0, 0, 0, 0], (2 << 11) | 0o102, mem={0o102: 0o177777})
    x_dsz = xeq_t([0, 0, 0, 0], (3 << 11) | 0o103, mem={0o103: 1})
    x_rel = xeq_t([0, 0, 0, 0], 0o20000 | (1 << 8) | 0o100, pc=0o200,
                  mem={0o300: 55, 0o120: 0o404})
    x_ind = xeq_t([0, 0, 0, 0], 0o20000 | (1 << 10) | 0o120, pc=0o200,
                  mem={0o120: 0o177, 0o177: 88})
    print(f"XEQ mem: LDA->{x_lda.frames[-1].args[0]} STA mem101=0o{x_sta.mem[0o101]:o} "
          f"ISZ->{x_isz.mem[0o102]} skip={x_isz.skip} wrap->{x_isz2.mem[0o102]} "
          f"skip={x_isz2.skip} n={x_isz2.xeq_next} DSZ->{x_dsz.mem[0o103]} "
          f"skip={x_dsz.skip}; PC-rel->{x_rel.frames[-1].args[0]} ind->{x_ind.frames[-1].args[0]}")
    checks.append(("XEQ memory refs: LDA/STA/ISZ/DSZ with wrap skip, PC-rel and @",
                   x_lda.frames[-1].args[0] == 77 and x_sta.mem[0o101] == 0x1234
                   and x_isz.mem[0o102] == 6 and x_isz.skip is False
                   and x_isz.xeq_next == 1 and x_isz2.mem[0o102] == 0
                   and x_isz2.skip is True and x_isz2.xeq_next == 2
                   and x_dsz.mem[0o103] == 0 and x_dsz.skip is True
                   and x_rel.frames[-1].args[0] == 55
                   and x_ind.frames[-1].args[0] == 88))

    # 70. XEQ-2 control and arithmetic I/O: JMP, JSR, JSRII, MUL, DIV, CYCLE
    x_jmp = xeq_t([0, 0, 0, 0], 0o100)
    x_jsr = xeq_t([0, 0, 0, 0], (1 << 11) | 0o110, pc=0o500)
    x_jsrii = xeq_t([0, 0, 0, 0], 0o64400 | 0o120, pc=0o400,
                    mem={0o520: 0o777, 0o777: 0o1234})
    x_mul = xeq_t([5, 3, 4, 0], 0o61020)
    x_div = xeq_t([0, 100, 7, 0], 0o61021)
    x_divo = xeq_t([1, 0, 1, 0], 0o61021)
    x_cyc = xeq_t([1, 0, 0, 0], 0o60003)
    print(f"XEQ ctl: JMP->{x_jmp.xeq_next} JSR a3=0o{x_jsr.a3:o}->{x_jsr.xeq_next} "
          f"JSRII a3=0o{x_jsrii.a3:o}->{x_jsrii.xeq_next} MUL->{x_mul.frames[-1].args[:2]} "
          f"DIV->{x_div.frames[-1].args[:2]} next={x_div.xeq_next} "
          f"overflow next={x_divo.xeq_next} CYCLE->{x_cyc.a0}")
    checks.append(("XEQ control/specials: JMP, JSR, JSRII, MUL, DIV, CYCLE",
                   x_jmp.xeq_next == 0o100 and x_jsr.a3 == 0o501
                   and x_jsr.xeq_next == 0o110 and x_jsrii.a3 == 0o401
                   and x_jsrii.xeq_next == 0o1234
                   and x_mul.frames[-1].args[:2] == [0, 17]
                   and x_div.frames[-1].args[:2] == [2, 14] and x_div.skip is True
                   and x_div.xeq_next == 2 and x_divo.xeq_next == 1
                   and x_divo.skip is False and x_cyc.a0 == 8))

    # 71. XEQ-2 BLT/BLKS/EIR/CONVERT; other I/O words raise
    x_blks = xeq_t([7, 0o100, 0, 0xFFFE], 0o61006)
    x_blt = xeq_t([0o200, 0o300, 0, 0xFFFE], 0o61005,
                  mem={0o201: 11, 0o202: 22})
    x_eir = xeq_t([0, 0, 0, 0], 0o61001)
    conv_mem = {0o1000: 0o2000, 0o2000: 0o100, 0o2001: 0, 0o3000: 0o20,
                0o3001: 1, 0o2777: 0o100000}
    x_conv = xeq_t([0o3000, 0, 0o2000, 0o1000], 0o67000, mem=conv_mem)
    io_bad = False
    try:
        xeq_t([0, 0, 0, 0], 0o61010)
    except ST72Error as e:
        io_bad = "not modelled" in str(e)
    print(f"XEQ more: BLKS 0o77={x_blks.mem.get(0o77)} 0o100={x_blks.mem.get(0o100)}; "
          f"BLT 0o277={x_blt.mem.get(0o277)} 0o300={x_blt.mem.get(0o300)} a0=0o{x_blt.a0:o}; "
          f"EIR->{x_eir.xeq_next} CONVERT 0o3100={x_conv.mem.get(0o3100, 0)} "
          f"a3=0o{x_conv.a3:o}; bad IO raises={io_bad}")
    checks.append(("XEQ BLT/BLKS/EIR/CONVERT work; unknown I/O raises ST72Error",
                   x_blks.mem.get(0o77) == 7 and x_blks.mem.get(0o100) == 7
                   and x_blt.mem.get(0o277) == 11 and x_blt.mem.get(0o300) == 22
                   and x_blt.a0 == 0o203 and x_eir.xeq_next == 1
                   and x_conv.mem.get(0o3100) == 1 and x_conv.a3 == 0o10
                   and x_conv.a1 == 0 and io_bad))

    # 72. EVAL FMODE/BIND: ':x + 2' fetches x and runs the number on the rest
    e72a = Interp(":x + 2")
    e72a.glob["x"] = 5
    r72a = EVAL(e72a)
    e72b = Interp(":x")
    e72b.glob["x"] = 5
    r72b = EVAL(e72b)
    print(f"EVAL bind: ':x + 2' -> {r72a}, ':x' -> {r72b}")
    checks.append(("EVAL FMODE/BIND: ':x + 2' -> 7 and ':x' -> 5",
                   r72a == 7 and r72b == 5))

    # 73. EVAL quote-bind ':"tok' and no-eval ':#name'
    e73a = Interp(':"hello')
    r73a = EVAL(e73a)
    e73b = Interp(":#n + 1")
    e73b.glob["n"] = 4
    r73b = EVAL(e73b)
    print(f"EVAL quote/no-eval: ':\"hello' -> {r73a!r}; ':#n + 1' (n=4) -> {r73b}")
    checks.append(("EVAL ':\"tok' quotes the token; ':#name' looks up without eval",
                   r73a == "hello" and r73b == 5))

    # 74. EVAL '!' FARET: fetch the next token and ARET
    e74 = Interp("! x")
    e74.glob["x"] = 9
    r74 = EVAL(e74)
    print(f"EVAL FARET: '! x' (x=9) -> {r74}")
    checks.append(("EVAL '!' (FARET) fetches the next token and returns it", r74 == 9))

    # 75. EVAL '%' MACH: match, ?-clause match, fallback false, '?' without '%'
    e75a = Interp("% a a 5")
    r75a = EVAL(e75a)
    e75b = Interp("% a b ? % a 7")
    r75b = EVAL(e75b)
    e75c = Interp("% a")
    r75c = EVAL(e75c)
    e75d = Interp("% a b ? 9")
    r75d = EVAL(e75d)
    print(f"EVAL MACH: match->{r75a}; ?-clause '%'->{r75b}; no '?'->{r75c}; "
          f"'?' no '%'->{r75d}")
    checks.append(("EVAL '%' MACH: peek match, ?-clause resume, false, ? resume",
                   r75a == 5 and r75b == 7 and r75c == -1 and r75d == 9))

    # 76. EVAL '?' CONDS: splice the following parenthesised list into the stream
    e76 = Interp("? ( 5 + 2 )")
    r76 = EVAL(e76)
    e76b = Interp("? ( 1 + 2 )")
    r76b = EVAL(e76b)
    print(f"EVAL CONDS: '? ( 5 + 2 )' -> {r76}; '? ( 1 + 2 )' -> {r76b}")
    checks.append(("EVAL '?' (CONDS) splices the list into the message stream",
                   r76 == 7 and r76b == 3))

    # 77. EVAL TORI/ACTIV: a Template (or @DO dict) runs its body as a message;
    #     @CODE n dispatches a CODE slot; unknown punctuation raises ERR1 text
    e77a = Interp("dbl")
    e77a.glob["dbl"] = Template("dbl", 0, ["3", "+", "4"])
    r77a = EVAL(e77a)
    e77b = Interp("m")
    e77b.glob["m"] = {"@TITL": "m", "@DO": ["6", "*", "7"]}
    r77b = EVAL(e77b)
    e77c = Interp("@CODE 32")
    EVAL(e77c)
    e77err = ""
    try:
        EVAL(Interp('"'))
    except ST72Error as e:
        e77err = str(e)
    print(f"EVAL TORI: template '3+4'->{r77a}; @DO dict '6*7'->{r77b}; "
          f"'@CODE 32' trace={e77c.trace}; bad token -> {e77err!r}")
    checks.append(("EVAL TORI/ACTIV runs Template and @DO bodies; @CODE dispatches",
                   r77a == 7 and r77b == 42 and "VFLUSH" in e77c.trace
                   and "ACTIV" in e77a.trace and "symbol has no value." in e77err))

    # 78. RDSCAN on the Msg stream: letters mask (4), stopping at a class boundary,
    #     a partial token keeps its remainder
    r78a = Interp()
    r78a.msg = _msg_from_text("4 hello world 42")
    v78a = RDSCAN(r78a)
    p78a = _peek_token(r78a)
    r78b = Interp()
    r78b.msg = _msg_from_text("4 abc123 x")
    v78b = RDSCAN(r78b)
    p78b = _peek_token(r78b)
    print(f"RDSCAN Msg: letters -> {v78a!r} next={p78a!r}; partial -> {v78b!r} "
          f"next={p78b!r}")
    checks.append(("RDSCAN reads the Msg text: letters mask, remainder token kept",
                   v78a == "hello" and p78a == "world" and v78b == "abc"
                   and p78b == "123"))

    # 79. RDSCAN digits mask (2) and inside EVAL through @CODE 14
    r79 = Interp()
    r79.msg = _msg_from_text("2 42 abc")
    v79 = RDSCAN(r79)
    p79 = _peek_token(r79)
    e79 = Interp("@CODE 14 4 abc 7")
    v79e = EVAL(e79)
    print(f"RDSCAN digits -> {v79!r} next={p79!r}; EVAL '@CODE 14 4 abc 7' -> {v79e}")
    checks.append(("RDSCAN digits mask; EVAL @CODE 14 scans a token then continues",
                   v79 == "42" and p79 == "abc" and v79e == 7
                   and "RDSCAN" in e79.trace))

    # 80. FALS displays as EMPTY (image: `4 = 5` shows EMPTY), and doit evaluates
    #     through EVAL so typed names work (`x _ 5` binds x and shows 5)
    m80 = Interp()
    for ch in "4 = 5\\":
        press(m80, ch)
    m80b = Interp()
    for ch in "x _ 5\\":
        press(m80b, ch)
    print(f"press '4 = 5\\' -> {m80.lines[-1]}, 'x _ 5\\' -> {m80b.lines[-1]} "
          f"GLOB={m80b.glob}")
    checks.append(("FALS displays false; doit runs EVAL (unbound x opens the error "
                   "frame with the message content)",
                   m80.lines[-1] == ("out", "false", False)
                   and m80b.display.error_frame() == {"err": "symbol has no value.",
                                                      "content": "x _ 5", "lines": []}
                   and m80b.lines[-1] == ("in", "x _ 5", True)
                   and "x" not in m80b.glob))

    # 81. TURTL FRM frame clips drawn pixels
    st81 = {"PENDN": 1, "COLOR": 1, "WIDTH": 1, "DIREC": 0, "X": 10, "FX": 0,
            "Y": 10, "FY": 0, "FRM": (10, 20, 0, 100)}
    m81 = Interp("go 30 .")
    m81.inst = st81
    TURTL(m81)
    def px81(x, y):
        return m81.display.pixel(x, y)
    print(f"TURTL FRM (10..20): drawn at 15={px81(15, 10)}, outside at 25={px81(25, 10)}")
    checks.append(("TURTL FRM frame clips the line at xmax",
                   px81(15, 10) and not px81(25, 10)
                   and st81["X"] == 40))

    # 82. atom interning (MKATOM) and ATOM1 "chars" returns the print name
    m82 = Interp(':"x _ 5')
    EVAL(m82)
    atom1 = m82.atoms.get("x")
    m82b = Interp("chars")
    m82b.inst = atom1
    pname = ATOM1(m82b)
    m82c = Interp("x")
    m82c.glob["x"] = 5
    EVAL(m82c)
    m82d = Interp(':"foo')
    EVAL(m82d)
    print(f"ATOM: interned x={atom1!r} ({type(atom1).__name__}); chars -> {pname!r}; "
          f"EVAL 'x'(bound) -> {m82c.value!r}; EVAL 'foo' -> {m82d.value!r} "
          f"({type(m82d.value).__name__})")
    checks.append(("atoms are interned (Atom) and ATOM1 'chars' returns the PNAME",
                   isinstance(atom1, Atom) and atom1 is m82.atoms.get("x")
                   and isinstance(m82d.value, Atom) and pname == "x"
                   and type(pname) is str and m82c.value == 5
                   and "ATOM1" in m82b.trace))

    # 83. STRVE new structure (STV4) and vector subscript load/store
    m83 = Interp("4")
    m83.inst = None
    newvec = STRVE(m83)
    m83b = Interp("[2 _ 42")
    m83b.inst = [None] * 4
    STRVE(m83b)
    m83c = Interp("[2")
    m83c.inst = m83b.inst
    got = STRVE(m83c)
    print(f"STRVE new(4) -> {newvec}; [2 _ 42 -> {m83b.inst}; [2 -> {got}")
    checks.append(("STRVE STV4 makes a new NIL vector; vector [load/store work",
                   newvec == [None, None, None, None]
                   and m83b.inst == [None, None, 42, None] and got == 42))

    # 84. STRVE list eval (STV3/LEVAL): run the vector body through EVAL, '.' -> nil
    m84 = Interp("eval")
    m84.inst = ["3", "*", "4"]
    r84 = STRVE(m84)
    m84b = Interp("eval")
    m84b.inst = ["1", ".", "2"]
    r84b = STRVE(m84b)
    print(f"STRVE eval: ['3','*','4'] -> {r84}; ['1','.','2'] -> {r84b}")
    checks.append(("STRVE list eval runs the body tokens; '.' resets the value",
                   r84 == 12 and r84b == 2))

    # 85. EMPT1 X4 operators: 'or' evaluates and returns the argument; '?' skips its
    #     clause and returns INST (RSELF)
    m85a = Interp("or 5")
    m85a.inst = "EMPTY"
    r85a = EMPT1(m85a)
    m85b = Interp("? 9")
    m85b.inst = "EMPTY"
    r85b = EMPT1(m85b)
    print(f"EMPT1: 'or 5' -> {r85a}; '? 9' -> {r85b}")
    checks.append(("EMPT1 operators: 'or' returns the evaluated argument, '?' RSELF",
                   r85a == 5 and r85b == "EMPTY" and "RSELF" in m85b.trace))

    # 86. SEQNC '% _' (SEQLA): byte store into a string (grows when past the end),
    #     string argument copies its chars, vector stores words
    m86 = Interp("_ 65")
    m86.inst = "abc"
    SEQNC(m86)
    m86b = Interp("_ 90")
    m86b.inst = list("abc")
    m86b.inst = "abc"
    m86b.seqpos = 5
    SEQNC(m86b)
    m86c = Interp("_ s")
    m86c.inst = "hello"
    m86c.glob["s"] = "hi"
    SEQNC(m86c)
    m86d = Interp("_ 42")
    m86d.inst = [0, 0, 0]
    m86d.seqpos = 1
    SEQNC(m86d)
    print(f"SEQNC '% _': byte -> {m86.inst!r} pos {m86.seqpos}; grow -> {m86b.inst!r}; "
          f"string arg -> {m86c.inst!r}; vector -> {m86d.inst}")
    checks.append(("SEQNC '% _' stores a byte (growing the string), copies a string "
                   "argument, stores vector words",
                   m86.inst == "Abc" and m86.seqpos == 1
                   and m86b.inst[:5] == "abc\0\0" and m86b.inst[5] == "Z"
                   and m86c.inst == "hillo" and m86d.inst == [0, 42, 0]))

    # 87. GLOB keys are the interned atoms (the same Atom object as m.atoms[name])
    m87 = Interp(':"x _ 5')
    EVAL(m87)
    key87 = next(iter(m87.glob))
    print(f"GLOB key type={type(key87).__name__}, is m.atoms['x']: "
          f"{key87 is m87.atoms.get('x')}")
    checks.append(("GLOB is keyed by the interned Atom object",
                   isinstance(key87, Atom) and key87 is m87.atoms.get("x")
                   and m87.glob[key87] == 5))

    # 88. nested sublists in list eval: each sublist runs as its own body
    m88 = Interp("eval")
    m88.inst = ["1", ".", ["2", "*", "3"]]
    r88 = STRVE(m88)
    m88b = Interp("eval")
    m88b.inst = [[4, "+", 5]]
    r88b = STRVE(m88b)
    print(f"STRVE list eval nested: ['1','.',['2','*','3']] -> {r88}; "
          f"[[4,'+',5]] -> {r88b}")
    checks.append(("list eval handles nested sublists recursively",
                   r88 == 6 and r88b == 9))

    # 89. STRVE STV4 class choice: SCLAS/string receiver -> new string; else vector
    m89 = Interp("3")
    m89.inst = None
    m89.self_val = "string"
    sv89 = STRVE(m89)
    m89b = Interp("3")
    m89b.inst = None
    vv89 = STRVE(m89b)
    print(f"STV4 new(3): class string -> {sv89!r}; default -> {vv89!r}")
    checks.append(("STV4 creates a string for the string class, a vector otherwise",
                   isinstance(sv89, str) and sv89 == "\0\0\0"
                   and vv89 == [None, None, None]))

    # 90. SEQNC '% contents' returns a copy (SEQCT allocates via SVALOC/SSCAN)
    m90 = Interp("contents")
    m90.inst = [1, 2, 3]
    cp90 = SEQNC(m90)
    cp90.append(4)
    print(f"SEQNC contents copy: {cp90}, original {m90.inst}")
    checks.append(("SEQNC '% contents' returns a fresh copy of a vector",
                   cp90 == [1, 2, 3, 4] and m90.inst == [1, 2, 3]
                   and cp90 is not m90.inst))

    # 91. typed '#': image evaluator skips the '#' token (7 # 3 -> 3; NUM1 leaves it)
    m91 = Interp("7 # 3")
    r91 = EVAL(m91)
    n91 = NUM1(Interp("7 # 3"))
    print(f"EVAL('7 # 3') -> {r91}; NUM1('7 # 3') -> {n91}")
    checks.append(("typed '#' is not the NUM25A operator in the image: EVAL skips it, "
                   "NUM1 returns the number",
                   r91 == 3 and n91 == 7))

    # 92. negative number layout: 7-px bar at x+2..x+8 rows +2/+3, digits from x+10
    m92 = Interp()
    m92.lines = [("in", "", True), ("out", "-1", False)]
    m92.cur = ""
    compose_screen(m92)
    def px92(x, y):
        return m92.display.pixel(x, y)
    bar92 = [px92(x, 544) for x in range(18, 25)]     # line 1 at y=542: bar rows 544-545
    gap92 = [px92(x, 544) for x in (25, 26)]
    print(f"negative layout: bar {bar92}, gap {gap92}, digit x27 row552: {px92(27, 552)}")
    checks.append(("negative output draws the image's 7-px bar and puts digits at x+10",
                   all(bar92) and not any(gap92) and px92(27, 552)
                   and not px92(16, 544)))

    # 93. MOUSE DCB tab word, negative branch: SP 1,1 does not skip MOVR when the tab
    #     word is negative (bit 15 set), so MOVR shifts it right one bit first
    adj93a = _mouse_x_adjust(0o1040)
    adj93b = _mouse_x_adjust(0x8100)               # negative (bit 15): MOVR >> 1
    print(f"MOUSE tab adjust: 0o1040 -> {adj93a}; 0x8100 (MOVR branch) -> {adj93b}")
    checks.append(("MOUSE DCB tab adjust handles the negative-tab MOVR branch",
                   adj93a == 32 and adj93b == (lambda t: (((t & 0o17400) & 0xFF) << 8 | ((t & 0o17400) >> 8)) << 4 & 0xFFFF)((0x8100 >> 1) & 0x7FFF)))

    # 94. scroll window: 12 slots starting at y=514 with the banner as slot 0; after
    #     overflow the banner scrolls away and the oldest visible line sits at y=514
    m94 = Interp()
    m94.lines = [(("in", "3+4", True) if i % 2 == 0 else ("out", "7", False))
                 for i in range(11)]                # 11 lines + input = 12 slots = 13 items
    m94.cur = ""
    compose_screen(m94)
    def px94(x, y):
        return m94.display.pixel(x, y)
    # banner text row 515 is gone (replaced by slot 0 = in line "3+4" prompt box/text)
    banner95 = sum(1 for x in range(40, 160) if px94(x, 515))   # banner text area only
    prompt_top = sum(1 for x in range(16, 32) if px94(x, 514))   # prompt box at y=514
    print(f"scroll window: banner pixels at row 515 = {banner95}; "
          f"slot0 prompt pixels at row 514 = {prompt_top}")
    checks.append(("scroll window: banner scrolls away, oldest visible line at y=514",
                   prompt_top > 0 and banner95 < 10))

    # 95. error frame geometry (measured from nova_emulator for `x _ 5`): frame border
    #     x=62..481 y=526..669, error text on the input row at x=64, "vector:" title
    #     at y=542, 16x9 cursor arrow at x=118, message content at x=134, prompt at 556
    m95 = Interp()
    for ch in "x _ 5\\":
        press(m95, ch)
    def px95(x, y):
        return m95.display.pixel(x, y)
    ok95 = (px95(62, 526) and px95(481, 669) and px95(62, 669) and px95(481, 526)
            and px95(118, 544) and px95(128, 544) and px95(68, 556)
            and not px95(40, 530))
    ef95 = m95.display.error_frame()
    print(f"error frame: border={px95(62, 526)},{px95(481, 669)}; arrow="
          f"{px95(118, 544)}; prompt={px95(68, 556)}; err_frame={ef95}")
    checks.append(("error frame draws the measured border, title line, cursor arrow "
                   "and inner prompt",
                   bool(ok95) and ef95 is not None
                   and ef95["err"] == "symbol has no value."))

    # 96. error frame continuation: the next do-it lines (and results) go inside the
    #     same frame, starting at y=input+28, and the main window is unchanged
    m96 = Interp()
    for ch in "x _ 5\\":
        press(m96, ch)
    for ch in "4+5\\":
        press(m96, ch)
    ef96 = m96.display.error_frame()
    print(f"error frame continuation: lines={ef96['lines'] if ef96 else None}")
    checks.append(("error frame continues: next input/result append inside the frame",
                   ef96 is not None
                   and ef96["lines"] == [("in", "4+5", True),
                                         ("out", "9", False)]
                   and m96.lines == [("in", "x _ 5", True)]))

    # 97. FLOAT.SR decimal literals and display: up to 9 significant digits, always
    #     with a point (measured: 4.0 -> "4.0", 1.0/3 -> "0.333333333", 10.0/3 ->
    #     "3.33333333", 1.5+2 -> "3.5", 1.5<1.4 -> false)
    def run97(line):
        mm = Interp()
        for ch in line + "\\":
            press(mm, ch)
        return mm
    outs97 = {ln: [t for k, t, _ in run97(ln).lines if k == "out"]
              for ln in ("4.0", "1.0 / 3", "10.0 / 3", "1.5 + 2", "1.5 < 1.4",
                         "1.5 + 2 + 3", "2.75 fpart", "2.75 ipart", "1.5 ipart + 1")}
    print(f"float outputs: {outs97}")
    checks.append(("FLOAT literals/ops/ipart/fpart with the image's 9-digit display",
                   outs97 == {"4.0": ["4.0"], "1.0 / 3": ["0.333333333"],
                              "10.0 / 3": ["3.33333333"], "1.5 + 2": ["3.5"],
                              "1.5 < 1.4": ["false"], "1.5 + 2 + 3": ["6.5"],
                              "2.75 fpart": ["0.75"], "2.75 ipart": ["2"],
                              "1.5 ipart + 1": ["2"]}))

    # ---- source-based model checks, not image parity (see SOURCE_BASED_CHECKS) ----
    # 98. ALLOC.SR/CODE.SR MKINSC: AC0=SIZE(TOTAL), AC1=CLASS -> word 0 class,
    #     words 1..SIZE-1 nil (ISNEWC passes class size + 1)
    #     Source-based model check, not image parity: the running image never exercised
    #     the allocator overflow table (docs/NEGATIVES.md).
    m98 = Interp()
    t98 = Template("box", 3)
    inst98 = MKINSC(m98, 4, t98)
    bad98 = False
    try:
        MKINSC(m98, 0, t98)
    except ST72Error:
        bad98 = True
    inst98.set_field(1, 77)
    print(f"MKINSC: {inst98}; bad size raised={bad98}")
    checks.append(("MKINSC lays out word 0 = class pointer, words 1.. nil; size 0 rejected",
                   isinstance(inst98, Instance) and inst98.words[0] is t98
                   and inst98.fields == [None, 77, None] and inst98.field(1) == 77
                   and inst98.refs == 1 and bad98))

    # 99. DSPCH modes 1..8 (DSPCH.SR jump table JMPTBA): frame buffer, clear frame/
    #     window replies, show/scroll, find token/char/word vectors
    #     Source-based model check, not image parity: exact DSPCH scan conversion was
    #     never recovered from the running image (docs/NEGATIVES.md).
    m99 = Interp()
    m99.display.set_frame_rect((16, 528, 300, 42))
    m99.display.set_window_rect((0, 520, 512, 60))
    m99.display.set_frame_text("abc def")
    m99.display.set_frame_last(7)
    r_show = dspch_dispatch(m99, 3)                 # SHOW
    r_scrol = dspch_dispatch(m99, 2)                # SCROL
    m99.display.set_frame_text("abc def")           # restore content
    m99.display.set_frame_text("abc def\nl2")
    r_tok = dspch_dispatch(m99, 6, 45, 528)         # FDTOK: 'def' is token 2
    r_chr = dspch_dispatch(m99, 7, 45, 528)         # FDCHR: index 4
    r_wrd = dspch_dispatch(m99, 8, 45, 528)         # FDWRD: index 4
    m99.display.set_frame_text("")
    r_nofind = dspch_dispatch(m99, 6, 45, 528)
    m99.display.set_frame_text("abc")
    m99.display.set_window_rect((0, 0, 10, 10))
    r_offwin = dspch_dispatch(m99, 7, 45, 528)
    m99.display.set_window_rect((0, 520, 512, 60))
    m99.display.set_frame_rect((16, 528, 300, 42))
    r_fcl = dspch_dispatch(m99, 4)                  # FCLER
    r_wcl = dspch_dispatch(m99, 5)                  # WCLER
    r_clr = dspch_dispatch(m99, 1)                  # CLEARS
    r_un = dspch_dispatch(m99, 9)                   # UNIMP
    print(f"DSPCH modes: show={r_show} scrol={r_scrol} tok={r_tok} chr={r_chr} "
          f"wrd={r_wrd} nofind={r_nofind} offwin={r_offwin} fcl={r_fcl} wcl={r_wcl} "
          f"clr={r_clr} unimp={r_un} buf={m99.display.frame_text()!r} "
          f"last={m99.display.frame_last()}")
    checks.append(("DSPCH modes 1-8: SHOW/SCROL/CLEARS and FCLER/WCLER replies; "
                   "FDTOK/FDCHR/FDWRD return the four-word vector",
                   r_show == 0 and r_scrol == 0 and r_fcl == 0 and r_wcl == 0
                   and r_clr == 0 and r_un == -1 and m99.display.frame_text() == ""
                   and m99.display.frame_last() == 0
                   and r_tok == [2, 41, 19, 528]      # a6 b8 c7 sp4 -> d at x=41
                   and r_chr == [4, 41, 7, 528]       # 'd' width 7
                   and r_wrd == [4, 41, 19, 528]      # 'def' 7+7+5
                   and r_nofind == [-1, 0, 0, 0]
                   and r_offwin == [-2, 0, 0, 0]))

    ok = all(v for _, v in checks)
    for n, v in checks:
        print(f"  [{'PASS' if v else 'FAIL'}] {n}")
    print(f"{sum(v for _, v in checks)}/{len(checks)} st72-handlers checks passed")
    RESULTS.clear()
    RESULTS.extend(checks)
    return bool(ok)
