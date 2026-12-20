"""Image and screen-layout constants shared by the model and the renderer.

Moved verbatim (with their measured-from-the-image comments) out of
`tools/st72_handlers.py` in Phase 3 of `docs/PLAN_model_architecture.md`. Only
constants that both `st72.model` and `st72.display` read live here; handler-local
tables (`TAB1`, `X8`, `X4`, `FP_OPS`, `CTYP`) stay next to the handlers in `model.py`.
"""

# ------------------------------------------------------------ screen composition
# Layout constants observed on the booted image screen (see st72_pygame.py,
# display_parity.py): banner rows 512..527, box border, 14-row lines from 528.
BOX_LEFT, BOX_RIGHT = 14, 496
BOX_TOP, BOX_BOTTOM = 512, 682
LINE_Y0, LINE_H, N_LINES = 528, 14, 11
WINDOW_Y0, WINDOW_SLOTS = 514, 12     # scrollable text window: 12 slots of 14 rows (banner is slot 0)
TEXT_X, PROMPT_X, OUT_X = 32, 16, 16
PROMPT_BOX = [0o7740, 0o17760, 0o14060, 0o14060, 0o14060, 0o14060, 0o14060,
              0o14060, 0o34070, 0o57764, 0o107742, 0o172536, 0o25250, 0o17760]
# error frame (measured from nova_emulator for `x _ 5` and `x`): rectangle x=62..481,
# y=top..top+143, 2-px border; error text at (64, input row), title "vector:" at
# (64, input row + 14), 16x9 cursor arrow at x=118 rows +2..+10, message content at
# x=134, prompt box at (64, input row + 28).
FRAME_LEFT, FRAME_RIGHT, FRAME_H = 62, 481, 144
ERR_CURSOR = [0xF030, 0xFC38, 0x7FFC, 0x3FFE, 0x3FFF, 0x3FFE, 0x7FFC, 0xFC38, 0xF030]
# ------------------------------------------------------------ display bitmap ops
SCREEN_W, SCREEN_H, RASTER = 512, 684, 32        # Alto display, same as nova_emulator.py
