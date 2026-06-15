#!/usr/bin/env python3
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Generate a deterministic checksum binary file from stdin bytes."""

import struct
import sys


MAGIC = b"CHK1"
UINT32_MODULUS = 2**32


def make_document(payload):
    checksum = sum(payload) % UINT32_MODULUS
    return (
        MAGIC
        + struct.pack("<I", len(payload))
        + payload
        + struct.pack("<I", checksum)
    )


def main(argv=None):
    if argv is None:
        argv = sys.argv

    if len(argv) != 2:
        print("usage: make_checksum.py OUTPUT", file=sys.stderr)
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
