"""The model's framebuffer renderer: glyph and pixel writes, screen composition.

Moved out of `tools/st72_handlers.py` in Phase 3 of
`docs/PLAN_model_architecture.md`. These functions write the 512x684 word array the
model keeps on `Interp.screen` (`y * RASTER + x // 16`, bit 15 = leftmost pixel) and
compose the presented screen from the model's lines.

Phase 3 keeps the current ownership: the renderer reads and writes the framebuffer
through the interpreter object it is handed, so `st72.model` imports this module and
this module refers to `Interp` only in type annotations (TYPE_CHECKING). Giving the
display ownership of the framebuffer is Phase 4; nothing here should be read as that
boundary already existing.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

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

if TYPE_CHECKING:                             # annotations only: no import cycle
    from st72.model import Interp


def _set_pixel(m: Interp, x: int, y: int, on: bool = True) -> None:
    if not (0 <= x < SCREEN_W and 0 <= y < SCREEN_H):
        return
    i = y * RASTER + x // 16
    bit = 15 - (x % 16)
    if on:
        m.screen[i] |= 1 << bit
    else:
        m.screen[i] &= ~(1 << bit) & 0xFFFF


def _draw_glyph_at(m: Interp, code: int, x: int, ybase: int) -> int:
    """Draw one image glyph at (x, ybase + hd) via CONVERT; return the next x."""
    ent = st72_font.FONT.get(code) or st72_font.FONT[32]
    hd, xh, width, rows = ent
    if xh > 0:
        CONVERT(m, code, x, ybase + hd)
    return x + width


def _draw_out_text(m: Interp, text: str, x: int, ybase: int) -> int:
    """Draw an output line's text.  A negative number has the image's own layout
    (measured from nova_emulator for `0 - 1` and `0 - 12`): a 7-pixel bar at
    x+2..x+8, rows y+2 and y+3, then the digits from x+10 (the digits' glyphs are
    the normal font; a positive multi-digit result already matches the image)."""
    if re.match(r"^-\d+$", text):
        for r in (2, 3):
            for dx in range(2, 9):
                _set_pixel(m, x + dx, ybase + r)
        x += 10
        for ch in text[1:]:
            x = _draw_glyph_at(m, ord(ch), x, ybase)
        return x
    for ch in text:
        x = _draw_glyph_at(m, ord(ch), x, ybase)
    return x


def compose_screen(m: Interp) -> list[int]:
    """Compose the whole 512x684 bitmap in m.screen from the model's lines:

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
                      output lines start at x=16 (negative numbers use _draw_out_text)."""
    m.screen = [0] * (SCREEN_H * RASTER)
    for y in range(BOX_TOP, BOX_BOTTOM + 2):
        _set_pixel(m, BOX_LEFT, y)
        _set_pixel(m, BOX_LEFT + 1, y)
        _set_pixel(m, BOX_RIGHT, y)
        _set_pixel(m, BOX_RIGHT + 1, y)
    for x in range(BOX_LEFT, BOX_RIGHT + 2):
        _set_pixel(m, x, BOX_TOP)
        _set_pixel(m, x, BOX_TOP + 1)
        _set_pixel(m, x, BOX_BOTTOM)
        _set_pixel(m, x, BOX_BOTTOM + 1)
    if m.err_frame is not None:
        items: list[Any] = [None] + list(m.lines)        # new prompt is inside the frame
    else:
        items = [None] + list(m.lines) + [("in", m.cur, False)]
    visible = items[-WINDOW_SLOTS:]
    for slot, item in enumerate(visible):
        if item is None:                             # banner still at the top
            for i, row in enumerate(st72_font.BANNER):
                base = (BOX_TOP + i) * RASTER
                m.screen[base:base + RASTER] = row
            continue
        kind, text, bar = item
        y = WINDOW_Y0 + slot * LINE_H
        if kind == "in":
            for r, w in enumerate(PROMPT_BOX):
                if r >= LINE_H:
                    break
                for bit in range(16):
                    if (w >> (15 - bit)) & 1:
                        _set_pixel(m, PROMPT_X + bit, y + r)
            x = TEXT_X
            for ch in text:
                x = _draw_glyph_at(m, ord(ch), x, y)
            if bar:                                  # do-it echo bar (as on the image)
                for r in list(range(1, 9)) + [10, 11, 12]:
                    for dx in (2, 3, 4):
                        _set_pixel(m, x + dx, y + r)
        else:
            _draw_out_text(m, text, OUT_X, y)
    if m.err_frame is not None and m.lines:
        # the frame is anchored at the input line's row (the last line entry)
        slot = len(visible) - 1
        _draw_error_frame(m, WINDOW_Y0 + slot * LINE_H)
    return m.screen


def _draw_error_frame(m: Interp, y_input: int) -> None:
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
            _set_pixel(m, x, y, False)
    for x in range(FRAME_LEFT, FRAME_RIGHT + 1):
        _set_pixel(m, x, top)
        _set_pixel(m, x, top + 1)
        _set_pixel(m, x, bottom - 1)
        _set_pixel(m, x, bottom)
    for y in range(top, bottom + 1):
        _set_pixel(m, FRAME_LEFT, y)
        _set_pixel(m, FRAME_LEFT + 1, y)
        _set_pixel(m, FRAME_RIGHT - 1, y)
        _set_pixel(m, FRAME_RIGHT, y)
    ef = m.err_frame
    assert ef is not None
    x = 64
    for ch in ef.get("err", ""):
        x = _draw_glyph_at(m, ord(ch), x, y_input)
    y_title = y_input + LINE_H
    x = 64
    for ch in "vector:":
        x = _draw_glyph_at(m, ord(ch), x, y_title)
    for r, bits in enumerate(ERR_CURSOR):
        for k in range(16):
            if (bits >> (15 - k)) & 1:
                _set_pixel(m, 118 + k, y_title + 2 + r)
    x = 134
    for ch in ef.get("content", ""):
        if ch == " ":
            x += 4
        else:
            x = _draw_glyph_at(m, ord(ch), x, y_title)
    y_prompt = y_input + 2 * LINE_H
    # frame body lines: start at y_input+28 (slot 0), 8 slots to the bottom border
    f_lines = list(ef.get("lines", [])) + [("in", m.cur, False)]
    for i, (kind, text, bar) in enumerate(f_lines[-8:]):
        y = y_prompt + i * LINE_H
        if kind == "in":
            for r, wd in enumerate(PROMPT_BOX):
                if r >= LINE_H:
                    break
                for bit in range(16):
                    if (wd >> (15 - bit)) & 1:
                        _set_pixel(m, 64 + bit, y + r)
            x = 80
            for ch in text:
                x = _draw_glyph_at(m, ord(ch), x, y)
            if bar:
                for r in list(range(1, 9)) + [10, 11, 12]:
                    for dx in (2, 3, 4):
                        _set_pixel(m, x + dx, y + r)
        else:
            _draw_out_text(m, text, 64, y)


def _rect_apply(m: Interp, x: int, w: int, y: int, h: int, value: int = 0,
                complement: bool = False) -> bool:
    """Set / clear / complement the pixels of a rectangle in m.screen (word rows of 32
    16-bit words, bit 15 = leftmost pixel), clipped to the display.  Returns False when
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
                m.screen[idx] ^= mask
            elif value & 1:
                m.screen[idx] |= mask
            else:
                m.screen[idx] &= ~mask & 0xFFFF
    return True


