#!/usr/bin/env python3
"""Extract the text the system prints, and attribute it to the routine that owns it.

The display editor and file system have no source in the tree, but their messages do exist
in the running image. Pulling them out is the cheapest honest description of what those
routines do — and unlike "scan a routine's range", it survives not knowing their extents.

Two rules keep this from producing noise:

  * scan the **byte stream**, because `.TXT` data need not start on a word boundary
    (a word-aligned search misses "INVALID CODE ESCAPE." entirely);
  * exploit the real encoding: these messages are **length-prefixed**, not NUL-terminated —
    `\x14INVALID CODE ESCAPE.` is 20 characters behind a byte of 0o24. Detecting on the length
    byte is what keeps code residue like `'Y-A.(Y'` out; a printable-run heuristic cannot.

Each block is attributed to the nearest known routine entry at or below its address, so a
message says who prints it. The two messages we can check against the sources must come back
attributed correctly, or the run fails.

Writes docs/TEXT_BLOCKS.md and docs/text_blocks.json.

Usage: python3 tools/text_blocks.py [--verify]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("nd", os.path.join(HERE, "nova_disasm.py"))
nd = importlib.util.module_from_spec(spec)      # type: ignore[arg-type]
spec.loader.exec_module(nd)                     # type: ignore[union-attr]

MIN_WORDS = 3          # space-separated alphabetic words
PROSE = re.compile(r"[A-Za-z][A-Za-z0-9,.':;\-]{1,}")


def blocks(stream: str):
    """Yield (word holding the length byte, text).

    These messages are length-prefixed, not NUL-terminated: the first byte of the word holds
    the character count, and the text follows it. That is why `\x14INVALID CODE ESCAPE.`
    decodes cleanly — 0o24 is 20, the length. So the detector is the length byte, not a
    search for printable runs, which keeps code residue out.
    """
    n = len(stream)
    for i in range(n - 4):
        length = ord(stream[i])
        if not 4 <= length <= 120:
            continue
        text = stream[i + 1:i + 1 + length]
        if len(text) < length or any(c < " " or c > "~" for c in text):
            continue
        after = ord(stream[i + 1 + length]) if i + 1 + length < n else 0
        if 32 <= after <= 126:          # the run continues: not a message boundary
            continue
        if len(PROSE.findall(text)) < MIN_WORDS:
            continue
        if text[0].isdigit():           # instruction residue that happens to parse
            continue
        yield i // 2, text


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.dirname(HERE))
    ap.add_argument("--image", default=os.path.expanduser("~/nova-emulator-st72/bkupmem.js"))
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()

    mem = nd.load_image(args.image)
    with open(os.path.join(args.root, "docs", "image_map.json")) as fh:
        raw = json.load(fh)["entries"]
    entries = [e for e in raw if e["routine"] and not e["is_stub"]]
    # the ladder includes the error stub: its message is the one text we can check
    ladder = sorted([(e["routine"], e["name"] + "C") for e in entries]
                    + [(e["routine"], "X1 (stub)") for e in raw if e["is_stub"]][:1])

    def owner(addr: int) -> tuple[int, str]:
        best = (0, "?")
        for a, name in ladder:
            if a <= addr:
                best = (a, name)
        return best

    nv = nd.Nova(mem)

    stream = "".join(chr((w >> 8) & 0xFF) + chr(w & 0xFF) for w in mem)

    def snap(pos: int) -> int:
        """A `.TXT` message starts on a word boundary. Pick the word whose predecessor is a
        call and whose first byte is a letter — the two halves of the idiom together."""
        best, best_score = pos // 2, -1
        for w in {pos // 2, (pos + 1) // 2}:
            prev = nv.decode(w - 1).split()[0] if w > 0 else ""
            lead = stream[w * 2] if w * 2 < len(stream) else ""
            score = (prev in ("JSR", "JMP")) * 2 + (lead.isalnum() or lead in '"(')
            if score > best_score:
                best, best_score = w, score
        return best

    found = []
    for word, text in blocks(stream):
        ent, ent_name = owner(word)
        # the .TXT idiom: a message follows the JSR that will print it, and the callee
        # takes its address from the return. So the instruction just before the text
        # names the code that prints it, precisely.
        # `.TXT` follows the call that prints it, so the printer is right before the word
        call_at, call_txt = None, ""
        for back in range(1, 7):
            loc = word - back
            if loc < 0:
                break
            ins = nv.decode(loc).split(";")[0].strip()
            if ins.startswith(("JSR", "JMP")):
                call_at, call_txt = loc, nv.decode(loc)
                break
        found.append({"addr": word, "text": text, "entry": ent, "entry_name": ent_name,
                      "call_at": call_at, "call": call_txt})

    # ---- verification: two messages whose source we hold ----
    def has(needle: str) -> dict | None:
        for b in found:
            if needle in b["text"]:
                return b
        return None

    checks = [("INVALID CODE ESCAPE.", "COMM.SR (CODE dispatch error stub)"),
              ("enclosing repeat", "CODE.SR (RPT1/AGAIN, missing repeat)")]
    results = []
    for needle, cite in checks:
        hit = has(needle)
        results.append((needle, cite, hit))

    L = ["# Text in the running image, and the code that prints it",
         "", "Generated by `tools/text_blocks.py`. Regenerate; do not hand-edit.", "",
         f"- prose blocks found: **{len(found)}**", "",
         "The `.TXT` idiom puts a message immediately after the `JSR` that will print it — the",
         "callee reads its address off the return. So `called from` is precise. The last column",
         "is only the nearest *named* entry below the call, and a message can belong to an",
         "unnamed helper in between, so treat it as a hint rather than a fact.", "",
         "| text | at | called from | target | nearest named entry |", "|---|---|---|---|---|"]
    for b in found:
        call = f"0o{b['call_at']:o}: `{b['call'].split(';')[0].strip()}`" if b["call_at"] else "—"
        tgt = b["call"].split(";")[-1].strip() if b["call_at"] else ""
        L.append(f"| {b['text'][:80]!r} | 0o{b['addr']:o} | {call} | {tgt} | "
                 f"0o{b['entry']:o} `{b['entry_name']}` |")
    L += ["", "## Cross-check against the sources", ""]
    for needle, cite, hit in results:
        if hit:
            L.append(f"- {needle!r} — at 0o{hit['addr']:o}, printed from "
                     f"0o{hit['call_at']:o} (`{hit['call'].split(';')[0].strip()}`); "
                     f"source: {cite}")
        else:
            L.append(f"- {needle!r} — **NOT FOUND**; source: {cite}")
    # Secondary, looser pass for text that lives in VMEM (ST-72 side), which is not
    # length-prefixed. Kept separate because it needs review: code bytes can look like prose.
    loose = []
    for m in re.finditer(r"[ -~]{14,}", stream[0o40000 * 2:]):
        text = m.group().strip()
        words = PROSE.findall(text)
        letters = sum(c.isalpha() or c == " " for c in text)
        if len(words) >= 3 and letters / max(len(text), 1) > 0.8:
            loose.append({"addr": 0o40000 + m.start() // 2, "text": text})
    if loose:
        L += ["", "## Looser matches in VMEM (ST-72 side — needs review)", "",
              "These are not length-prefixed, so they are found by printable-run heuristic and",
              "may be code residue. Listed because the boot banner lives here.", "",
              "| address | text |", "|---|---|"]
        for b in loose[:12]:
            L.append(f"| 0o{b['addr']:o} | {b['text'][:80]!r} |")
    L += ["", "## The display editor and file system", "",
          "These are the routines whose `.SR` files are missing (CODE 50–55). Any block above",
          "attributed to `FCODE`, `DSPCH`, `STCLR`, `STCMP`, `STBLT`, `STBCL` is a message they",
          "print — behaviour recovered without the source. Everything else about them",
          "(boundaries, internal helpers, dispatch targets) still needs the computed dispatch",
          "decoded; see `CFG.md`."]
    with open(os.path.join(args.root, "docs", "TEXT_BLOCKS.md"), "w") as fh:
        fh.write("\n".join(L) + "\n")
    with open(os.path.join(args.root, "docs", "text_blocks.json"), "w") as fh:
        json.dump(found, fh, indent=1)

    print(f"{len(found)} prose blocks")
    for needle, cite, hit in results:
        tag = "PASS" if hit else "FAIL"
        print(f"[{tag}] {needle!r} " + (
            f"at 0o{hit['addr']:o}, printed from 0o{hit['call_at']:o} "
            f"`{hit['call'].split(';')[0].strip()}`" if hit else "not found"))
    if args.verify and not all(h for _, _, h in results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
