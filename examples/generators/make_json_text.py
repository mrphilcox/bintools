#!/usr/bin/env python3
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Generate deterministic JSON from UTF-8 stdin text."""

import json
import sys


def make_document(text):
    return {
        "format": "sample-json-v1",
        "length": len(text),
        "lines": text.splitlines(),
        "text": text,
    }


def main(argv=None):
    if argv is None:
        argv = sys.argv

    if len(argv) != 2:
        print("usage: make_json_text.py OUTPUT", file=sys.stderr)
        return 2

    try:
        text = sys.stdin.buffer.read().decode("utf-8")
    except UnicodeDecodeError:
        print("error: stdin is not valid UTF-8", file=sys.stderr)
        return 1

    try:
        with open(argv[1], "w", encoding="utf-8", newline="\n") as output:
            json.dump(make_document(text), output, sort_keys=True, indent=2)
            output.write("\n")
    except OSError:
        print("error: could not write output file", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
