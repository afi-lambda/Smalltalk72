#!/usr/bin/env python3
"""pygame front-end for the Python CODE-handler model (tools/st72_handlers.py).

Mirrors nova_emulator.py's AltoDisplay: a 512x684 window backed by the Alto display
bitmap layout — 32 16-bit words per scan line, bit 15 of a word = leftmost pixel.
Nothing is emulated: keys are pushed into the model's keyboard queue (put_kb) and the
model's own handlers (KYBD, NUM1, DSPCH ...) produce the output; the display only
rasterises text into the bitmap words and blits them to the window.

Keys: printable characters -> put_kb(ord(ch)); '\\' -> ASCII 10 (do-it, as in the
emulator UI); Return -> 13; Backspace -> 8; F5 -> reset; ESC -> quit.

Usage:
    python3 tools/st72_pygame.py                 # interactive window
    python3 tools/st72_pygame.py --verify        # scripted session (dummy video driver)

--verify exits 1 on failure (4 checks).
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import st72_handlers as H            # noqa: E402  (the Python handler model)

SCREEN_W, SCREEN_H = 512, 684        # Alto display size, as nova_emulator.py
RASTER = SCREEN_W // 16              # 32 words per scan line


class Bitmap:
    """The Alto display bitmap: SCREEN_H * RASTER 16-bit words, MSB = leftmost pixel."""

    def __init__(self) -> None:
        self.words = [0] * (SCREEN_H * RASTER)

    def clear(self) -> None:
        self.words = [0] * (SCREEN_H * RASTER)

    def set_pixel(self, x: int, y: int, on: bool = True) -> None:
        if not (0 <= x < SCREEN_W and 0 <= y < SCREEN_H):
            return
        i = y * RASTER + x // 16
        bit = 15 - (x % 16)
        if on:
            self.words[i] |= 1 << bit
        else:
            self.words[i] &= ~(1 << bit)

    def get_pixel(self, x: int, y: int) -> bool:
        if not (0 <= x < SCREEN_W and 0 <= y < SCREEN_H):
            return False
        i = y * RASTER + x // 16
        return bool(self.words[i] & (1 << (15 - (x % 16))))

    def blit_text(self, font, x: int, y: int, text: str, on: bool = True) -> None:
        """Rasterise text with a pygame font into the bitmap words."""
        surf = font.render(text, False, (0, 0, 0) if on else (255, 255, 255))
        w, h = surf.get_size()
        for yy in range(h):
            for xx in range(w):
                r, g, b, *rest = surf.get_at((xx, yy))
                if (r + g + b) < 384:            # dark pixel -> 1 bit
                    self.set_pixel(x + xx, y + yy, on)
        return None


class ModelDisplay:
    """Window + bitmap around one Interp (the Python handler model)."""

    def __init__(self, headless: bool = False) -> None:
        if headless:
            os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        import pygame
        self.pygame = pygame
        pygame.init()
        self.screen = pygame.display.set_mode((SCREEN_W, SCREEN_H))
        pygame.display.set_caption("Smalltalk-72 / Python handlers")
        self.clock = pygame.time.Clock()
        self.font = pygame.font.SysFont("Courier New", 14)
        self.bitmap = Bitmap()
        self.prior_bits: list = [None] * (SCREEN_H * RASTER)
        self.reset()

    # ---------------------------------------------------------------- model
    def reset(self) -> None:
        self.m = H.Interp()
        self.render_text()

    def press(self, ch: str) -> None:
        """One key: queue it for the model and let the model consume the queue."""
        code = 10 if ch == "\\" else (ord(ch) if isinstance(ch, str) else int(ch))
        H.put_kb(self.m, code)
        H.keyboard_loop(self.m)

    # ---------------------------------------------------------------- drawing
    def render_text(self) -> None:
        self.bitmap.clear()
        m = self.m
        self.bitmap.blit_text(self.font, 16, 20, "Smalltalk-72 - CODE handlers (Python)")
        self.bitmap.blit_text(self.font, 16, 60, "in:  " + m.buf + "_")
        self.bitmap.blit_text(self.font, 16, 84, "out: " + "".join(m.out))
        show = m.last_result if m.last_result is not None else m.value
        self.bitmap.blit_text(self.font, 16, 110, "value: " + str(show))
        self.bitmap.blit_text(self.font, 16, SCREEN_H - 40,
                              "digits + - * /   \\ = do-it   F5 reset   ESC quit")
        if m.waiting:
            self.bitmap.blit_text(self.font, 16, 136, "state: waiting for keyboard (TTGETC)")

    def render_screen(self, repaint: bool = False) -> None:
        """Blit the bitmap words to the window — the AltoDisplay dirty-word scheme."""
        screen = self.screen
        if repaint:
            self.prior_bits = [None] * (SCREEN_H * RASTER)
            screen.fill((255, 255, 255))
        words = self.bitmap.words
        prior = self.prior_bits
        for y in range(SCREEN_H):
            base = y * RASTER
            for wx in range(RASTER):
                i = base + wx
                w = words[i]
                if w == prior[i]:
                    continue
                prior[i] = w
                x = wx * 16
                for bit in range(16):
                    screen.set_at((x + bit, y),
                                  (0, 0, 0) if (w >> (15 - bit)) & 1 else (255, 255, 255))

    # ---------------------------------------------------------------- loop
    def run(self) -> None:
        pygame = self.pygame
        self.render_screen(repaint=True)
        while True:
            dirty = False
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    pygame.quit()
                    return
                if event.type == pygame.KEYDOWN:
                    k = event.key
                    if k == pygame.K_ESCAPE:
                        pygame.quit()
                        return
                    if k == pygame.K_F5:
                        self.reset()
                    elif k == pygame.K_BACKSPACE:
                        self.press(chr(8))
                    elif k == pygame.K_RETURN:
                        self.press(chr(13))
                    elif event.unicode:
                        self.press("\\" if event.unicode == "\\" else event.unicode)
                    self.render_text()
                    dirty = True
            if dirty:
                self.render_screen()
                pygame.display.flip()
            self.clock.tick(30)


def verify() -> int:
    checks: list[tuple[str, bool]] = []

    # 1. bitmap geometry as the Alto display
    b = Bitmap()
    b.set_pixel(0, 0)
    b.set_pixel(15, 0)
    b.set_pixel(16, 0)
    ok1 = (len(b.words) == SCREEN_H * RASTER and RASTER == 32
           and b.words[0] == 0x8001 and b.words[1] == 0x8000
           and b.get_pixel(15, 0) and not b.get_pixel(14, 0))
    print(f"bitmap: {SCREEN_W}x{SCREEN_H}, {RASTER} words/row, MSB-leftmost: {ok1}")
    checks.append(("Alto bitmap geometry: 32 words/row, bit 15 = leftmost pixel", ok1))

    d = ModelDisplay(headless=True)

    # 2. typing 3+4 and do-it through the window's press() path
    for ch in "3+4\\":
        d.press(ch)
    ok2 = (d.m.out == ["3", "+", "4", "7"] and d.m.waiting and d.m.buf == ""
           and d.m.last_result == 7)
    print(f"press('3+4\\\\'): out={d.m.out} waiting={d.m.waiting}")
    checks.append(("keys 3+4 + do-it produce the echo and the result 7 in the model",
                   ok2))

    # 3. the text is rasterised into the bitmap words (non-zero bits, top-left area)
    d.render_text()
    used = sum(1 for w in d.bitmap.words if w)
    ok3 = used > 50 and used < SCREEN_H * RASTER // 2
    print(f"render_text: {used} non-zero bitmap words")
    checks.append(("render_text writes pixels into the bitmap words", ok3))

    # 4. F5 reset clears the model and the screen text
    d.reset()
    ok4 = (d.m.buf == "" and d.m.out == [] and d.m.value is None and d.m.waiting is False
           and d.m.last_result is None)
    print(f"reset: buf={d.m.buf!r} out={d.m.out} value={d.m.value}")
    checks.append(("reset() gives a fresh model", ok4))

    ok = all(v for _, v in checks)
    for n, v in checks:
        print(f"  [{'PASS' if v else 'FAIL'}] {n}")
    print(f"{sum(v for _, v in checks)}/{len(checks)} st72-pygame checks passed")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()
    if args.verify:
        return verify()
    ModelDisplay().run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
