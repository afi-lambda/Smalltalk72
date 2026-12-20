"""Ordering tests at the model/display seam (Phase 4 of the architecture plan).

These tests use the real headless `Display` and a recording subclass injected into
`Interp` — no monkeypatching of imports or module globals.  They protect only the
ordering that is observable, not an exact transcript of every renderer call:

- the typed-character echo is drawn before the do-it result;
- error-frame continuation appends the next input/result before the next compose, and
  closing the frame returns composition to the main window;
- pixel writes and clear are visible at the next existing read/compose point.

Phase 0 of `docs/PLAN_ui_evaluation_separation.md` adds characterization cases for the
`press` console transaction itself (see the audit block there): the non-enter echo, a
successful line, a caught evaluator error, a handler's QERR text, the already-open
continuation branch, pending keyboard input across an error, the 200-line history cap,
and direct `doit` without any console module. Each case pins one read/write/reset
detail the move of `press` must not change.
"""
from __future__ import annotations

import os
import sys

import pytest

TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

from st72.display import Display, ErrFrame   # noqa: E402
from st72.model import (                     # noqa: E402
    Interp,
    JUNTA,
    ST72Error,
    STCLR,
    Frame,
    FileState,
    XPAND,
    doit,
    put_kb,
)
from st72.session import press              # noqa: E402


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


# ---------------------------------------------------------------------------------
# Phase 0 of docs/PLAN_ui_evaluation_separation.md: characterization of the `press`
# console transaction (read/write/reset order), before `press` moves to session.py.
# ---------------------------------------------------------------------------------
def test_typing_a_key_echoes_then_composes_and_waits() -> None:
    """Non-enter key: echo at the output cursor, then exactly one compose.

    The echo is the *model's* DSPCH echo path, so it reaches `m.out` and `m.cur`, and
    the press ends with one composition of the live transcript.
    """
    d = RecordingDisplay()
    m = Interp(display=d)
    press(m, "3")
    assert d.events == [("text", "3"), ("compose", (), "3")]
    assert (m.buf, m.cur, m.out, m.lines) == ("3", "3", ["3"], [])
    assert m.waiting is True                     # the idle loop returned from TTGETC
    assert (m.kbpr, m.kbpw) == (0o61, 0o61)      # the key was consumed: PR advanced, PW kept
    assert m.kbq[0o60] == ord("3")               # the queue cell itself is not cleared


def test_do_it_shows_the_result_before_the_final_compose() -> None:
    """Successful line: echo, result DSPCH, then one compose carrying both lines.

    A move of `compose` before the result DSPCH, or of the result out of `doit`, would
    break the last event of the transaction and the composed `lines` snapshot.
    """
    d = RecordingDisplay()
    m = Interp(display=d)
    for ch in "3+4\\":
        press(m, ch)
    composes = _of(d, "compose")
    assert len(composes) == 4                              # one observation point per key
    assert [e[1] for e in _of(d, "text")] == ["3", "+", "4", "7"]
    assert composes[-1][1] == (("in", "3+4", True), ("out", "7", False))
    assert composes[-1][2] == ""
    assert d.events.index(("text", "7")) < d.events.index(composes[-1])
    # the do-it compose is the transaction's last model action; only drawing done inside
    # that compose follows it
    compose_at = d.events.index(composes[-1])
    assert compose_at < len(d.events) - 1
    assert not [e for e in d.events[compose_at + 1:]
                if e[0] in ("compose", "open-error", "error-line", "close-error")]

    assert m.lines == [("in", "3+4", True), ("out", "7", False)]
    assert (m.buf, m.cur) == ("", "")
    assert m.out == ["3", "+", "4", "7"]                   # the normal path keeps m.out
    assert m.last_result == 7
    assert m.value == 0                                    # the idle loop's next KYBD zeroes VALUE
    assert ("close-error",) in d.events                    # called on this path (no frame open)
    assert m.display.error_frame() is None


def test_caught_evaluator_error_resets_only_evaluator_state() -> None:
    """`ST72Error` on do-it: the in line and the frame open, the evaluator is reset,
    and the machine-visible state (queue, storage, mouse, `dhite`) keeps identity.
    """
    d = RecordingDisplay()
    m = Interp(display=d)
    m.files["f"] = FileState(words=[1, 2], pos=2, ro=True)
    store, fstate = m.files, m.files["f"]
    m.file_in, m.tget = "text", "FGET"
    m.glob["g"] = 5
    glob = m.glob
    m.mem[100] = 7
    mem = m.mem
    m.mouse.set_position(100, 20)
    m.mouse.set_button(0o177776)
    m.frames.append(Frame("eval", [100]))
    XPAND(m)                                               # .DHITE 684 -> 584
    assert m.dhite == 584

    for ch in "x _ 5\\":
        press(m, ch)

    assert _of(d, "open-error") == [("open-error", "symbol has no value.", "x _ 5")]
    assert _of(d, "error-line") == [] and _of(d, "close-error") == []
    opened = d.events.index(_of(d, "open-error")[0])
    assert opened < len(d.events) - 1
    assert d.events[-1] == ("compose", (("in", "x _ 5", True),), "")
    assert m.lines == [("in", "x _ 5", True)]              # no out line on the error branch

    # cleared by the reset (never by constructing a new Interp)
    assert (m.buf, m.cur, m.out, m.msg, m.src, m.pos) == ("", "", [], None, "", 0)
    assert m.value is None and m.last_result is None and m.waiting is False
    assert len(m.frames) == 1 and m.frames[0].mode == "eval" and m.frames[0].args == []

    # kept: identity where the object is retained, content where it is a value
    assert m.files is store and m.files["f"] is fstate
    assert fstate == FileState(words=[1, 2], pos=2, ro=True)
    assert (m.file_in, m.tget) == ("text", "FGET")
    assert m.glob is glob and m.glob["g"] == 5
    assert m.mem is mem and m.mem[100] == 7
    assert (m.mouse.position(), m.mouse.read(8), m.mouse.read(9)) == ((100, 20), 68, 20)
    assert m.dhite == 584
    assert (m.kbpr, m.kbpw) == (0o66, 0o66)                # only this key was consumed
    assert m.display.error_frame() == ErrFrame("symbol has no value.", "x _ 5", [])


