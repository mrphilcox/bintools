# Tools

A stdlib-only toolkit for **gathering evidence about binary-ish artifacts**. Each
tool answers a specific question — *which bytes are stable across these files? where
does this input appear in that output? does any offset look like a length or a
count? does my proposed layout actually fit?* — and emits machine- and
human-readable evidence you combine into a hypothesis. The tools are small and
composable, run fine by hand or from scripts, and need no services or AI.

This page is the per-tool reference, organized around the **question each tool
answers**. For end-to-end, worked examples with real output, see the workflow
guides:

- [docs/workflows/unknown-format-walkthrough.md](docs/workflows/unknown-format-walkthrough.md) — raw samples → evidence → validated layout → overlay.
- [docs/workflows/comparing-related-files.md](docs/workflows/comparing-related-files.md) — stable vs. variable regions, masking noise, candidate fields.
- [docs/workflows/validating-layouts.md](docs/workflows/validating-layouts.md) — writing a layout spec and reading `layoutcheck` diagnostics.
- [docs/workflows/generating-overlays.md](docs/workflows/generating-overlays.md) — exporting overlay JSON for the multihex viewer.

A common source of a sample corpus is *running a target program* over controlled
inputs (`controlled input -> program -> output file`), but the comparison and
inference tools work on **any** set of related binary files you already have — you
don't need a target to interrogate. For project overview, installation, and
development commands, see `README.md`.

**Invocation.** Installed via `python3 -m pip install -e .`, the tools are console
commands: `genbytes`, `bindiffmap`, `mapranges`, `bindelta`, `fieldscan`,
`payloadscan`, `maskdiff`, `offsetstats`, `layoutcheck`. From a checkout
before installing, use the module form, e.g.
`PYTHONPATH=src python3 -m bintools.bindiffmap ...`. Examples below use the bare
installed names.

## Overall workflow

1. **Generate controlled inputs** with `genbytes`.
2. **Run the unknown target** on each input (an external runner — no tool here runs it).
3. **Collect output files**.
4. **Test determinism**: feed identical inputs repeatedly and compare outputs.
5. **Build stability maps** from the outputs with `bindiffmap`.
6. **Collapse maps into structural spans** with `mapranges`.
7. **Compare selected output pairs** with `bindelta`.
8. **Write and validate a file-format hypothesis** (parser, ideally a generator).

Guiding habits:

- Do not inspect or disassemble the executable. Infer only from outputs.
- Vary **one input axis at a time** so each variable output region has one cause.
- **Replicate identical inputs.** If identical inputs produce differing outputs,
  expect timestamps, salts, randomness, counters, uninitialized memory, or
  environment-dependent fields. Establish this before attributing variance to input.

## Exact vs. inferential tools

Two classes of tool, and you must read their output differently:

- **Exact tools report observed facts.** What they print is true of the samples given.
- **Inferential tools report candidates** — evidence about layout, not proof. Treat
  their structure claims as hypotheses to confirm.

| Tool         | Class                                                              |
| ------------ | ----------------------------------------------------------------- |
| `genbytes`   | exact / input generation                                          |
| `bindiffmap` | exact                                                             |
| `mapranges`  | exact                                                             |
| `bindelta`   | exact in offset mode; **inferential** in align mode               |
| `fieldscan`  | **inferential**                                                  |
| `payloadscan`| **inferential** (individual raw matches are exact)                |
| `maskdiff`   | exact                                                            |
| `offsetstats`| **inferential** (classifications are heuristic labels)            |
| `layoutcheck`| exact (reports whether samples fit a layout *you* wrote)          |

`bindelta`'s alignment mode can invent structure when the alignment is noisy
(repeated bytes, zero runs), so its aligned hunks are candidates, not facts.
`fieldscan` proposes what offsets might *mean* as scalars; exact-match rows
(against a manifest column or the file size) are strong, but every other row is
a heuristic candidate.

## genbytes

**Question it answers:** what controlled inputs should I feed a target so its
outputs vary along axes I can reason about — and how do I track that corpus?

**Useful when:**
- you control the inputs to a producer and want a planned, deterministic corpus
- you need replicate (identical-input) rows to test whether output is deterministic
- you want a `manifest.csv` recording each sample's pattern/seed/length for later tools

**Typical workflow:**
1. `genbytes` writes input files + a `manifest.csv` under a corpus directory.
2. An external runner feeds each `input_path` to the target, writing `output_path`.
3. `bindiffmap`/`offsetstats` compare the outputs; `fieldscan`/`payloadscan` use the
   manifest to anchor candidates against known input values.

**Exact / input generation.** Deterministic input generator and manifested corpus
builder. Use it to create controlled binary inputs with planned variation in
length, byte pattern, seed, and replicate group. It **never runs the target**.

