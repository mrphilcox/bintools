# Example Generators

This directory is the destination for generated sample target programs used as
examples and validation fixtures for `bintools`.

Generated scripts in this directory are not part of the Python package and
should not be installed as command-line tools. They should be simple target
programs that convert controlled stdin input into deterministic output files for
analysis.

Each generated script should:

- read input from stdin
- require exactly one output path argument, `argv[1]`
- write generated output only to that path
- keep stdout empty on success
- write diagnostics and usage errors to stderr
- use only the Python standard library
- avoid timestamps, randomness, hostnames, usernames, filesystem paths,
  locale-dependent formatting, current dates, and other environment-dependent
  metadata

Each reads stdin and writes a deterministic output file to `argv[1]`, so you can
build a corpus by running one over many `genbytes` inputs and then analyze the
outputs with the rest of the toolkit.

Included generators:

- `make_csv_vowels.py` — split UTF-8 text on vowels into a CSV table.
- `make_json_text.py` — wrap input text in a small JSON envelope.
- `make_svg_text.py` — embed input text in an SVG document.
- `make_ppm_from_bytes.py` — render input bytes as a PPM image.
- `make_bmp_from_bytes.py` — render input bytes as a BMP image.
- `make_wav_from_bytes.py` — wrap input bytes as WAV audio samples.
- `make_lenpref.py` — emit a length-prefixed payload record.
- `make_offset_table.py` — emit an `OTBL` header with an offset table and records.
- `make_checksum.py` — emit a `CHK1` magic + length + payload + checksum record.
- `make_rle.py` — run-length-encode the input with an `RLE1` header.

For a runnable, self-narrating example per generator — generate output, run the
relevant `bintools` commands, and assert stable facts — see
[`examples/workflows/`](../workflows/) (one workflow per generator, plus
`run_all.sh`).

For a worked end-to-end analysis, the
[workflow guides](../../docs/workflows/) use a separate synthetic corpus generator
(`tests/integration/generators/make_odd_corpus.py`).
