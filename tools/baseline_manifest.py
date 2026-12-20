#!/usr/bin/env python3
"""Baseline manifest for the Python Smalltalk-72 model — Phase 0 of the plan.

Records what the model *is* at the current HEAD, before any refactoring, so a
later phase can prove that only file/line movement happened:

  checks      ordered check IDs (derived from the description strings, which are
              the only stable handle the suite has), per-check source line in
              tools/st72_checks.py (Phase 1 moved it out of st72_handlers.main),
              result and evidence label, plus the classification rule
              (model-level vs image-parity) and the two source-based-only items;
  slots       CODE slot -> handler -> Python function, aliases (slots bound to
              the same function, the NUM1 operator jump table) and the
              unlinked ``SPLOT`` slot (CODE 43, code-table cell 0 in the image);
  digests     ``docs/code_table.json`` (raw + canonical entries), the image font
              ``st72_font.FONT`` / ``BANNER``, and the framebuffer words at the
              existing ``tools/eval_parity.py`` comparison points (plus the
              single ``tools/display_parity.py`` point);
  inputs      repo/emulator revisions, ``bkupmem.js``, ``nova_emulator.py``,
              model source files and tool versions, so the observations above
              are pinned to exact inputs.

The output is a generated file: do not hand-edit it.  Regenerate with

    python3 tools/baseline_manifest.py --write

and inspect with ``--check`` (recomputes the cheap facts and reports drift).

Usage:
    python3 tools/baseline_manifest.py --write          # ~40-90 s (framebuffer)
    python3 tools/baseline_manifest.py --write --no-framebuffer   # ~2 s
    python3 tools/baseline_manifest.py                  # summary only
    python3 tools/baseline_manifest.py --check          # drift check, exit 1
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

DEFAULT_OUT = os.path.join(ROOT, "docs", "review", "manifest_model_baseline.json")
DEFAULT_EMU = os.path.expanduser("~/nova-emulator-st72")
SCHEMA = 1

# ---------------------------------------------------------------- digests


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def digest_obj(obj: Any) -> str:
    """sha256 of the canonical JSON encoding (sorted keys, no whitespace)."""
    return hashlib.sha256(canonical(obj)).hexdigest()


def digest_words(words: Any) -> str:
    """sha256 of the words as little-endian 16-bit integers."""
    flat: list[int] = []
    stack = [words]
    while stack:
        item = stack.pop()
        if isinstance(item, (list, tuple)):
            stack.extend(reversed(item))
        else:
            flat.append(int(item) & 0xFFFF)
    return hashlib.sha256(struct.pack(f"<{len(flat)}H", *flat)).hexdigest()


def file_facts(path: str) -> dict[str, Any]:
    with open(path, "rb") as f:
        data = f.read()
    return {
        "path": os.path.relpath(path, ROOT),
        "sha256": hashlib.sha256(data).hexdigest(),
        "bytes": len(data),
        "lines": data.count(b"\n") + (0 if data.endswith(b"\n") else 1),
    }


# ---------------------------------------------------------------- repo/inputs


def _git(cwd: str, *args: str) -> str:
    try:
        out = subprocess.run(["git", "-C", cwd, *args], capture_output=True,
                             text=True, check=False)
    except OSError:
        return ""
    return out.stdout.strip()


def repo_facts() -> dict[str, Any]:
    dirty = _git(ROOT, "status", "--porcelain")
    return {
        "root": ROOT,
        "head": _git(ROOT, "rev-parse", "HEAD"),
        "branch": _git(ROOT, "rev-parse", "--abbrev-ref", "HEAD"),
        "describe": _git(ROOT, "describe", "--tags", "--always", "--dirty"),
        "tags_at_head": [t for t in _git(ROOT, "tag", "--points-at", "HEAD")
                         .splitlines() if t],
        "dirty_files": [ln for ln in dirty.splitlines() if ln],
    }


def tool_version(argv: list[str]) -> str:
    try:
        out = subprocess.run(argv, capture_output=True, text=True, check=False)
    except OSError as exc:
        return f"unavailable ({exc.__class__.__name__})"
    text = (out.stdout or out.stderr).strip().splitlines()
    return text[0] if text else f"exit {out.returncode}"


def inputs_section(emu_repo: str) -> dict[str, Any]:
    emu_files: dict[str, Any] = {}
    for name in ("bkupmem.js", "nova_emulator.py"):
        path = os.path.join(emu_repo, name)
        if os.path.exists(path):
            facts = file_facts(path)
            facts["path"] = f"{emu_repo}/{name}"
            facts["mtime_utc"] = time.strftime(
                "%Y-%m-%dT%H:%M:%SZ", time.gmtime(os.path.getmtime(path)))
            emu_files[name] = facts
        else:
            emu_files[name] = {"path": f"{emu_repo}/{name}", "missing": True}
    py = tool_version([sys.executable, "-c",
                       "import platform,sys;print(sys.version.split()[0], "
                       "platform.platform())"])
    model_files = {}
    for name in ("st72_handlers.py", "st72_checks.py", "st72_font.py", "eval_parity.py",
                 "display_parity.py", "st72_pygame.py", "extract_font.py",
                 "code_table.py"):
        path = os.path.join(HERE, name)
        if os.path.exists(path):
            model_files[name] = file_facts(path)
    # Phase 3 moved the production code into tools/st72/; pin every package module
    # (sorted, so the manifest stays deterministic as modules are added).
    pkg = os.path.join(HERE, "st72")
    if os.path.isdir(pkg):
        for name in sorted(os.listdir(pkg)):
            path = os.path.join(pkg, name)
            if name.endswith(".py") and os.path.isfile(path):
                model_files[f"st72/{name}"] = file_facts(path)
    return {
        "python": {
            "version": ".".join(str(n) for n in sys.version_info[:3]),
            "platform": py,
            "executable": sys.executable,
        },
        "tools": {
            "ruff": tool_version(["ruff", "--version"]),
            "mypy": tool_version(["mypy", "--version"]),
            "pygame": tool_version([sys.executable, "-c",
                                    "import pygame;print(pygame.version.ver)"]),
            "git": tool_version(["git", "--version"]),
        },
        "emulator": {
            "repo": emu_repo,
            "head": _git(emu_repo, "rev-parse", "HEAD"),
            "describe": _git(emu_repo, "describe", "--tags", "--always", "--dirty"),
            "dirty_files": [ln for ln in
                            _git(emu_repo, "status", "--porcelain").splitlines()
                            if ln],
            "files": emu_files,
            "framebuffer": {"base": "0o124200", "raster_words": 32,
                            "rows": 684},
        },
        "model_files": model_files,
    }


# ---------------------------------------------------------------- checks

# Deterministic evidence rule: a check whose own source region (the lines
# between the previous `checks.append` and this one, or from the top of main()
# for the first check) mentions a measurement or the emulator is flagged as
# mentioning a measurement; everything else gets "none". The flag records where
# the expected value came from, not what kind of run the check performs.
EVIDENCE_RE = re.compile(r"measured|nova_emulator|in the image|image's",
                         re.IGNORECASE)
EVIDENCE_RULE = ("source_evidence = 'mentions-measurement' when the lines "
                 "between the previous check and this one match "
                 "measured|nova_emulator|in the image|image's (ignore case), "
                 "else 'none'; the check still runs against the model, not "
                 "against the emulator")
# Phase 1 item 4: these two are explicitly source-based model checks. Kept in sync with
# tools/st72_checks.SOURCE_BASED_CHECKS (same indices; description text unchanged so the
# IDs derived from it stay stable).
SOURCE_BASED_ONLY = {98, 99}
CLASSIFICATION_RULE = (
    "model-level: no check boots nova_emulator or reads docs/img; the suite "
    "asserts in-process model state only (verified: tools/st72_checks.py and the "
    "tools/st72/ model package never import the emulator). Image parity lives in "
    "tools/eval_parity.py (framebuffer words) and tools/display_parity.py, not in "
    "these checks."
)
ID_RULE = ("id = printf('%03d', 1-based order) + '-' + slug(description): "
           "lowercase, runs of non-alphanumerics -> '-', truncated to 52 chars; "
           "duplicates get '-2', '-3'. The description text is preserved by "
           "Phase 1, so IDs survive the move.")


def slug(text: str) -> str:
    out = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return out[:52].rstrip("-")


def checks_from_source() -> list[dict[str, Any]]:
    """Ordered check descriptions and source lines, from run_all() in st72_checks.py.

    Phase 1 moved the suite out of `st72_handlers.py:main()`; the descriptions, their
    order and the check IDs derived from them are unchanged, only the file/line the
    `checks.append(...)` calls sit at.
    """
    with open(os.path.join(HERE, "st72_checks.py"), encoding="utf-8") as f:
        src = f.read()
    lines = src.splitlines()
    tree = ast.parse(src)
    main = next((n for n in tree.body
                 if isinstance(n, ast.FunctionDef) and n.name == "run_all"), None)
    if main is None:
        raise SystemExit("st72_checks.py: run_all() not found")
    calls = [n for n in ast.walk(main)
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
             and n.func.attr == "append" and getattr(n.func.value, "id", "") == "checks"]
    calls.sort(key=lambda n: (n.lineno, n.col_offset))
    out: list[dict[str, Any]] = []
    prev_end = (main.lineno or 1) - 1
    for n in calls:
        first = n.args[0]
        if not (isinstance(first, ast.Tuple) and first.elts
                and isinstance(first.elts[0], ast.Constant)
                and isinstance(first.elts[0].value, str)):
            raise SystemExit(f"unexpected check shape at line {n.lineno}")
        region = "\n".join(lines[prev_end:n.lineno])
        out.append({
            "description": first.elts[0].value,
            "source_line": n.lineno,
            "source_end_line": n.end_lineno,
            "source_evidence": ("mentions-measurement"
                                if EVIDENCE_RE.search(region) else "none"),
        })
        prev_end = (n.end_lineno or n.lineno) - 1
    return out


def run_verify(cmd: list[str], timeout: int = 300) -> dict[str, Any]:
    started = time.time()
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                          timeout=timeout, check=False)
    return {
        "command": " ".join(os.path.relpath(p, ROOT) if p.startswith(ROOT) else p
                            for p in cmd),
        "returncode": proc.returncode,
        "duration_s": round(time.time() - started, 2),
        "stdout": proc.stdout,
        "stderr": proc.stderr,
    }


def checks_section() -> dict[str, Any]:
    static = checks_from_source()
    run = run_verify([sys.executable, os.path.join(HERE, "st72_handlers.py"),
                      "--verify"])
    runtime: list[tuple[str, bool]] = []
    for line in run["stdout"].splitlines():
        m = re.match(r"  \[(PASS|FAIL)\] (.*)$", line)
        if m:
            runtime.append((m.group(2), m.group(1) == "PASS"))
    summary = next((ln for ln in reversed(run["stdout"].splitlines())
                    if "st72-handlers checks passed" in ln), "")

    match = len(runtime) == len(static) and all(
        a["description"] == b[0] for a, b in zip(static, runtime))
    if not match:
        # Keep the runtime order (authoritative) and drop unmatched statics.
        static = static[:len(runtime)]

    items: list[dict[str, Any]] = []
    seen: dict[str, int] = {}
    for i, (description, passed) in enumerate(runtime, 1):
        entry = static[i - 1] if i - 1 < len(static) else {}
        base = f"{i:03d}-{slug(description)}"
        seen[base] = seen.get(base, 0) + 1
        cid = base if seen[base] == 1 else f"{base}-{seen[base]}"
        item = {
            "index": i,
            "id": cid,
            "description": description,
            "classification": "model",
            "source_evidence": entry.get("source_evidence", "unknown"),
            "result_at_baseline": "pass" if passed else "fail",
            "source_line": entry.get("source_line"),
        }
        if i in SOURCE_BASED_ONLY:
            item["source_based_model_check"] = True
            item["parity_note"] = ("source-based model check, not image parity "
                                   "(docs/NEGATIVES.md: MKINSC/Instance "
                                   "allocator; DSPCH modes 1-8)")
        items.append(item)

    n_passed = sum(1 for it in items if it["result_at_baseline"] == "pass")
    classification = {
        "model": sum(1 for it in items if it["classification"] == "model"),
        "parity": sum(1 for it in items if it["classification"] == "parity"),
    }
    return {
        "command": run["command"],
        "returncode": run["returncode"],
        "duration_s": run["duration_s"],
        "summary_line": summary,
        "total": len(items),
        "passed": n_passed,
        "failed": len(items) - n_passed,
        "source_runtime_order_matches": match,
        "id_rule": ID_RULE,
        "classification_rule": CLASSIFICATION_RULE,
        "classification_counts": classification,
        "source_evidence_rule": EVIDENCE_RULE,
        "source_evidence_counts": {
            "mentions-measurement": sum(
                1 for it in items
                if it["source_evidence"] == "mentions-measurement"),
            "none": sum(1 for it in items if it["source_evidence"] == "none"),
        },
        "digest": digest_obj([{"id": it["id"], "description": it["description"]}
                              for it in items]),
        "items": items,
    }


# ---------------------------------------------------------------- slots


def slots_section() -> dict[str, Any]:
    import st72_handlers as Hh  # noqa: PLC0415 - tools dir is on sys.path

    with open(os.path.join(ROOT, "docs", "code_table.json"), encoding="utf-8") as f:
        table = json.load(f)
    entries = []
    by_func: dict[int, list[int]] = {}
    for e in table:
        fn = Hh.HANDLERS[e["code"]]
        by_func.setdefault(id(fn), []).append(e["code"])
        entry = {
            "slot": e["code"],
            "handler": e["handler"],
            "defined_in": e.get("defined_in") or [],
            "python_mirrors_in_code_table": e.get("python") or [],
            "registered_function": fn.__name__,
            "implemented": e["handler"] in Hh.IMPLEMENTED,
        }
        if not entry["implemented"]:
            entry["stub"] = True
            entry["stub_message"] = (fn.__doc__ or "").strip()
        if e["handler"] == "SPLOT":
            entry["unlinked"] = True
            entry["unlinked_note"] = (
                "CODE 43: code-table cell at 0o13416+43 is 0 in this image, so "
                "the slot has no definer and no transliteration; registered as "
                "a stub (docs/NEGATIVES.md).")
        entries.append(entry)

    aliases: list[dict[str, Any]] = []
    for codes in by_func.values():
        if len(codes) > 1:
            aliases.append({
                "function": Hh.HANDLERS[codes[0]].__name__,
                "slots": sorted(codes),
            })
    aliases.sort(key=lambda a: a["slots"][0])

    ops = [{"opix": i, "token": tok, "handler": fn.__name__}
           for i, (tok, fn) in enumerate(zip(Hh.TAB1, Hh.OPS))]
    stubs = [e["slot"] for e in entries if e["implemented"] is False]
    return {
        "source": "docs/code_table.json + tools/st72_handlers.build_registry()",
        "total_slots": len(entries),
        "implemented": sum(1 for e in entries if e["implemented"]),
        "stubs": {"count": len(stubs), "slots": stubs},
        "unlinked": [e["handler"] for e in entries if e.get("unlinked")],
        "aliases": {
            "rule": ("slots whose registered function is the same object are "
                     "aliases (the image's X1 error stub fills the unused "
                     "slots)"),
            "shared_function_slots": aliases,
        },
        "operator_jump_table": {
            "source": "CODE.SR TAB1 (lines 81-93) + the X8 forms in NUM1",
            "entries": ops,
            "x8_forms": [{"token": t, "opix": 12 + i}
                         for i, t in enumerate(Hh.X8)],
        },
        "digest": digest_obj([{k: e[k] for k in
                               ("slot", "handler", "defined_in",
                                "registered_function", "implemented")}
                              for e in entries]),
        "items": entries,
    }


# ---------------------------------------------------------------- font


def font_section() -> dict[str, Any]:
    import st72_font as F  # noqa: PLC0415

    glyph_rows = {code: rows[3] for code, rows in F.FONT.items()}
    widths = {code: rows[2] for code, rows in F.FONT.items()}
    return {
        "file": "tools/st72_font.py",
        "generated_by": "tools/extract_font.py (do not hand-edit)",
        "font": {
            "name": "FONT",
            "glyphs": len(F.FONT),
            "first_code": min(F.FONT),
            "last_code": max(F.FONT),
            "glyph_rows": sum(len(r) for r in glyph_rows.values()),
            "width_total": sum(widths.values()),
            "digest": digest_words([[code, *v] for code, v in
                                    sorted(F.FONT.items())]),
            "digest_method": ("sha256 of little-endian 16-bit words flattened "
                              "from [code, hd, xh, width, *row_words] per glyph, "
                              "sorted by code"),
        },
        "banner": {
            "name": "BANNER",
            "rows": len(F.BANNER),
            "words_per_row": len(F.BANNER[0]) if F.BANNER else 0,
            "digest": digest_words(F.BANNER),
            "digest_method": ("sha256 of little-endian 16-bit words, rows in "
                              "order, left to right"),
        },
    }


# ---------------------------------------------------------------- framebuffer


def framebuffer_section(emu_repo: str, limit: int | None,
                        with_display_point: bool) -> dict[str, Any]:
    import eval_parity as ep  # noqa: PLC0415 - existing comparison points

    # The pygame front end must be imported before eval_parity.emu_screen runs:
    # that helper installs an empty `pygame` stub via sys.modules.setdefault,
    # and a later real import would then return the stub (display_parity.py
    # imports st72_pygame first for the same reason).
    display_point = None
    if with_display_point:
        import st72_pygame as P  # noqa: PLC0415

        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        disp = P.ModelDisplay(headless=True)
        for ch in "3+4\\":
            disp.press(ch)
        ours = list(disp.bitmap.words)
        theirs = ep.emu_screen("3+4", emu_repo)
        differing = sum(1 for a, b in zip(ours, theirs) if a != b)
        differing += abs(len(ours) - len(theirs))
        display_point = {
            "source": "tools/display_parity.py (mirrored through the same "
                      "helpers: st72_pygame.ModelDisplay vs "
                      "eval_parity.emu_screen)",
            "keys": "3+4\\ (do-it = backslash)",
            "words": len(theirs),
            "differing_words": differing,
            "frontend_digest": digest_words(ours),
            "emulator_digest": digest_words(theirs),
            "match": differing == 0,
        }

    cases: list[dict[str, Any]] = []
    for text in ep.PARITY:
        cases.append({"kind": "line", "text": text})
    for session in ep.PARITY_SESSIONS:
        cases.append({"kind": "session", "text": list(session)})
    if limit is not None:
        cases = cases[:limit]

    started = time.time()
    results = []
    for case in cases:
        model_words = ep.model_screen(case["text"])
        emu_words = ep.emu_screen(case["text"], emu_repo)
        differing = sum(1 for a, b in zip(model_words, emu_words) if a != b)
        differing += abs(len(model_words) - len(emu_words))
        results.append({
            "kind": case["kind"],
            "text": case["text"],
            "words": len(emu_words),
            "differing_words": differing,
            "model_digest": digest_words(model_words),
            "emulator_digest": digest_words(emu_words),
            "match": differing == 0,
        })
    fb_time = time.time() - started

    return {
        "source": "tools/eval_parity.py PARITY + PARITY_SESSIONS",
        "comparison_point": {
            "model": "st72_handlers.press() sequence (Interp.screen)",
            "emulator": "nova_emulator framebuffer words at 0o124200",
            "words_per_case": 32 * 684,
            "digest_method": ("sha256 of little-endian 16-bit words, row "
                              "major (32 words per row, 684 rows)"),
        },
        "complete": limit is None or limit >= len(ep.PARITY) +
        len(ep.PARITY_SESSIONS),
        "cases_total": len(ep.PARITY) + len(ep.PARITY_SESSIONS),
        "cases_recorded": len(results),
        "duration_s": round(fb_time, 1),
        "display_parity_point": display_point,
        "cases": results,
    }


# ---------------------------------------------------------------- assembly


def build(emu_repo: str, no_framebuffer: bool, limit: int | None) -> dict[str, Any]:
    t0 = time.time()
    timings: dict[str, float] = {}

    def timed(name: str, fn, *a, **kw):
        started = time.time()
        value = fn(*a, **kw)
        timings[name] = round(time.time() - started, 2)
        return value

    repo = repo_facts()
    inputs = timed("inputs", inputs_section, emu_repo)
    code_table_path = os.path.join(ROOT, "docs", "code_table.json")
    with open(code_table_path, encoding="utf-8") as f:
        table_entries = json.load(f)
    code_table = timed("code_table", file_facts, code_table_path)
    checks = timed("checks", checks_section)
    slots = timed("slots", slots_section)
    font = timed("font", font_section)
    framebuffer = None
    if not no_framebuffer:
        framebuffer = timed("framebuffer", framebuffer_section, emu_repo, limit,
                            True)
    timings["total"] = round(time.time() - t0, 2)

    return {
        "_generated": {
            "do_not_edit": ("generated file — regenerate with `python3 "
                            "tools/baseline_manifest.py --write`; never hand-edit"),
            "tool": "tools/baseline_manifest.py",
            "schema": SCHEMA,
            "phase": "Phase 0 of docs/PLAN_model_architecture.md",
            "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "generator_sha256": sha256_file(os.path.abspath(__file__)),
            "runtime_python": ".".join(str(n) for n in sys.version_info[:3]),
        },
        "repo": repo,
        "inputs": inputs,
        "code_table": {
            "file": code_table,
            "entries": len(table_entries),
            "entries_digest": digest_obj(
                [{k: e[k] for k in ("code", "handler", "defined_in")}
                 for e in table_entries]),
            "entries_digest_method": ("sha256 of the canonical JSON of "
                                      "[code, handler, defined_in] per slot"),
        },
        "checks": checks,
        "slots": slots,
        "font": font,
        "framebuffer": framebuffer,
        "timings_s": timings,
    }


def summary(manifest: dict[str, Any]) -> str:
    checks = manifest["checks"]
    slots = manifest["slots"]
    out = [
        f"HEAD {manifest['repo']['head'][:12]} ({manifest['repo']['describe']})",
        f"checks: {checks['passed']}/{checks['total']} pass; "
        f"{checks['classification_counts']['model']} model-level, "
        f"{checks['classification_counts']['parity']} parity; digest "
        f"{checks['digest'][:16]}",
        f"slots: {slots['implemented']}/{slots['total_slots']} implemented; "
        f"unlinked {slots['unlinked']}; stub slots {slots['stubs']['count']}",
        f"font: {manifest['font']['font']['glyphs']} glyphs, "
        f"{manifest['font']['font']['glyph_rows']} rows; banner "
        f"{manifest['font']['banner']['rows']} rows",
    ]
    fb = manifest.get("framebuffer")
    if fb:
        bad = [c for c in fb["cases"] if not c["match"]]
        out.append(f"framebuffer: {fb['cases_recorded']} comparison points, "
                   f"{len(bad)} differing; {fb['duration_s']} s")
        if fb.get("display_parity_point"):
            dp = fb["display_parity_point"]
            out.append(f"display parity point: {dp['differing_words']} "
                       f"differing words")
    else:
        out.append("framebuffer: skipped (--no-framebuffer)")
    out.append("timings: " + ", ".join(f"{k} {v}s"
                                       for k, v in manifest["timings_s"].items()))
    return "\n".join(out)


def drift(expected: dict[str, Any], actual: dict[str, Any]) -> list[str]:
    """Compare pinned facts; generated_utc and timings are ignored."""
    problems = []
    for key in ("head", "branch"):
        if expected.get("repo", {}).get(key) != actual.get("repo", {}).get(key):
            problems.append(f"repo.{key} changed")
    for key in ("entries_digest",):
        if expected.get("code_table", {}).get(key) != \
                actual.get("code_table", {}).get(key):
            problems.append(f"code_table.{key} changed")
    for key in ("digest",):
        if expected.get("font", {}).get("font", {}).get(key) != \
                actual.get("font", {}).get("font", {}).get(key):
            problems.append(f"font.font.{key} changed")
        if expected.get("font", {}).get("banner", {}).get(key) != \
                actual.get("font", {}).get("banner", {}).get(key):
            problems.append(f"font.banner.{key} changed")
    exp_ids = [it["id"] for it in expected.get("checks", {}).get("items", [])]
    act_ids = [it["id"] for it in actual.get("checks", {}).get("items", [])]
    if exp_ids != act_ids:
        problems.append(f"check IDs/order changed ({len(exp_ids)} -> "
                        f"{len(act_ids)})")
    if expected.get("slots", {}).get("digest") != \
            actual.get("slots", {}).get("digest"):
        problems.append("slot -> handler map changed")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Record the Phase 0 baseline of the Python ST-72 model.")
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--repo", default=DEFAULT_EMU,
                    help="nova_emulator checkout (default ~/nova-emulator-st72)")
    ap.add_argument("--write", action="store_true",
                    help="write the manifest artifact (default: summary only)")
    ap.add_argument("--no-framebuffer", action="store_true",
                    help="skip the eval-parity framebuffer digests")
    ap.add_argument("--framebuffer-limit", type=int, default=None,
                    help="record at most N comparison points (default: all)")
    ap.add_argument("--json", action="store_true", help="print the manifest")
    ap.add_argument("--check", action="store_true",
                    help="compare against the existing artifact; exit 1 on drift")
    args = ap.parse_args()

    manifest = build(args.repo, args.no_framebuffer, args.framebuffer_limit)

    if args.json:
        print(json.dumps(manifest, indent=1))
    else:
        print(summary(manifest))

    rc = 0
    if not manifest["checks"]["source_runtime_order_matches"]:
        print("ERROR: source check descriptions do not match --verify output",
              file=sys.stderr)
        rc = 1
    if manifest["checks"]["failed"]:
        print(f"ERROR: {manifest['checks']['failed']} checks fail at baseline",
              file=sys.stderr)
        rc = 1

    if args.check:
        if not os.path.exists(args.out):
            print(f"ERROR: no manifest at {args.out}", file=sys.stderr)
            return 1
        with open(args.out, encoding="utf-8") as f:
            expected = json.load(f)
        problems = drift(expected, manifest)
        if problems:
            print("DRIFT vs " + os.path.relpath(args.out, ROOT) + ":",
                  file=sys.stderr)
            for p in problems:
                print("  - " + p, file=sys.stderr)
            return 1
        print("manifest matches " + os.path.relpath(args.out, ROOT))

    if args.write:
        os.makedirs(os.path.dirname(args.out), exist_ok=True)
        payload = json.dumps(manifest, indent=1) + "\n"
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(payload)
        print(f"wrote {os.path.relpath(args.out, ROOT)} "
              f"({len(payload)} bytes)")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