Emit one ad hoc input:

```
genbytes --length 16 --pattern fill --fill 0x41 --out probe.bin
```

Build a corpus and manifest:

```
genbytes --lengths 0-256:16 --pattern zeros,increment,random \
         --seeds 1,2 --replicates 3 --out-dir corpus/
```

Patterns: `zeros`, `fill`, `increment`, `random`, `ascii`.

Notes:

- `random` and `ascii` are **deterministic**, produced from a SHA-256
  counter-mode stream keyed by seed — repeatable across runs.
- Corpus mode writes inputs under `corpus/inputs/` and records experiments in
  `corpus/manifest.csv`. All manifest paths are relative to the manifest directory.
- `output_path` is where the external runner should write the target's output.
- `replicate_group` marks rows that share identical input bytes (set with
  `--replicates N`), so you can detect output variance that is not input-driven.
- Other flags: `--increment-start` (start value for `increment`),
  `--output-template` (must contain `{sample_id}`), `--force` (overwrite an
  existing manifest), `--dry-run` (print the plan without writing).

Manifest fields (in order):

```
sample_id, input_path, output_path, replicate_group, pattern, seed, fill,
length, zero_count, nonzero_count, distinct_bytes, sha256, exit_code, status
```

`exit_code` and `status` are left blank for the runner to fill.

**Runner contract.** For each manifest row: feed `input_path` to the target, write
the target's output to `output_path`, and record `exit_code`/`status`. Do not treat
a crashed or rejected run as a valid zero-length output.

## bindiffmap

**Question it answers:** across many related samples, which byte (and bit) positions
are identical everywhere, and which vary?

**Useful when:**
- you have several outputs and want to separate fixed scaffolding from per-file data
- you want to read magic/version/static bytes straight out of a `values` map
- you need bit-level stability (a length byte whose top bits never move)

**Typical workflow:**
1. Build `eq`/`values`/`zero`/`fixed` maps over the whole corpus at once.
2. Inspect maps with `xxd`/`od`, or collapse them into spans with `mapranges`.
3. Drill into a variable region with `bindelta`; propose scalars with `fieldscan`.

**Exact.** Compares many sample files produced by an unknown generator and emits
byte/bit "confidence maps" that flag candidate fixed structure, input-derived data,
padding, counters, checksums, hashes, timestamps, salts, or encoded/compressed
regions.

### Recommended commands

First, test determinism: run the generator several times with IDENTICAL input
and compare the outputs.

```
bindiffmap --mode eq     same_input_*.bin -o deterministic.eq
bindiffmap --mode values same_input_*.bin -o deterministic.values
```

If identical inputs do not produce identical outputs, expect timestamps, salts,
randomness, counters, uninitialized memory, or environment-dependent fields. This
tells you whether later variance is input-driven or caused by non-input state — do
it before anything else.

Then generate a diverse corpus: vary input length (1, 2, 100, 1000 bytes), content
(all-zeros, all-0x41, incrementing bytes), and boundary sizes (powers of 2). Then
compare everything at once:

```
bindiffmap --mode eq     out_*.bin -o stable.eq
bindiffmap --mode values out_*.bin -o stable.values
bindiffmap --mode zero   out_*.bin -o always-zero.map
bindiffmap --mode fixed  out_*.bin -o stable-bits.map
```

Inspect any map with `od -A x -t x1z map.bin` (or `xxd`).

### Modes

`eq`, `values`, `zero`, `and`, `or`, `fixed`.

### Reading the maps

- `stable.eq` (`--mode eq`) — 0xFF at offsets identical across all samples (candidate
  format scaffolding); 0x00 where bytes vary (likely data, but also checksums,
  hashes, timestamps, salts, counters, compressed/encoded regions, or
  length-sensitive cascades).
- `stable.values` (`--mode values`) — the actual stable byte (magic, version,
  delimiters) where offsets agree, else 0x00. AMBIGUOUS: a 0x00 means EITHER
  "variable" OR "stable and genuinely zero" — always read it next to `stable.eq`
  or `always-zero.map`.
- `always-zero.map` (`--mode zero`) — 0xFF only where the byte is 0x00 in every
  sample (padding, reserved fields, high bytes of small ints).
- `stable-bits.map` (`--mode fixed`) — bit-level: each 1 bit is stable across all
  samples. Catches small-integer fields, e.g. a length byte whose top bits never
  change while the low bits track input size. `--mode and`/`--mode or` bracket each
  bit (AND = bits set in every file, OR = bits set in any); where they agree, the
  bit is fixed (`fixed` = `~(AND ^ OR)`).

### Length handling

Compares up to the SHORTEST file by default (safe). `--pad` extends to the longest
with `--pad-byte` (default 0x00); do NOT combine `--pad` with `--mode zero` or
`--mode values` — synthetic pad bytes get reported as real zeros, creating
misleading trailing stability.

