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

Planned generated scripts:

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

No generated scripts are included yet.
