# bintools

Small Python tools for black-box binary format analysis.

`bintools` helps you design repeatable binary experiments, compare the outputs
of an unknown generator or encoder, and turn byte-level differences into useful
format evidence. The tools are intentionally small, scriptable, and based on
Python's standard library.

## What It Is

Use this project when you have binary files produced by a program or device and
want to learn which offsets are fixed, which vary with input, where padding or
reserved bytes live, and whether changes look like in-place edits, insertions,
or deletions.

The toolkit is evidence-oriented:

- exact tools report directly observed facts from files and maps
- inferential tools expose candidates and uncertainty
- field meaning still needs to be validated by changing one input axis at a
  time

## Tools

The package installs nine command-line tools:

| Tool | Purpose |
| --- | --- |
| `genbytes` | Generate deterministic binary inputs or a manifested input corpus. |
| `bindiffmap` | Build byte-level and bit-level stability maps across many sample files. |
| `mapranges` | Collapse a map file into contiguous labeled spans. |
| `bindelta` | Compare one base binary against one or more changed binaries. |
| `fieldscan` | Find candidate scalar fields (counts, lengths, timestamps, offsets) at fixed offsets. |
| `payloadscan` | Find where input bytes (raw, hex, or base64) appear in related output artifacts. |
| `maskdiff` | Compare files after masking known noisy ranges; report differences that remain. |
| `offsetstats` | Compute per-offset and per-range statistics (stability, zero/printable ratio, entropy) across a corpus. |
| `layoutcheck` | Validate a hypothesized binary layout against sample files and report exactly where each fails. |

See [TOOLS.md](TOOLS.md) for deeper usage notes and caveats for each command.

## Prompts and Examples

The [prompts](prompts/) directory contains agent-facing prompts for building
deterministic sample target programs and future analysis workflows. These
prompts are repository assets, not package modules.

Generated sample target programs should live under
[examples/generators](examples/generators/). They are examples and validation
fixtures for the black-box workflow, not installed `bintools` commands.

## Installation

Install the package from a checkout:

```sh
python3 -m pip install -e .
```

Install development dependencies too:

```sh
python3 -m pip install -e .[dev]
```

The project requires Python 3.10 or newer and has no runtime third-party
dependencies.

During local development, you can also run modules directly without installing:

```sh
PYTHONPATH=src python3 -m bintools.bindiffmap --help
PYTHONPATH=src python3 -m bintools.mapranges --help
PYTHONPATH=src python3 -m bintools.genbytes --help
PYTHONPATH=src python3 -m bintools.bindelta --help
PYTHONPATH=src python3 -m bintools.fieldscan --help
PYTHONPATH=src python3 -m bintools.payloadscan --help
PYTHONPATH=src python3 -m bintools.maskdiff --help
PYTHONPATH=src python3 -m bintools.offsetstats --help
PYTHONPATH=src python3 -m bintools.layoutcheck --help
```

## Quick Start

Generate a small deterministic input:

```sh
genbytes --length 16 --pattern fill --fill 0x41 --out probe.bin
```

Generate a planned corpus and manifest:

```sh
genbytes --lengths 0-256:16 --pattern zeros,increment,random \
         --seeds 1,2 --replicates 2 --out-dir corpus/
```

`genbytes` writes inputs under `corpus/inputs/` and records experiments in
`corpus/manifest.csv`. It does not run your target program. A separate runner
should execute the target once per manifest row, write each output to the
recorded `output_path`, and fill in `exit_code` and `status`.

After you have target outputs, build common maps:

```sh
bindiffmap --mode eq     corpus/outputs/*.out -o stable.eq
bindiffmap --mode values corpus/outputs/*.out -o stable.values
bindiffmap --mode zero   corpus/outputs/*.out -o always-zero.map
bindiffmap --mode fixed  corpus/outputs/*.out -o stable-bits.map
```

Summarize stable and variable regions:

```sh
mapranges stable.eq --ref stable.values
```

Compare two concrete outputs:

```sh
bindelta base.bin changed.bin
bindelta --mode offset --bytes --xor base.bin changed.bin
```

### A first workflow you can run now

The repository ships a tiny synthetic corpus generator so you can try the tools
without supplying your own binaries. It writes four related sample files (a toy
format with a 3-byte `ODD` identifier, deliberately *not* a canonical layout):

```sh
python3 tests/integration/generators/make_odd_corpus.py /tmp/odd
cd /tmp/odd
```