### Filtering vs. accumulation

`--mask PRIORMAP` applies `result &= mask` bitwise. It is a FILTER for focusing
attention, NOT a statistical accumulator: a byte stable within two separate batches
can still differ between them, so `eq_old & eq_new` over-reports stability. For
corpus-wide-correct results across batches, either compare all files in one
invocation (above) or use `--accumulate`:

```
bindiffmap --mode eq batch1_*.bin -o run.eq --accumulate state
bindiffmap --mode eq batch2_*.bin -o run.eq --accumulate state
# ...repeat per batch; run.eq reflects the full corpus each time
```

`--accumulate` persists `state.{and,or,ref,eq}`, judging byte stability against a
saved reference snapshot (not by ANDing eq maps). One file per batch is allowed.
Partial state (some but not all four files) is a hard error. State tracks only the
common length across all batches — a shorter later batch truncates it permanently.

Do NOT run multiple `--accumulate` processes against the same prefix concurrently.
`--mask` and `--accumulate` are mutually exclusive.

## mapranges

**Question it answers:** where are the contiguous stable and variable regions, and
what are the actual stable bytes?

**Useful when:**
- a raw `bindiffmap` map is hard to read and you want labeled spans
- you want the literal hex/ASCII of invariant regions (with `--ref`)
- you want span boundaries as JSON for scripting

**Typical workflow:**
1. Run `bindiffmap --mode eq` and `--mode values` over the corpus.
2. `mapranges stable.eq --ref stable.values` to label spans and show stable content.
3. Take the variable spans to `bindelta`/`fieldscan`/`payloadscan` for meaning.

**Exact.** Collapses a `bindiffmap` map into contiguous labeled spans. It reports
span boundaries and labels only — it does **not** infer field meaning.

```
mapranges stable.eq
mapranges stable.eq --ref stable.values
mapranges always-zero.map --label 0xff=ZERO --label 0x00=NONZERO
mapranges stable-bits.map
mapranges stable-bits.map \
    --label 0xff=FIXED_BYTE \
    --label 0x00=NO_FIXED_BITS \
    --default-label PARTIAL_BITS
```

Default labels: `0xff -> STABLE`, `0x00 -> VARIABLE`, anything else -> `PARTIAL`
(override the catch-all with `--default-label`).

Notes:

- Ranges are half-open: `0x00000000..0x00000008` means bytes 0 through 7.
- Spans coalesce by **label**, not by exact byte value.
- `PARTIAL` is especially useful on bit-stability maps (`stable-bits.map`).
- `--ref FILE` shows hex/ASCII content for invariant (STABLE) spans.
- `--show-variable-bytes` (with `--ref`) also dumps non-invariant spans, but those
  bytes come from a **single sample** and must NOT be treated as invariant.
- `--json` emits JSON. Other flags: `--invariant-labels A,B` (which labels count as
  invariant content, default `STABLE`), `--max-hex N`, `--full-hex`, `--no-summary`.

## bindelta

**Question it answers:** how exactly do two specific files differ — in-place byte
changes, or insertions/deletions that shift the tail?

**Useful when:**
- a map points at a variable region and you want the concrete before/after bytes
- you suspect a counter/increment and want `--xor` between changed bytes
- you need to tell a fixed-position edit from an inserted/removed record

**Typical workflow:**
1. Pick two samples that differ along one input axis.
2. `bindelta` (auto) — or force `--mode offset` for a clean fixed-position view.
3. Read `clean` vs `noisy`: confirm noisy alignments by varying one axis at a time.

**Exact in offset mode; inferential in align mode.** Concrete byte-level diff
between one BASE file and one or more comparison files. Use it after `bindiffmap`
points at a variable region, or to distinguish in-place byte changes from
insertions/deletions.

```
bindelta base.out new.out
bindelta --mode offset base.out new.out
bindelta --mode align  base.out new.out
bindelta --context 8   base.out new.out
bindelta --bytes --xor base.out new.out
```

Modes:

- `auto` (default): equal lengths -> `offset`, unequal -> `align`.
- `offset`: fixed-position exact comparison.
- `align`: alignment-aware hunk model using `SequenceMatcher(autojunk=False)`.

Hunk kinds: `EQUAL`, `REPLACE`, `INSERT`, `DELETE`.

Notes and caveats:

- Offset mode is exact and best for equal-length files.
- Align mode can identify insertions/deletions and shifted tails — but alignment
  over binary data can **hallucinate structure**, especially around repeated bytes
  or zero runs.
- The tool labels each alignment `clean` or `noisy` and prints an offset-vs-align
  disagreement report. Noisy alignments are candidates only and need confirmation
  (vary one input axis at a time).
