# Workflow: `rle`

Exercises [`make_rle.py`](../../generators/make_rle.py).

## What the generator produces

A run-length-encoded record:

```
offset  size  field
0x00    4     magic            "RLE1"
0x04    4     u32              original_length   (uncompressed input size)
0x08    4     u32              run_count
0x0c    …     (u8 count, u8 value) * run_count
```

The magic, the header fields, and the run encoding are properties of **this**
generator. Runs cap at 255, so longer stretches split into multiple runs.

## What this workflow demonstrates

- The payload is **transformed**, not copied: highly repetitive input shrinks to a
  few runs, so the output is much smaller than the input. (Contrast with the PPM
  and WAV workflows, where the payload is copied verbatim.)
- `layoutcheck` models the header plus the repeated `(count, value)` records and
  rejects a deliberately wrong layout.
- `fieldscan` shows `original_length` (offset 4) matching the **uncompressed**
  input size across a corpus — not the file size.
- A `layout-overlay-v1` document is exported (the runs expand into indexed paths)
  and validated.

## Commands run

- `layoutcheck --layout layout.json rle.bin` (exit 0, `records_parsed == 2`) and
  `--layout layout-bad.json` (exit 1).
- `fieldscan rle_*.bin --manifest manifest.csv --expect orig_len=orig_len`.
- `layoutcheck … --overlay-out rle.overlay.json` + overlay validation.

## Evidence to notice

- Output size < input size for repetitive data.
- The known-good layout parses exactly two runs to EOF.
- `fieldscan` reports `expected:orig_len` at offset 4 with `match_ratio` 1.0.

## What is intentionally not inferred

- This is one specific RLE scheme, not a universal one.
- Because the input is transformed, `payloadscan` would **not** find the input
  verbatim here — so this workflow deliberately does not use it.
