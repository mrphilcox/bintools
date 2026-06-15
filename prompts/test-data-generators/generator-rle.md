Generate a Python 3 script named make_rle.py.

Use this contract:

[PASTE COMMON CONTRACT]

Format-specific requirements:
- Read raw bytes from stdin.
- Generate a simple deterministic RLE binary format.
- Layout:
  - magic: b"RLE1"
  - u32le uncompressed_length
  - u32le run_count
  - runs
- Each run:
  - u8 count, range 1..255
  - u8 value
- Split runs longer than 255 into multiple runs.
- No checksum.
- No padding.
- No metadata.
- All integer fields are little-endian.
- Use explicit little-endian struct.pack() format strings.