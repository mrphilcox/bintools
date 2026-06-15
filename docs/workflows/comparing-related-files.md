# Comparing related files

A common question: *I have several files that should be "the same" — are they really,
or do they differ, and where?* For example, two runs of the same producer, or a
"before" and "after" capture. The differences are usually concentrated in a few
noisy regions (a counter, a timestamp-like field, a checksum) while the rest is
identical.

This guide shows how to separate stable structure from per-file noise, mask known
noise out, and surface candidate scalar fields. It reuses the toy **ODD** corpus from
the [walkthrough](unknown-format-walkthrough.md) — generate it with:

```sh
python3 tests/integration/generators/make_odd_corpus.py /tmp/odd
cd /tmp/odd
```

All output below is real. When a block shows file contents rather than command
stdout/stderr, the text says so explicitly.

> As always, these tools report *evidence*. "Stable across four samples" is not
> "constant forever"; "differs only in a masked range" is not "that range is a
> timestamp". Treat results as clues to confirm by varying one input at a time.

## Which offsets are stable, which vary?

`offsetstats` summarizes every offset across the corpus: how many distinct values it
takes, whether it's always zero, how printable it is, its entropy, and a
classification. `--ranges` groups adjacent like-behaving offsets into spans:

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

Reading the classes:

- `stable` / `stable_zero` / `stable_printable` — one value across all samples.
- `high_variance` / `mostly_printable` — changes per sample; the per-file data.
- The `note` column flags likely roles (`reserved/padding candidate`, etc.) and shows
  a preview for stable spans.

Two length modes control what gets analyzed when files differ in length:

- `--mode common` (default) stops at the shortest file — every analyzed offset is
  present in every sample, so counts are honest.
- `--mode union` analyzes up to the longest file and reports `present`/`missing`
  counts per offset, so you can see variable-length tails.

`offsetstats --csv stats.csv` and `--json stats.json` write the full per-offset
table for scripting.

## Stable vs variable spans, with content

Where `offsetstats` gives statistics, `bindiffmap` + `mapranges` give you the actual
stable bytes laid out as spans. Build an equality map and a value map, then collapse:

```sh
bindiffmap --mode eq     odd_*.bin -o stable.eq
bindiffmap --mode values odd_*.bin -o stable.values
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

`offsetstats` and `mapranges` answer the same question from two angles —
statistics vs. concrete spans. `offsetstats` adds entropy/printability and handles
variable-length tails; `mapranges` reads out the literal stable bytes. Use both.

## Masking out known noise

Once you know which regions are noisy, `maskdiff` answers: *are two files identical
apart from those regions?* It compares files while ignoring the masked byte ranges.

To demonstrate cleanly, make a copy of one sample that differs **only** in the
unaligned 4-byte field at `0x07`:

```sh
python3 -c "import struct;d=bytearray(open('odd_0.bin','rb').read());d[7:11]=struct.pack('<I',1780500999);open('variant_0.bin','wb').write(d)"
```

Compare them *without* a mask — they differ:

```sh
maskdiff odd_0.bin variant_0.bin --pairwise
```

```
maskdiff: 1 comparison(s), 0 equal after masking, 1 different
Comparison: odd_0.bin vs variant_0.bin
Mode: wildcard
Result: different after masking

Bytes differing only inside masked ranges: 0
Unmasked differences: 2 byte(s) in 1 hunk(s)

0x00000007: (2 byte(s))
  left : 20 46  | F|
  right: 07 4a  |.J|
```

Now mask the 4-byte field at `0x07` and they're equal-after-mask:

```sh
maskdiff odd_0.bin variant_0.bin --pairwise --mask 0x07:+4
```

```
maskdiff: 1 comparison(s), 1 equal after masking, 0 different
Comparison: odd_0.bin vs variant_0.bin
Mode: wildcard
Masks:
  0x00000007..0x0000000b
Result: equal after masking

