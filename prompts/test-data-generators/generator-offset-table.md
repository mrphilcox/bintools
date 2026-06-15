Generate a Python 3 script named make_offset_table.py.

Use this contract:

- Read all input from stdin.
- Require exactly one output path argument: argv[1].
- Write the generated file only to argv[1].
- Do not write generated file contents to stdout.
- stdout must be empty on success.
- Diagnostics and usage errors go to stderr.
- Exit 0 on success, nonzero on invalid usage or write failure.
- Use only the Python standard library.
- Output must be deterministic:
  - no timestamps
  - no random values
  - no hostnames
  - no usernames
  - no filesystem paths embedded in the output
  - no locale-dependent formatting
  - no current dates
  - no environment-dependent metadata
- Keep the structure stable across runs.
- Prefer simple, boring output over cleverness.
- Include a small main() function and normal if __name__ == "__main__" entry point.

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