- `--pad` is a DIAGNOSTIC offset comparison over the full length (missing bytes of
  the shorter file treated as 0x00); it is not the default way to handle unequal
  lengths — `align` is.
- `--max-align 0` disables alignment entirely (falls back to offset for all files).
- Exit status is cmp-style: `0` identical, `1` differences, `2` error.
- Other flags: `--min-anchor N`, `--show-equal`, `--width N`, `--no-ascii`,
  `--quiet`, `--limit N`, `--color {auto,always,never}`.

## fieldscan

**Question it answers:** does any offset look like a scalar field — a count, length,
size, timestamp, or offset — under some width/endianness/signedness?

**Useful when:**
- `bindiffmap`/`offsetstats` flagged a low-variance region and you want its meaning
- you have known values in a manifest and want to find where they're encoded
- you want to test endianness/width hypotheses for a numeric field

**Typical workflow:**
1. Run `fieldscan` over the corpus (add `--manifest ... --expect name=column` if you
   have known values — that turns guesses into exact, checkable matches).
2. Take the strongest candidates (exact manifest/`file_size` matches) forward.
3. Confirm with `bindelta`/`maskdiff` and encode in a `layoutcheck` spec.

**Inferential.** Scans fixed offsets across a corpus of related artifacts,
decodes the bytes there as integers under several widths/endianness/signedness,
and reports offsets whose values look like meaningful scalars: record counts,
lengths, file sizes, Unix timestamps, or offsets/pointers into the file. Use it
after `bindiffmap`/`mapranges` have located stable or low-variance regions, to
generate hypotheses about what those regions encode.

```
fieldscan outputs/*.bin
fieldscan --manifest manifest.csv --path-column output_path \
          --expect token_count=count --expect input_len=length outputs/*.bin
fieldscan outputs/*.bin --csv field_candidates.csv --json field_candidates.json
fieldscan outputs/*.bin --widths 4,8 --endian le --top 20
```

How it scans:

- Offsets `[--offset-start, --offset-end)` at `--stride` (default: 0 to the
  shortest file length, step 1). Each offset is decoded under every requested
  `--widths` (default `1,2,4,8`), `--endian` (default `le,be`), and
  `--signedness` (default `unsigned,signed`).
- Only offsets where a classifier fires are reported. The raw cartesian scan is
  never dumped. `--top N` limits the **text table only** — CSV and JSON always
  contain every candidate.

Candidate types:

- `expected:<name>` / `file_size` — decoded values exactly match a manifest
  column named via `--expect NAME=COLUMN`, or the built-in per-file size.
  `file_size` is always available, even with no manifest. `--min-match-ratio`
  (default `1.0`) sets how exact the match must be to be reported.
- `unix_time` — 32/64-bit unsigned values falling within `--timestamp-min`..
  `--timestamp-max` (default `2000-01-01`..`2100-01-01`).
- `offset_absolute` / `size_or_length_candidate` / `offset_to_payload_candidate`
  — unsigned values that fit within each corresponding file (kept conservative;
  tiny integers score low).
- `constant` / `zero` / `monotonic_increasing` / `small_integer` /
  `low_variance` — structural shape of the field across the corpus.

Manifest matching: `--path-column` names the column holding artifact paths; if
omitted, fieldscan tries `output_path`, `path`, `file`, `filename`. Paths match
by manifest-relative path and by basename. Files with no row, and rows with no
file, are warned about. Non-integer manifest cells are treated as missing (with
a warning), never a crash.

Output columns (text, CSV, JSON share them): `offset, width, endian,
signedness, candidate_type, score, matches, total, match_ratio, expected_name,
min_value, max_value, unique_count, examples, notes`.

Notes and caveats:

- **fieldscan finds candidate scalar fields. It does not prove semantics by
  itself. Treat output as evidence for hypotheses to validate with other
  tools.** A lot of small integers are technically valid offsets and many byte
  positions are coincidentally constant in a small corpus.
- Strongest evidence: exact matches to a manifest column or to `file_size`
  across **all** files. These rank above timestamps, offsets, and constants.
- Confirm a candidate by varying the corresponding input axis and checking that
  the same offset tracks it, and by cross-reading `bindiffmap`/`mapranges`.

## payloadscan

**Question it answers:** where do bytes from one artifact appear inside another
artifact?

**Useful when:**
- input data may be copied into an output file
- payloads may be truncated to a prefix
- delimiters may be omitted between copied records
- payloads may appear at non-obvious offsets, or hex/base64-encoded

**Typical workflow:**
1. Run payloadscan against input/output pairs (`--pair` or a `--manifest`).
2. Inspect candidate copied ranges and their offsets.
3. Use `offsetstats` to see whether surrounding offsets are stable.
4. Use `fieldscan` to look for a nearby length/count field.
5. Encode the hypothesis in `layoutcheck`.

