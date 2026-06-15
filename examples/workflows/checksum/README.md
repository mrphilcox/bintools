# Workflow: `checksum`

Exercises [`make_checksum.py`](../../generators/make_checksum.py).

## What the generator produces

A record with a trailing checksum:

```
offset  size  field
0x00    4     magic     "CHK1"
0x04    4     u32       length        (little-endian, == payload size)
0x08    …     bytes     payload[length]
…       4     u32       checksum      (sum of payload bytes mod 2^32)
```

The magic, the layout, and the checksum rule are properties of **this**
generator.

## What this workflow demonstrates

- `layoutcheck` accepts a layout that fully models the record (magic, length,
  payload, checksum) and rejects a deliberately wrong layout.
- `maskdiff` separates the **derived** checksum trailer from the **real** content
  difference between two records that differ in one payload byte:
  - masking only the checksum → still different (the payload byte remains),
  - masking the payload byte **and** the checksum → equal.
- A `layout-overlay-v1` document is exported and validated.

## Commands run

- `layoutcheck --layout layout.json a.bin` (exit 0) and `--layout layout-bad.json`
  (exit 1).
- `maskdiff a.bin b.bin --mask 0x11:+4` (checksum only).
- `maskdiff a.bin b.bin --mask 0x0f --mask 0x11:+4` (payload byte + checksum).
- `layoutcheck … --overlay-out a.overlay.json` + overlay validation.

## Evidence to notice

- Masking only the checksum leaves `unmasked_diff_count == 1` (the changed payload
  byte); `equal_after_mask` is false.
- Masking both ranges makes `equal_after_mask` true — the trailer is fully
  explained by the payload change.

## What is intentionally not inferred

- Not all formats have a checksum; this one does, and that is a property of the
  generator.
- `maskdiff` proves only that the **selected** ranges explain the **selected**
  difference. It does not, by itself, prove the trailer *is* a checksum — pair it
  with `fieldscan`/`bindelta` to argue semantics.
