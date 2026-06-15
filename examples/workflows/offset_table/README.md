# Workflow: `offset_table`

Exercises [`make_offset_table.py`](../../generators/make_offset_table.py).

## What the generator produces

A document with an offset table:

```
offset  size  field
0x00    4     magic           "OTBL"
0x04    4     u32             record_count
0x08    4     u32             header_size       (12 + record_count * 8)
0x0c    …     (u32 rec_offset, u32 rec_length) * record_count
header_size …  the record bytes (input split into 16-byte chunks)
```

The magic and the table layout are properties of **this** generator.

## What this workflow demonstrates

- `layoutcheck` models the header and the offset/length table (a `repeat`), and
  rejects a deliberately wrong layout.
- `fieldscan` shows `record_count` (offset 4) matching a known column across
  inputs that produce 1, 2, and 3 records.
- `payloadscan` shows the record bytes stored verbatim after the header+table.

## Commands run

- `layoutcheck --layout layout.json otbl.bin` (exit 0, `records_parsed == 3`) and
  `--layout layout-bad.json` (exit 1).
- `fieldscan otbl_*.bin --manifest manifest.csv --expect rec_count=rec_count`.
- `payloadscan --pair in.bin:otbl.bin`.

## Evidence to notice

- The known-good layout parses exactly three table entries.
- `fieldscan` reports `expected:rec_count` at offset 4 with `match_ratio` 1.0.
- `payloadscan` places all record bytes verbatim at offset `0x24` (the
  `header_size` for this input).

## What is intentionally not inferred

- The records area is left as **allowed trailing bytes**, not modeled field by
  field. Each record's length lives in the **table** (a separate `repeat` scope),
  not adjacent to the record, and `layoutcheck`'s `length_from` references resolve
  within the current/enclosing record scope — they cannot reach across into the
  table. That is a property of the tool's reference scoping, called out here
  rather than hidden.
- `OTBL` and the 8-byte table entries are this generator's design, confirmed by
  `layoutcheck` — not assumptions in the tools.
