# Workflow: `wav_from_bytes`

Exercises [`make_wav_from_bytes.py`](../../generators/make_wav_from_bytes.py).

## What the generator produces

An 8-bit mono PCM WAV file: the canonical 44-byte header (RIFF/WAVE container, a
16-byte `fmt ` chunk, and a `data` chunk header) followed by the input bytes used
directly as samples.

```
offset  size  field
0x00    4     "RIFF"
0x04    4     u32   riff_size
0x08    4     "WAVE"
0x0c    4     "fmt "
0x10    4     u32   fmt_size = 16
0x14    2     u16   audio_format = 1 (PCM)
0x16    2     u16   channels = 1
0x18    4     u32   sample_rate = 8000
0x1c    4     u32   byte_rate
0x20    2     u16   block_align
0x22    2     u16   bits_per_sample = 8
0x24    4     "data"
0x28    4     u32   data_size
0x2c    …     bytes samples[data_size]
```

The fixed 44-byte header is a property of the **WAV/RIFF format** — not a bintools
assumption.

## What this workflow demonstrates

- `layoutcheck` fully models the header **and** the length-prefixed samples
  (`samples` is `length_from: data_size`), parsing to EOF, and rejects a
  deliberately wrong layout.
- `payloadscan` shows the samples copied verbatim at offset `0x2c`.
- A `layout-overlay-v1` document is exported and validated.

## Commands run

- `layoutcheck --layout layout.json out.wav` (exit 0) and `--layout layout-bad.json`
  (exit 1).
- `payloadscan --pair in.bin:out.wav`.
- `layoutcheck … --overlay-out out.overlay.json` + overlay validation.

## Evidence to notice

- The known-good layout parses with `trailing_bytes == 0` (header + samples cover
  the whole file).
- `payloadscan` places all input bytes verbatim at `0x2c`.

## What is intentionally not inferred

- WAV's fixed header is a property of the format; that is **why** `layoutcheck`
  can model it fully — in contrast to the PPM image, whose ASCII header has a
  variable width and is not modeled.
