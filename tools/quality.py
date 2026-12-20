#!/usr/bin/env python3
"""Quality gate for the Python Smalltalk-72 model — Phase 0 of the plan.

Runs every gate the model has today and reports one status line per gate:

  ruff          tools/st72_handlers.py (pinned scope)
  mypy          tools/st72_handlers.py (pinned scope)
  py_compile    every module under tools/
  handlers      python3 tools/st72_handlers.py --verify      (99/99)
  pygame        python3 tools/st72_pygame.py --verify       (6/6, real pygame)
  display       python3 tools/display_parity.py             (0 differing words)
  parity        python3 tools/eval_parity.py                (35/35, slow)
  closure       python3 tools/recovery_closure.py --verify  (7/7)
  svg           parse every docs/img/*.svg
  manifest      docs/review/manifest_model_baseline.json still describes HEAD

Policy for lint and typing (Phase 0 -> Phase 1 only).  The model currently has
5 ruff findings and 61 mypy errors.  This gate does **not** call that green: the
findings are recorded as known baseline debt in `BASELINE` below, printed as
"BASELINE DEBT", and the final line says NOT GREEN.  Any *new* finding (a rule
or error code not in the baseline, or a higher count than the baseline) is a
regression and fails the run with exit 1.  `--strict-lint` makes the debt itself
fatal, which is the Phase 2 acceptance mode.

Exit status: 1 if any gate fails, any new lint/type finding appears, the
manifest drifts from the tree, or (with --strict-lint) baseline debt remains;
0 otherwise.  Debt alone does not set exit 1, but it is never reported as green.

Usage:
    python3 tools/quality.py --verify              # everything, ~2 min
    python3 tools/quality.py --verify --fast       # skip eval_parity (~40 s)
    python3 tools/quality.py --verify --strict-lint
    python3 tools/quality.py --verify --json /tmp/quality.json
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from typing import Any, TypedDict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
PY = sys.executable

# ---------------------------------------------------------------- baselines

# Pinned at HEAD 52a76d2 (Phase 0), scope extended in Phase 1 when the 99 checks moved
# out of st72_handlers.py into st72_checks.py.  Totals and by-rule counts are unchanged
# by that move: the debt travelled with the code.  Phase 2 fixes it.


class RuffBaseline(TypedDict):
    version: str
    scope: list[str]
    total: int
    by_rule: dict[str, int]
    note: str


class MypyBaseline(TypedDict):
    version: str
    scope: list[str]
    total: int
    by_code: dict[str, int]
    note: str


class Baseline(TypedDict):
    head: str
    ruff: RuffBaseline
    mypy: MypyBaseline


BASELINE: Baseline = {
    "head": "52a76d2",
    "ruff": {
        "version": "0.15.14",
        "scope": ["tools/st72_handlers.py", "tools/st72_checks.py"],
        "total": 5,
        "by_rule": {"E731": 2, "F841": 3},
        "note": ("E731 lambda assignments in the model's dsp table (st72_handlers.py); "
                 "F841 unused checker locals r_put, r77c, px_show (st72_checks.py)"),
    },
    "mypy": {
        "version": "1.15.0",
        "scope": ["tools/st72_handlers.py", "tools/st72_checks.py"],
        "total": 61,
        "by_code": {"assignment": 56, "operator": 2, "no-redef": 1,
                    "return-value": 1, "index": 1},
        "note": ("mostly None-initialised checker variables that are later assigned a "
                 "list/str: 35 in st72_checks.py (check code), 26 in st72_handlers.py"),
    },
}

GATES = [
    {
        "name": "handlers",
        "label": "st72_handlers --verify",
        "cmd": [PY, "tools/st72_handlers.py", "--verify"],
        "expect": r"99/99 st72-handlers checks passed",
        "timeout": 300,
    },
    {
        "name": "pygame",
        "label": "st72_pygame --verify",
        "cmd": [PY, "tools/st72_pygame.py", "--verify"],
        "expect": r"6/6 st72-pygame checks passed",
        "timeout": 300,
    },
    {
        "name": "display",
        "label": "display_parity",
        "cmd": [PY, "tools/display_parity.py"],
        "expect": r"\[PASS\] st72_pygame bitmap equals nova_emulator framebuffer",
        "timeout": 300,
    },
    {
        "name": "parity",
        "label": "eval_parity",
        "cmd": [PY, "tools/eval_parity.py"],
        "expect": r"35/35 parity cases match word for word",
        "timeout": 900,
        "slow": True,
    },
    {
        "name": "closure",
        "label": "recovery_closure --verify",
        "cmd": [PY, "tools/recovery_closure.py", "--verify"],
        "expect": r"recovery-closure checks: 7/7; PASS",
        "timeout": 300,
    },
]


# ---------------------------------------------------------------- helpers


def run(cmd: list[str], timeout: int = 300) -> dict:
    started = time.time()
    try:
        proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                              timeout=timeout, check=False)
        out, err, rc = proc.stdout, proc.stderr, proc.returncode
    except subprocess.TimeoutExpired:
        out, err, rc = "", f"timed out after {timeout}s", 124
    except OSError as exc:
        out, err, rc = "", f"{exc.__class__.__name__}: {exc}", 127
    return {
        "command": " ".join(cmd),
        "returncode": rc,
        "stdout": out,
        "stderr": err,
        "text": out + err,
        "duration_s": round(time.time() - started, 1),
    }


def tail(text: str, n: int = 3) -> str:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    return " | ".join(lines[-n:]) if lines else ""


def counts_match(observed: dict[str, int], allowed: dict[str, int]) -> list[str]:
    """Names whose count exceeds the baseline (empty means no regression)."""
    return [k for k, v in observed.items() if v > allowed.get(k, 0)]


# ---------------------------------------------------------------- lint steps


def ruff_step() -> dict:
    cmd = ["ruff", "check", "--output-format=concise", *BASELINE["ruff"]["scope"]]
    res = run(cmd, 120)
    findings: list[dict[str, Any]] = []
    for line in res["text"].splitlines():
        m = re.match(r"^(?P<file>[^:]+):(?P<line>\d+):(?P<col>\d+): "
                     r"(?P<rule>[A-Z]+\d+) (?P<msg>.*)$", line)
        if m:
            findings.append({"file": m.group("file"),
                             "line": int(m.group("line")),
                             "rule": m.group("rule"),
                             "message": m.group("msg")})
    by_rule: dict[str, int] = {}
    for f in findings:
        by_rule[f["rule"]] = by_rule.get(f["rule"], 0) + 1
    version = run(["ruff", "--version"], 30)["text"].strip().splitlines()
    step = {
        "name": "ruff",
        "command": res["command"],
        "duration_s": res["duration_s"],
        "tool_version": version[0] if version else "?",
        "findings": len(findings),
        "by_rule": by_rule,
        "items": findings,
    }
    base = BASELINE["ruff"]
    notes = []
    if base["version"] not in step["tool_version"]:
        notes.append(f"tool version differs from pinned {base['version']}")
    new = counts_match(by_rule, base["by_rule"])
    if res["returncode"] not in (0, 1):
        step["status"] = "fail"
        notes.append(f"ruff exited {res['returncode']}: {tail(res['text'])}")
    elif len(findings) == 0:
        step["status"] = "pass"
    elif new or len(findings) > base["total"]:
        step["status"] = "fail"
        if new:
            notes.append("new findings beyond baseline: " +
                         ", ".join(f"{r} x{by_rule[r]}" for r in new))
        else:
            notes.append(f"total {len(findings)} > baseline {base['total']}")
    else:
        step["status"] = "debt"
    step["detail"] = "; ".join(notes) if notes else (
        f"{len(findings)} known findings ({_fmt(by_rule)})")
    return step


def mypy_step() -> dict:
    cmd = ["mypy", "--no-color", *BASELINE["mypy"]["scope"]]
    res = run(cmd, 600)
    errors: list[dict[str, Any]] = []
    for line in res["text"].splitlines():
        m = re.match(r"^(?P<file>[^:]+):(?P<line>\d+): error: (?P<msg>.*?)"
                     r"(?:  \[(?P<code>[a-z-]+)\])?$", line)
        if m:
            errors.append({"file": m.group("file"), "line": int(m.group("line")),
                           "code": m.group("code") or "?", "message": m.group("msg")})
    by_code: dict[str, int] = {}
    for e in errors:
        by_code[e["code"]] = by_code.get(e["code"], 0) + 1
    version = run(["mypy", "--version"], 30)["text"].strip().splitlines()
    step = {
        "name": "mypy",
        "command": res["command"],
        "duration_s": res["duration_s"],
        "tool_version": version[0] if version else "?",
        "findings": len(errors),
        "by_code": by_code,
        "items": errors,
    }
    base = BASELINE["mypy"]
    notes = []
    if base["version"] not in step["tool_version"]:
        notes.append(f"tool version differs from pinned {base['version']}")
    new = counts_match(by_code, base["by_code"])
    m = re.search(r"Found (\d+) error", res["text"])
    found = int(m.group(1)) if m else len(errors)
    if res["returncode"] not in (0, 1):
        step["status"] = "fail"
        notes.append(f"mypy exited {res['returncode']}: {tail(res['text'])}")
    elif found == 0:
        step["status"] = "pass"
    elif new or found > base["total"]:
        step["status"] = "fail"
        if new:
            notes.append("new error codes beyond baseline: " + ", ".join(new))
        else:
            notes.append(f"total {found} > baseline {base['total']}")
    else:
        step["status"] = "debt"
    step["detail"] = "; ".join(notes) if notes else (
        f"{found} known errors ({_fmt(by_code)})")
    return step


def py_compile_step() -> dict:
    res = run([PY, "-m", "compileall", "-q", "tools"], 300)
    step = {"name": "py_compile", "command": res["command"],
            "duration_s": res["duration_s"],
            "status": "pass" if res["returncode"] == 0 else "fail",
            "detail": tail(res["text"]) or "tools/ compiles"}
    return step


def svg_step() -> dict:
    started = time.time()
    files = sorted(glob.glob(os.path.join(ROOT, "docs", "img", "*.svg")))
    failures = []
    for path in files:
        try:
            root = ET.parse(path).getroot()
        except ET.ParseError as exc:
            failures.append(f"{os.path.basename(path)}: {exc}")
            continue
        if not root.tag.endswith("svg"):
            failures.append(f"{os.path.basename(path)}: root is {root.tag}")
    return {
        "name": "svg",
        "command": "xml.etree.ElementTree parse docs/img/*.svg",
        "duration_s": round(time.time() - started, 1),
        "status": "pass" if files and not failures else "fail",
        "detail": (f"{len(files)} SVG files parse" if not failures
                   else "; ".join(failures)),
        "files": [os.path.basename(p) for p in files],
    }


# ---------------------------------------------------------------- gates


def gate_step(spec: dict, skip: bool = False) -> dict:
    if skip:
        return {"name": spec["name"], "label": spec["label"],
                "command": " ".join(spec["cmd"]), "status": "skip",
                "detail": "skipped by flag"}
    res = run(spec["cmd"], spec["timeout"])
    m = re.search(spec["expect"], res["text"])
    ok = res["returncode"] == 0 and bool(m)
    return {
        "name": spec["name"],
        "label": spec["label"],
        "command": res["command"],
        "duration_s": res["duration_s"],
        "status": "pass" if ok else "fail",
        "expect": spec["expect"],
        "matched": m.group(0) if m else None,
        "detail": tail(res["text"], 2) if not ok else (m.group(0) if m else ""),
    }


# ---------------------------------------------------------------- manifest


def manifest_step() -> dict:
    """Compare the tree's pinned facts with docs/review/manifest_model_baseline."""
    path = os.path.join(ROOT, "docs", "review", "manifest_model_baseline.json")
    started = time.time()
    if not os.path.exists(path):
        return {"name": "manifest", "command": "docs/review/manifest_model_baseline.json",
                "status": "skip", "detail": "no manifest artifact present",
                "duration_s": 0.0}
    try:
        import baseline_manifest as bm  # noqa: PLC0415 - reuse the digest rules
    except Exception as exc:  # pragma: no cover - environment failure
        return {"name": "manifest", "command": "baseline_manifest import",
                "status": "fail", "detail": f"{exc.__class__.__name__}: {exc}",
                "duration_s": 0.0}
    with open(path, encoding="utf-8") as f:
        expected = json.load(f)

    problems: list[str] = []
    code_table = os.path.join(ROOT, "docs", "code_table.json")
    if bm.sha256_file(code_table) != \
            expected.get("code_table", {}).get("file", {}).get("sha256"):
        problems.append("docs/code_table.json digest changed")

    import st72_font as F  # noqa: PLC0415

    font = {
        "font": bm.digest_words([[c, *v] for c, v in sorted(F.FONT.items())]),
        "banner": bm.digest_words(F.BANNER),
    }
    if font["font"] != expected.get("font", {}).get("font", {}).get("digest"):
        problems.append("st72_font.FONT digest changed")
    if font["banner"] != expected.get("font", {}).get("banner", {}).get("digest"):
        problems.append("st72_font.BANNER digest changed")

    import st72_handlers as Hh  # noqa: PLC0415

    with open(os.path.join(ROOT, "docs", "code_table.json"), encoding="utf-8") as f:
        table = json.load(f)
    slots = bm.digest_obj([{"slot": e["code"], "handler": e["handler"],
                            "defined_in": e.get("defined_in") or [],
                            "registered_function": Hh.HANDLERS[e["code"]].__name__,
                            "implemented": e["handler"] in Hh.IMPLEMENTED}
                           for e in table])
    if slots != expected.get("slots", {}).get("digest"):
        problems.append("slot -> handler map changed")

    res = run([PY, "tools/st72_handlers.py", "--verify"], 300)
    runtime = [m.group(2) for m in
               (re.match(r"  \[(PASS|FAIL)\] (.*)$", ln)
                for ln in res["stdout"].splitlines()) if m]
    ids = [f"{i:03d}-{bm.slug(d)}" for i, d in enumerate(runtime, 1)]
    expected_ids = [it["id"] for it in expected.get("checks", {}).get("items", [])]
    if ids != expected_ids:
        problems.append(f"check IDs/order changed ({len(expected_ids)} -> "
                        f"{len(ids)})")

    return {
        "name": "manifest",
        "command": "compare docs/review/manifest_model_baseline.json",
        "duration_s": round(time.time() - started, 1),
        "status": "pass" if not problems else "fail",
        "detail": ("manifest matches the tree" if not problems
                   else "; ".join(problems)),
    }


