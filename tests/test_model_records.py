"""Focused tests for the Phase 5 typed records (model/data-model ownership).

`docs/PLAN_model_architecture.md` Phase 5 turns the remaining dict-key state into
small typed records: `MouseInput` (already a slots class, now exercised as a port),
`ErrFrame` (display), `FileState`/`FileHandle` (FCODE's store and INST handle) and
`TurtleState` (TURTL's `m.inst`).  These tests pin the read/consume, snapshot, file and
turtle semantics the 99 checks rely on; they do not replace those checks and leave their
descriptions, order and outcomes untouched.

Headless: the real `Display`/`Interp` are used; no pygame import and no monkeypatching.
"""
from __future__ import annotations

import os
import sys

import pytest

TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

from st72.display import Display, DspFrame, ErrFrame    # noqa: E402
from st72.model import (                            # noqa: E402
    FCODE,
    MOUSE,
    ST72Error,
    TURTL,
    FileHandle,
    FileState,
    Frame,
    Interp,
    MouseInput,
    TurtleState,
)


# --------------------------------------------------------------- mouse read port
def test_mouse_read_is_active_low_and_does_not_consume() -> None:
    port = MouseInput()
    assert [port.read(a) for a in range(8)] == [0] * 8      # default button word ~0
    port.set_button(0o177776)                              # bit 0 low = button 1
    assert port.read(1) == 1 and port.read(2) == 0
    assert port.read(1) == 1                               # a read consumes nothing

    port.set_position(123, 45)
    assert port.read(8) == 123 - 32                        # default DCB tab word 0o1040
    assert port.read(9) == 45
    port.set_tab(0)
    assert port.read(8) == 123
    assert port.position() == (123, 45)


def test_mouse_handler_uses_the_port_without_mutating_it() -> None:
    m = Interp()
    m.mouse.set_position(100, 20)
    m.mouse.set_button(0o177776)
    m.frames.append(Frame("eval", [8]))
    assert MOUSE(m) == 100 - 32
    m.frames.append(Frame("eval", [9]))
    assert MOUSE(m) == 20
    assert m.mouse.position() == (100, 20)
    assert m.mouse.button() == 0o177776


# --------------------------------------------------------------- error frame record
def test_error_frame_open_add_close_is_a_snapshot_transition() -> None:
    d = Display()
    assert d.error_frame() is None
    d.open_error_frame("symbol has no value.", "x _ 5")
    frame = d.error_frame()
    assert isinstance(frame, ErrFrame)
    assert frame == ErrFrame("symbol has no value.", "x _ 5", [])

    # the returned record is a snapshot: mutating it does not change the display
    frame.lines.append(("in", "4+5", True))
    assert d.error_frame() == ErrFrame("symbol has no value.", "x _ 5", [])

    d.add_error_line("in", "4+5", True)
    d.add_error_line("out", "9", False)
    assert d.error_frame() == ErrFrame(
        "symbol has no value.", "x _ 5",
        [("in", "4+5", True), ("out", "9", False)])

    d.close_error_frame()
    assert d.error_frame() is None


def test_error_frame_lines_append_only_while_open() -> None:
    d = Display()
    d.add_error_line("in", "ignored", False)               # no frame: no effect
    assert d.error_frame() is None
    d.open_error_frame("err", "content")
    d.add_error_line("out", "1", False)
    d.close_error_frame()
    d.add_error_line("out", "2", False)
    assert d.error_frame() is None


# --------------------------------------------------------------- display frame cells
def test_dsp_frame_cells_are_typed_records() -> None:
    dsp = DspFrame()
    assert (dsp.buf, dsp.last, dsp.frame, dsp.window, dsp.mood) == ("", 0, None, None, 0)
    dsp.buf, dsp.last = "hello", 5
    dsp.frame = (0, 0, 10, 20)
    dsp.window = (5, 5, 10, 20)
    assert DspFrame._rect_inter(dsp.frame, dsp.window) == (5, 5, 5, 15)
    assert DspFrame._rect_inter(None, dsp.window) is None
    assert DspFrame._rect_inter((0, 0, 1, 1), (2, 2, 1, 1)) is None


# --------------------------------------------------------------- FCODE file records
def test_file_state_defaults_and_mutation() -> None:
    f = FileState()
    assert (f.words, f.pos, f.ro) == ([], 0, False)
    f.words.extend([1, 2])
    f.pos = 2
    f.ro = True
    assert (f.words, f.pos, f.ro) == ([1, 2], 2, True)


def test_fcode_enters_a_file_state_and_keeps_handle_identity() -> None:
    m = Interp()
    handle = FileHandle("f1")
    m.inst = handle
    m.value = 3
    FCODE(m)                                                # ENTR
    assert isinstance(m.files["f1"], FileState)
    assert m.files["f1"].words == [] and m.files["f1"].pos == 0

    m.src, m.pos, m.value = "0 2", 0, 5
    FCODE(m)                                                # SETWB page 0 char 2
    assert m.files["f1"].pos == 2

    m.src, m.pos, m.value = "4660", 0, 7
    FCODE(m)                                                # PUTW
    assert m.files["f1"].words == [0, 0, 4660]
    assert m.files["f1"].pos == 3

    m.src, m.pos, m.value = "0 2", 0, 4
    FCODE(m)                                                # SETRB
    m.value = 6
    assert FCODE(m) == 4660                                 # GETW
    assert m.files["f1"].pos == 3
    stored = m.files["f1"]

    m.src, m.pos, m.value = "b", 0, 23
    m.glob["b"] = "renamed"
    FCODE(m)                                                # RENM
    assert handle.name == "renamed"
    assert m.files["renamed"] is stored and "f1" not in m.files


def test_fcode_read_only_file_and_bad_handle() -> None:
    m = Interp()
    m.inst = FileHandle("ro")
    m.value = 3
    FCODE(m)
    m.files["ro"].ro = True
    m.src, m.pos, m.value = "1", 0, 7
    with pytest.raises(ST72Error, match="read-only"):
        FCODE(m)                                            # PUTW

    m.inst = "not a file handle"
    m.value = 3
    with pytest.raises(ST72Error, match="file instance"):
        FCODE(m)


# --------------------------------------------------------------- turtle record
def test_turtle_state_defaults_and_frame() -> None:
    st = TurtleState()
    assert (st.PENDN, st.COLOR, st.WIDTH, st.DIREC) == (0, 0, 1, 0)
    assert (st.X, st.FX, st.Y, st.FY) == (0, 0.0, 0, 0.0)
    assert st.FRM is None
    st.FRM = (0, 10, 0, 10)
    assert st.FRM == (0, 10, 0, 10)


def test_turtl_moves_and_draws_the_typed_state() -> None:
    down = TurtleState(PENDN=1, COLOR=1, WIDTH=1, X=10, Y=10)
    m = Interp("go 20 turn 90 goto 5 40 .")
    m.inst = down
    assert TURTL(m) is down
    assert down.DIREC == 90 and down.X == 5 and down.Y == 40
    assert m.display.pixel(20, 10) and m.display.pixel(5, 40)

    up = TurtleState(PENDN=0, X=10, Y=10)
    m2 = Interp("go 20 .")
    m2.inst = up
    TURTL(m2)
    assert up.X == 30 and up.FX == 0.0
    assert not any(m2.display.framebuffer())

    with pytest.raises(ST72Error, match="turtle state"):
        bad = Interp("go 1 .")
        bad.inst = {"PENDN": 1}
        TURTL(bad)