Build an equality map and a value map:

```sh
bindiffmap --mode eq     odd_*.bin -o stable.eq
bindiffmap --mode values odd_*.bin -o stable.values
```

Then collapse the map into labeled spans. The stable bytes (including the
identifier) read out directly:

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

The full story — turning this evidence into a validated layout and an overlay you
can open in a hex viewer — is in
[docs/workflows/unknown-format-walkthrough.md](docs/workflows/unknown-format-walkthrough.md).

## Workflows

Worked, example-driven guides (all command output in them is real):

- [Unknown-format walkthrough](docs/workflows/unknown-format-walkthrough.md) — raw
  samples → evidence-gathering with several tools → a layout hypothesis →
  `layoutcheck` → overlay JSON.
- [Comparing related files](docs/workflows/comparing-related-files.md) — stable vs.
  variable regions, masking known noise with `maskdiff`, candidate scalar fields.
- [Validating layouts](docs/workflows/validating-layouts.md) — writing a layout
  spec, reading `layoutcheck` failure diagnostics, strict-EOF vs allowed-trailing.
- [Generating overlays](docs/workflows/generating-overlays.md) — exporting
  `layout-overlay-v1` JSON for the sibling **multihex** viewer.

## Typical Analysis Workflow

1. Generate controlled inputs that vary length, byte pattern, seed, and
   boundary sizes. Include repeated identical inputs with `--replicates` to
   detect timestamps, salts, counters, randomness, or other non-input variance.
2. Run the target externally for every manifest row. Keep output paths and
   status values tied to the manifest so rejected or crashed runs are not
   mistaken for valid zero-length outputs.
3. Test determinism first by comparing outputs from identical inputs:

   ```sh
   bindiffmap --mode eq     same_input_*.bin -o deterministic.eq
   bindiffmap --mode values same_input_*.bin -o deterministic.values
   ```

4. Build corpus-wide maps with `bindiffmap`:
   - `eq` for offsets where all samples agree
   - `values` for the actual byte value at stable offsets
   - `zero` for offsets that are always `0x00`
   - `fixed` for bit positions that remain stable
5. Use `mapranges` to turn flat maps into spans that can become a format
   skeleton.
6. Use `bindelta` on representative sample pairs to inspect concrete changes
   in variable regions.
7. Use `fieldscan` to propose what stable or low-variance offsets might *mean*
   as scalars — record counts, lengths, file sizes, timestamps, or offsets —
   cross-checking against the `genbytes` manifest:

   ```sh
   fieldscan --manifest corpus/manifest.csv --path-column output_path \
             --expect input_len=length corpus/outputs/*.out
   ```

8. Validate suspected fields by changing one input property at a time and
   checking whether the same offsets track that property.

## Command Reference

### genbytes

`genbytes` creates deterministic binary inputs. In single mode it writes one
sample to stdout or a file. In corpus mode it creates `inputs/` plus
`manifest.csv`.

Patterns:

- `zeros`
- `fill`
- `increment`
- `random`
- `ascii`

Examples:

```sh
genbytes --length 32 --pattern zeros --out zeros.bin
genbytes --length 32 --pattern random --seeds 7 --out random.bin
genbytes --lengths 1,2,4,8,16 --pattern ascii,random --seeds 1,2 --out-dir corpus/
```

Seeded patterns use a deterministic SHA-256 counter-mode stream, so output is
reproducible across machines and Python versions.

### bindiffmap

`bindiffmap` compares many files and writes a map file.

Common modes:

- `eq`: `0xff` where every input has the same byte, otherwise `0x00`
- `values`: the stable byte value where inputs agree, otherwise `0x00`
- `zero`: `0xff` where every input byte is `0x00`, otherwise `0x00`
- `and`: bitwise AND across all inputs
- `or`: bitwise OR across all inputs
- `fixed`: each bit is `1` if that bit is identical across all inputs

By default, differing-length files are compared up to the shortest length.
`--pad` extends shorter files to the longest length using `--pad-byte`, but be
careful with `zero` and `values` maps because synthetic padding can look like
real observed bytes.

For incremental corpus processing, use `--accumulate STATE_PREFIX` instead of
combining maps manually:

```sh
bindiffmap --mode eq batch1/*.out -o stable.eq --accumulate state/run
bindiffmap --mode eq batch2/*.out -o stable.eq --accumulate state/run
```