def test_handler_qerr_text_opens_the_same_frame() -> None:
    """No handler opens a frame: it raises `ST72Error` with its QERR text, and `press`
    is what turns it into `Display.open_error_frame`.  FILIN (CODE 16) with no file
    argument is such a handler, reachable from a typed line.
    """
    d = RecordingDisplay()
    m = Interp(display=d)
    for ch in "@CODE 16\\":
        press(m, ch)
    assert _of(d, "open-error") == [("open-error", "filin choked!", "@CODE 16")]
    assert d.events[-1] == ("compose", (("in", "@CODE 16", True),), "")
    assert m.lines == [("in", "@CODE 16", True)]
    assert m.display.error_frame() == ErrFrame("filin choked!", "@CODE 16", [])
    assert m.tget == "TTGET" and m.file_in is None         # the handler's own restore
    assert m.last_result is None and m.value is None


def test_continuation_appends_inside_the_open_frame_not_the_main_history() -> None:
    """Already-open continuation: the in/out pair goes to the display's frame record,
    before that key's compose; the main history, the live input and the machine
    frames are untouched, and an error there does not reset `last_result`.
    """
    d = RecordingDisplay()
    m = Interp(display=d)
    for ch in "x _ 5\\":
        press(m, ch)
    m.frames.append(Frame("apply"))              # retained machine state the branch must not rebuild
    frames = m.frames
    main = list(m.lines)

    start = len(d.events)
    for ch in "4+5\\":
        press(m, ch)
    tail = d.events[start:]
    lines = [e for e in tail if e[0] == "error-line"]
    assert lines == [("error-line", "in", "4+5", True), ("error-line", "out", "9", False)]
    composes = [e for e in tail if e[0] == "compose"]
    compose_at = tail.index(composes[-1])        # unique: the do-it compose has cur ""
    assert tail[compose_at][1] == tuple(main)    # the main window is unchanged ...
    assert tail[compose_at][2] == ""             # ... and the text never becomes the live input
    assert tail.index(lines[0]) < tail.index(lines[1]) < compose_at
    assert not [e for e in tail[compose_at + 1:] if e[0] in ("compose", "error-line")]

    assert m.lines == main
    assert m.frames is frames and len(frames) == 2
    assert (m.out, m.buf, m.cur) == ([], "", "")
    assert m.last_result == 9
    assert not [e for e in tail if e[0] == "close-error"]   # the frame stays open
    assert m.display.error_frame() == ErrFrame(
        "symbol has no value.", "x _ 5", [("in", "4+5", True), ("out", "9", False)])

    # an error inside the open frame is appended there too, and keeps the observation
    for ch in "@CODE 16\\":
        press(m, ch)
    assert m.display.error_frame().lines[-2:] == [("in", "@CODE 16", True),
                                                  ("out", "filin choked!", False)]
    assert m.lines == main and m.last_result == 9


def test_pending_input_survives_a_caught_error_and_the_in_line_reads_cur() -> None:
    """A queue that already holds a line when the error is caught is not flushed, and
    `press` reports `m.cur` (its own echo text), not the machine's `m.buf`.
    """
    d = RecordingDisplay()
    m = Interp(display=d)
    for ch in "x _ 5\n":
        put_kb(m, ord(ch))
    press(m, "\n")                               # the host's next key, with input still queued
    assert (m.kbpr, m.kbpw) == (0o66, 0o67)      # six characters consumed, the host key pending
    assert m.kbq[0o66] == 10
    assert m.display.error_frame() is not None
    assert m.lines == [("in", "", True)]        # m.cur was never written: only press writes it
    assert m.display.error_frame().content == ""


def test_do_it_history_is_capped_at_200_lines() -> None:
    """The cap is applied in the do-it branch after appending, so 210 empty lines keep
    the last 200 entries and drop the oldest pair from the top.
    """
    d = RecordingDisplay()
    m = Interp(display=d)
    for _ in range(210):
        press(m, "\n")
    assert len(m.lines) == 200
    assert m.lines[0] == ("in", "", True)
    assert m.lines[-1] == ("out", "0", False)


def test_direct_doit_skips_the_console_transaction() -> None:
    """`doit` alone assigns `last_result` and shows the result, but writes no lines,
    no `cur` and composes nothing; an exception there leaves the previous observation.
    """
    d = RecordingDisplay()
    m = Interp(display=d)
    assert doit(m, "6*7") == 42
    assert (m.last_result, m.out, m.lines, m.cur) == (42, ["42"], [], "")
    assert _of(d, "compose") == []
    assert _of(d, "text") == [("text", "42")]

    with pytest.raises(ST72Error, match="symbol has no value"):
        doit(m, "x _ 5")
    assert m.last_result == 42                   # only press resets it
    assert m.value == 0
    assert m.display.error_frame() is None
    # direct doit never loads the console module (fresh process: this test module
    # itself imports press from st72.session above)
    import subprocess
    repo = os.path.dirname(TOOLS)
    probe = ("import sys; sys.path.insert(0, 'tools'); "
             "import st72.model as M; m = M.Interp(); M.doit(m, '6*7'); "
             "print('st72.session' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", probe], cwd=repo, check=True,
                         capture_output=True, text=True).stdout.strip()
    assert out == "False"
