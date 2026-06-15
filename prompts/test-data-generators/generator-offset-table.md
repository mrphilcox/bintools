Generate a Python 3 script named make_offset_table.py.

Use this contract:

[PASTE COMMON CONTRACT]

Format-specific requirements:
- Read raw bytes from stdin.
- Split input into records of up to 16 bytes.
- Generate a binary format:
  - magic: b"OTBL"
  - u32le record_count
  - u32le header_size
  - table of record_count entries
- Each table entry:
  - u32le offset
  - u32le length
- Payload section:
  - concatenated record bytes
- Offsets are absolute file offsets from the beginning of the file.
- All integers little-endian.
- No checksum.
- No timestamps.
- All integer fields are little-endian.
- Use explicit little-endian struct.pack() format strings.