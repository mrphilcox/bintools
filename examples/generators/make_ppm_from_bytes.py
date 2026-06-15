#!/usr/bin/env python3
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Generate a deterministic binary PPM image from stdin bytes."""

import math
import sys


WIDTH = 32


def main(argv=None):
    if argv is None:
        argv = sys.argv

    if len(argv) != 2:
        print(f"usage: {argv[0]} OUTPUT_PATH", file=sys.stderr)
        return 2

    output_path = argv[1]
    input_bytes = sys.stdin.buffer.read()

    height = max(1, math.ceil(len(input_bytes) / 3 / WIDTH))
    pixel_data_len = WIDTH * height * 3
    pixel_data = input_bytes.ljust(pixel_data_len, b"\x00")
    header = f"P6\n{WIDTH} {height}\n255\n".encode("ascii")

    try:
        with open(output_path, "wb") as output_file:
            output_file.write(header)
            output_file.write(pixel_data)
    except OSError as exc:
        print(f"error: could not write output: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
