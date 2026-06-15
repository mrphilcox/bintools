Generate a Python 3 script named make_lenpref.py.

Use this contract:

[PASTE COMMON CONTRACT]

Format-specific requirements:
- Read raw bytes from stdin.
- Generate a simple binary format:
  - magic: b"LPF1"
  - u32le payload length
  - raw payload bytes
- No checksum.
- No padding.
- No metadata.
- All integer fields little-endian.
- All integer fields are little-endian.
- Use explicit little-endian struct.pack() format strings.