"""Tests for the scope docs' "For visitors" lines, which sos-site's build lists on What's new and refuses when one is
malformed (design/v0/v0.9.51.md)."""
from __future__ import annotations

import re
from pathlib import Path

DESIGN = Path(__file__).resolve().parents[1] / "design"
KINDS = ("New dataset", "Updated dataset", "Gallery", "Simulator", "Privacy")   # sos-site's CHANGE_KINDS
SECTION = re.compile(r"(?ms)^## For visitors[ \t]*\n(.*?)(?=^## |\Z)")
BULLET = re.compile(rf"- (?:{'|'.join(KINDS)}): \S")


def bad_lines(text: str) -> list[str]:
    """Return a scope doc's For visitors lines that are neither "- Kind: text" nor an indented wrap of one. Tested by test_a_bad_line_is_found with each kind of bad line and with good ones."""
    section, bad, open_bullet = SECTION.search(text), [], False
    for line in section.group(1).splitlines() if section else ():
        if BULLET.match(line):
            open_bullet = True
        elif line.strip() and not (open_bullet and line.startswith("  ")):
            bad.append(line)
    return bad


def test_a_bad_line_is_found():
    """Checks a line with a word that isn't a kind, no text, no bullet or a wrap of nothing is found, and good ones aren't. Covers bad_lines; this test is not itself tested."""
    doc = "# v1\n\n## For visitors\n\n{}\n\n## What it decides\n\n- Eight more: not read.\n"
    for line in ("- Eight new datasets: Mercury", "- New dataset:", "New dataset: Mars", "  a wrap of nothing"):
        assert bad_lines(doc.format(line)) == [line]
    assert bad_lines(doc.format("- New dataset: Mars,\n  whole.\n- Gallery: Bigger cards.")) == []
    assert bad_lines("# v1\n\n## What it decides\n\n- Anything.\n") == []


def test_every_scope_doc_keeps_the_rule():
    """Checks every scope doc here, so a line sos-site would refuse never reaches a tag. Covers the docs in design/; sos-site's own parser is tested in its repo."""
    docs = sorted(DESIGN.glob("v*/v*.md"))
    assert docs and {d.name: bad_lines(d.read_text(encoding="utf-8")) for d in docs if bad_lines(d.read_text(encoding="utf-8"))} == {}
