# Walkthrough: from raw samples to a validated layout

This is a complete, end-to-end example of using `bintools` to interrogate an
unknown binary format. It walks from a directory of related sample files, through
evidence-gathering with several tools, to a layout hypothesis, validation, and a
JSON overlay you can open in a hex viewer.

> **This demonstrates a *workflow*, not a preferred format shape.** The toy format
> below is deliberately *non-canonical* — a 3-byte identifier (not a 4-byte magic),
> a big-endian counter next to little-endian data, a scalar at an unaligned offset,
> and 2-byte (not 4-byte) record padding. Real formats vary wildly; the point is the
> *method*, not the bytes. `bintools` produces evidence, not conclusions — every
> step below is a clue you confirm with the next tool.

All command output on this page is real, captured from the commands shown.
When a block shows file contents rather than command stdout/stderr, the text says
so explicitly.

## The sample corpus

The repository ships a small generator that writes four related samples plus a
`manifest.csv` and a `layout.json`:

```sh
python3 tests/integration/generators/make_odd_corpus.py /tmp/odd
```

```
ODD corpus written to /tmp/odd
```

It produces four files of different lengths and a manifest recording one known
fact per file — a per-file `count`:

```
output_path,count
odd_0.bin,1
odd_1.bin,2
odd_2.bin,3
odd_3.bin,4
```

We'll pretend we *don't* know the layout yet and rediscover it. Here are two of the
samples in hex (`xxd`), for reference:

```
$ xxd /tmp/odd/odd_0.bin
00000000: 4f44 4401 0001 0020 4620 6a00 0461 6161  ODD.... F j..aaa
00000010: 6100                                     a.

$ xxd /tmp/odd/odd_3.bin
00000000: 4f44 4401 0004 003b 4f20 6a00 0464 6464  ODD....;O j..ddd
00000010: 6400 0279 7900 0279 7900 0279 7900       d..yy..yy..yy.
```

The rest of this page runs from inside the corpus directory:

```sh
cd /tmp/odd
```

## Step 1 — Which offsets are stable, and which vary?

Start with `offsetstats` to get a per-offset picture across all samples. `--ranges`
groups adjacent like-behaving offsets:

```sh
offsetstats odd_*.bin --ranges
```

```
offsetstats: 4 file(s), mode common, analyzed offsets 0..18 (18 offsets)
Files: 4
Mode: common
Offsets analyzed: 0x0000..0x0012

Ranges:
range           len  class             zero%  print%  entropy     preview/note
0x0000..0x0004  4    stable            0      100     0.00..0.00  4f 44 44 01
0x0004..0x0005  1    stable_zero       100    0       0.00..0.00  reserved/padding candidate
0x0005..0x0006  1    high_variance     0      0       2.00..2.00
0x0006..0x0007  1    stable_zero       100    0       0.00..0.00  reserved/padding candidate
0x0007..0x0009  2    mostly_printable  0      100     2.00..2.00
0x0009..0x000b  2    stable_printable  0      100     0.00..0.00  " j"
0x000b..0x000c  1    stable_zero       100    0       0.00..0.00  reserved/padding candidate
0x000c..0x000d  1    stable            0      0       0.00..0.00  04
0x000d..0x0011  4    mostly_printable  0      100     2.00..2.00
0x0011..0x0012  1    stable_zero       100    0       0.00..0.00  reserved/padding candidate

Interesting offsets:
offset  class             present  uniq  common  zero%  print%  entropy  note
0x0000  stable            4/4      1     0x4f    0      100     0.00     constant printable 'O'
0x0001  stable            4/4      1     0x44    0      100     0.00     constant printable 'D'
0x0002  stable            4/4      1     0x44    0      100     0.00     constant printable 'D'
0x0003  stable            4/4      1     0x01    0      0       0.00     constant 0x01
0x0004  stable_zero       4/4      1     0x00    100    0       0.00     reserved/padding candidate
0x0005  high_variance     4/4      4     0x01    0      0       2.00     payload-like/noisy
0x0006  stable_zero       4/4      1     0x00    100    0       0.00     reserved/padding candidate
0x0007  mostly_printable  4/4      4     0x20    0      100     2.00     text-like
0x0008  mostly_printable  4/4      4     0x46    0      100     2.00     text-like
0x0009  stable            4/4      1     0x20    0      100     0.00     constant printable ' '
0x000a  stable            4/4      1     0x6a    0      100     0.00     constant printable 'j'
0x000b  stable_zero       4/4      1     0x00    100    0       0.00     reserved/padding candidate
0x000c  stable            4/4      1     0x04    0      0       0.00     constant 0x04
0x000d  mostly_printable  4/4      4     0x61    0      100     2.00     text-like
0x000e  mostly_printable  4/4      4     0x61    0      100     2.00     text-like
0x000f  mostly_printable  4/4      4     0x61    0      100     2.00     text-like
0x0010  mostly_printable  4/4      4     0x61    0      100     2.00     text-like
0x0011  stable_zero       4/4      1     0x00    100    0       0.00     reserved/padding candidate
```

Early reads, all still unproven:

