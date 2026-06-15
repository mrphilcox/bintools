Generate a Python 3 script named make_bmp_from_bytes.py.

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
