#!/usr/bin/env python3
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Generate a deterministic PCM WAV file from stdin bytes."""

import struct
import sys


SAMPLE_RATE = 8000
CHANNEL_COUNT = 1
BITS_PER_SAMPLE = 8
BYTES_PER_SAMPLE = BITS_PER_SAMPLE // 8
AUDIO_FORMAT_PCM = 1
FMT_CHUNK_SIZE = 16
RIFF_HEADER_SIZE = 4
CHUNK_HEADER_SIZE = 8


def make_wav(input_bytes):
    byte_rate = SAMPLE_RATE * CHANNEL_COUNT * BYTES_PER_SAMPLE
    block_align = CHANNEL_COUNT * BYTES_PER_SAMPLE
    data_size = len(input_bytes)
    riff_size = (
        RIFF_HEADER_SIZE
        + CHUNK_HEADER_SIZE
        + FMT_CHUNK_SIZE
        + CHUNK_HEADER_SIZE
        + data_size
    )

    header = (
        b"RIFF"
        + struct.pack("<I", riff_size)
        + b"WAVE"
        + b"fmt "
        + struct.pack("<I", FMT_CHUNK_SIZE)
        + struct.pack("<H", AUDIO_FORMAT_PCM)
        + struct.pack("<H", CHANNEL_COUNT)
        + struct.pack("<I", SAMPLE_RATE)
        + struct.pack("<I", byte_rate)
        + struct.pack("<H", block_align)
        + struct.pack("<H", BITS_PER_SAMPLE)
        + b"data"
        + struct.pack("<I", data_size)
    )
    return header + input_bytes


def main(argv=None):
    if argv is None:
        argv = sys.argv

    if len(argv) != 2:
        print(f"usage: {argv[0]} OUTPUT_PATH", file=sys.stderr)
        return 2

    input_bytes = sys.stdin.buffer.read()
    output_bytes = make_wav(input_bytes)

    try:
        with open(argv[1], "wb") as output_file:
            output_file.write(output_bytes)
    except OSError as exc:
        print(f"error: could not write output: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
