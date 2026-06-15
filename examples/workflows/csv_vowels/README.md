# Workflow: `csv_vowels`

Exercises [`make_csv_vowels.py`](../../generators/make_csv_vowels.py).

## What the generator produces

It reads UTF-8 text from stdin, splits it on vowels (`[aeiou]`, case-insensitive),
and writes the resulting fragments as a CSV table (up to 5 cells per row). It is
a plain-text transform: **no magic number, no header row, no fixed-width fields,
no checksum.**

## What this workflow demonstrates

- The output is well-formed CSV (it round-trips through `csv.reader`).
- The consonant fragments left after splitting are copied through **verbatim** —
  the transform only removes vowels.

## Commands run

- `payloadscan --pair in.txt:out.csv` — locates where input bytes reappear in the
  output. With a vowel-free token in the input (`XYZWVT`), a contiguous run
  survives the split and shows up as a raw match.

The CSV structure itself is validated directly with Python's `csv` module.

## Evidence to notice

- `payloadscan`'s `has_raw_match` flag is true: a fragment of the input is present
  byte-for-byte in the CSV.
- The vowel-free token appears unchanged in the file.

## What is intentionally not inferred

- The **whole** input is not copied — vowels are dropped — so this is not a
  verbatim-copy format.
- There is no magic, length, count, or checksum field to look for; CSV is text.
- `payloadscan` reports where bytes *appear*; it does not claim the CSV has any
  binary structure.
