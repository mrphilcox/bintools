#!/usr/bin/env python3
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Generate CSV rows by splitting stdin text on vowels."""

import csv
import re
import sys


VOWEL_RE = re.compile("[aeiou]", re.IGNORECASE)
MAX_COLUMNS = 5


def rows_from_text(text):
    fields = VOWEL_RE.split(text)
    for index in range(0, len(fields), MAX_COLUMNS):
        yield fields[index : index + MAX_COLUMNS]


def main(argv=None):
    if argv is None:
        argv = sys.argv

    if len(argv) != 2:
        print("usage: make_csv_vowels.py OUTPUT", file=sys.stderr)
        return 2

    try:
        text = sys.stdin.buffer.read().decode("utf-8")
    except UnicodeDecodeError:
        print("error: stdin is not valid UTF-8", file=sys.stderr)
        return 1

    try:
        with open(argv[1], "w", encoding="utf-8", newline="") as output:
            writer = csv.writer(output)
            writer.writerows(rows_from_text(text))
    except OSError:
        print("error: could not write output file", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
