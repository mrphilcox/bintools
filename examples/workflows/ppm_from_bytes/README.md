# Workflow: `ppm_from_bytes`

Exercises [`make_ppm_from_bytes.py`](../../generators/make_ppm_from_bytes.py).

## What the generator produces

It reads raw bytes from stdin and writes a binary (`P6`) PPM image: an ASCII
header (`P6\n<width> <height>\n255\n`) followed by the input bytes used directly
as RGB pixel data, zero-padded to fill the last row. Width is fixed at 32; height
grows with the input size.

## What this workflow demonstrates

- The input bytes are copied **verbatim** into the pixel region, immediately
  after the header (a raw payload at a fixed offset).
- Across three same-size inputs, the ASCII header region is **stable** while the
  pixel region **varies** with the input.

## Commands run

- `payloadscan --pair in_a.bin:img_a.ppm` — shows the whole input as one verbatim
  run and classifies it as `raw_payload_at_fixed_offset`.
- `offsetstats img_*.ppm` — per-offset stability: the header bytes are stable,
  the pixel bytes are not.

## Evidence to notice

- The PPM begins with the `P6` signature.
- `payloadscan` reports a single match covering all input bytes.
- `offsetstats` classifies offset 0 as `stable` and the pixel region (offset 12+)
  as not stable.

## What is intentionally not inferred

- `P6` is the PPM format's signature — a property of PPM, not a bintools
  assumption.
- The header is **ASCII text of variable width** (it spells out the dimensions),
  so it is not modeled as a fixed-offset binary header with `layoutcheck`.
- There is no checksum or binary length field; the only "length" is the textual
  dimensions in the header.
