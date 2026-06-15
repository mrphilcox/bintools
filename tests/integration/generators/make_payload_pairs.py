#!/usr/bin/env python3
"""Generate input/output file pairs for payloadscan integration testing.

Each scenario writes a `<name>_in.bin` / `<name>_out.bin` pair into OUTPUT_DIR:

    raw    full input copied verbatim into the output after a header
    trunc  a long input that the output keeps only a 255-byte prefix of
    split  two input tokens kept in the output with their delimiter dropped
    bin    binary payload with NUL and high bytes copied into the output

Usage:
    python3 make_payload_pairs.py OUTPUT_DIR
"""
import sys
from pathlib import Path


def write_pair(out_dir: Path, name: str, inp: bytes, out: bytes):
    (out_dir / ("%s_in.bin" % name)).write_bytes(inp)
    (out_dir / ("%s_out.bin" % name)).write_bytes(out)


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

    print("payload pairs written to %s" % out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
