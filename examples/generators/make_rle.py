#!/usr/bin/env python3
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Generate a deterministic RLE binary file from stdin bytes."""

import struct
import sys


MAGIC = b"RLE1"
MAX_RUN_LENGTH = 255


def encode_runs(payload):
    runs = []
    index = 0

    while index < len(payload):
        value = payload[index]
        count = 1
        index += 1

        while (
            index < len(payload)
            and payload[index] == value
            and count < MAX_RUN_LENGTH
        ):
            count += 1
            index += 1

        runs.append((count, value))

    return runs


def make_document(payload):
    runs = encode_runs(payload)
    header = MAGIC + struct.pack("<I", len(payload)) + struct.pack("<I", len(runs))
    body = b"".join(struct.pack("<BB", count, value) for count, value in runs)
    return header + body


def main(argv=None):
    if argv is None:
        argv = sys.argv

    if len(argv) != 2:
        print("usage: make_rle.py OUTPUT", file=sys.stderr)
        return 2

    payload = sys.stdin.buffer.read()

    try:
        with open(argv[1], "wb") as output:
            output.write(make_document(payload))
    except OSError:
        print("error: could not write output file", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
