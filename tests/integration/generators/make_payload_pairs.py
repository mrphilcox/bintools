#!/usr/bin/env python3
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Generate input/output file pairs for payloadscan integration testing.

Each scenario writes a `<name>_in.bin` / `<name>_out.bin` pair into OUTPUT_DIR:

    raw    full input copied verbatim into the output after a header
    trunc  a long input that the output keeps only a 255-byte prefix of
    split  two input tokens kept in the output with their delimiter dropped
    bin    binary payload with NUL and high bytes copied into the output
    hex    input emitted as lowercase hexadecimal text
    b64    input emitted as base64 text
    repeat input emitted twice
    nomatch no input bytes emitted

Usage:
    python3 make_payload_pairs.py OUTPUT_DIR
"""
import base64
import csv
import sys
from pathlib import Path


def write_pair(out_dir: Path, name: str, inp: bytes, out: bytes):
    (out_dir / ("%s_in.bin" % name)).write_bytes(inp)
    (out_dir / ("%s_out.bin" % name)).write_bytes(out)


def write_manifest(out_dir: Path, names):
    with (out_dir / "manifest.csv").open("w", newline="") as f:
        w = csv.DictWriter(
            f, fieldnames=["input_path", "output_path"], lineterminator="\n")
        w.writeheader()
        for name in names:
            w.writerow({
                "input_path": "%s_in.bin" % name,
                "output_path": "%s_out.bin" % name,
            })

    with (out_dir / "custom_manifest.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["src", "dst"], lineterminator="\n")
        w.writeheader()
        for name in names:
            w.writerow({
                "src": "%s_in.bin" % name,
                "dst": "%s_out.bin" % name,
            })


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print("usage: make_payload_pairs.py OUTPUT_DIR", file=sys.stderr)
        return 2
    out_dir = Path(argv[0])
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Full raw input embedded at a fixed offset after a header.
    write_pair(out_dir, "raw", b"hello world!",
               b"HEAD" + b"hello world!" + b"\x00\x00")

    # 2. Input far longer than the output keeps -> prefix truncation.
    write_pair(out_dir, "trunc", b"A" * 300, b"HEAD" + b"A" * 255)

    # 3. Two tokens separated by a space in the input; output drops the space.
    write_pair(out_dir, "split", b"AAAA" + b"\x20" + b"BBBB",
               b"HD" + b"AAAA" + b"BBBB")

    # 4. Binary payload containing NUL and high bytes.
    payload = b"\x00\x80\xff" + b"DATA"
    write_pair(out_dir, "bin", payload, b"XX" + payload)

    # 5. Payload emitted as lowercase hex text.
    payload = b"\xde\xad\xbe\xef\x01\x02"
    write_pair(out_dir, "hex", payload,
               b"PRE" + payload.hex().encode("ascii"))

    # 6. Payload emitted as base64 text.
    payload = b"hello world payload"
    write_pair(out_dir, "b64", payload, b"PRE" + base64.b64encode(payload))

    # 7. Payload repeated in the output.
    payload = b"WXYZ"
    write_pair(out_dir, "repeat", payload, payload + b"..." + payload)

    # 8. No input bytes appear in the output.
    write_pair(out_dir, "nomatch", b"abcdefgh", b"ZZZZZZZZ")

    write_manifest(out_dir, [
        "raw", "trunc", "split", "bin", "hex", "b64", "repeat", "nomatch",
    ])

    print("payload pairs written to %s" % out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
