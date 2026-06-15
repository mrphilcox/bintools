Generate a Python 3 script named make_ppm_from_bytes.py.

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
- Generate a binary PPM P6 image file.
- Use deterministic dimensions:
  - width = 32
  - height = ceil(len(input) / 3 / width), minimum 1
- Interpret input bytes as RGB triples.
- If the final pixel is incomplete, pad missing RGB components with 0x00.
- If the image has unused trailing pixels, fill them with 0x00.
- Header must be exactly:
  P6
  <width> <height>
  255
  followed by one newline and then binary pixel data.
- Do not include comments in the PPM header.