### mapranges

`mapranges` converts a map into contiguous spans. For an `eq` map, the defaults
are:

- `0xff` -> `STABLE`
- `0x00` -> `VARIABLE`
- any other byte -> `PARTIAL`

Examples:

```sh
mapranges stable.eq
mapranges stable.eq --ref stable.values
mapranges always-zero.map --label 0xff=ZERO --label 0x00=NONZERO
mapranges stable-bits.map --json
```

When `--ref` is provided, invariant spans include hex and ASCII content. For
non-invariant spans, `--show-variable-bytes` can show the reference sample value
while marking it as varying sample data.

### bindelta

`bindelta` compares a base file against one or more comparison files.

Modes:

- `auto`: equal-length files use fixed-offset comparison; unequal lengths use
  alignment-aware comparison
- `offset`: compare bytes at fixed positions
- `align`: use an alignment hunk model for insertions, deletions, and
  replacements

Examples:

```sh
bindelta base.bin changed.bin
bindelta --mode offset --bytes --xor base.bin changed.bin
bindelta --context 8 --limit 20 base.bin changed1.bin changed2.bin
bindelta --color never base.bin changed.bin
```

Exit status follows `cmp`-style behavior:

- `0`: all comparisons are identical
- `1`: at least one comparison differs
- `2`: command or file error

Alignment over binary data can match coincidental repeated bytes. Treat clean
alignments as useful evidence and noisy alignments as candidates to validate
with better-controlled inputs.

### fieldscan

`fieldscan` scans fixed offsets across a corpus, decodes the bytes there as
integers (widths `1,2,4,8`; endian `le,be`; `unsigned,signed`), and reports
offsets whose values look meaningful. It only emits offsets where a classifier
fires; the raw cartesian scan is never dumped.

Candidate types include `expected:<name>` and `file_size` (exact matches to a
manifest column or the built-in file size), `unix_time`, `offset_absolute` /
`size_or_length_candidate`, and `constant` / `zero` / `monotonic_increasing` /
`small_integer` / `low_variance`.

Examples:

```sh
fieldscan outputs/*.bin
fieldscan --manifest manifest.csv --path-column output_path \
          --expect token_count=count --expect input_len=length outputs/*.bin
fieldscan outputs/*.bin --csv field_candidates.csv --json field_candidates.json
fieldscan outputs/*.bin --widths 4,8 --endian le --top 20
```

The built-in `file_size` expected series is always available, even without a
manifest. `--min-match-ratio` (default `1.0`) controls how exact a manifest
match must be to be reported; `--top N` limits the text table only — CSV and
JSON always contain every candidate.

`fieldscan` reports **evidence, not conclusions**. Every row is a scored
candidate; confirm semantics with `bindiffmap`, `bindelta`, and `mapranges`,
and by varying one input axis at a time.

### payloadscan

`payloadscan` takes input/output artifact pairs and finds where the *input*
bytes appear in the *output*: copied verbatim, after a header, truncated to a
prefix, split into records, repeated, or transformed into ASCII hex or base64.

Pairs come from repeatable `--pair INPUT:OUTPUT` flags or a manifest:

```sh
payloadscan --pair in.bin:out.bin --pair in2.bin:out2.bin
payloadscan --manifest manifest.csv --input-column input_path \
            --output-column output_path
payloadscan --pair in.bin:out.bin --csv matches.csv --json matches.json
```

Each raw match is exact, but cross-pair candidate observations
(`raw_payload_at_fixed_offset`, `input_prefix_truncated`, `delimiter_omitted`,
`payload_repeated`, `hex_encoded_payload`, ...) are **evidence, not proof**.
Short coincidental matches are suppressed by `--min-run` (default 4). Confirm
semantics with `fieldscan`, `bindelta`, `bindiffmap`, and `mapranges`.

### maskdiff

`maskdiff` compares binary artifacts while ignoring byte ranges you mark as
noisy — timestamps, counters, checksums, reserved fields. It answers "are these
files identical once I ignore those bytes, and what differences remain?"

Ranges are half-open `[start, end)`, with offsets in decimal or hex:

```text
START:END       mask bytes START through END-1   (e.g. 0x08:0x0c)
START:+LEN      mask LEN bytes starting at START  (e.g. 0x20:+4)
OFFSET          mask the single byte at OFFSET    (e.g. 0x2f)
```

Examples:

