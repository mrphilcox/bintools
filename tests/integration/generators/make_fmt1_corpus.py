#!/usr/bin/env python3
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Generate a generic synthetic "FMT1" binary corpus for integration testing.

This is deliberately NOT tied to any historical example format. It exercises a
mix of field widths (u8/u16/u32), a 4-byte magic, a constant-zero reserved
region, a noisy timestamp-like field, and length-prefixed records padded to a
2-byte (not 4-byte) boundary.

Layout (little-endian):

    offset  size  field
    0x00    4     magic            "FMT1"
    0x04    2     u16  record_count
    0x06    2     u16  flags        (constant 0)
    0x08    4     u32  noisy        plausible Unix timestamp, varies per file
    0x0c    4     u32  file_size    == total file length
    0x10    1     u8   version      (constant 1)
    0x11    3     -    reserved     constant zero
    0x14    ...   records: u8 length, payload[length], zero pad to 2-byte align

Usage:
    python3 make_fmt1_corpus.py OUTPUT_DIR

Writes good files, a mask-test triple, malformed files, a JSON layout spec, and
a CSV manifest of expected values into OUTPUT_DIR.
"""
import csv
import json
import struct
import sys
from pathlib import Path

MAGIC = b"FMT1"
VERSION = 1
HEADER_SIZE = 0x14
TS_BASE = 1_780_000_000  # mid-2026, a plausible Unix timestamp


def encode_record(payload: bytes) -> bytes:
    """u8 length + payload, zero-padded to a 2-byte boundary."""
    body = bytes([len(payload)]) + payload
    pad = (-len(body)) % 2
    return body + b"\x00" * pad


def build_fmt1(payloads, noisy, flags=0, count_override=None):
    """Build one FMT1 file from a list of record payloads."""
    records = b"".join(encode_record(p) for p in payloads)
    count = count_override if count_override is not None else len(payloads)
    total = HEADER_SIZE + len(records)
    header = (
        MAGIC
        + struct.pack("<H", count)
        + struct.pack("<H", flags)
        + struct.pack("<I", noisy)
        + struct.pack("<I", total)
        + bytes([VERSION])
        + b"\x00\x00\x00"
    )
    return header + records


LAYOUT = {
    "name": "fmt1",
    "endian": "little",
    "fields": [
        {"name": "magic", "type": "bytes", "offset": 0, "value_hex": "464d5431"},
        {"name": "record_count", "type": "u16", "offset": 4},
        {"name": "flags", "type": "u16", "offset": 6},
        {"name": "noisy", "type": "u32", "offset": 8},
        {"name": "file_size", "type": "u32", "offset": 12},
        {"name": "version", "type": "u8", "offset": 16, "equals": VERSION},
        {"name": "reserved", "type": "padding", "offset": 17, "length": 3,
         "value": 0},
        {"name": "records", "type": "repeat", "offset": 20,
         "count_from": "record_count", "fields": [
             {"name": "length", "type": "u8"},
             {"name": "payload", "type": "bytes", "length_from": "length"},
             {"name": "padding", "type": "padding", "align": 2, "value": 0},
         ]},
    ],
    "end": {"mode": "eof"},
}


def write_good_corpus(out_dir: Path):
    """Same-layout files whose record_count, noisy, file_size, and first-record
    payload all vary -- the corpus for fieldscan and offsetstats."""
    rows = []
    for i in range(4):
        first = bytes([0x41 + i]) * 4          # "AAAA", "BBBB", ...
        extra = [b"zz"] * i                    # pad out to record_count = i + 1
        noisy = TS_BASE + i * 1000
        data = build_fmt1([first] + extra, noisy)
        name = "good_%d.bin" % i
        (out_dir / name).write_bytes(data)
        rows.append({
            "output_path": name,
            "record_count": str(i + 1),
            "file_size": str(len(data)),
            "noisy": str(noisy),
        })
    manifest = out_dir / "manifest.csv"
    with manifest.open("w", newline="") as f:
        w = csv.DictWriter(
            f, fieldnames=["output_path", "record_count", "file_size", "noisy"],
            lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def write_mask_triple(out_dir: Path):
    """Three files for maskdiff: a and b differ ONLY in the noisy field; c
    differs from a only in the payload (outside the noisy mask)."""
    (out_dir / "mask_a.bin").write_bytes(build_fmt1([b"payload!"], noisy=1000))
    (out_dir / "mask_b.bin").write_bytes(build_fmt1([b"payload!"], noisy=2000))
    (out_dir / "mask_c.bin").write_bytes(build_fmt1([b"PAYLOADX"], noisy=1000))


def write_malformed(out_dir: Path):
    """Single-record base file plus four targeted corruptions for layoutcheck."""
    # Named so it is NOT picked up by a good_*.bin glob.
    base = build_fmt1([b"AAAA"], noisy=TS_BASE)
    (out_dir / "base.bin").write_bytes(base)

    bad_magic = bytearray(base)
    bad_magic[0:4] = b"FMTX"
    (out_dir / "bad_magic.bin").write_bytes(bad_magic)

    bad_reserved = bytearray(base)
    bad_reserved[0x11] = 0x01            # reserved region must be zero
    (out_dir / "bad_reserved.bin").write_bytes(bad_reserved)

    bad_padding = bytearray(base)
    bad_padding[0x19] = 0x01             # record pad byte must be zero
    (out_dir / "bad_padding.bin").write_bytes(bad_padding)

    bad_count = bytearray(base)
    struct.pack_into("<H", bad_count, 0x04, 5)   # claim 5 records, only 1 present
    (out_dir / "bad_count.bin").write_bytes(bad_count)

    bad_length = bytearray(base)
    bad_length[0x14] = 16             # first record claims payload past EOF
    (out_dir / "bad_length.bin").write_bytes(bad_length)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print("usage: make_fmt1_corpus.py OUTPUT_DIR", file=sys.stderr)
        return 2
    out_dir = Path(argv[0])
    out_dir.mkdir(parents=True, exist_ok=True)
    write_good_corpus(out_dir)
    write_mask_triple(out_dir)
    write_malformed(out_dir)
    (out_dir / "layout.json").write_text(json.dumps(LAYOUT, indent=2))
    print("FMT1 corpus written to %s" % out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
