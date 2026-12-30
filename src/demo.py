#!/usr/bin/env python3
"""Puts the web interface of this version into site/demo.html. The pretend server before it and the stories after it stay as they are.

Usage: python3 src/demo.py"""
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "lang"))
sys.dont_write_bytecode = True
import translate  # noqa: E402

PAGE = HERE.parent / "site" / "demo.html"
END = "\n// ---------- Stories for the page around this demo"


def swap(text, begin, end, new):
    """Replaces what is between the first begin and the end after it."""
    i = text.index(begin) + len(begin)
    return text[:i] + new + text[text.index(end, i):]


def main():
    old = PAGE.read_text()
    script, missing, _ = translate.english((HERE / "web" / "app.js").read_text())
    assert not missing, missing
    script = script.replace("'use strict';\n", "", 1).strip("\n")
    first = script.split("\n", 1)[0]
    version = re.search(r'^VERSION = "([\d.]+)"', (HERE / "main.py").read_text(), re.M)[1]
    new = swap(old, "<style>", "</style>", "\n" + (HERE / "web" / "style.css").read_text().strip("\n") + "\n")
    new = swap(new, first, END, script[len(first):] + "\n")
    was = re.search(r'"version":"([\d.]+)"', new)[1]
    new = new.replace(f'"version":"{was}"', f'"version":"{version}"')
    PAGE.write_text(new)
    print(f"{PAGE.name}: {was} -> {version}, {len(new.encode())} bytes")


if __name__ == "__main__":
    main()