```sh
maskdiff file1.bin file2.bin --mask 0x08:0x0c
maskdiff file1.bin file2.bin --mask 0x08:0x0c --mask 0x20:+4 --mask 100:120
maskdiff --baseline base.bin samples/*.bin --mask 0x08:0x0c
maskdiff --pairwise samples/*.bin --mask 0x08:0x0c
maskdiff --mask-file masks.txt file1.bin file2.bin
maskdiff --baseline base.bin samples/*.bin --mask 0x08:0x0c \
         --csv maskdiff.csv --json maskdiff.json
```

Masks may also come from a plain-text **mask file** (one range per line, blank
lines and `#` comments ignored, optional trailing label):

```text
# timestamp
0x08:0x0c timestamp
0x20:+4   checksum_candidate
0x2f      noisy_flag
```

Labels are carried into JSON and CSV output, so masks produced by `fieldscan`
or manual analysis can be reused. In the default **wildcard** mode masked bytes
are ignored for equality; in **normalize** mode they are replaced with
`--mask-byte` (default `0x00`) before comparison. Compare exactly two files, or
many against `--baseline`, or all `--pairwise`. `--max-diffs` and `--context`
bound the printed diff hunks; `--csv`/`--json` write a summary and structured
output.

`maskdiff` reports **exact** byte facts, but it proves only that the *selected*
ranges explain the *selected* differences — never the meaning of a masked
field. Pair it with `fieldscan`, `payloadscan`, `bindelta`, `bindiffmap`, and
`mapranges`.

### offsetstats

`offsetstats` is the broad statistical first look at a corpus. It scans every
file offset-by-offset and reports how each byte position behaves: how often it
is present, its unique-value count, min/max, most-common value, zero/printable/
control ratios, mean, variance, and Shannon entropy. Each offset gets a
heuristic label (`stable`, `stable_zero`, `mostly_zero`, `mostly_printable`,
`mostly_stable`, `high_variance`, `low_variance`, `printable`, `absent`).

```sh
offsetstats samples/*.bin
offsetstats samples/*.bin --ranges
offsetstats samples/*.bin --csv offsetstats.csv --json offsetstats.json
offsetstats samples/*.bin --mode union --offset-start 0 --offset-end 32
```

Two length modes handle variable-length corpora: `--mode common` (default)
analyzes only offsets present in *every* file (best for fixed headers), while
`--mode union` analyzes every offset present in at least one file, counting
shorter files as missing past their end. With `--ranges`, adjacent like-behaving
offsets collapse into labeled spans (stable headers, zero/reserved areas,
printable strings, noisy payloads); `--range-key` chooses the grouping
(`class`, `stability`, `zero`, `printable`) and `--min-range-len` drops short
spans. The text output shows ranges and the most interesting offsets only;
`--csv` and `--json` always carry the full per-offset table.

`offsetstats` reports **statistical behavior by offset; it does not prove
semantic meaning**. Every label is a heuristic. Use it to find regions worth
investigating, then test specific hypotheses with `fieldscan`, `payloadscan`,
`maskdiff`, `bindelta`, `bindiffmap`, and `mapranges`.

### layoutcheck

`layoutcheck` is the hypothesis-testing step. After the other tools suggest a
structure, you write a small JSON layout spec and `layoutcheck` validates it
against every sample: it checks fixed/magic/reserved bytes, scalar integers
(with `equals`/`min`/`max`), length-prefixed payloads, count-driven records, and
zero padding, then reports per file whether parsing succeeded and ended exactly
at EOF — with the precise offset of any mismatch.

```sh
layoutcheck --layout layout.json samples/*.bin
layoutcheck --layout layout.json samples/*.bin --dump-fields
layoutcheck --layout layout.json samples/*.bin --strict
layoutcheck --layout layout.json samples/*.bin --csv lc.csv --json lc.json
```

The layout is JSON (only JSON in this version — no third-party dependency). A
spec has a default `endian`, a list of `fields`, and an optional `end` mode
(`eof` or `allow_trailing`). Field types are `bytes`, `string`, `u8`/`u16`/`u32`/
`u64`, `i8`/`i16`/`i32`/`i64`, `padding`, and `repeat`. A field with an explicit
`offset` is parsed there; otherwise it follows the previous field. `bytes` take a
`length`, a `length_from` reference, or a `value_hex` constant; `repeat` takes a
`count_from` reference and nested `fields`; `padding` aligns to a boundary
(`align`) or a fixed `length`. Example record format (magic + counted records):