- `0x00..0x04` is stable and printable — looks like an identifier/header.
- `0x04` is always zero but `0x05` is `high_variance` — a classic sign of a **small
  big-endian counter**: the high byte stays `0x00` while the low byte changes.
- `0x07..0x09` varies but `0x09..0x0b` is stable — only *part* of a multi-byte field
  is changing. That's typical of a wider scalar whose high bytes barely move.
- `0x0c` onward looks like repeating record-ish content.

`offsetstats` analyzed only `0x00..0x12` because the files differ in length and the
default `common` mode stops at the shortest file. That's the safe default; the
header is what we care about right now.

## Step 2 — Read the stable bytes directly

`bindiffmap` builds byte-level maps across the corpus. The `eq` map marks offsets
where every sample agrees; the `values` map shows *what* that agreed-upon byte is:

```sh
bindiffmap --mode eq     odd_*.bin -o stable.eq
bindiffmap --mode values odd_*.bin -o stable.values
```

```
Compared 4 files, aligned length 18 bytes, mode=eq
      eq: 11/18 bytes non-zero (61.1%)
Wrote stable.eq
Compared 4 files, aligned length 18 bytes, mode=values
  values: 7/18 bytes non-zero (38.9%)
Wrote stable.values
```

Now collapse the `eq` map into labeled spans, using the `values` map as the
reference content so invariant spans show their actual bytes:

```sh
mapranges stable.eq --ref stable.values
```

```
# map: stable.eq  length=18 bytes
# ref: stable.values
# spans: 7  (STABLE: 4 spans / 11 bytes, VARIABLE: 3 spans / 7 bytes)

0x00000000..0x00000005  STABLE    len=5  4f 44 44 01 00  |ODD..|
0x00000005..0x00000006  VARIABLE  len=1
0x00000006..0x00000007  STABLE    len=1  00  |.|
0x00000007..0x00000009  VARIABLE  len=2
0x00000009..0x0000000d  STABLE    len=4  20 6a 00 04  | j..|
0x0000000d..0x00000011  VARIABLE  len=4
0x00000011..0x00000012  STABLE    len=1  00  |.|
```

The magic reads out directly: `4f 44 44` = `ODD`, followed by a stable `01`
(a version byte, perhaps). The variable spans at `0x05`, `0x07..0x09`, and
`0x0d..0x11` are where per-sample data lives.

> The `values` map alone is ambiguous: a `0x00` in it can mean *either* "varies
> here" *or* "stable and genuinely zero". Pairing it with the `eq` map (as
> `mapranges --ref` does here) resolves that — a span is only labeled STABLE when
> `eq` confirms it.

## Step 3 — Diff two samples concretely

Maps tell you *where* things change; `bindelta` shows you *how*. Compare two samples
and add `--xor` to see the difference between changed bytes:

```sh
bindelta --mode offset --xor odd_0.bin odd_1.bin
```

```
========================
odd_1.bin  vs  odd_0.bin
========================
  mode:       offset
  lengths:    base=0x12 (18)   new=0x16 (22)   [DIFFER]
  alignment:  noisy
  hunks:      1 INSERT, 0 DELETE, 3 REPLACE, 4 EQUAL
  -> alignment is noisy; do NOT read these as clean edits (see disagreement report).
  compared:   0x12 (18) bytes  (truncate-to-shortest)
  changed:    7 byte(s) in 3 run(s)  (38.89% of compared)

  offset vs align:
    offset view:  7/18 byte(s) differ in the compared region
    align view:   1 INSERT, 0 DELETE, 3 REPLACE, 4 EQUAL  (anchored on many short equal runs)
    -> alignment may be coincidental over repeated bytes; do not trust it as a
       clean insertion/deletion. Prefer the offset view, or confirm structure by
       varying one input axis at a time.

  @ 0x00000005..0x00000005  len=1  (1 differ)
  base 0x00000005  01                                               |.               |
  new              02                                               |.               |
  xor              03                                             

  @ 0x00000007..0x00000008  len=2  (2 differ)
  base 0x00000007  20 46                                            | F              |
  new              29 49                                            |)I              |
  xor              09 0f                                          

  @ 0x0000000d..0x00000010  len=4  (4 differ)
  base 0x0000000d  61 61 61 61                                      |aaaa            |
  new              62 62 62 62                                      |bbbb            |
  xor              03 03 03 03                                    

  tail:      4 byte(s) past 0x12 exist only in new (uncompared)
    0x00000012  02 79 79 00                                      |.yy.            |
```

Three changing regions, matching what `offsetstats` and `mapranges` flagged:

- `0x05`: `01` → `02`. The counter we saw in the manifest (1 → 2).
- `0x07..0x08`: part of a wider scalar.
- `0x0d..0x10`: `aaaa` → `bbbb`, payload content.
- The tail (`02 79 79 00`) is the extra record that exists only in `odd_1`.

`bindelta` is deliberately cautious here: because the files are different lengths,
it labels the alignment **noisy** and tells you not to over-trust it. We forced
`--mode offset` to get a clean fixed-position view of the common header. That
honesty is the point — a diff is *evidence about* structure, not proof of it.