# ---------------------------------------------------------------- output


def _fmt(counts: dict[str, int]) -> str:
    return ", ".join(f"{k} {v}" for k, v in sorted(counts.items()))


def main() -> int:
    ap = argparse.ArgumentParser(description="Run every model gate at once.")
    ap.add_argument("--verify", action="store_true",
                    help="run the full suite (default behaviour; kept for "
                         "consistency with the other tools)")
    ap.add_argument("--fast", action="store_true",
                    help="skip eval_parity (the slow framebuffer differential)")
    ap.add_argument("--strict-lint", action="store_true",
                    help="treat the recorded lint/type debt as a failure "
                         "(Phase 2 acceptance mode)")
    ap.add_argument("--json", metavar="PATH", default=None,
                    help="also write the report as JSON")
    args = ap.parse_args()

    started = time.time()
    steps: list[dict] = []
    steps.append(ruff_step())
    steps.append(mypy_step())
    steps.append(py_compile_step())
    for spec in GATES:
        steps.append(gate_step(spec, skip=bool(args.fast and spec.get("slow"))))
    steps.append(svg_step())
    steps.append(manifest_step())

    failed = [s for s in steps if s["status"] == "fail"]
    skipped = [s for s in steps if s["status"] == "skip"]
    debt = [s for s in steps if s["status"] == "debt"]

    width = max(len(s.get("label", s["name"])) for s in steps)
    print("quality gate — Smalltalk-72 Python model")
    for s in steps:
        label = s.get("label", s["name"]).ljust(width)
        status = s["status"].upper()
        dur = s.get("duration_s")
        print(f"  {status:<6} {label}  {s.get('detail', '')}"
              + (f"  [{dur}s]" if dur is not None else ""))

    if debt:
        print("lint/type baseline debt (recorded, not fixed in Phase 0/1):")
        lint: dict[str, RuffBaseline | MypyBaseline] = {
            "ruff": BASELINE["ruff"], "mypy": BASELINE["mypy"]}
        for s in debt:
            print(f"  {s['name']}: {s['detail']} — {lint[s['name']]['note']}")
    if failed:
        print("REGRESSIONS / failures:")
        for s in failed:
            print(f"  {s['name']}: {s.get('detail', '')}")

    gates_ok = not failed and not skipped
    print(f"gates: {sum(1 for s in steps if s['status'] == 'pass')}/"
          f"{len(steps)} pass"
          + (f", {len(skipped)} skipped ({', '.join(s['name'] for s in skipped)})"
             if skipped else ""))

    strict_debt = bool(debt) and args.strict_lint
    if failed or strict_debt:
        print("status: FAIL" + (" (baseline debt is fatal under --strict-lint)"
                                if strict_debt and not failed else ""))
        rc = 1
    elif debt:
        total = sum(s["findings"] for s in debt)
        print(f"status: NOT GREEN — gates pass, but {total} known lint/type "
              f"findings remain (Phase 2 clears them)")
        rc = 0
    elif skipped:
        print("status: PARTIAL — gates green, but part of the suite was skipped")
        rc = 0
    else:
        print("status: GREEN")
        rc = 0
    print(f"total {round(time.time() - started, 1)}s")

    if args.json:
        report = {
            "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "python": ".".join(str(n) for n in sys.version_info[:3]),
            "status": ("fail" if rc else ("not-green" if debt else "green")),
            "baseline": BASELINE,
            "steps": steps,
            "regressions": [s["name"] for s in failed],
            "gates_ok": gates_ok,
        }
        with open(args.json, "w", encoding="utf-8") as f:
            f.write(json.dumps(report, indent=1) + "\n")
        print(f"wrote {args.json}")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
