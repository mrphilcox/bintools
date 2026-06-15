# Workflow: `svg_text`

Exercises [`make_svg_text.py`](../../generators/make_svg_text.py).

## What the generator produces

It reads UTF-8 text from stdin and embeds each line in an SVG document (an XML
text format): an `<?xml …?>` declaration, an `<svg>` element with a white
background rect, then one `<text>` element per input line. Only `<`, `>`, and `&`
are XML-escaped.

## What this workflow demonstrates

- The output is an SVG document containing the input lines.
- The input text appears **verbatim** inside the SVG, at a **nonzero** offset —
  the fixed SVG preamble (XML declaration + `<svg>` + background) comes first.

## Commands run

- `payloadscan --pair in.txt:out.svg` — finds the input text inside the SVG and
  reports the offset where it lands.

## Evidence to notice

- `payloadscan`'s `has_raw_match` is true and the first match's `output_offset`
  is greater than `0`: the text follows output-only framing bytes.

## What is intentionally not inferred

- That leading offset is simply where the template literal ends; it is **not** a
  parsed length/header field, and bintools does not treat it as one.
- SVG is text — there is no magic number, fixed-width field, or checksum to scan
  for. (`<svg` is an XML tag, not a binary signature.)
