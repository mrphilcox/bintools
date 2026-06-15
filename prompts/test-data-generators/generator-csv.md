Generate a Python 3 script named make_csv_vowels.py.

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
- Read UTF-8 text from stdin.
- Use vowels as column delimiters:
  - a, e, i, o, u
  - case-insensitive
- Split the input text on those vowels.
- Emit deterministic CSV to the output file.
- Maximum 5 columns per row.
- Preserve empty fields if adjacent vowels occur.
- Use csv.writer from the Python standard library.
- Use newline="" when opening the output file.
- Do not include timestamps or comments in the generated CSV.