**Inferential.** Takes pairs of related input/output artifacts and locates
where the *input* bytes appear inside the *output*: copied verbatim, copied
after a fixed header, truncated to a prefix, split into records with delimiters
dropped, repeated, or transformed into ASCII hex or base64. Individual raw
matches are exact (the bytes really are equal), but the cross-pair conclusions
are evidence. Use it to answer "where did the payload go?" — for example when
`bindiffmap`/`mapranges` show a stable header followed by a variable region that
tracks the input.

```
payloadscan --pair in.bin:out.bin --pair in2.bin:out2.bin
payloadscan --manifest manifest.csv --input-column input_path \
            --output-column output_path
payloadscan --pair in.bin:out.bin --csv matches.csv --json matches.json
payloadscan --manifest manifest.csv --no-scan-base64 --min-run 6 --top 20
```

How it scans:

- For each pair it indexes input byte windows of `--min-run` (default 4) and
  walks the output left to right, recording the maximal equal run at each
  position and advancing past it. Output matches are non-overlapping, so
  repetitive data (all-zero, all-`A`) yields one maximal match, not thousands.
- Matches are ranked by length, then input offset, then output offset.
- Optional encoded scans (`--scan-hex`/`--scan-base64`, on by default; disable
  with `--no-scan-*`) look for the input encoded as `hex-lower`, `hex-upper`, or
  `base64`. `--case-insensitive-hex` matches hex regardless of case.
- Gaps between adjacent raw matches are reported with an interpretation, e.g. a
  single input byte (such as `0x20`) absent from the output between two
  payload regions ("omitted delimiter"), or output-only framing/padding bytes.

Pair input: repeatable `--pair INPUT:OUTPUT` (one `:`; use a manifest for paths
containing `:`), and/or `--manifest`. Manifest columns are resolved from
`--input-column`/`--output-column`, else the first present of
`input_path,input,infile,source_path` and
`output_path,output,outfile,artifact_path`. Manifest paths are interpreted
relative to the manifest's directory unless absolute.

Match columns (text uses a compact subset; CSV/JSON share the full set):
`pair_id, encoding, input_path, output_path, input_offset, output_offset,
length, input_end, output_end, input_hex_preview, output_hex_preview,
input_ascii_preview, output_ascii_preview, note`. JSON additionally carries
per-pair `flags`/`gaps` and an `aggregate` block with recurring offsets and
ranked `candidates` (`candidate_type, pair_count, support_ratio, details,
confidence`).

Candidate types: `raw_payload_at_fixed_offset`, `input_prefix_truncated`,
`input_split_by_delimiter`, `delimiter_omitted`, `payload_repeated`,
`hex_encoded_payload`, `base64_encoded_payload`, `no_payload_found`.

Notes and caveats:

- **payloadscan finds evidence that input bytes appear in output. It does not
  prove file-format semantics by itself. Use it with `fieldscan`, `bindelta`,
  `bindiffmap`, and `mapranges`.**
- Short matches are coincidental in any non-trivial corpus; keep `--min-run` at
  4 or higher. Encoded matches still respect `--min-run`, but hex doubles
  length, so a 4-byte payload needs an 8-char hex run to register.
- Exit status is `0` whether or not anything matched (no match is not an error);
  `2` on usage or I/O errors.

## maskdiff

**Question it answers:** are two (or more) files identical once I ignore the byte
ranges I believe are noise — and what differences remain?

**Useful when:**
- you suspect a timestamp/counter/checksum region and want to factor it out
- you want to prove a noisy field is the *only* difference between two files
- you have a reusable set of known-noisy ranges to apply across a corpus

**Typical workflow:**
1. Use `fieldscan`/`bindelta` to identify the noisy ranges.
2. `maskdiff --mask RANGE ...` to mask them and check `equal_after_mask`.
3. Inspect any remaining unmasked differences — that's the real content delta.

**Exact.** Compares binary artifacts after masking byte ranges you mark as
noisy — timestamps, counters, checksums, reserved fields — and reports whether
the files are equal once those bytes are ignored, plus the exact unmasked
differences that remain. Everything it prints is a literal byte fact about the
files given. It does **not** infer what a masked field means; it proves only
that the *selected* ranges explain the *selected* differences.

Use it to confirm a hypothesis from the inferential tools: when `fieldscan`
flags offset `0x08` as a likely timestamp, `maskdiff --mask 0x08:+4 a b` shows
the files are identical except for that field; when `bindelta` shows changes at
`0x08` and `0x14`, masking `0x08:+4` confirms `0x14` is the only remaining
content difference.

