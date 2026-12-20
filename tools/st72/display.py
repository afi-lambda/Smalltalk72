"""The model's synchronous display: framebuffer, glyph/pixel writes, composition.

Phase 4 of `docs/PLAN_model_architecture.md` moved ownership of the framebuffer and of
the presentation geometry here.  A `Display` owns the 512x684 word array (the Alto
bitmap: `y * RASTER + x // 16`, bit 15 = leftmost pixel), the output cursor, the error
frame and the DSPCH frame-buffer cells.  The model keeps the *decisions* (what a DSPCH
mode means, when output happens, ordering, register effects) and asks the display
specific questions; there is no mutable `DisplayState` handle and no output queue.

Observation timing is part of the contract: every call is synchronous, a write is
visible to the next read, and `compose()` rebuilds the current frame from the model's
lines.  Front ends blit `framebuffer()` and parity tools hash it; they never write words.

The module-level functions (`compose_screen`, `CONVERT`, `_set_pixel`, ...) remain as
compatibility wrappers over the display object for the façade and the older tools.  New
model code calls the `Display` methods directly.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, cast

import st72_font                              # image glyph bitmaps (generated)

from st72.constants import (
    BOX_BOTTOM,
    BOX_LEFT,
    BOX_RIGHT,
    BOX_TOP,
    ERR_CURSOR,
    FRAME_H,
    FRAME_LEFT,
    FRAME_RIGHT,
    LINE_H,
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


#: One composed line: (kind, text, do-it bar).  Model and display share this shape.
OutLine = tuple[str, str, bool]
#: A screen rectangle (x, y, width, height).
Rect = tuple[int, int, int, int]


@dataclass(slots=True)
class ErrFrame:
    """The open error frame record (DSPCH.SR `ERRF`/`XBAD` continuation).

    The display owns this while the image's error frame stays open: the QERR text
    (`err`), the message content line (`content`), and the lines appended while the
    frame is open (`lines`, same (kind, text, bar) shape as the main window).  The
    model reaches it only through `Display.error_frame()` (a snapshot) and the
    open/add/close transitions, never as a mutable state handle.
    """

    err: str
    content: str
    lines: list[OutLine] = field(default_factory=list)


@dataclass(slots=True)
class DspFrame:
    """DSPCH.SR frame buffer state (the model's stand-in for BUF/BFLN/LAST and the
    frame/window parameter cells).  `buf` is the frame text buffer, `last` the byte
    pointer to the last good character, `frame`/`window` are (x0, y0, width,
    height) rectangles on the 512x684 screen.  Modes 1..8 operate on these cells
    as described in DSPCH.SR's header comment.

    The display owns one of these privately; the model reaches it only through the
    `Display` frame queries, never as a mutable state object.
    """

    buf: str = ""
    last: int = 0
    frame: Rect | None = None
    window: Rect | None = None
    mood: int = 0

    @staticmethod
    def _rect_inter(a: Rect | None, b: Rect | None) -> Rect | None:
        if a is None or b is None:
            return None
        ax, ay, aw, ah = a
        bx, by, bw, bh = b
        x0, y0 = max(ax, bx), max(ay, by)
        x1, y1 = min(ax + aw, bx + bw), min(ay + ah, by + bh)
        if x0 >= x1 or y0 >= y1:
            return None
        return (x0, y0, x1 - x0, y1 - y0)

    def __repr__(self) -> str:
        return (f"DspFrame(buf={self.buf!r}, last={self.last}, frame={self.frame}, "
                f"window={self.window}, mood={self.mood})")


def _glyph_width(code: int) -> int:
    ent = st72_font.FONT.get(code)
    return int(ent[2]) if ent and ent[2] > 0 else 8


def _char_width(ch: str) -> int:
    """Advance of one character as the DSPCH line geometry measures it (space = 4)."""
    if ch == " ":
        return 4
    return st72_font.FONT[ord(ch)][2] if ord(ch) in st72_font.FONT else 8


class Display:
    """Synchronous framebuffer and presentation state (the narrow display contract).

    Narrow, model-facing operations only: glyph/pixel writes, rectangle/turtle raster
    ops, frame composition, error-frame state transitions, the output cursor and the
    DSPCH frame/window cells.  The model passes its own `lines`/`cur` text to
    `compose()`; the display never reads model state.
    """

    __slots__ = ("_words", "_cur_x", "_cur_y", "_error", "_dsp")

    def __init__(self) -> None:
        self._words: list[int] = [0] * (SCREEN_H * RASTER)
        self._cur_x = 16                  # glyph cursor: result line x=16, top row 543
        self._cur_y = 543
        self._error: ErrFrame | None = None   # open error frame (measured from the image)
        self._dsp = DspFrame()            # DSPCH frame-buffer cells

    # ------------------------------------------------------------ observation
    def framebuffer(self) -> list[int]:
        """A snapshot of the current 512x684 bitmap words.  Read-only by contract:
        front ends blit it and parity tools hash it; all writes go through the methods
        below, so no caller can hold a mutable framebuffer handle."""
        return list(self._words)

    def word(self, index: int) -> int:
        """One framebuffer word (row-major, 32 words per row)."""
        return self._words[index]

    def pixel(self, x: int, y: int) -> bool:
        if not (0 <= x < SCREEN_W and 0 <= y < SCREEN_H):
            return False
        return bool(self._words[y * RASTER + x // 16] & (1 << (15 - x % 16)))

    def cursor(self) -> tuple[int, int]:
        """The model's output cursor (x, y) in display coordinates."""
        return self._cur_x, self._cur_y

    # ------------------------------------------------------------ pixel/glyph writes
    def _set_pixel(self, x: int, y: int, on: bool = True) -> None:
        if not (0 <= x < SCREEN_W and 0 <= y < SCREEN_H):
            return
        i = y * RASTER + x // 16
        bit = 15 - (x % 16)
        if on:
            self._words[i] |= 1 << bit
        else:
            self._words[i] &= ~(1 << bit) & 0xFFFF

    def set_pixel(self, x: int, y: int, on: bool = True) -> None:
        """Set or clear one pixel (clipped to the display)."""
        self._set_pixel(x, y, on)

    def _convert(self, code: int, x: int, y: int) -> bool:
        """The display glyph routine (DSPCH.SR, entry 0o15532 -> 0o7110 -> 0o15542;
        glyph table at VMEM 0o41224, extracted into tools/st72_font.FONT by
        extract_font.py): look the character's glyph up and blit its xh rows into the
        display bitmap.  Row r, glyph bit k (MSB = leftmost) is OR-ed at (x + k, y + r).
        Returns False when the code has no glyph."""
        ent = st72_font.FONT.get(code)
        if ent is None or ent[1] <= 0:
            return False
        hd, xh, width, rows = ent
        for r in range(xh):
            yy = y + r
            if not 0 <= yy < SCREEN_H:
                continue
            gr = rows[r]
            for k in range(width):
                if (gr >> (15 - k)) & 1:
                    xx = x + k
                    if 0 <= xx < SCREEN_W:
                        self._words[yy * RASTER + xx // 16] |= 1 << (15 - xx % 16)
        return True

    def convert(self, code: int, x: int, y: int) -> bool:
        """CONVERT: blit the image glyph for `code`; False when it has no glyph."""
        return self._convert(code, x, y)

    def draw_glyph(self, code: int, x: int, ybase: int) -> int:
        """Draw one image glyph at (x, ybase + hd) via CONVERT; return the next x."""
        ent = st72_font.FONT.get(code) or st72_font.FONT[32]
        hd, xh, width, rows = ent
        if xh > 0:
            self._convert(code, x, ybase + hd)
        return x + width

    def glyph_width(self, code: int) -> int:
        return _glyph_width(code)

    def char_width(self, ch: str) -> int:
        """DSPCH line geometry: advance of one character (space = 4)."""
        return _char_width(ch)

    def draw_text(self, text: str, x: int | None = None, y: int | None = None) -> int:
        """Blit text through CONVERT, advancing x by each glyph's width.  With no x/y,
        draw at the model output cursor and advance it."""
        at_cursor = x is None
        if x is None:
            x = self._cur_x
        if y is None:
            y = self._cur_y
        for ch in text:
            self._convert(ord(ch), x, y)
            x += _glyph_width(ord(ch))
        if at_cursor:
            self._cur_x = x
        return x

    def draw_out_text(self, text: str, x: int, ybase: int) -> int:
        """Draw an output line's text.  A negative number has the image's own layout
        (measured from nova_emulator for `0 - 1` and `0 - 12`): a 7-pixel bar at
        x+2..x+8, rows y+2 and y+3, then the digits from x+10 (the digits' glyphs are
        the normal font; a positive multi-digit result already matches the image)."""
        if re.match(r"^-\d+$", text):
            for r in (2, 3):
                for dx in range(2, 9):
                    self._set_pixel(x + dx, ybase + r)
            x += 10
            for ch in text[1:]:
                x = self.draw_glyph(ord(ch), x, ybase)
            return x
        for ch in text:
            x = self.draw_glyph(ord(ch), x, ybase)
        return x

    # ------------------------------------------------------------ whole-frame ops
    def clear(self) -> None:
        """Clear the whole display bitmap (JUNTA's .CLR)."""
        self._words = [0] * (SCREEN_H * RASTER)

    def fill_rect(self, x: int, w: int, y: int, h: int, value: int = 0,
                  complement: bool = False) -> bool:
        """Set / clear / complement the pixels of a rectangle (word rows of 32 16-bit
        words, bit 15 = leftmost pixel), clipped to the display.  Returns False when
        the rectangle does not intersect the display."""
        x0, x1 = max(0, x), min(SCREEN_W, x + w)
        y0, y1 = max(0, y), min(SCREEN_H, y + h)
        if x0 >= x1 or y0 >= y1:
            return False
        for yy in range(y0, y1):
            base = yy * RASTER
            for wx in range(x0 // 16, (x1 - 1) // 16 + 1):
                pa, pb = max(x0, wx * 16), min(x1, wx * 16 + 16)
                mask = 0
                for px in range(pa, pb):
                    mask |= 1 << (15 - (px - wx * 16))
                idx = base + wx
                if complement:
                    self._words[idx] ^= mask
                elif value & 1:
                    self._words[idx] |= mask
                else:
                    self._words[idx] &= ~mask & 0xFFFF
        return True

    def move_rect(self, sx: int, w: int, sy: int, dx: int, dy: int, h: int,
                  mode: int, clear_source: bool) -> None:
        """STBLT / STBCL: move a w×h rectangle from (sx,sy) to (dx,dy).  mode 0 clears
        the destination rectangle before OR-ing the source (overwrite); mode 1 overlays.
        With clear_source the source pixels outside the destination intersection are
        cleared."""
        snap = list(self._words)                   # read source from a snapshot (overlap)
        rows = []
        for r in range(h):
            yy = sy + r
            row = []
            for c in range(w):
                xx = sx + c
                if 0 <= xx < SCREEN_W and 0 <= yy < SCREEN_H:
                    row.append((snap[yy * RASTER + xx // 16] >> (15 - xx % 16)) & 1)
                else:
                    row.append(0)
            rows.append(row)
        if mode == 0:
            self.fill_rect(dx, w, dy, h, value=0)
        for r in range(h):
            yy = dy + r
            if not 0 <= yy < SCREEN_H:
                continue
            for c in range(w):
                xx = dx + c
                if 0 <= xx < SCREEN_W and rows[r][c]:
                    self._words[yy * RASTER + xx // 16] |= 1 << (15 - xx % 16)
        if clear_source:
            ix0, ix1 = max(sx, dx), min(sx + w, dx + w)
            iy0, iy1 = max(sy, dy), min(sy + h, dy + h)
            for r in range(h):
                yy = sy + r
                if not 0 <= yy < SCREEN_H:
                    continue
                for c in range(w):
                    xx = sx + c
                    if not 0 <= xx < SCREEN_W:
                        continue
                    if ix0 <= xx < ix1 and iy0 <= yy < iy1:
                        continue
                    self._words[yy * RASTER + xx // 16] &= ~(1 << (15 - xx % 16)) & 0xFFFF

    def _turtle_setpix(self, x: int, y: int, color: int,
                       frame: Sequence[int] | None = None) -> None:
        """TURTL.SR G1: the frame FRM (XMIN, XMAX, YMIN, YMAX) is intersected with the
        screen; the model takes the turtle state's "FRM" as (xmin, xmax, ymin, ymax)
        inclusive bounds (None = no frame)."""
        if frame is not None and len(frame) == 4:
            xmin, xmax, ymin, ymax = frame
            if not (xmin <= x <= xmax and ymin <= y <= ymax):
                return
        if not (0 <= x < SCREEN_W and 0 <= y < SCREEN_H):
            return
        i = y * RASTER + x // 16
        bit = 1 << (15 - x % 16)
        if color == 1:                               # 1 = black ink
            self._words[i] |= bit
        elif color == 0:                             # 0 = white (erase)
            self._words[i] &= ~bit & 0xFFFF
        else:                                        # 2 = xor
            self._words[i] ^= bit

    def turtle_line(self, x0: float, y0: float, x1: float, y1: float,
                    color: int, width: int, frame: Sequence[int] | None = None) -> None:
        """Rasterise a turtle vector into the bitmap (Bresenham; width 1..8 thickened by
        a square of half-size (w-1)//2 around each point), clipped to the FRM frame."""
        x0i, y0i, x1i, y1i = int(round(x0)), int(round(y0)), int(round(x1)), int(round(y1))
        w = max(1, min(8, int(width or 1)))
        dx, dy = abs(x1i - x0i), abs(y1i - y0i)
        sx = 1 if x0i < x1i else -1
        sy = 1 if y0i < y1i else -1
        err = dx - dy
        off = (w - 1) // 2
        while True:
            for ox in range(-off, off + 1):
                for oy in range(-off, off + 1):
                    self._turtle_setpix(x0i + ox, y0i + oy, color, frame)
            if x0i == x1i and y0i == y1i:
                break
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                x0i += sx
            if e2 < dx:
                err += dx
                y0i += sy

    def clear_rect_clipped(self, rect: tuple[int, int, int, int]) -> None:
        """Clear a frame/window rectangle as the DSPCH modes do.  The historical model
        clips the horizontal range to RASTER (32 pixels), not SCREEN_W; that clip is
        preserved here rather than silently changed."""
        x0, y0, w, h = rect
        for y in range(max(0, y0), min(SCREEN_H, y0 + h)):
            for x in range(max(0, x0), min(RASTER, x0 + w)):
                self._set_pixel(x, y, False)

    # ------------------------------------------------------------ composition
    def compose(self, lines: list[OutLine], cur: str) -> list[int]:
        """Compose the whole 512x684 bitmap from the model's lines:

          rows 512..513   top border (stays fixed when the text scrolls)
          rows 512..683   box border: left cols 14-15, right cols 496-497, bottom 682-683
          rows 514..681   the scrollable text window: 12 slots of 14 rows, WINDOW_SLOTS.
                          Slot 0 starts as the banner (st72_font.BANNER at rows 512..527,
                          which includes the top border); the rest are the model's lines
                          plus the current input line.  When the logical list [banner] +
                          lines + input is longer than 12 slots, the oldest entries scroll
                          off the top (measured in nova_emulator: after six 2-line entries
                          the window shows out1, in2, out2, ..., out6, prompt, with out1 at
                          y=514).
                          input lines draw the prompt box glyph at x=16, chars from x=32
                          (image glyphs via CONVERT) and the do-it bar after the last char;
                          output lines start at x=16 (negative numbers use draw_out_text).
        """
        self._words = [0] * (SCREEN_H * RASTER)
        for y in range(BOX_TOP, BOX_BOTTOM + 2):
            self._set_pixel(BOX_LEFT, y)
            self._set_pixel(BOX_LEFT + 1, y)
            self._set_pixel(BOX_RIGHT, y)
            self._set_pixel(BOX_RIGHT + 1, y)
        for x in range(BOX_LEFT, BOX_RIGHT + 2):
            self._set_pixel(x, BOX_TOP)
            self._set_pixel(x, BOX_TOP + 1)
            self._set_pixel(x, BOX_BOTTOM)
            self._set_pixel(x, BOX_BOTTOM + 1)
        if self._error is not None:
            items: list[OutLine | None] = [None] + list(lines)   # new prompt is inside the frame
        else:
            items = [None] + list(lines) + [("in", cur, False)]
        visible = items[-WINDOW_SLOTS:]
        for slot, item in enumerate(visible):
            if item is None:                             # banner still at the top
                for i, row in enumerate(st72_font.BANNER):
                    base = (BOX_TOP + i) * RASTER
                    self._words[base:base + RASTER] = row
                continue
            kind, text, bar = item
            y = WINDOW_Y0 + slot * LINE_H
            if kind == "in":
                for r, w in enumerate(PROMPT_BOX):
                    if r >= LINE_H:
                        break
                    for bit in range(16):
                        if (w >> (15 - bit)) & 1:
                            self._set_pixel(PROMPT_X + bit, y + r)
                x = TEXT_X
                for ch in text:
                    x = self.draw_glyph(ord(ch), x, y)
                if bar:                                  # do-it echo bar (as on the image)
                    for r in list(range(1, 9)) + [10, 11, 12]:
                        for dx in (2, 3, 4):
                            self._set_pixel(x + dx, y + r)
            else:
                self.draw_out_text(text, OUT_X, y)
        if self._error is not None and lines:
            # the frame is anchored at the input line's row (the last line entry)
            slot = len(visible) - 1
            self._draw_error_frame(WINDOW_Y0 + slot * LINE_H, cur)
        return self.framebuffer()

    def _draw_error_frame(self, y_input: int, cur: str) -> None:
        """Draw the image's error frame (geometry measured from nova_emulator): clears a
        144-row rectangle x=62..481 starting two rows above the input row, draws its 2-px
        border, the error text at (64, y_input), then the vector line at y_input+14:
        "vector:" at x=64, the 16x9 cursor arrow at x=118 (rows +2..+10), the message
        content at x=134; and the prompt box at (64, y_input+28) with any typed text at
        x=80."""
        top = y_input - 2
        bottom = top + FRAME_H - 1
        for y in range(top, bottom + 1):
            for x in range(FRAME_LEFT, FRAME_RIGHT + 1):
                self._set_pixel(x, y, False)
        for x in range(FRAME_LEFT, FRAME_RIGHT + 1):
            self._set_pixel(x, top)
            self._set_pixel(x, top + 1)
            self._set_pixel(x, bottom - 1)
            self._set_pixel(x, bottom)
        for y in range(top, bottom + 1):
            self._set_pixel(FRAME_LEFT, y)
            self._set_pixel(FRAME_LEFT + 1, y)
            self._set_pixel(FRAME_RIGHT - 1, y)
            self._set_pixel(FRAME_RIGHT, y)
        ef = self._error
        assert ef is not None
        x = 64
        for ch in ef.err:
            x = self.draw_glyph(ord(ch), x, y_input)
        y_title = y_input + LINE_H
        x = 64
        for ch in "vector:":
            x = self.draw_glyph(ord(ch), x, y_title)
        for r, bits in enumerate(ERR_CURSOR):
            for k in range(16):
                if (bits >> (15 - k)) & 1:
                    self._set_pixel(118 + k, y_title + 2 + r)
        x = 134
        for ch in ef.content:
            if ch == " ":
                x += 4
            else:
                x = self.draw_glyph(ord(ch), x, y_title)
        y_prompt = y_input + 2 * LINE_H
        # frame body lines: start at y_input+28 (slot 0), 8 slots to the bottom border
        f_lines = list(ef.lines) + [("in", cur, False)]
        for i, (kind, text, bar) in enumerate(f_lines[-8:]):
            y = y_prompt + i * LINE_H
            if kind == "in":
                for r, wd in enumerate(PROMPT_BOX):
                    if r >= LINE_H:
                        break
                    for bit in range(16):
                        if (wd >> (15 - bit)) & 1:
                            self._set_pixel(64 + bit, y + r)
                x = 80
                for ch in text:
                    x = self.draw_glyph(ord(ch), x, y)
                if bar:
                    for r in list(range(1, 9)) + [10, 11, 12]:
                        for dx in (2, 3, 4):
                            self._set_pixel(x + dx, y + r)
            else:
                self.draw_out_text(text, 64, y)

    # ------------------------------------------------------------ error frame state
    def error_frame(self) -> ErrFrame | None:
        """A snapshot of the open error frame (err, content, lines), or None."""
        if self._error is None:
            return None
        return ErrFrame(self._error.err, self._error.content, list(self._error.lines))

    def open_error_frame(self, err: str, content: str) -> None:
        self._error = ErrFrame(err, content)

    def add_error_line(self, kind: str, text: str, bar: bool) -> None:
        if self._error is not None:
            self._error.lines.append((kind, text, bar))

    def close_error_frame(self) -> None:
        self._error = None

    # ------------------------------------------------------------ DSPCH frame cells
    def frame_text(self) -> str:
        return self._dsp.buf

    def set_frame_text(self, text: str) -> None:
        self._dsp.buf = text

    def frame_last(self) -> int:
        return self._dsp.last

    def set_frame_last(self, last: int) -> None:
        self._dsp.last = last

    def frame_rect(self) -> tuple[int, int, int, int] | None:
        return self._dsp.frame

    def set_frame_rect(self, rect: tuple[int, int, int, int] | None) -> None:
        self._dsp.frame = rect

    def window_rect(self) -> tuple[int, int, int, int] | None:
        return self._dsp.window

    def set_window_rect(self, rect: tuple[int, int, int, int] | None) -> None:
        self._dsp.window = rect

    def frame_layout(self) -> tuple[int, int, int]:
        """Frame origin x, first baseline y and line height (14 rows in the model)."""
        if self._dsp.frame is None:
            return 16, 528, LINE_H
        return self._dsp.frame[0], self._dsp.frame[1], LINE_H

    def screen_rect(self) -> tuple[int, int, int, int]:
        return (0, 0, RASTER, SCREEN_H)

    @staticmethod
    def rect_intersection(a: Rect | None, b: Rect | None) -> Rect | None:
        return DspFrame._rect_inter(a, b)

    @staticmethod
    def char_cell(line: str, x: int, x0: int) -> tuple[int, int, int] | None:
        """Return (index, leftx, width) of the character at screen x, or None."""
        cx = x0
        for i, ch in enumerate(line):
            w = _char_width(ch)
            if cx <= x < cx + w:
                return i, cx, w
            cx += w
        return None


# ---------------------------------------------------------------- compatibility wrappers
def _set_pixel(m: Any, x: int, y: int, on: bool = True) -> None:
    m.display.set_pixel(x, y, on)


def _draw_glyph_at(m: Any, code: int, x: int, ybase: int) -> int:
    return cast(int, m.display.draw_glyph(code, x, ybase))


def _draw_out_text(m: Any, text: str, x: int, ybase: int) -> int:
    return cast(int, m.display.draw_out_text(text, x, ybase))


def _draw_text(m: Any, text: str) -> None:
    m.display.draw_text(text)


def compose_screen(m: Any) -> list[int]:
    """Compatibility wrapper: compose from the model's lines and input line."""
    return cast("list[int]", m.display.compose(m.lines, m.cur))


def _draw_error_frame(m: Any, y_input: int) -> None:
    m.display._draw_error_frame(y_input, m.cur)


def _rect_apply(m: Any, x: int, w: int, y: int, h: int, value: int = 0,
                complement: bool = False) -> bool:
    return cast(bool, m.display.fill_rect(x, w, y, h, value, complement))


def _rect_move(m: Any, sx: int, w: int, sy: int, dx: int, dy: int, h: int,
               mode: int, clear_source: bool) -> None:
    m.display.move_rect(sx, w, sy, dx, dy, h, mode, clear_source)


def _turtle_setpix(m: Any, x: int, y: int, color: int,
                   frame: Sequence[int] | None = None) -> None:
    m.display._turtle_setpix(x, y, color, frame)


def _turtle_line(m: Any, x0: float, y0: float, x1: float, y1: float,
                 color: int, width: int, frame: Sequence[int] | None = None) -> None:
    m.display.turtle_line(x0, y0, x1, y1, color, width, frame)


def CONVERT(m: Any, code: int, x: int, y: int) -> bool:
    return cast(bool, m.display.convert(code, x, y))
