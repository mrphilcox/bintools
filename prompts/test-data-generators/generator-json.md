Generate a Python 3 script named make_json_text.py.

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
- Emit deterministic JSON to the output file.
- Use Python's built-in json module.
- Use json.dump(), not handwritten serialization.
- Do not manually construct JSON strings.
- Use stable key ordering.
- The JSON object should include:
  - "format": "sample-json-v1"
  - "length": input character count
  - "lines": list of input lines
  - "text": complete input text
- Use json.dump(..., sort_keys=True, indent=2).
- Ensure all escaping is handled by the json module.