Bytes differing only inside masked ranges: 2
Unmasked differences: 0 byte(s) in 0 hunk(s)
```

"Equal after masking" with two bytes differing *inside* the masked range is strong
evidence that `0x07..0x0b` is the *only* thing distinguishing these two files.

### Mask range syntax

`--mask` is repeatable and accepts several forms:

| Form | Meaning |
| --- | --- |
| `0x08:0x0c` | offsets 8–12, end exclusive |
| `100:120` | decimal offsets |
| `0x20:+4` | start `0x20`, length 4 |
| `0x2f` | a single byte |

For a reusable set of ranges, put them in a file (one per line, with optional
labels) and pass `--mask-file`:

```
# header noise
0x05         counter_low
0x07:+4      noisy_u32
```

### Modes and comparison strategy

- `--mode wildcard` (default) ignores masked bytes entirely.
- `--mode normalize` replaces masked bytes with `--mask-byte` (default `0x00`) before
  comparing — useful when you want a normalized copy semantics.
- `--baseline PATH` compares every file against one baseline; `--pairwise` compares
  all positional files against each other.
- `--csv` / `--json` write structured summaries.

`maskdiff` reports **exact byte facts**: it proves only that the chosen ranges
explain the chosen differences — never what a masked field *means*.

## Surfacing candidate scalar fields

`fieldscan` reads the corpus and proposes offsets that decode as plausible scalar
fields (counts, sizes, timestamps, offsets) across widths `1/2/4/8`, both
endiannesses, signed and unsigned:

```sh
fieldscan odd_*.bin --offset-end 12 --top 12
```

```
fieldscan: 4 file(s), scanned offsets 0..12, 223 candidate(s)
offset  width  endian  signed    type             score  matches  values                  note
0x0000  4      be      unsigned  unix_time        0.95   4/4      1329873921              plausible Unix timestamp (4/4 in range, e.g. 2012-02-22)
0x0001  4      be      unsigned  unix_time        0.95   4/4      1145307392              plausible Unix timestamp (4/4 in range, e.g. 2006-04-17)
0x0002  4      be      unsigned  unix_time        0.95   4/4      1140916225..1140916228  plausible Unix timestamp (4/4 in range, e.g. 2006-02-26)
0x0005  4      le      unsigned  unix_time        0.95   4/4      1176502273..1329266692  plausible Unix timestamp (4/4 in range, e.g. 2007-04-13)
0x0007  4      le      unsigned  unix_time        0.95   4/4      1780500000..1780502331  plausible Unix timestamp (4/4 in range, e.g. 2026-06-03)
0x0008  4      be      unsigned  unix_time        0.95   4/4      1176529408..1327524352  plausible Unix timestamp (4/4 in range, e.g. 2007-04-14)
0x000a  4      be      unsigned  unix_time        0.95   4/4      1778386017..1778386020  plausible Unix timestamp (4/4 in range, e.g. 2026-05-10)
0x000a  4      le      unsigned  unix_time        0.95   4/4      1627652202..1677983850  plausible Unix timestamp (4/4 in range, e.g. 2021-07-30)
0x000b  4      le      unsigned  unix_time        0.95   4/4      1633747968..1684276224  plausible Unix timestamp (4/4 in range, e.g. 2021-10-09)
0x0004  2      be      unsigned  offset_absolute  0.50   4/4      1..4                    values are valid offsets into corresponding files
0x0005  1      be      unsigned  offset_absolute  0.50   4/4      1..4                    values are valid offsets into corresponding files
0x0005  1      le      unsigned  offset_absolute  0.50   4/4      1..4                    values are valid offsets into corresponding files
... (211 more; see --csv/--json for all)
```

This is the raw, un-anchored view, and it's a useful reminder of the tool's nature:
**most of these are false positives.** Any 4 bytes in a plausible numeric range will
"look like" a Unix timestamp. The real counter at `0x04` only appears modestly,
scored `0.50` as an `offset_absolute`. To turn guesses into checkable claims, feed
`fieldscan` known values from a manifest with `--expect` — see
[the walkthrough, Step 4](unknown-format-walkthrough.md#step-4--is-0x04-really-a-count-ask-the-manifest).

`fieldscan` reports evidence, not conclusions. Each row is a scored candidate;
confirm semantics by changing one input axis at a time and re-checking.

## Putting it together

A typical comparison loop:

1. `offsetstats --ranges` — get the stable/variable shape of the corpus.
2. `bindiffmap` + `mapranges --ref` — read the literal stable bytes.
3. `bindelta --xor` — diff two specific samples concretely.
4. `fieldscan` (with `--expect` if you have known values) — propose scalar fields.
5. `maskdiff --mask ...` — confirm that masking the noisy regions makes related
   files equal.

When you're ready to encode a full hypothesis, move on to
[validating-layouts.md](validating-layouts.md).