```
maskdiff file1.bin file2.bin --mask 0x08:0x0c
maskdiff file1.bin file2.bin --mask 0x08:0x0c --mask 0x20:+4 --mask 100:120
maskdiff --baseline base.bin samples/*.bin --mask 0x08:0x0c
maskdiff --pairwise samples/*.bin --mask 0x08:0x0c
maskdiff --mask-file masks.txt file1.bin file2.bin
maskdiff --baseline base.bin samples/*.bin --mask 0x08:0x0c \
         --csv maskdiff.csv --json maskdiff.json
```

Range syntax (half-open `[start, end)`, offsets decimal or hex):

- `START:END` — bytes `START` through `END-1` (e.g. `0x08:0x0c`).
- `START:+LEN` — `LEN` bytes from `START` (e.g. `0x20:+4`).
- `OFFSET` — the single byte at `OFFSET` (e.g. `0x2f`).

A range may extend past a short file; the overshoot is clipped and noted.
Overlapping and adjacent masks are merged internally.

Masks come from repeatable `--mask RANGE` and/or a `--mask-file`. The mask file
is one range per line, blank lines and `#` comments ignored, with an optional
trailing label that is carried into JSON/CSV — so masks from `fieldscan` or
manual analysis can be reused:

```
# timestamp
0x08:0x0c timestamp
0x20:+4   checksum_candidate
0x2f      noisy_flag
```

Modes and comparison scope:

- **wildcard** (default): masked bytes are ignored for equality.
- **normalize**: masked bytes are replaced with `--mask-byte` (default `0x00`)
  before comparison. Both modes yield the same `equal_after_mask`; normalize is
  the basis for future normalized-file emission.
- Compare exactly two positional files, or many against `--baseline`, or all
  `--pairwise`.
- When file sizes differ, the common prefix is compared under the masks and the
  longer file's tail bytes count as differences unless a mask covers them; the
  size difference is reported either way.

Per-comparison fields (CSV is summary-only; JSON adds `diff_hunks`):
`left_path, right_path, left_size, right_size, mode, equal_after_mask,
unmasked_diff_count, masked_diff_count, masked_equal_count,
masked_ranges_applied, size_difference, notes`. `--max-diffs` caps the printed
hunks per comparison and `--context N` adds surrounding bytes to each hunk's
hex/ASCII preview. `--no-text` suppresses the human-readable output.

- **maskdiff proves only that selected ranges explain selected differences. It
  does not prove the semantic meaning of a masked field. Use it with
  `fieldscan`, `payloadscan`, `bindelta`, `bindiffmap`, and `mapranges`.**
- Exit status is `0` whether or not the files are equal after masking; `2` on
  usage or I/O errors.

## offsetstats

**Question it answers:** how does each byte offset behave across the corpus — stable,
zero, printable, or high-variance — and where are the like-behaving ranges?

**Useful when:**
- you want a fast first-look map of a corpus before reaching for exact tools
- you need per-offset entropy / zero-ratio / printable-ratio statistics
- files vary in length and you want `common` vs `union` handling of tails

**Typical workflow:**
1. `offsetstats --ranges` to see headers, reserved/zero areas, and noisy payloads.
2. Take stable spans to `mapranges`/`bindiffmap`, noisy spans to `fieldscan`.
3. Use `--csv`/`--json` to drive scripts or feed other tools.

**Inferential.** The broad statistical first look at a corpus. Reads many
related binary artifacts offset-by-offset and reports how each byte position
behaves across the corpus, then optionally collapses adjacent like-behaving
offsets into labeled ranges. Everything it prints is a heuristic statistical
label — `stable`, `stable_zero`, `high_variance` — never a claim about a field's
semantic meaning. Use it to find regions worth investigating before reaching for
the exact tools.

```
offsetstats samples/*.bin
offsetstats samples/*.bin --ranges
offsetstats samples/*.bin --csv offsetstats.csv --json offsetstats.json
offsetstats samples/*.bin --mode union --offset-start 0 --offset-end 32
offsetstats samples/*.bin --ranges --range-key stability --min-range-len 4
```

Per offset it computes: present/missing counts and `present_ratio`,
`unique_count`, min/max, most-common value (+count/ratio), zero/nonzero counts,
printable count/ratio (`0x20..0x7e`), ASCII-control count/ratio, byte sum, mean,
variance, and Shannon entropy (bits, `0` for a constant column, approaching `8`
for a uniform spread). Each offset is then classified:

- `stable` — one value across all files (`stable_zero` if that value is `0`).
- `mostly_stable` / `mostly_zero` / `mostly_printable` — the corresponding ratio
  is `>= 0.95`.
- `high_variance` — entropy `>= 6.0`, or many distinct values relative to the
  present count (payload-/noise-like).
- `low_variance` — entropy `<= 1.0` and not stable (e.g. small integer-like).
- `printable` — often printable but below the `mostly` cutoff.
- `absent` — no file reaches this offset.

### Length handling

