Generate a Python 3 script named make_wav_from_bytes.py.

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
- Generate a deterministic WAV file.
- Format:
  - PCM
  - mono
  - 8-bit unsigned samples
  - sample rate 8000 Hz
- Treat each input byte as one audio sample.
- Use a standard RIFF/WAVE header.
- Correctly populate all chunk sizes.
- Do not add metadata chunks.
- Do not normalize, compress, or transform the input bytes.
- All multi-byte integer fields in RIFF/WAVE headers must be little-endian.
- Use explicit little-endian struct.pack() format strings.
