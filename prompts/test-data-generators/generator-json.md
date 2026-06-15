Generate a Python 3 script named make_json_text.py.

Use this contract:

[PASTE COMMON CONTRACT]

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
