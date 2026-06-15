Generate a Python 3 script named make_bmp_from_bytes.py.

Use this contract:

[PASTE COMMON CONTRACT]

Format-specific requirements:
- Read raw bytes from stdin.
- Generate a deterministic uncompressed 24-bit BMP file.
- Fixed width: 32 pixels.
- Height derived from input length, minimum 1.
- Interpret input bytes as RGB triples.
- Pad incomplete pixels with 0x00.
- BMP rows must be padded to 4-byte boundaries.
- Use a standard BMP file header and DIB header.
- Fill unused trailing pixels with 0x00.
- Do not include timestamps, metadata, or color profiles.
- All multi-byte integer fields in the BMP file header and DIB header must be little-endian.
- Use explicit little-endian struct.pack() format strings (e.g. '<I', '<H').