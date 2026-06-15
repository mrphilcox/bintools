Generate a Python 3 script named make_csv_vowels.py.

Use this contract:

[PASTE COMMON CONTRACT]

Format-specific requirements:
- Read UTF-8 text from stdin.
- Use vowels as column delimiters:
  - a, e, i, o, u
  - case-insensitive
- Split the input text on those vowels.
- Emit deterministic CSV to the output file.
- Maximum 5 columns per row.
- Preserve empty fields if adjacent vowels occur.
- Use csv.writer from the Python standard library.
- Use newline="" when opening the output file.
- Do not include timestamps or comments in the generated CSV.