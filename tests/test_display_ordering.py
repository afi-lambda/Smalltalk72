"""Ordering tests at the model/display seam (Phase 4 of the architecture plan).

These tests use the real headless `Display` and a recording subclass injected into
`Interp` — no monkeypatching of imports or module globals.  They protect only the
ordering that is observable, not an exact transcript of every renderer call:

- the typed-character echo is drawn before the do-it result;
- error-frame continuation appends the next input/result before the next compose, and
  closing the frame returns composition to the main window;
- pixel writes and clear are visible at the next existing read/compose point.
"""
from __future__ import annotations

import os
import sys

TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

from st72.display import Display        # noqa: E402
from st72.model import (                # noqa: E402
    Interp,
    JUNTA,
    STCLR,
    Frame,
    press,
)


class RecordingDisplay(Display):
    """Real display that records the operations the model asks for, in order."""

    __slots__ = ("events",)

    def __init__(self) -> None:
        self.events: list[tuple] = []
        super().__init__()

    def draw_text(self, text: str, x: int | None = None, y: int | None = None) -> int:
        self.events.append(("text", text))
        return super().draw_text(text, x, y)

    def draw_out_text(self, text: str, x: int, ybase: int) -> int:
        self.events.append(("out-text", text))
        return super().draw_out_text(text, x, ybase)

    def compose(self, lines, cur: str) -> list[int]:
        self.events.append(("compose", tuple(lines), cur))
        return super().compose(lines, cur)

    def open_error_frame(self, err: str, content: str) -> None:
        self.events.append(("open-error", err, content))
        super().open_error_frame(err, content)

    def add_error_line(self, kind: str, text: str, bar: bool) -> None:
        self.events.append(("error-line", kind, text, bar))
        super().add_error_line(kind, text, bar)

    def close_error_frame(self) -> None:
        self.events.append(("close-error",))
        super().close_error_frame()


def _of(d: RecordingDisplay, kind: str) -> list[tuple]:
    return [e for e in d.events if e[0] == kind]


def test_echo_is_drawn_before_the_result() -> None:
    d = RecordingDisplay()
    m = Interp(display=d)
    for ch in "3+4\\":
        press(m, ch)
    texts = [e[1] for e in _of(d, "text")]
    assert texts == ["3", "+", "4", "7"]        # echo, then the result
    composes = _of(d, "compose")
    assert len(composes) == 4                   # one observation point per press
    assert composes[-1][1] == (("in", "3+4", True), ("out", "7", False))
    assert composes[-1][2] == ""
    # every echo is composed before the next key, and the result is composed too
    assert d.events.index(("text", "3")) < d.events.index(("text", "7"))
    assert d.events.index(("text", "7")) < d.events.index(composes[-1])


def test_error_frame_continuation_and_close() -> None:
    d = RecordingDisplay()
    m = Interp(display=d)
    for ch in "x _ 5\\":
        press(m, ch)
    opened = _of(d, "open-error")
    assert opened == [("open-error", "symbol has no value.", "x _ 5")]
    assert _of(d, "compose")[-1][1] == (("in", "x _ 5", True),)

    start = len(d.events)
    for ch in "4+5\\":
        press(m, ch)
    lines = _of(d, "error-line")
    assert lines == [("error-line", "in", "4+5", True),
                     ("error-line", "out", "9", False)]
    # the continuation is appended during the do-it key, before that key's compose
    assert d.events.index(lines[0]) > start
    assert d.events.index(lines[1]) > d.events.index(lines[0])
    after = [i for i, e in enumerate(d.events)
             if e[0] == "compose" and i > d.events.index(lines[1])]
    assert after, "no compose observed after the error-frame continuation"
    assert m.lines == [("in", "x _ 5", True)]    # main window unchanged

    # closing the frame is a display transition the model calls on the non-error path;
    # the next compose shows the main window and its current input line again
    m.display.close_error_frame()
    m.display.compose(m.lines, "2*3")
    assert _of(d, "compose")[-1][1] == (("in", "x _ 5", True),)
    assert _of(d, "compose")[-1][2] == "2*3"
    assert m.display.error_frame() is None


def test_pixel_write_and_clear_are_visible_at_the_next_read_or_compose() -> None:
    m = Interp()
    d = m.display
    d.set_pixel(0, 0)
    assert d.pixel(0, 0) and d.word(0) == 0x8000          # read-after-write, no flush
    d.clear()
    assert d.word(0) == 0                                 # clear seen at the next read

    # a display rectangle write is visible at the next read ...
    m.frames.append(Frame("eval", [0, 16, 0, 1, 0o177777]))
    STCLR(m)
    assert d.word(0) == 0xFFFF and d.pixel(0, 0)

    # ... and JUNTA's clear is visible at the next framebuffer read
    r, g = 20, 600
    d.set_pixel(r, g)
    assert d.pixel(r, g)
    JUNTA(m)
    assert not any(d.framebuffer())

    # the next existing compose point rebuilds the frame (prompt box at y=528)
    press(m, "3")
    assert d.pixel(21, 528)
