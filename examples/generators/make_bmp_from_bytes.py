#!/usr/bin/env python3
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Generate a deterministic uncompressed 24-bit BMP from stdin bytes."""

import struct
import sys


WIDTH = 32
BYTES_PER_PIXEL = 3
FILE_HEADER_SIZE = 14
DIB_HEADER_SIZE = 40
PIXEL_OFFSET = FILE_HEADER_SIZE + DIB_HEADER_SIZE


def _bmp_bytes(input_bytes):
    row_rgb_len = WIDTH * BYTES_PER_PIXEL
    height = max(1, (len(input_bytes) + row_rgb_len - 1) // row_rgb_len)
    pixel_rgb_len = row_rgb_len * height
    pixel_rgb = input_bytes.ljust(pixel_rgb_len, b"\x00")

    row_padding_len = (4 - (row_rgb_len % 4)) % 4
    row_stride = row_rgb_len + row_padding_len
    image_size = row_stride * height
    file_size = PIXEL_OFFSET + image_size

    file_header = (
        b"BM"
        + struct.pack("<I", file_size)
        + struct.pack("<H", 0)
        + struct.pack("<H", 0)
        + struct.pack("<I", PIXEL_OFFSET)
    )
    dib_header = (
        struct.pack("<I", DIB_HEADER_SIZE)
        + struct.pack("<i", WIDTH)
        + struct.pack("<i", height)
        + struct.pack("<H", 1)
        + struct.pack("<H", 24)
        + struct.pack("<I", 0)
        + struct.pack("<I", image_size)
        + struct.pack("<I", 0)
        + struct.pack("<I", 0)
        + struct.pack("<I", 0)
        + struct.pack("<I", 0)
    )

    rows = []
    padding = b"\x00" * row_padding_len
    for row_index in range(height - 1, -1, -1):
        row = pixel_rgb[row_index * row_rgb_len : (row_index + 1) * row_rgb_len]
        bgr_row = bytearray()
        for pixel_index in range(0, len(row), BYTES_PER_PIXEL):
            red, green, blue = row[pixel_index : pixel_index + BYTES_PER_PIXEL]
            bgr_row.extend((blue, green, red))
        rows.append(bytes(bgr_row) + padding)

    return file_header + dib_header + b"".join(rows)


def main(argv=None):
    if argv is None:
        argv = sys.argv

    if len(argv) != 2:
        print(f"usage: {argv[0]} OUTPUT_PATH", file=sys.stderr)
        return 2

    input_bytes = sys.stdin.buffer.read()
    output_bytes = _bmp_bytes(input_bytes)

    try:
        with open(argv[1], "wb") as output_file:
            output_file.write(output_bytes)
    except OSError as exc:
        print(f"error: could not write output: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
