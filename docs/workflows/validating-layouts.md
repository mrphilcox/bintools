# Validating a layout hypothesis

Once you've gathered enough evidence about a format (see
[comparing-related-files.md](comparing-related-files.md) and the
[walkthrough](unknown-format-walkthrough.md)), you can write that hypothesis down as
a layout spec and have `layoutcheck` test it against your samples. `layoutcheck`
*does not discover* a layout — it checks whether files **fit** one you wrote, and
when they don't, tells you exactly which field failed and where.

This guide uses the toy **ODD** corpus:

```sh
python3 tests/integration/generators/make_odd_corpus.py /tmp/odd
cd /tmp/odd
```

All output below is real. When a block shows file contents rather than command
stdout/stderr, the text says so explicitly.

## The layout spec

A layout is a JSON document: a top-level default `endian`, an ordered `fields` list,
and an `end` rule. Here's the spec for the ODD format (shipped as `layout.json`):

```json
{
  "name": "odd",
  "endian": "little",
  "fields": [
    { "name": "magic",    "type": "bytes",   "offset": 0,  "value_hex": "4f4444" },
    { "name": "version",  "type": "u8",      "offset": 3,  "equals": 1 },
    { "name": "count",    "type": "u16",     "offset": 4,  "endian": "big" },
    { "name": "flags",    "type": "u8",      "offset": 6 },
    { "name": "noisy",    "type": "u32",     "offset": 7 },
    { "name": "reserved", "type": "padding", "offset": 11, "length": 1, "value": 0 },
    { "name": "records",  "type": "repeat",  "offset": 12, "count_from": "count",
      "fields": [
        { "name": "length",  "type": "u8" },
        { "name": "payload", "type": "bytes",   "length_from": "length" },
        { "name": "padding", "type": "padding", "align": 2, "value": 0 }
      ]
    }
  ],
  "end": { "mode": "eof" }
}
```

### Field types

| `type` | Meaning | Options |
| --- | --- | --- |
| `u8` `u16` `u32` `u64` | unsigned integer | `equals`, `min`, `max`, per-field `endian` |
| `i8` `i16` `i32` `i64` | signed integer | `equals`, `min`, `max`, per-field `endian` |
| `bytes` | raw bytes | one of `length`, `length_from`, or `value_hex` |
| `string` | text | `value` (required), `encoding` (default `ascii`) |
| `padding` | filler | `align` *or* `length`, plus optional `value` (default 0) |
| `repeat` | record loop | `count_from` (a prior field), nested `fields` |

### Constraints and references

- `equals` / `min` / `max` — assert an integer field's value.
- `value_hex` — assert exact bytes for a `bytes` field (also fixes its length).
- `endian` — per-field override of the layout default (`"little"` or `"big"`).
- `length_from` — a `bytes` field takes its length from a previously parsed integer.
- `count_from` — a `repeat` runs that many times, reading its integer from a prior field.
- `offset` — optional; anchors where a field is expected to start (handy for
  documenting and catching drift). Nested fields inside a `repeat` flow sequentially.

### End rule

`"end": { "mode": "eof" }` requires the parse to consume the file exactly.
`"allow_trailing"` permits leftover bytes. The CLI flags `--strict` and
`--allow-trailing` override whatever the spec says (see below).

## A clean pass

```sh
layoutcheck odd_0.bin odd_1.bin odd_2.bin odd_3.bin --layout layout.json
```

```
layoutcheck: 4 file(s), 4 ok, 0 failed
layout: odd
files: 4
ok: 4
failed: 0

OK     odd_0.bin  size=18  final=0x00000012  records=1
OK     odd_1.bin  size=22  final=0x00000016  records=2
OK     odd_2.bin  size=26  final=0x0000001a  records=3
OK     odd_3.bin  size=30  final=0x0000001e  records=4
```

