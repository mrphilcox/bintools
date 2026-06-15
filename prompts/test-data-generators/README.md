# Test Data Generator Prompts

This directory contains format-specific prompts for generating simple,
deterministic sample target programs. The generated programs are intended to
produce output files that can validate the `bintools` workflow:

controlled input -> generated target program -> output file -> toolkit analysis

To use one of these prompts, paste the common contract from
`prompts/templates/generator-template.md` into the `[PASTE COMMON CONTRACT]`
section, then ask a coding agent to generate the named script under
`examples/generators/`.

The prompt files are committed repository assets. The generated scripts are
examples and validation fixtures, not part of the `bintools` Python package.

## Planned Generated Scripts

- `make_csv_vowels.py`
- `make_json_text.py`
- `make_svg_text.py`
- `make_ppm_from_bytes.py`
- `make_bmp_from_bytes.py`
- `make_wav_from_bytes.py`
- `make_lenpref.py`
- `make_offset_table.py`
- `make_checksum.py`
- `make_rle.py`

Each generated script should read from stdin, write only to the output path
given as `argv[1]`, keep stdout empty on success, use only the Python standard
library, and avoid environment-dependent metadata.
