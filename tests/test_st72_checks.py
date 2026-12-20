"""pytest adapter over the one authoritative check set: `tools/st72_checks.run_all()`.

The 99 checks are not independent test cases: they were transliterated as one script and
several of them read state built by earlier ones (a shared `Interp`, the handler table,
the keyboard queue). Phase 1 of `docs/PLAN_model_architecture.md` therefore keeps the
sequence intact and this adapter runs it **once**, then reports one pytest case per
check from `st72_checks.RESULTS`. `tools/st72_handlers.py --verify` uses the same
`run_all()` and does not depend on pytest.

Headless: `st72_checks` imports only the model (`st72_handlers`, `st72_font`) — never
`pygame`, `st72_pygame`, `display_parity` or `nova_emulator` — so no GUI stub is needed
and none is installed here.
"""
from __future__ import annotations

import os
import sys

import pytest

TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

import st72_checks  # noqa: E402  (tools/ is on sys.path, as in the CLI)

#: True when the sequential run completed and every check passed.
ALL_PASSED = st72_checks.run_all()
#: Ordered `(description, passed)` pairs, exactly as the CLI prints them.
RESULTS = list(st72_checks.RESULTS)


def test_check_count() -> None:
    """The suite is 99 checks; a moved or dropped check must not pass silently."""
    assert len(RESULTS) == 99, f"expected 99 checks, got {len(RESULTS)}"


@pytest.mark.parametrize("index", range(len(RESULTS)),
                         ids=[f"{i:03d}-{d}" for i, (d, _) in enumerate(RESULTS, 1)])
def test_check(index: int) -> None:
    """One pytest case per check, in the CLI's order and with its description."""
    description, passed = RESULTS[index]
    assert passed, f"check {index + 1:03d} failed: {description}"


def test_verify_verdict() -> None:
    """`run_all()`'s return value (what `--verify` exits on) is all-pass."""
    assert ALL_PASSED is True