```json
{
  "name": "example_rec",
  "endian": "little",
  "fields": [
    {"name": "magic", "type": "bytes", "offset": 0, "value_hex": "54455354"},
    {"name": "record_count", "type": "u32", "offset": 4},
    {"name": "timestamp", "type": "u32", "offset": 8},
    {"name": "reserved", "type": "u32", "offset": 12, "equals": 0},
    {"name": "records", "type": "repeat", "offset": 16,
     "count_from": "record_count", "fields": [
       {"name": "length", "type": "u32"},
       {"name": "payload", "type": "bytes", "length_from": "length"},
       {"name": "padding", "type": "padding", "align": 4, "value": 0}
     ]}
  ],
  "end": {"mode": "eof"}
}
```

`--strict` forces end-at-EOF; `--allow-trailing` permits leftover bytes;
`--dump-fields` adds parsed values to the text and JSON output. The exit code is
`0` when all files pass, `1` when any file fails validation, and `2` for a
usage/configuration error (bad layout, missing inputs).

`--overlay-out PATH` writes a `bintools.layout-overlay` version 1 JSON document
for a single binary (`-` for stdout) that [multihex](docs/layout-overlay-v1.md)
can load to colour and label the same file. Each parsed field becomes a resolved
range with its offset, length, dotted path, overlay type, decoded value, and a
`status` of `ok`/`error`/`unchecked`; validation failures also surface as
machine-readable diagnostics, so even a failing check yields a useful overlay:

```sh
layoutcheck --layout layout.json sample.bin --overlay-out sample.overlay.json
multihex sample.bin --layout sample.overlay.json
```

`layoutcheck` checks whether samples **fit** a layout you wrote; it does **not**
discover the layout and does **not** prove semantic meaning. Use it together with
`fieldscan`, `payloadscan`, `offsetstats`, `maskdiff`, `bindelta`, `bindiffmap`,
and `mapranges`.

## Reading Diff Maps

Inspect raw maps with common hex tools:

```sh
od -A x -t x1z stable.eq
xxd stable.values
```

Important interpretation notes:

- In a `values` map, `0x00` is ambiguous: it can mean "variable here" or
  "stable and genuinely zero." Read it alongside an `eq` or `zero` map.
- A stable byte is evidence from the current corpus, not proof that the field is
  constant for all possible inputs.
- A variable region can be input-derived data, a length, a checksum, a hash, a
  timestamp, a salt, compression output, or a length-sensitive cascade.
- For bit-level maps, `fixed` highlights individual stable bits even when a
  whole byte varies.

## Development

Run the test suite:

```sh
python3 -m pytest
```

Run linting:

```sh
ruff check .
```

Run the full local validation suite (lint, pytest, integration tests, and
placeholders for not-yet-implemented layers) with one command:

```sh
scripts/run-full-test-suite.sh
```

Install editable development dependencies before working on the project:

```sh
python3 -m pip install -e .[dev]
```

Command-line entrypoints are defined in `pyproject.toml`. Keep tests,
documentation, and package metadata in sync when adding tools or changing CLI
behavior.

## Project Layout

```text
src/bintools/
  bindiffmap.py   byte/bit stability map builder
  bindelta.py     concrete binary diff reporter
  genbytes.py     deterministic input and corpus generator
  mapranges.py    map span summarizer
  fieldscan.py    candidate scalar-field finder
  payloadscan.py  input-bytes-in-output locator
  maskdiff.py     masked binary comparison reporter
  offsetstats.py  per-offset / per-range corpus statistics
  layoutcheck.py  declarative layout validator
  overlay_export.py  layoutcheck -> layout-overlay-v1 exporter
  layout_overlay_v1.py  layout-overlay-v1 schema validator
tests/
  pytest coverage for the tools and packaging
TOOLS.md
  detailed user-facing command notes
binary_format_toolkit_roadmap.md
  longer roadmap and design notes
```

## Notes and Caveats

- These tools do not infer a complete format automatically. They help produce
  defensible evidence for a human or agent to validate.
- `genbytes` is input-side only; it never runs the target being analyzed.
- Do not treat masks as statistical accumulators. Use `bindiffmap --accumulate`
  or compare all files in one invocation for corpus-wide results.
- Keep generated corpora, binary outputs, caches, and virtual environments out
  of commits unless they are intentionally added as small test fixtures.
