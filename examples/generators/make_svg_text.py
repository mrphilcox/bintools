#!/usr/bin/env python3
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Generate deterministic SVG from UTF-8 stdin text."""

import sys
from xml.sax.saxutils import escape


WIDTH = 800
HEIGHT = 600
FONT_FAMILY = "monospace"
FONT_SIZE = 16
TEXT_X = 16
TEXT_Y_START = 24
LINE_HEIGHT = 20


def make_svg(text):
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" viewBox="0 0 {WIDTH} {HEIGHT}">',
        '  <rect width="100%" height="100%" fill="white"/>',
    ]

    for index, line in enumerate(text.splitlines()):
        y = TEXT_Y_START + (index * LINE_HEIGHT)
        escaped_line = escape(line)
        lines.append(
            f'  <text x="{TEXT_X}" y="{y}" font-family="{FONT_FAMILY}" '
            f'font-size="{FONT_SIZE}" fill="black">{escaped_line}</text>'
        )

    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def main(argv=None):
    if argv is None:
        argv = sys.argv

    if len(argv) != 2:
        print("usage: make_svg_text.py OUTPUT", file=sys.stderr)
        return 2

    try:
        text = sys.stdin.buffer.read().decode("utf-8")
    except UnicodeDecodeError:
        print("error: stdin is not valid UTF-8", file=sys.stderr)
        return 1

    try:
        with open(argv[1], "w", encoding="utf-8", newline="\n") as output:
            output.write(make_svg(text))
    except OSError:
        print("error: could not write output file", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
