Generate a Python 3 script named make_checksum.py.

Use this contract:

[PASTE COMMON CONTRACT]

Format-specific requirements:
- Read raw bytes from stdin.
- Generate a binary format:
  - magic: b"CHK1"
  - u32le payload length
  - raw payload
  - u32le checksum
- Checksum:
  - sum of all payload bytes modulo 2^32
- All integers little-endian.
- No padding.
- No metadata.
- All integer fields are little-endian.
- Use explicit little-endian struct.pack() format strings.