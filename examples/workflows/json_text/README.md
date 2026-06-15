# Workflow: `json_text`

Exercises [`make_json_text.py`](../../generators/make_json_text.py).

## What the generator produces

It reads UTF-8 text from stdin and writes a small JSON envelope:

```json
{
  "format": "sample-json-v1",
  "length": <character count>,
  "lines": [ ...text split on newlines... ],
  "text": "<the original text>"
}
```

The `format` tag and the key set are conventions of **this** generator.

## What this workflow demonstrates

- The output is valid JSON whose fields are internally consistent
  (`length == len(text)`, `lines == text.splitlines()`).
- The decoded `text` field equals the original input.
- Individual input lines appear as exact raw byte runs inside the JSON file.

## Commands run

- `payloadscan --pair in.txt:out.json` — locates raw input fragments inside the
  JSON file.

JSON structure is validated directly with Python's `json` module.

## Evidence to notice

- `payloadscan`'s `has_raw_match` is true: line fragments such as `hello world`
  and `second line` are present byte-for-byte.
- `payloadscan`'s `full_input_match` is false: the newline is JSON-escaped as
  `\n`, so the whole two-line input is not present as one raw byte run.
- The envelope's `length` and `lines` fields agree with the embedded `text`.

## What is intentionally not inferred

- `"sample-json-v1"` is a label chosen by this generator, not a magic number that
  bintools recognizes.
- JSON is text; there are no fixed-offset length/count/checksum byte fields to
  scan for here.