`final` is where parsing stopped (here, exactly each file's size) and `records` is
how many repeat iterations ran. To see the decoded values, add `--dump-fields`
(`--offset-base dec` renders offsets in decimal):

```sh
layoutcheck odd_0.bin --layout layout.json --dump-fields --offset-base dec
```

```
layoutcheck: 1 file(s), 1 ok, 0 failed
layout: odd
files: 1
ok: 1
failed: 0

OK     odd_0.bin  size=18  final=18  records=1

odd_0.bin:
  magic @ 0 (bytes) = 4f4444
  version @ 3 (u8) = 1
  count @ 4 (u16) = 1
  flags @ 6 (u8) = 0
  noisy @ 7 (u32) = 1780500000
  reserved @ 11 (padding) len=1
  records: repeat count=1
    [0]
      length @ 12 (u8) = 4
      payload @ 13 (bytes) = 61616161
      padding @ 17 (padding) len=1
```

## Reading a failure

The value of `layoutcheck` is in its failures. Suppose we got the counter's
endianness wrong — we drop the `"endian": "big"` override so `count` inherits the
little-endian default:

```sh
python3 -c "import json;s=json.load(open('layout.json'));[f.pop('endian',None) for f in s['fields'] if f['name']=='count'];json.dump(s,open('layout_broken.json','w'),indent=2)"
layoutcheck odd_0.bin --layout layout_broken.json
```

```
layoutcheck: 1 file(s), 0 ok, 1 failed
layout: odd
files: 1
ok: 0
failed: 1

FAIL   odd_0.bin  size=18  final=0x00000012  records=1  errors=1

odd_0.bin:
  0x00000012 records[1].length: read past EOF: expected 1 byte(s), got 0 available [record 1]
```

The diagnostic doesn't say "endian wrong" — `layoutcheck` can't know that. It says
something concrete and true: at offset `0x12` (EOF) it tried to read
`records[1].length` and ran out of bytes. The chain of reasoning is yours: the bytes
`00 01` read little-endian are `256`, so `count_from` told the parser to expect 256
records; it parsed the one real record, then hit EOF looking for a second. The error
*location* (the repeat overran) points straight at the count field. Fix the endian
and it passes again.

Other common diagnostics you'll see:

- `value-mismatch` — a `value_hex`/`equals`/`value` constraint didn't hold (expected
  vs. actual are both shown).
- `below min` / `above max` — an integer fell outside its declared range.
- `trailing bytes after layout` — the parse ended before EOF under `eof` mode.

`--max-errors N` caps how many errors are recorded per file (default 20); the first
error is usually the informative one.

## Strict EOF vs. allowed trailing

By default this layout requires exact EOF. Append a few bytes to a sample and it
fails:

```sh
cat odd_0.bin > odd_0_trail.bin; printf 'XXX' >> odd_0_trail.bin
layoutcheck odd_0_trail.bin --layout layout.json
```

```
layoutcheck: 1 file(s), 0 ok, 1 failed
layout: odd
files: 1
ok: 0
failed: 1

FAIL   odd_0_trail.bin  size=21  final=0x00000012  records=1  errors=1

odd_0_trail.bin:
  0x00000012 <end>: trailing bytes after layout: expected EOF at 0x12, got 3 trailing byte(s)
```

Pass `--allow-trailing` to accept the leftover bytes (overriding the spec's `eof`):

```sh
layoutcheck odd_0_trail.bin --layout layout.json --allow-trailing
```

```
layoutcheck: 1 file(s), 1 ok, 0 failed
layout: odd
files: 1
ok: 1
failed: 0

OK     odd_0_trail.bin  size=21  final=0x00000012  records=1
```

Conversely, `--strict` forces exact-EOF even if the spec says `allow_trailing`. Use
`--strict` when you want to be sure your layout accounts for *every* byte, and
`--allow-trailing` when records are followed by data you're not modeling yet.

## Machine-readable output and exit codes

For scripting, write a CSV or JSON summary:

```sh
layoutcheck odd_0.bin odd_1.bin odd_2.bin odd_3.bin --layout layout.json --no-text --csv check.csv
```

The command prints `layoutcheck: 4 file(s), 4 ok, 0 failed` on stderr. The
resulting `check.csv` contains:

```
path,size,ok,error_count,warning_count,final_offset,trailing_bytes,fields_parsed,records_parsed,first_error
odd_0.bin,18,yes,0,0,0x00000012,0,9,1,
odd_1.bin,22,yes,0,0,0x00000016,0,12,2,
odd_2.bin,26,yes,0,0,0x0000001a,0,15,3,
odd_3.bin,30,yes,0,0,0x0000001e,0,18,4,
```

`--json -` and `--csv -` both write their respective reports to stdout (the JSON
report includes per-field detail when combined with `--dump-fields`) — handy for
piping into another tool without an intermediate file.

Exit codes: `0` = all files valid, `1` = at least one file failed validation, `2` =
usage/spec error. That makes `layoutcheck` usable as a regression gate in CI once
your layout stabilizes.

## Refining the hypothesis

A practical loop:

1. Write the simplest spec that covers the header.
2. Run it across the whole corpus; read the first failure.
3. Add or fix one field; re-run.
4. Add `repeat` records once the fixed header parses.
5. Tighten with `equals`/`min`/`max`/`value_hex` to catch regressions.
6. Switch to `--strict` once you believe you've modeled every byte.

When the layout holds, export an overlay so you can *see* it over the bytes — that's
[generating-overlays.md](generating-overlays.md).
