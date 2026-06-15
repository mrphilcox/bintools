#!/usr/bin/env python3
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Generate an intentionally "odd-shaped" synthetic binary corpus.

Its only job is to keep the toolchain honest: NOT every format has a 4-byte
magic, u32 fields, or 4-byte alignment. This fixture has a 3-byte magic, a
big-endian u16, and a u32 sitting at an unaligned offset.

Layout:

    offset  size  field
    0x00    3     magic     "ODD"      (3-byte, non-4-byte magic)
    0x03    1     u8 version           (constant 1)
    0x04    2     u16be count          (big-endian, varies per file)
    0x06    1     u8 flags             (constant 0)
    0x07    4     u32le noisy          (u32 at UNALIGNED offset 0x07)
    0x0b    1     -     reserved        constant zero
    0x0c    ...   records: u8 length, payload[length], zero pad to 2-byte align

Usage:
    python3 make_odd_corpus.py OUTPUT_DIR
"""
import csv
import json
import struct
import sys
from pathlib import Path

MAGIC = b"ODD"
VERSION = 1
HEADER_SIZE = 0x0c
TS_BASE = 1_780_500_000


def encode_record(payload: bytes) -> bytes:
    body = bytes([len(payload)]) + payload
    pad = (-len(body)) % 2
    return body + b"\x00" * pad


def build_odd(payloads, count, noisy, flags=0):
    records = b"".join(encode_record(p) for p in payloads)
    header = (
        MAGIC
        + bytes([VERSION])
        + struct.pack(">H", count)      # big-endian count
        + bytes([flags])
        + struct.pack("<I", noisy)       # unaligned little-endian u32
        + b"\x00"
    )
    return header + records


LAYOUT = {
    "name": "odd",
    "endian": "little",
    "fields": [
        {"name": "magic", "type": "bytes", "offset": 0, "value_hex": "4f4444"},
        {"name": "version", "type": "u8", "offset": 3, "equals": VERSION},
        {"name": "count", "type": "u16", "offset": 4, "endian": "big"},
        {"name": "flags", "type": "u8", "offset": 6},
        {"name": "noisy", "type": "u32", "offset": 7},
        {"name": "reserved", "type": "padding", "offset": 11, "length": 1,
         "value": 0},
        {"name": "records", "type": "repeat", "offset": 12,
         "count_from": "count", "fields": [
             {"name": "length", "type": "u8"},
             {"name": "payload", "type": "bytes", "length_from": "length"},
             {"name": "padding", "type": "padding", "align": 2, "value": 0},
         ]},
    ],
    "end": {"mode": "eof"},
}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print("usage: make_odd_corpus.py OUTPUT_DIR", file=sys.stderr)
        return 2
    out_dir = Path(argv[0])
    out_dir.mkdir(parents=True, exist_ok=True)

    rows = []
    for i in range(4):
        count = i + 1
        payloads = [bytes([0x61 + i]) * 4] + [b"yy"] * i
        noisy = TS_BASE + i * 777
        data = build_odd(payloads, count, noisy)
        name = "odd_%d.bin" % i
        (out_dir / name).write_bytes(data)
        rows.append({"output_path": name, "count": str(count)})

    manifest = out_dir / "manifest.csv"
    with manifest.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["output_path", "count"],
                           lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    (out_dir / "layout.json").write_text(json.dumps(LAYOUT, indent=2))
    print("ODD corpus written to %s" % out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
