# Workflow: `lenpref`

Exercises [`make_lenpref.py`](../../generators/make_lenpref.py).

## What the generator produces

A length-prefixed binary record:

```
offset  size  field
0x00    4     magic    "LPF1"
0x04    4     u32      length        (little-endian, == payload size)
0x08    …     bytes    payload[length]
```

The magic, the u32 length, and its offset are properties of **this** generator.

## What this workflow demonstrates

- `layoutcheck` accepts a hand-written layout that matches the record and parses
  it exactly to EOF.
- `layoutcheck` **rejects** a deliberately wrong layout (bad magic).
- `fieldscan` shows offset 4 exactly matching a known `payload_len` column across
  a varying-length corpus — strong evidence it is the length field.
- `payloadscan` shows the payload copied verbatim at offset `0x08`.
- A `layout-overlay-v1` JSON document is exported and validated.

## Commands run

- `layoutcheck --layout layout.json rec.bin` (exit 0) and
  `layoutcheck --layout layout-bad.json rec.bin` (exit 1).
- `fieldscan rec_*.bin --manifest manifest.csv --expect payload_len=payload_len`.
- `payloadscan --pair payload.bin:rec.bin`.
- `layoutcheck … --overlay-out rec.overlay.json` + package overlay validation.

## Evidence to notice

- The known-good layout reports `ok` with `trailing_bytes == 0`; the bad layout
  fails.
- `fieldscan` reports `expected:payload_len` at offset 4 with `match_ratio` 1.0.
- `payloadscan` places the payload at `0x08` with length equal to the input size.

## What is intentionally not inferred

- `LPF1` and the 4-byte little-endian length are this generator's choices,
  *confirmed* by `layoutcheck` — not assumptions baked into the tools.
- `fieldscan` proposes the length field; the exact manifest match (not the tool's
  guess alone) is what makes it strong evidence.
