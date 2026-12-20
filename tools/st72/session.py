"""Console session transaction for the Python Smalltalk-72 model.

Phase 1 of `docs/PLAN_ui_evaluation_separation.md` moved `press` here, unchanged,
from `st72.model`.  It is an ordinary function, not a `Session` object: one key
through the model (put_kb + keyboard_loop), with the host character mapping, the
output checkpoint, the existing `ST72Error` catch scope, transcript/error-frame
continuation policy and the `compose` call.  Runtime direction is
`session -> model -> display -> constants`; `model` never imports this module.
"""

from __future__ import annotations

from st72.model import Frame, Interp, ST72Error, _tokenize, keyboard_loop, put_kb


def press(m: Interp, ch: str) -> Interp:
    """One key through the model: put_kb + keyboard_loop; the typed line and its
    result (or an error line) become m.lines entries on do-it, and the display is
    recomposed.  On ST72Error the line shows "error: ..." and the evaluator state is
    reset to idle (like a fresh Interp)."""
    code = 10 if ch in ("\\", "\n") else ord(ch)
    before = len(m.out)
    err: Exception | None = None
    put_kb(m, code)
    try:
        keyboard_loop(m)
    except ST72Error as e:
        err = e
    new = "".join(m.out[before:])
    if code == 10:                                   # do-it: echo line, result line, new line
        typed = m.cur
        if m.display.error_frame() is not None:
            # inside the open error frame: lines continue at y=input+28 (slot 0)
            if err is not None:
                m.display.add_error_line("in", typed, True)
                m.display.add_error_line("out", str(err), False)
            else:
                m.display.add_error_line("in", typed, True)
                m.display.add_error_line("out", new, False)
            m.buf = ""
            m.cur = ""
            m.out = []
            m.msg = None
            m.display.compose(m.lines, m.cur)
            return m
        m.lines.append(("in", typed, True))
        if err is not None:
            # the image prints the error at x=64 on the input row and opens the
            # "vector:" frame with the message content (no separate error line)
            m.display.open_error_frame(str(err), " ".join(_tokenize(typed)))
            m.buf = ""
            m.cur = ""
            m.value = None
            m.last_result = None
            m.frames = [Frame("eval")]
            m.pos = 0
            m.src = ""
            m.waiting = False
            m.out = []
            m.msg = None
        else:
            m.display.close_error_frame()
            m.lines.append(("out", new, False))
        m.cur = ""
        if len(m.lines) > 200:                       # keep the history bounded; the
            del m.lines[:-200]                       # window shows the last 12 slots
    else:
        m.cur += new or ch
    m.display.compose(m.lines, m.cur)
    return m