## Step 4 — Is `0x04` really a count? Ask the manifest

The manifest records a known `count` per file. `fieldscan` can test which
offset/width/endianness/signedness combination reproduces those values:

```sh
fieldscan odd_*.bin --manifest manifest.csv --expect count=count --offset-end 12 --top 8
```

```
fieldscan: 4 file(s), scanned offsets 0..12, 231 candidate(s)
offset  width  endian  signed    type            score  matches  values  note
0x0004  2      be      signed    expected:count  1.00   4/4      1..4    exact match to manifest column count
0x0004  2      be      unsigned  expected:count  1.00   4/4      1..4    exact match to manifest column count
0x0005  1      be      signed    expected:count  1.00   4/4      1..4    exact match to manifest column count
0x0005  1      be      unsigned  expected:count  1.00   4/4      1..4    exact match to manifest column count
0x0005  1      le      signed    expected:count  1.00   4/4      1..4    exact match to manifest column count
0x0005  1      le      unsigned  expected:count  1.00   4/4      1..4    exact match to manifest column count
0x0005  2      le      signed    expected:count  1.00   4/4      1..4    exact match to manifest column count
0x0005  2      le      unsigned  expected:count  1.00   4/4      1..4    exact match to manifest column count
... (223 more; see --csv/--json for all)
```

A `u16` **big-endian** at `0x04` reproduces the counts exactly. Several other
candidates also score 1.00 — because the values are small (1–4), the single low
byte at `0x05` matches too, in either endianness. `fieldscan` reports *all* the
evidence; you pick the interpretation that fits the rest of the structure. The
two-byte field starting at `0x04` is the natural read, and it explains the stable
`0x00` high byte we saw in Step 1.

> Without `--expect`, `fieldscan` falls back to heuristics and will happily report
> dozens of "plausible Unix timestamp" candidates — including the unaligned scalar
> at `0x07`. Those are *guesses*, not findings. Anchoring on a manifest column
> turns a guess into a checkable claim.

## Step 5 — Where does payload data land?

Suppose we believe one of the things we fed the producer was the 4-byte string
`aaaa`. `payloadscan` locates where given input bytes appear inside an output:

```sh
printf 'aaaa' > input_0.bin
payloadscan --pair input_0.bin:odd_0.bin
```

```
pair     encoding  in_off  out_off  len  note
input_0  raw       0x0000  0x000d   4    full input appears at output[0xd:0x11]

candidate                    support  confidence  details
raw_payload_at_fixed_offset  1/1      high        full input appears verbatim in output
```

The payload appears verbatim at output offset `0x0d` — exactly the variable span
from Step 2 and the changing region from Step 3. The byte just before it (`0x0c`,
stable `04`) is a strong **length** candidate: `0x04` = the 4-byte payload length.

## Step 6 — Write the layout hypothesis

We now have enough evidence to write a layout spec. `layoutcheck` reads a JSON
description and checks whether every sample parses cleanly. Our hypothesis:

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

Note how the evidence maps onto the spec: the default `endian` is little, but
`count` carries a per-field `"endian": "big"` override (Step 4); `noisy` is a `u32`
at the unaligned offset `7` (Steps 1–3); records repeat `count_from` the counter,
each a `length`-prefixed `payload` padded to a 2-byte boundary (Steps 3 & 5). This
exact spec ships as `/tmp/odd/layout.json`.

## Step 7 — Validate against the whole corpus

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

Every sample parses to exactly EOF, with the right record counts. If the hypothesis
were wrong, `layoutcheck` would point at the first field that fails and where — see
[validating-layouts.md](validating-layouts.md) for how to read those diagnostics.

## Step 8 — Export an overlay for a hex viewer

With the layout confirmed, export a `layout-overlay-v1` JSON document. It annotates
one specific file, byte-range by byte-range:

```sh
layoutcheck odd_0.bin --layout layout.json --overlay-out odd_0.overlay.json --no-text
```

The command prints `layoutcheck: 1 file(s), 1 ok, 0 failed` on stderr and writes
`odd_0.overlay.json`. The overlay records the file's size and SHA-256 so a viewer
can refuse to annotate the wrong file. The sibling **multihex** viewer loads this
JSON and paints the ranges over the same bytes. See
[generating-overlays.md](generating-overlays.md) for the complete real overlay
file and how multihex consumes it.

## What just happened

We never assumed a format shape. Each tool produced *evidence*:

| Question | Tool |
| --- | --- |
| Which offsets are stable / variable? | `offsetstats`, `bindiffmap` + `mapranges` |
| What are the stable bytes? | `bindiffmap --mode values` + `mapranges --ref` |
| How do two samples differ, concretely? | `bindelta --xor` |
| Does an offset reproduce a known value? | `fieldscan --expect` |
| Where does input data land in the output? | `payloadscan` |
| Does my whole hypothesis hold? | `layoutcheck` |
| Can I see it in a hex viewer? | `layoutcheck --overlay-out` → multihex |

For more on the comparison and masking tools, see
[comparing-related-files.md](comparing-related-files.md).
