# Workflow: `bmp_from_bytes`

Exercises [`make_bmp_from_bytes.py`](../../generators/make_bmp_from_bytes.py).

## What the generator produces

An uncompressed 24-bit BMP: a 14-byte file header (`BM` + sizes/offsets) and a
40-byte DIB header (dimensions, planes, bits-per-pixel, …), then the pixel data.
The pixels are written with channels reordered to **BGR**, rows **bottom-up**, and
each row padded to a 4-byte boundary. Width is fixed at 32; height grows with the
input.

The fixed 54-byte header is a property of the **BMP format** — not a bintools
assumption.

## What this workflow demonstrates

- `layoutcheck` accepts a layout for the fixed 54-byte header (pixel data left as
  allowed trailing bytes) and rejects a deliberately wrong layout.
- `offsetstats` shows the header region **stable** across a same-size corpus while
  the pixel region **varies**.
- `payloadscan` correctly finds **no** verbatim copy of the input: because the
  pixels are reordered, row-flipped, and padded, the payload is **transformed**.
  (Contrast with the PPM and WAV workflows, where the payload is copied verbatim.)

## Commands run

- `layoutcheck --layout layout.json img_a.bmp` (exit 0) and `--layout layout-bad.json`
  (exit 1).
- `offsetstats img_*.bmp`.
- `payloadscan --pair in_a.bin:img_a.bmp` (expects no full match).

## Evidence to notice

- The known-good header layout reports `ok`.
- `offsetstats` classifies offset 0 as `stable` and the pixel region (offset 54+)
  as not stable.
- `payloadscan`'s `full_input_match` is **false** — the transform means the input
  does not appear intact.

## What is intentionally not inferred

- Only the **header** is modeled; the pixel data is left as allowed trailing bytes
  (its meaning is per-pixel BGR with row padding, not a single scalar field).
- `BM` and the header layout are properties of the BMP format, confirmed by
  `layoutcheck`. The lesson is the contrast with verbatim-payload formats, not
  that "all formats have a fixed header."
