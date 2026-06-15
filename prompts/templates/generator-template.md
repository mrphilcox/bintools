Generate a Python 3 script.

Contract:
- Read all input from stdin as bytes or UTF-8 text, depending on the format.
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