- **common** (default): only offsets present in *every* file, capped at the
  shortest file length. Best for fixed headers; avoids noisy tails.
- **union**: every offset present in at least one file, up to the longest. Files
  shorter than an offset count toward `missing_count` and contribute nothing to
  that offset's statistics; `present_ratio` shows the coverage.

### Range summaries

With `--ranges`, adjacent offsets sharing a coarse key are merged into spans with
classification, the min/max envelope of each ratio/entropy/unique-count, and —
for fully stable spans — a `stable_preview_hex` / `stable_preview_ascii` of the
invariant bytes (a stable printable run is promoted to `stable_printable`).
`--range-key` selects the grouping: `class` (default), `stability`, `zero`, or
`printable`. `--min-range-len` drops spans shorter than N bytes.

### Output

Text shows a summary header, the range table (with `--ranges`), and an
*interesting offsets* table (stable, stable-zero, high-entropy, mostly-*, and
union-missing offsets) — never the full offset dump; `--top` caps both tables.
`--csv` writes one row per offset with decimal+hex byte columns; `--json` writes
`{summary, offsets, ranges}`. Both always carry the complete per-offset data
regardless of `--no-text`.

- **offsetstats reports statistical behavior by offset. It does not prove
  semantic meaning. Use it with `fieldscan`, `payloadscan`, `maskdiff`,
  `bindelta`, `bindiffmap`, and `mapranges`.**
- A single-file run works but is trivially "all stable" — it notes the limited
  evidence. Exit status is `2` on usage or I/O errors, `0` otherwise.

## layoutcheck

**Question it answers:** does my proposed layout actually fit every sample — and if
not, exactly which field fails, and where?

**Useful when:**
- you've gathered enough evidence to write a structural hypothesis
- you want a regression gate that re-checks a layout against a corpus (exit codes)
- you want to export a concrete overlay for a hex viewer

**Typical workflow:**
1. Write a JSON layout spec from your candidate fields.
2. `layoutcheck --layout spec.json samples/*.bin`; read the first failure and refine.
3. Tighten with `equals`/`min`/`max`/`value_hex`; switch to `--strict` once complete.
4. `--overlay-out` to export a `layout-overlay-v1` JSON for multihex.

See [docs/workflows/validating-layouts.md](docs/workflows/validating-layouts.md) for
worked failure diagnostics.

**Exact.** The hypothesis-testing step. You write a declarative JSON layout spec
describing the structure you believe a format has; `layoutcheck` parses each
sample against it and reports, per file, whether it parsed cleanly, where it
broke, and whether parsing ended exactly at EOF. It reports only what is true of
the bytes — but the *layout* is your hypothesis, so a pass is evidence the samples
fit your guess, not proof the guess is the real format. It never discovers the
layout for you and never assigns meaning.

```
layoutcheck --layout layout.json samples/*.bin
layoutcheck --layout layout.json samples/*.bin --dump-fields
layoutcheck --layout layout.json samples/*.bin --strict
layoutcheck --layout layout.json samples/*.bin --csv lc.csv --json lc.json
layoutcheck --layout layout.json sample.bin --overlay-out sample.overlay.json
```

### Layout spec

JSON only (no third-party dependency in this version; a `.yaml`/`.yml` path is
still parsed as JSON, with a warning). Top level:

- `name` — label echoed in output.
- `endian` — `little` (default) or `big`; any field may override it.
- `fields` — ordered list (below).
- `end` — `{"mode": "eof"}` (default) requires parsing to finish at EOF;
  `{"mode": "allow_trailing"}` permits leftover bytes.

A field has a `name`, a `type`, and an optional absolute `offset` (when omitted it
is parsed at the current cursor; an explicit offset that moves backward is allowed
but noted). Supported types:

- **scalars** `u8`/`u16`/`u32`/`u64`, `i8`/`i16`/`i32`/`i64` — read with the
  field/layout endian; optional `equals`, `min`, `max` checks. The parsed value is
  stored and can be referenced later.
- **`bytes`** — length from `length`, a `length_from` reference, or the byte count
  of a `value_hex` constant; `value_hex` (e.g. `"54455354"`) validates the bytes.
- **`string`** — convenience wrapper: an expected `value` plus optional `encoding`
  (default `ascii`), compared as bytes.
- **`padding`** — bytes from the cursor to the next `align` boundary (zero if
  already aligned) or an explicit `length`; every byte must equal `value`
  (default `0`).
- **`repeat`** — `count_from` references a previously parsed integer; the nested
  `fields` are parsed that many times. References resolve in the current record
  scope first, then enclosing/global scope, so `length_from` inside a record sees
  that record's own length field.

### Reading the output

