Generate a Python 3 script named make_rle.py.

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
