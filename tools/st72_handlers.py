#!/usr/bin/env python3
"""Compatibility facade + CLI for the Python Smalltalk-72 model.

The production code moved into the `st72` package in Phase 3 of
`docs/PLAN_model_architecture.md`:

    tools/st72/constants.py   image/layout constants shared by model and renderer
    tools/st72/display.py     framebuffer, glyph/pixel writes, presentation geometry
    tools/st72/model.py       Interp, data types, tokenizer/EVAL, dispatch, handlers
    tools/st72/session.py     console transaction (`press`)

This module re-exports every name the old single-file module defined, from those
modules, so existing callers (`st72_checks`, `st72_pygame`, `eval_parity`,
`display_parity`, `diagrams_handlers`, `baseline_manifest`, `quality`, `tests/`) keep
working unchanged. The re-exported objects are the package's objects: one canonical
module identity, no type here is defined twice.

Usage (unchanged):
    python3 tools/st72_handlers.py              # the 99 model checks (st72_checks.run_all)
    python3 tools/st72_handlers.py --verify     # same; exit 1 on failure
    python3 -m pytest tests/ -q                 # same checks, one pytest case each
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:                            # run from anywhere / imported by pytest
    sys.path.insert(0, HERE)

import st72_font                                    # noqa: E402,F401  image glyph bitmaps (re-export)

from st72.constants import (  # noqa: E402,F401  - re-export (Phase 3 facade)
    BOX_BOTTOM,
    BOX_LEFT,
    BOX_RIGHT,
    BOX_TOP,
    ERR_CURSOR,
    FRAME_H,
    FRAME_LEFT,
    FRAME_RIGHT,
    LINE_H,
    LINE_Y0,
    N_LINES,
    OUT_X,
    PROMPT_BOX,
    PROMPT_X,
    RASTER,
    SCREEN_H,
    SCREEN_W,
    TEXT_X,
    WINDOW_SLOTS,
    WINDOW_Y0,
)

from st72.display import (  # noqa: E402,F401  - re-export (Phase 3 facade)
    CONVERT,
    Display,
    DspFrame,
    ErrFrame,
    _draw_error_frame,
    _draw_glyph_at,
    _draw_out_text,
    _draw_text,
    _glyph_width,
    _rect_apply,
    _rect_move,
    _set_pixel,
    _turtle_line,
    _turtle_setpix,
    compose_screen,
)

from st72.model import (  # noqa: E402,F401  - re-export (Phase 3 facade)
    AGAIN,
    APLY1,
    APRET,
    ARET,
    ATOM1,
    Atom,
    CHOKE,
    CLEARS,
    CTYP,
    CTYP_RANGES,
    DONE1,
    DSPCH,
    DSPCH_MODES,
    EMPT1,
    EQ1,
    ERET,
    EVAL,
    FALS,
    FCLER,
    FCODE,
    FDCHR,
    FDTOK,
    FDWRD,
    FECH,
    FET1,
    FILIN,
    FOR1,
    FPCOD,
    FP_OPS,
    FalsVal,
    FileHandle,
    FileState,
    Frame,
    GET1,
    HANDLERS,
    Handler,
    IMPLEMENTED,
    INRET,
    INTN,
    INTNR,
    ISNEW,
    Instance,
    Interp,
    JUNTA,
    KBCKC,
    KYBD,
    LEECH,
    MAT1,
    MEM1,
    MKINSC,
    MOUSE,
    MouseInput,
    Msg,
    NATMS,
    NULL,
    NUM1,
    NUM20,
    NUM21,
    NUM22,
    NUM23,
    NUM24,
    NUM24A,
    NUM25,
    NUM25A,
    NUM26,
    NUM26A,
    NUM27,
    NUM30,
    NUM31,
    NUM32,
    NUM33,
    ONEWAY,
    OPS,
    PEEKR,
    POPRP,
    PUT1,
    QFET,
    QUOT1,
    RDSCAN,
    READ1,
    RFALSE,
    RPT1,
    RSELF,
    RSELFC,
    SCROL,
    SEQNC,
    SHOW,
    SSCOD,
    ST72Error,
    STBCL,
    STBLT,
    STCLR,
    STCMP,
    STOP,
    STRVE,
    SVAL,
    SVLI,
    TAB1,
    TO1,
    TOKEN_RE,
    TTGETC,
    TURTL,
    TWOWAY,
    Template,
    TurtleState,
    USERL,
    VFLUSH,
    WCLER,
    X1,
    X4,
    X8,
    XEQ,
    XPAND,
    _Again,
    _Done,
    _activate,
    _arg_int,
    _argv_addr,
    _bind,
    _dsp_find,
    _dsp_lines,
    _eval_body,
    _fmode,
    _intern_atom,
    _list_eval,
    _load_table,
    _mach,
    _mouse_x_adjust,
    _msg_from_text,
    _next_token,
    _not_yet,
    _nova_eff_addr,
    _nova_exec,
    _nova_exec_alu,
    _num_apply,
    _peek_after,
    _peek_token,
    _read_list,
    _s16,
    _to_float,
    _tokenize,
    _tori,
    build_registry,
    cur,
    dispatch,
    doit,
    dspch_dispatch,
    eval_number,
    keyboard_loop,
    put_kb,
)

from st72.session import press  # noqa: E402,F401  - re-export (Phase 1 session home)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()

    # Phase 1 (docs/PLAN_model_architecture.md): the 99 model checks live in
    # tools/st72_checks.py -- one authoritative check set for this CLI and for the
    # pytest adapter under tests/.  The output and the exit status are unchanged.
    import st72_checks  # noqa: PLC0415 - imported late: st72_checks imports this façade

    ok = st72_checks.run_all()
    return 0 if (ok or not args.verify) else 1


if __name__ == "__main__":
    # Run as a script: register this module under its import name first, so that
    # st72_checks (imported by main) reuses it instead of loading a second copy with
    # duplicate class objects.  One canonical module identity (ARCHITECTURE.md §13.2).
    sys.modules.setdefault("st72_handlers", sys.modules[__name__])
    sys.exit(main())