Per file: `ok`, `size`, `final_offset`, `trailing_bytes`, `fields_parsed`,
`records_parsed`, and a list of errors each carrying the field path, offset,
expected vs. actual, a message, and a `repeat_index` when the failure is inside a
record. `--dump-fields` adds parsed values (text and JSON). `--offset-base
hex|dec` controls offset rendering (default `hex`); `--max-errors N` caps errors
per file (default `20`). `--strict` forces end-at-EOF regardless of the layout's
`end`; `--allow-trailing` does the opposite. `--csv` writes one flat row per file;
`--json` writes `{layout, summary, files}`. Both accept `-` to write to stdout.

### Overlay export (for multihex)

`--overlay-out PATH` writes a `bintools.layout-overlay` version 1 JSON document
for the checked binary (`-` sends it to stdout). The overlay is a concrete,
resolved annotation that [multihex](docs/layout-overlay-v1.md) can load to colour
and label the same file:

```
layoutcheck --layout layout.json sample.bin --overlay-out sample.overlay.json
multihex sample.bin --layout sample.overlay.json
```

Because an overlay describes a single binary, `--overlay-out` requires exactly one
input file. Each parsed field becomes a `range` carrying its `offset`, `length`,
dotted `path` (`records[0].payload`), a `type` mapped to the overlay vocabulary
(`u8`, `u16le`/`u16be`, `u32le`/`u32be`, `u64le`/`u64be`, `bytes`, `ascii`, `utf8`),
a `decoded` value (large `u64`s as strings), a lowercase `raw_hex_preview` for
ranges up to 64 bytes, and a `status` of `ok` (a constraint was checked and
matched), `error` (it failed), or `unchecked` (annotated but nothing was
validated). Signed integer fields (`i8`/`i16`/`i32`/`i64`) have no dedicated
overlay type in this version of the schema; they are exported with `type:
"bytes"`, though their `decoded` value is still included. Validation failures
also appear as machine-readable `diagnostics` (e.g. `value-mismatch`,
`read-past-eof`). The overlay is written even when validation finds errors — as
long as ranges still resolve — so a failing check still produces a useful, loadable
overlay. See [`docs/layout-overlay-v1.md`](docs/layout-overlay-v1.md) for the full
schema.

- **layoutcheck validates whether samples *fit* a proposed layout. It does not
  discover the layout and does not prove semantic meaning. Use it with
  `fieldscan`, `payloadscan`, `offsetstats`, `maskdiff`, `bindelta`, `bindiffmap`,
  and `mapranges`.**
- Exit status: `0` when every file passes, `1` when any file fails validation,
  `2` on a usage/configuration error (bad layout, missing/unreadable inputs).

## Suggested investigation loop

1. Build a corpus with `genbytes` using varied lengths and patterns.
2. Include `--replicates` so identical inputs appear in distinct rows (determinism test).
3. Run the target over every manifest row, writing each output to its `output_path`.
4. Get the statistical lay of the land with `offsetstats --ranges` — which
   regions are stable headers, zero/reserved areas, printable strings, or noisy
   payloads — before drilling in with the exact tools.
5. Build `eq`/`values`/`zero`/`fixed` maps with `bindiffmap`.
6. Collapse maps into structural spans with `mapranges`.
7. Compare selected pairs with `bindelta`:
   - same length, different content
   - different length, same pattern
   - replicated identical inputs
   - boundary cases
8. Run `fieldscan` (with `--manifest`/`--expect`) to propose scalar roles for
   stable or low-variance offsets — counts, lengths, file sizes, timestamps,
   offsets.
9. Run `payloadscan` over input/output pairs to locate where the input payload
   lands in the output (fixed offset, prefix/truncation, splits, encodings).
10. Confirm candidate noisy fields with `maskdiff`: mask the suspected
    timestamp/counter/checksum ranges and check that the files are equal after
    masking, or that only the expected content differences remain.
11. Record candidate fields as `[offset, length, role]`.
12. Write a small JSON layout spec from those candidates and confirm it parses
    every sample exactly with `layoutcheck` (use `--strict` to require EOF).
13. Validate by writing a parser, and ideally a generator.

## Planned / not yet implemented

These tools do **not** exist yet — do not invoke them.

- `scalarmap.py` — correlate integer output fields with known input/output scalars (beyond the exact-match comparison `fieldscan` already does).
- `fieldprobe.py` — systematically mutate inputs and summarize affected output regions.
- `structscan.py` — narrow structural scan for strings, zero runs, and repeated records (complements `fieldscan`'s scalar focus).
- `hexsummary.py` / `bytehist.py` — first-look single-file summaries and byte histograms.
- `layoutdump` / `layoutxdiff` — future overlay-oriented helpers (e.g. dump a layout-overlay as text, or diff two overlays by `path`). Only sketched as future tools in `docs/layout-overlay-v1.md`; not designed or scheduled.
