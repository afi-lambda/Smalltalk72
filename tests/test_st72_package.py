"""The Phase 3 package move: one canonical module identity, façade is re-export only.

`docs/PLAN_model_architecture.md` Phase 3 and `docs/ARCHITECTURE.md` §13.2 rule 6: the
production code lives in `tools/st72/` and `tools/st72_handlers.py` re-exports it, so no
type may be loaded under two module names. These tests fail if a duplicate definition
reappears in the façade or a package name stops being reachable from the old module.
"""
from __future__ import annotations

import os
import sys
import types

TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

import st72.constants  # noqa: E402
import st72.display  # noqa: E402
import st72.model  # noqa: E402
import st72.session  # noqa: E402
import st72_handlers  # noqa: E402

PACKAGE = (st72.constants, st72.display, st72.model, st72.session)
#: Per-module path variables and typing flags; the façade has its own HERE, no ROOT,
#: and does not re-export `TYPE_CHECKING`.
NOT_REEXPORTED = {"HERE", "ROOT", "TYPE_CHECKING"}


def _owned(module: types.ModuleType) -> list[str]:
    """Names the module defines itself: its functions/classes and data assignments."""
    out = []
    for name, value in vars(module).items():
        if name.startswith("_") or name in NOT_REEXPORTED:
            continue
        if isinstance(value, types.ModuleType):
            continue
        if isinstance(value, (int, float, bool, str, list, dict, tuple)):
            out.append(name)
        elif isinstance(value, (types.FunctionType, type)) and \
                getattr(value, "__module__", None) == module.__name__:
            out.append(name)
    return out


def test_facade_reexports_the_same_objects() -> None:
    """Every name the package modules own is the façade's object, not a copy."""
    missing = []
    for module in PACKAGE:
        for name in _owned(module):
            if vars(st72_handlers).get(name) is not getattr(module, name):
                missing.append(f"{module.__name__}.{name}")
    assert not missing, f"not re-exported from st72_handlers: {missing}"


def test_types_have_the_package_as_their_module() -> None:
    """The model types are the package's types (no `__main__`/façade duplicates)."""
    for name in ("ST72Error", "FalsVal", "Atom", "Template", "Instance",
                 "Msg", "Frame", "Interp"):
        cls = getattr(st72_handlers, name)
        assert cls is getattr(st72.model, name), name
        assert cls.__module__ == "st72.model", (name, cls.__module__)
    # Phase 4: the display owns the DSPCH frame cells; DspFrame is a display type.
    for name in ("Display", "DspFrame"):
        cls = getattr(st72_handlers, name)
        assert cls is getattr(st72.display, name), name
        assert cls.__module__ == "st72.display", (name, cls.__module__)


def test_facade_defines_no_model_type() -> None:
    """The façade's own namespace holds no class/exception defined in itself."""
    own = [n for n, v in vars(st72_handlers).items()
           if isinstance(v, type) and getattr(v, "__module__", "") == "st72_handlers"]
    assert not own, f"types defined in the façade: {own}"
