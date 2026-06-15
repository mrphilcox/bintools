#!/usr/bin/env python3
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Generate a deterministic offset-table binary file from stdin bytes."""

import struct
import sys


MAGIC = b"OTBL"
RECORD_SIZE = 16
FIXED_HEADER_SIZE = 12
TABLE_ENTRY_SIZE = 8


def split_records(payload):
    return [
        payload[index : index + RECORD_SIZE]
        for index in range(0, len(payload), RECORD_SIZE)
    ]


def make_document(payload):
    records = split_records(payload)
    record_count = len(records)
    header_size = FIXED_HEADER_SIZE + (record_count * TABLE_ENTRY_SIZE)

    header = MAGIC + struct.pack("<I", record_count) + struct.pack("<I", header_size)

    offset = header_size
    table_entries = []
    for record in records:
        table_entries.append(struct.pack("<II", offset, len(record)))
        offset += len(record)

    return header + b"".join(table_entries) + b"".join(records)


def main(argv=None):
    if argv is None:
        argv = sys.argv

    if len(argv) != 2:
        print("usage: make_offset_table.py OUTPUT", file=sys.stderr)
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