def _rect_move(m: Interp, sx: int, w: int, sy: int, dx: int, dy: int, h: int,
               mode: int, clear_source: bool) -> None:
    """STBLT / STBCL: move a w×h rectangle from (sx,sy) to (dx,dy).  mode 0 clears the
    destination rectangle before OR-ing the source (overwrite); mode 1 overlays.  With
    clear_source the source pixels outside the destination intersection are cleared."""
    snap = list(m.screen)                        # read source from a snapshot (overlap)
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
        _rect_apply(m, dx, w, dy, h, value=0)
    for r in range(h):
        yy = dy + r
        if not 0 <= yy < SCREEN_H:
            continue
        for c in range(w):
            xx = dx + c
            if 0 <= xx < SCREEN_W and rows[r][c]:
                m.screen[yy * RASTER + xx // 16] |= 1 << (15 - xx % 16)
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
                m.screen[yy * RASTER + xx // 16] &= ~(1 << (15 - xx % 16)) & 0xFFFF


# ------------------------------------------------------------ turtle + mouse + ether
def _turtle_setpix(m: Interp, x: int, y: int, color: int,
                   frame: tuple | list | None = None) -> None:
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
        m.screen[i] |= bit
    elif color == 0:                             # 0 = white (erase)
        m.screen[i] &= ~bit & 0xFFFF
    else:                                        # 2 = xor
        m.screen[i] ^= bit


def _turtle_line(m: Interp, x0: float, y0: float, x1: float, y1: float,
                 color: int, width: int, frame: tuple | list | None = None) -> None:
    """Rasterise a turtle vector into m.screen (Bresenham; width 1..8 thickened by a
    square of half-size (w-1)//2 around each point), clipped to the FRM frame."""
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
                _turtle_setpix(m, x0i + ox, y0i + oy, color, frame)
        if x0i == x1i and y0i == y1i:
            break
        e2 = 2 * err
        if e2 > -dy:
            err -= dy
            x0i += sx
        if e2 < dx:
            err += dx
            y0i += sy


def _glyph_width(code: int) -> int:
    ent = st72_font.FONT.get(code)
    return int(ent[2]) if ent and ent[2] > 0 else 8


def CONVERT(m: Interp, code: int, x: int, y: int) -> bool:
    """The display glyph routine (DSPCH.SR, entry 0o15532 -> 0o7110 -> 0o15542; glyph
    table at VMEM 0o41224, extracted into tools/st72_font.FONT by extract_font.py):
    look the character's glyph up and blit its xh rows into the display bitmap.

    Model: st72_font.FONT[code] = (hd, xh, width, rows); row r, glyph bit k (MSB =
    leftmost) is OR-ed into m.screen at pixel (x + k, y + r).  Returns False when the
    code has no glyph."""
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
                    m.screen[yy * RASTER + xx // 16] |= 1 << (15 - xx % 16)
    return True


def _draw_text(m: Interp, text: str) -> None:
    """Blit text into m.screen through CONVERT at the model glyph cursor (m.scr_x,
    m.scr_y), advancing x by each glyph's width."""
    for ch in text:
        CONVERT(m, ord(ch), m.scr_x, m.scr_y)
        m.scr_x += _glyph_width(ord(ch))
