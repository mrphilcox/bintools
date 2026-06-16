# bintools Reference Manual

This manual is a single, self-contained reference for `bintools`, a small
collection of command-line tools for examining and comparing binary files. It
is written for a technically capable reader who is comfortable with a shell,
file paths, and reading command output, but who has never used `bintools`
before and is not assumed to have any reverse-engineering background.

You can read it front to back to learn the toolkit, or jump to the
[Tool-by-Tool Reference](#6-tool-by-tool-reference) for a specific command. Terms
are defined in [Core Concepts](#4-core-concepts) before they are used, and every
introduced term also appears in the [Glossary](#12-glossary).

Where another document already covers something in depth, this manual
summarizes it and links out rather than copying it. The detailed per-tool notes
live in [TOOLS.md](../TOOLS.md), the project overview in
[README.md](../README.md), worked end-to-end guides under
[docs/workflows/](workflows/), and the overlay file format in
[docs/layout-overlay-v1.md](layout-overlay-v1.md). This manual is additive: it
does not replace any of those.

All command output shown below was produced by running the tools against the
repository's own example corpus. It is real, not illustrative.

---

## Table of Contents

1. [Introduction](#1-introduction)
2. [Mental Model and Scope](#2-mental-model-and-scope)
3. [Installation and First Invocation](#3-installation-and-first-invocation)
4. [Core Concepts](#4-core-concepts)
5. [Tool Map](#5-tool-map)
6. [Tool-by-Tool Reference](#6-tool-by-tool-reference)
7. [Output Conventions](#7-output-conventions)
8. [Layout and Overlay Reference](#8-layout-and-overlay-reference)
9. [Example Workflows](#9-example-workflows)
10. [Testing and Verification Approach](#10-testing-and-verification-approach)
11. [Troubleshooting](#11-troubleshooting)
12. [Glossary](#12-glossary)
13. [Cross-Reference Index](#13-cross-reference-index)

---

## 1. Introduction

### 1.1 What bintools is

`bintools` is a collection of nine independent command-line tools for examining,
comparing, and experimenting with binary files and byte streams. Each tool is a
small, single-purpose program. They are written in Python using only the
standard library, with no third-party runtime dependencies, and they run on
Python 3.10 or newer.

The tools do not share a single launcher. Each one is a separate command
(`genbytes`, `bindiffmap`, `mapranges`, `bindelta`, `fieldscan`, `payloadscan`,
`maskdiff`, `offsetstats`, `layoutcheck`) that reads files, prints a report, and
optionally writes machine-readable output. They are designed to be composed: a
typical investigation uses several of them in sequence rather than expecting one
command to explain a file by itself.

### 1.2 What problem it solves

Suppose you have a set of related binary files - for example, several output
files produced by the same program from different inputs, or two versions of the
same artifact - and you want to understand how they are structured and how they
differ. Concretely, `bintools` helps answer questions such as:

- Which byte positions are identical across all the files, and which vary?
- Which exact bytes changed between two specific files?
- Where did known input bytes end up inside an output file?
- Which positions look like they could be a count, a length, a timestamp, or an
  offset?
- If I write down a guess about the file's structure, does that guess actually
  fit every sample, and if not, exactly where does it break?
- Can I export a validated structure description so a hex viewer can color and
  label the bytes?

`bintools` produces *evidence* and *candidates* to help you answer these
questions. It is a set of measuring instruments, not an oracle. The
interpretation - deciding what a stable region or a candidate field actually
means - is always yours.

### 1.3 Who this manual is for

This manual assumes you are comfortable with:

- running commands in a shell and chaining them with pipes and wildcards,
- file paths, redirection, and exit codes,
- the idea that a file is a sequence of bytes, and that a byte is a number from
  0 to 255.

It does *not* assume you have done reverse engineering before, that you know any
particular binary file format, or that you have read any other `bintools`
document. Concepts like "byte offset", "endianness", "stability map", and
"overlay" are all defined in [Core Concepts](#4-core-concepts).

### 1.4 How to read this manual

If you are new to the toolkit, read [Mental Model and Scope](#2-mental-model-and-scope)
and [Core Concepts](#4-core-concepts) first; they establish the vocabulary the
rest of the manual uses. Then skim the [Tool Map](#5-tool-map) to see how the
nine tools relate, and work through [Example Workflows](#9-example-workflows) to
see them used together.

If you already know what you want, go straight to the
[Tool-by-Tool Reference](#6-tool-by-tool-reference). Each tool entry is
self-contained: purpose, inputs, outputs, every option, runnable examples, and
how it relates to the other tools.

---

## 2. Mental Model and Scope

### 2.1 The core idea: observe bytes, gather evidence, you decide meaning

`bintools` treats a file as a flat sequence of bytes and nothing more. The tools
measure properties of those bytes - where they are stable, where they differ,
where one file's bytes appear inside another, what a position would decode to as
an integer - and report what they measured. They never decide what a region
*means*. That conclusion is always left to you.

This is a deliberate design. A program cannot, in general, know whether a stable
4-byte region is a magic number, a version field, a flag word, or a coincidence.
What it can do is tell you, truthfully, that those 4 bytes were identical across
every file you gave it. From there you form a hypothesis and test it.

### 2.2 Exact tools vs. inferential tools

The single most important distinction in `bintools` is between *exact* tools and
*inferential* tools, because you must read their output differently.

- **Exact tools report observed facts.** What they print is literally true of
  the files you provided. If `bindiffmap` says offset 0 is stable, then offset 0
  really was identical in every input file.
- **Inferential tools report candidates.** Their output is evidence about
  possible structure, not proof. If `fieldscan` says offset 4 looks like a
  count, that is a scored hypothesis you should confirm, not a conclusion.

| Tool          | Class                                                          |
| ------------- | -------------------------------------------------------------- |
| `genbytes`    | exact (input generation)                                       |
| `bindiffmap`  | exact                                                          |
| `mapranges`   | exact                                                          |
| `bindelta`    | exact in offset mode; inferential in align mode                |
| `fieldscan`   | inferential                                                    |
| `payloadscan` | inferential (each individual raw match is exact)               |
| `maskdiff`    | exact                                                          |
| `offsetstats` | inferential (classifications are heuristic labels)             |
| `layoutcheck` | exact (reports whether samples fit a layout *you* wrote)       |

Two subtleties worth keeping in mind:

- `bindelta` is exact when it compares equal-length files position by position,
  but its alignment mode (for unequal-length files) can invent structure around
  repeated bytes or zero runs, so aligned results are candidates.
- `payloadscan` reports exact byte matches (the bytes really are equal), but its
  higher-level conclusions about *how* the payload was transformed are evidence.

### 2.3 What bintools does NOT do

Being explicit about the boundaries matters as much as the features. `bintools`
is not:

- a file-type detector - it will not tell you "this is a PNG",
- an automatic format-discovery engine - it does not infer a layout for you,
- a parser generator,
- a checksum or compression recognizer,
- a disassembler,
- a graphical application,
- a format database.

It performs no hidden inference and no "format magic". It never assumes that a
file has a magic number, a fixed-size header, 4-byte alignment, `u32` fields, a
fixed payload offset, or a fixed endianness. Widths, offsets, endianness, and
alignment are always things you specify or hypothesize, never things the tools
silently assume.

Most commands read their input files fully into memory. `bintools` is intended
for small-to-moderate artifacts, controlled corpora, fixtures, and focused
investigations - not huge disk images or streaming analysis.

### 2.4 Evidence vs. proof

Because the tools measure samples, their results are statements about *those
samples*, not universal truths:

- A byte that is stable across four samples is not proven to be constant
  forever; you have only seen four files.
- A candidate length field is not proof of meaning; it is a value that happened
  to match a known length.
- A passing layout check proves only that the supplied samples fit the layout
  *you wrote*, under the rules you expressed - not that your layout is the real
  format.
- A masked difference that disappears proves only that the masked ranges explain
  the observed differences, not that you correctly identified what those ranges
  mean.

Good practice: vary one input property at a time, keep a manifest recording what
each sample was, compare repeated identical inputs to check for non-deterministic
fields, and confirm any candidate meaning against fresh samples.

---

## 3. Installation and First Invocation

### 3.1 Requirements

- Python 3.10 or newer.
- No third-party runtime dependencies (standard library only).
- The development extra (`pytest`, `ruff`, `coverage`) is optional and only
  needed if you intend to run the test suite or linter.

### 3.2 Installing

From a checkout of the repository:

```sh
python3 -m pip install -e .
```

To install the development dependencies as well:

```sh
python3 -m pip install -e .[dev]
```

Installation puts nine console commands on your `PATH`: `genbytes`,
`bindiffmap`, `mapranges`, `bindelta`, `fieldscan`, `payloadscan`, `maskdiff`,
`offsetstats`, and `layoutcheck`.

### 3.3 Running without installing

You can run any tool from a checkout without installing it by pointing Python at
the `src` directory and invoking the module:

```sh
PYTHONPATH=src python3 -m bintools.bindiffmap --help
PYTHONPATH=src python3 -m bintools.layoutcheck --help
```

Throughout this manual, examples use the short installed command names
(`bindiffmap`, `layoutcheck`, and so on). If you are running from a checkout
without installing, substitute the `PYTHONPATH=src python3 -m bintools.<tool>`
form.

### 3.4 Your first command

Every tool responds to `--help` with its full option list. The simplest useful
command is `genbytes`, which writes a deterministic file of bytes:

```sh
genbytes --length 16 --pattern fill --fill 0x41 --out probe.bin
```

This writes 16 bytes, each `0x41` (the ASCII letter `A`), to `probe.bin`. It is
a good first command because it needs no existing files and its output is
completely predictable.

To try the analysis tools against a ready-made set of related files, the
repository ships a generator that writes a small synthetic corpus:

```sh
python3 tests/integration/generators/make_odd_corpus.py /tmp/odd
cd /tmp/odd
```

This creates four related files (`odd_0.bin` through `odd_3.bin`), a
`manifest.csv`, and a `layout.json`. The rest of this manual uses this corpus
for its examples.

### 3.5 Common conventions

A few conventions apply across most or all tools:

- **Reports go to stdout.** By default the tools print a human-readable report
  to standard output. Status lines (such as `wrote N files`) may go to standard
  error so they do not pollute piped output.
- **`--no-text` silences the report.** When you only want machine-readable
  output, most tools accept `--no-text` to suppress the human-readable table.
- **`--csv PATH` and `--json PATH` write structured output.** Tools that produce
  tabular or structured results accept these flags. Several accept `-` as the
  path to mean "write to stdout". See [Output Conventions](#7-output-conventions).
- **Offsets render in hex by default.** Tools that print offsets generally show
  them in hexadecimal; some accept `--offset-base dec` to switch to decimal.
- **Exit codes are meaningful.** Comparison and validation tools follow a
  `cmp`-style convention: `0` for "same / valid", `1` for "different / invalid",
  and `2` for a usage or I/O error. The exact meaning per tool is given in each
  tool's reference entry and summarized in
  [Output Conventions](#74-offset-bases-and-exit-codes).

---

## 4. Core Concepts

This section defines the vocabulary used by every tool. Read it once and the
rest of the manual will be unambiguous.

### 4.1 Bytes and byte offsets

A **byte** is a single 8-bit value, an integer from 0 to 255, usually written in
hexadecimal (`0x00` to `0xff`). A file is a sequence of bytes.

A **byte offset** (or just **offset**) is the zero-based position of a byte
within a file. The first byte is at offset 0, the second at offset 1, and so on.
Offsets are commonly written in hex, so offset 16 is `0x10`.

Ranges of offsets in `bintools` are **half-open**: a range written
`0x00000000..0x00000005` covers offsets 0, 1, 2, 3, and 4 - that is, it includes
the start and excludes the end. The same convention applies to mask ranges
(`START:END` masks `START` through `END-1`).

### 4.2 Corpora and manifests

A **corpus** is simply a set of related binary files you want to analyze
together - for example, several outputs of one program, or several versions of
one file. Most `bintools` analysis tools take a corpus as their positional
arguments (often via a shell wildcard like `odd_*.bin`).

A **manifest** is a CSV file that records metadata about each sample: which input
produced it, where its output lives, what pattern or seed was used, its size,
and so on. `genbytes` can write a manifest when it builds a corpus; `fieldscan`
and `payloadscan` can read one to anchor their candidates against known values.
A manifest is how you remember "this file was produced from an input of length
7" so a tool can later check whether some offset encodes the value 7.

### 4.3 Stability: stable vs. variable bytes

Across a corpus, a byte position is **stable** if every file has the same byte
value at that offset, and **variable** if the value differs between files.
Stability is the foundation of several tools: stable regions are candidate
scaffolding (magic numbers, version fields, fixed headers, padding), while
variable regions are candidate data (payloads, counters, timestamps, checksums).

Stability is always relative to the corpus you measured. "Stable across these
four files" is a fact about four files, not a guarantee.

### 4.4 Map files

A **map file** is a raw binary file, the same length as the data it describes,
that encodes a per-offset signal. The convention is:

- `0xff` at an offset means "signal present" (for example, stable, or zero, or
  bit-fixed, depending on the map),
- `0x00` means "no signal".

`bindiffmap` produces map files. Its modes produce different kinds of map:

- An **`eq` map** marks `0xff` where all inputs agree (stable) and `0x00` where
  they differ.
- A **`values` map** stores the actual agreed byte where inputs agree, and
  `0x00` elsewhere. This lets you read magic bytes and strings straight out of
  the map. It has one important ambiguity: a `0x00` in a `values` map means
  *either* "this offset varies" *or* "this offset is stable and the stable value
  genuinely is 0x00". Always interpret a `values` map together with an `eq` map
  or a `zero` map, which resolve the ambiguity.
- A **`zero` map** marks `0xff` only where the byte is `0x00` in every file
  (padding, reserved fields, high bytes of small integers).
- A **`fixed` map**, plus the **`and`** and **`or`** maps, work at the bit level
  (see [bindiffmap](#62-bindiffmap)).

You can inspect any map with a hex dump tool, for example `od -A x -t x1z map.bin`
or `xxd map.bin`.

### 4.5 Ranges and spans

A **span** is a contiguous run of offsets that share a label. `mapranges` reads
a map file and collapses it into labeled spans - for example, turning a long
`eq` map into a short list like "offsets 0-4 STABLE, offset 5 VARIABLE, ...".
Spans make a raw map human-readable. A span coalesces by *label*, not by exact
byte value, so two adjacent stable spans with different stable bytes merge into
one STABLE span.

### 4.6 Candidate scalar fields

A **scalar field** is a position in a file that encodes a single number - a
count, a length, a size, a timestamp, an offset/pointer. To decode bytes as a
number you need three choices:

- **Width**: how many bytes the number occupies (1, 2, 4, or 8).
- **Endianness**: the byte order. **Little-endian** (`le`) stores the least
  significant byte first; **big-endian** (`be`) stores the most significant byte
  first. The two bytes `01 00` decode to 1 in little-endian and 256 in
  big-endian.
- **Signedness**: whether the value is **unsigned** (only non-negative) or
  **signed** (can be negative, using two's complement).

A **candidate scalar field** is an offset where, under some combination of
width, endianness, and signedness, the decoded values look meaningful.
`fieldscan` finds these. It never assumes a width or endianness; it tries the
combinations you ask for and reports which ones produced plausible numbers.

### 4.7 Payloads

A **payload** is the meaningful input data carried inside a file, as opposed to
the surrounding structure (headers, lengths, padding). When a program takes some
input and embeds it into an output, the input bytes are the payload.
`payloadscan` looks for where an input's bytes appear inside an output: copied
verbatim, copied after a header, truncated to a prefix, split into records,
repeated, or re-encoded as hex or base64.

### 4.8 Masks

A **mask** marks byte ranges you want a comparison to ignore - typically known
noisy fields like timestamps, counters, or checksums. `maskdiff` compares files
while ignoring masked ranges, so you can ask "are these files identical once I
factor out the timestamp?" A mask range uses the same half-open syntax as other
ranges (`0x08:0x0c`, `0x20:+4`, or a single byte `0x2f`).

### 4.9 Layout specifications

A **layout specification** (or **layout spec**) is a JSON document *you write*
that describes the structure you believe a format has: an ordered list of fields,
each with a type (integer, raw bytes, string, padding, or a repeated record),
and optional constraints. `layoutcheck` parses each sample against your spec and
reports whether it fits and, if not, exactly where it broke. The layout is your
hypothesis; `layoutcheck` does not invent it. See
[Layout and Overlay Reference](#8-layout-and-overlay-reference).

### 4.10 Overlays

An **overlay** is a JSON document that annotates a *single* binary file: a list
of byte ranges, each with an offset, a length, a type, a decoded value, a
validation status, and diagnostics. Where a layout spec is a reusable description
of a *format*, an overlay is resolved evidence about *one file*. `layoutcheck`
can export an overlay (`--overlay-out`) that the sibling `multihex` viewer loads
to color and label the bytes. The overlay file format is specified in
[docs/layout-overlay-v1.md](layout-overlay-v1.md).

### 4.11 Hunks and deltas

A **delta** is the concrete set of differences between two files. `bindelta`
reports deltas. In its alignment mode it expresses the delta as a sequence of
**hunks**, each labeled `EQUAL`, `REPLACE`, `INSERT`, or `DELETE`, describing how
to turn the base file into the comparison file. A hunk is a region of the
comparison; `REPLACE`/`INSERT`/`DELETE` hunks are where the files differ.

---

## 5. Tool Map

The nine tools fall into a rough pipeline: generate inputs, build stability maps,
collapse them into spans, diff specific files, then propose and validate
structure. You rarely use all nine at once; you reach for the one that answers
your current question.

- **`genbytes`** generates deterministic input files and, in corpus mode, a
  `manifest.csv` recording the plan. It never runs a target program - a separate
  runner feeds the inputs to the program under study and collects the outputs.

- **`bindiffmap`** compares many related files byte by byte (and bit by bit) and
  writes map files marking which offsets are stable, which agreed value they
  hold, which are always zero, and which bits are fixed. It is the primary tool
  for separating fixed structure from per-file data.

- **`mapranges`** reads one map file and collapses it into a short list of
  labeled spans (STABLE, VARIABLE, PARTIAL), optionally showing the literal
  hex/ASCII content of stable spans. It makes a raw map readable.

- **`bindelta`** compares one base file against one or more others and prints the
  concrete byte-level differences. For equal-length files it diffs position by
  position; for unequal lengths it can align them to spot insertions and
  deletions.

- **`fieldscan`** scans fixed offsets across a corpus, decodes them as integers
  under chosen widths/endianness/signedness, and reports offsets whose values
  look like counts, lengths, sizes, timestamps, or offsets - especially when
  they exactly match a known value from a manifest.

- **`payloadscan`** takes input/output pairs and locates where the input's bytes
  appear inside the output, including truncated, split, repeated, and
  hex/base64-encoded copies.

- **`maskdiff`** compares files after masking byte ranges you mark as noisy, and
  reports whether they are equal once those ranges are ignored, plus any
  differences that remain.

- **`offsetstats`** is the broad statistical first look: per offset it reports
  presence, unique-value count, zero/printable ratios, entropy, and a heuristic
  class, optionally collapsing adjacent like-behaving offsets into ranges.

- **`layoutcheck`** validates a JSON layout spec you wrote against your samples,
  reporting per file whether it parsed cleanly and exactly where it failed, and
  can export an overlay for the `multihex` viewer.

A typical relationship: `offsetstats` and `bindiffmap`/`mapranges` show you
*where* the interesting regions are; `bindelta`, `fieldscan`, and `payloadscan`
propose *what* those regions are; `maskdiff` confirms a noisy-field hypothesis;
and `layoutcheck` records and tests the whole structure.

---

## 6. Tool-by-Tool Reference

Each entry below gives the tool's purpose, inputs, outputs, every option,
runnable examples against the `/tmp/odd` corpus from
[section 3.4](#34-your-first-command), and how it relates to the other tools.
The option lists are authoritative as of this writing; run `<tool> --help` to
confirm against your installed version.

### 6.1 genbytes

**Purpose.** Generate deterministic binary inputs, and optionally a manifested
corpus, so a target program's outputs vary along axes you can reason about.
`genbytes` never runs the target; it only produces inputs and records the plan.

**Inputs.** None (it generates data). Behavior is controlled entirely by
options.

**Outputs.** In single mode, one file (to a path or stdout). In corpus mode, an
`inputs/` directory plus a `manifest.csv` under the chosen output directory.

**Options.**

| Option | Meaning |
| --- | --- |
| `--pattern PATTERN` | comma list of `zeros`, `fill`, `increment`, `random`, `ascii` (default `zeros`) |
| `--length LENGTH` | single-mode length in bytes |
| `--lengths LENGTHS` | corpus length spec, e.g. `0-256:16,512,1024` |
| `--seeds SEEDS` | comma list of seeds for `random`/`ascii` (default `0`) |
| `--fill FILL` | byte value for the `fill` pattern (default `0xff`) |
| `--increment-start INCREMENT_START` | starting value for the `increment` pattern (default `0`) |
| `--replicates REPLICATES` | emit N rows per sample sharing identical input bytes, for jitter probing (default `1`) |
| `--out FILE` | single-mode output file (default stdout) |
| `--out-dir DIR` | corpus mode: write inputs and `manifest.csv` here |
| `--output-template OUTPUT_TEMPLATE` | manifest `output_path` template (default `outputs/{sample_id}.out`) |
| `--force` | overwrite an existing manifest |
| `--dry-run` | corpus mode: print the plan without writing |

The `random` and `ascii` patterns are deterministic: they come from a SHA-256
counter-mode stream keyed by the seed, so they reproduce across machines and
Python versions.

**Examples.**

```sh
# One ad hoc 16-byte input, all 0x41:
genbytes --length 16 --pattern fill --fill 0x41 --out probe.bin

# A corpus: lengths 0,16,32,...,256, three patterns, two seeds, two replicates:
genbytes --lengths 0-256:16 --pattern zeros,increment,random \
         --seeds 1,2 --replicates 2 --out-dir corpus/
```

The manifest columns, in order, are: `sample_id, input_path, output_path,
replicate_group, pattern, seed, fill, length, zero_count, nonzero_count,
distinct_bytes, sha256, exit_code, status`. The `exit_code` and `status` columns
are left blank for an external runner to fill in after it executes the target.

**Runner contract.** For each manifest row, an external runner feeds `input_path`
to the target program, writes the target's output to `output_path`, and records
`exit_code`/`status`. A crashed or rejected run must not be treated as a valid
zero-length output.

**Relationships.** `genbytes` seeds the whole pipeline. Its `--replicates`
feature lets you detect non-deterministic output (feed identical inputs, compare
outputs with `bindiffmap`). Its manifest anchors `fieldscan --expect` and
`payloadscan --manifest`.

### 6.2 bindiffmap

**Purpose.** Compare many related sample files byte by byte and bit by bit, and
emit map files that flag which positions are fixed structure and which vary.

**Inputs.** Two or more sample files (one is allowed only with `--accumulate`).

**Outputs.** A map file at the path given by `-o`. The map is raw binary, the
same length as the aligned comparison region.

**Options.**

| Option | Meaning |
| --- | --- |
| `-o OUTPUT`, `--output OUTPUT` | output map file path (required) |
| `--mode {eq,values,and,or,fixed,zero}` | comparison mode (default `eq`) |
| `--mask MASK` | prior map applied bitwise (`result &= mask`); a filter, not an accumulator |
| `--accumulate STATE_PREFIX` | maintain correct cross-batch state files (`STATE_PREFIX.and/.or/.ref/.eq`); the `-o` map reflects the full accumulated corpus |
| `--pad` | pad short files to the longest length instead of truncating |
| `--pad-byte PAD_BYTE` | byte value used for padding (default `0x00`) |

**Modes.**

- `eq` - stability map: `0xff` where all inputs agree at that offset, else
  `0x00`.
- `values` - same-value map: the actual byte where all inputs agree, else
  `0x00`. Ambiguous for genuine zero bytes (see [section 4.4](#44-map-files));
  read it alongside an `eq` or `zero` map.
- `and` - bitwise AND across all inputs: a bit is 1 only if set in every input.
- `or` - bitwise OR across all inputs: a bit is 1 if set in any input. Where AND
  and OR agree on a bit, that bit is fixed.
- `fixed` - fixed-bit map: each output bit is 1 if that bit is identical across
  all inputs (computed as `~(AND ^ OR)`). Catches small-integer fields whose
  high bits never move.
- `zero` - zero-field map: `0xff` where the byte is `0x00` in every input, else
  `0x00`.

**Length handling.** Files of differing length are compared up to the shortest
length by default (the safe choice). `--pad` extends shorter files to the longest
length using `--pad-byte`. Do not combine `--pad` with `--mode zero` or
`--mode values`: synthetic pad bytes will be reported as real zeros, creating a
misleading "always zero" trailing region.

**Masking vs. accumulation.** `--mask` applies a previous map bitwise to focus
attention; it is a *filter*, not a statistical accumulator. A byte that is stable
within two separate batches can still differ between them, so chaining `eq` maps
with `--mask` over-reports stability. For correct corpus-wide results across
batches, either compare all files in one invocation or use `--accumulate`, which
maintains proper incremental state (an AND map, an OR map, a reference snapshot,
and an `eq` map) so the `-o` output reflects the full accumulated corpus.
`--mask` and `--accumulate` are mutually exclusive, and you must not run multiple
`--accumulate` processes against the same prefix concurrently.

**Examples.**

```sh
# In /tmp/odd: build an equality map and a values map over the whole corpus.
bindiffmap --mode eq     odd_*.bin -o stable.eq
bindiffmap --mode values odd_*.bin -o stable.values
```

```
Compared 4 files, aligned length 18 bytes, mode=eq
      eq: 11/18 bytes non-zero (61.1%)
Wrote stable.eq
```

```sh
# Incremental accumulation across batches:
bindiffmap --mode eq batch1_*.bin -o run.eq --accumulate state
bindiffmap --mode eq batch2_*.bin -o run.eq --accumulate state
```

**Relationships.** `bindiffmap` is usually the first analysis step after you have
a corpus. Feed its `eq`/`values` maps to `mapranges` for readable spans, and take
its variable regions to `bindelta` and `fieldscan`. `offsetstats` covers similar
ground statistically and is a good companion first look.

### 6.3 mapranges

**Purpose.** Collapse a `bindiffmap` map into contiguous labeled spans, so a long
raw map becomes a short readable summary.

**Inputs.** One map file (positional). Optionally a reference file or `values`
map via `--ref`.

**Outputs.** A text summary (default) or JSON (`--json`).

**Options.**

| Option | Meaning |
| --- | --- |
| `--ref FILE` | reference sample, or a `bindiffmap --mode values` map, used to show stable-span content |
| `--label VALUE=NAME` | map a byte value to a label (repeatable); e.g. `0xff=ZERO`. Defaults: `0xff=STABLE`, `0x00=VARIABLE` |
| `--default-label NAME` | label for byte values not covered by `--label` (default `PARTIAL`) |
| `--invariant-labels A,B` | comma-separated labels treated as invariant content (default `STABLE`) |
| `--show-variable-bytes` | with `--ref`, also show bytes of non-invariant spans, tagged as a single varying sample |
| `--max-hex N` | max bytes of inline hex per span (default `16`) |
| `--full-hex` | show full hex for every span (no truncation) |
| `--no-summary` | omit the summary header (text mode) |
| `--json` | emit JSON |

By default `0xff` becomes `STABLE`, `0x00` becomes `VARIABLE`, and any other byte
value becomes `PARTIAL` (useful on bit-stability maps, where partially-fixed
bytes are common). With `--ref`, invariant spans show their literal hex and ASCII
content. With `--show-variable-bytes`, non-invariant spans also show bytes, but
those come from a single sample and must not be read as invariant.

**Example.**

```sh
# In /tmp/odd, after building stable.eq and stable.values:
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

The stable spans immediately reveal the `ODD` identifier (`4f 44 44`) and other
fixed bytes; the variable spans mark where the files differ.

**Relationships.** `mapranges` consumes `bindiffmap` output. Take its variable
spans to `bindelta`, `fieldscan`, and `payloadscan` to find their meaning.

### 6.4 bindelta

**Purpose.** Show the concrete byte-level differences between a base file and one
or more comparison files, distinguishing in-place changes from
insertions/deletions.

**Inputs.** A `BASE` file followed by one or more `FILE` arguments to compare
against it.

**Outputs.** A human-readable diff report. Exit status is `cmp`-style.

**Options.**

Diff engine:

| Option | Meaning |
| --- | --- |
| `--mode {auto,offset,align}` | `auto` (default): equal lengths use offset, unequal use align. `offset`: fixed-position. `align`: alignment-aware hunk model |
| `--min-anchor N` | equal runs shorter than N bytes count as weak alignment anchors when judging clean/noisy (default `4`) |
| `--max-align N` | skip alignment for files larger than N bytes (falls back to offset); default `2000000`. `0` disables alignment entirely |
| `--pad` | DIAGNOSTIC: force offset comparison over the full length, treating missing bytes of the shorter file as `0x00` (warns) |

Output format:

| Option | Meaning |
| --- | --- |
| `--bytes` | offset mode: one line per differing byte (default collapses contiguous bytes into runs) |
| `--context N` | show N bytes of unchanged context around each change (default `0`) |
| `--xor` | also show byte-wise `base ^ new` where positions align; a constant XOR hints at a counter/increment |
| `--show-equal` | align mode: also dump the bytes of EQUAL hunks |
| `--width N` | bytes per dump line (default `16`) |
| `--no-ascii` | suppress the ASCII gutter |
| `--quiet` | offset mode: run offsets only, no byte dumps |
| `--limit N` | cap change regions/bytes/hunks shown per comparison; `0` = no limit (default) |
| `--color {auto,always,never}` | colorize changed bytes (default `auto`: on if writing to a TTY) |

**Modes.** `offset` mode compares bytes at fixed positions and is exact - best
for equal-length files. `align` mode uses a sequence-matching model to find
insertions, deletions, and shifted tails, but alignment over binary data can
hallucinate structure around repeated bytes or zero runs. The tool labels each
alignment `clean` or `noisy` and prints an offset-vs-align disagreement report;
treat noisy alignments as candidates only.

**Example.**

```sh
# In /tmp/odd: odd_0.bin (18 bytes) vs odd_1.bin (22 bytes) - unequal, so align:
bindelta odd_0.bin odd_1.bin --color never
```

```
========================
odd_1.bin  vs  odd_0.bin
========================
  mode:       align   (auto: unequal lengths -> align)
  lengths:    base=0x12 (18)   new=0x16 (22)   [DIFFER]
  alignment:  noisy
  hunks:      1 INSERT, 0 DELETE, 3 REPLACE, 4 EQUAL
  -> alignment is noisy; do NOT read these as clean edits (see disagreement report).
```

The `noisy` label and the disagreement report are warning you that the alignment
may be coincidental; confirm structure by varying one input axis at a time.

**Exit status.** `0` identical, `1` differences found, `2` error.

**Relationships.** Use `bindelta` after `bindiffmap`/`mapranges` point at a
variable region, to see the concrete before/after bytes. `--xor` pairs well with
a suspected counter; confirm a noisy alignment hypothesis with `maskdiff` or by
generating more controlled samples with `genbytes`.

### 6.5 fieldscan

**Purpose.** Find candidate scalar fields - counts, lengths, sizes, timestamps,
offsets - at fixed offsets across a corpus, by decoding each offset under several
widths/endianness/signedness and reporting the plausible ones.

**Inputs.** Binary files (positional). Optionally a manifest of expected values
via `--manifest` plus one or more `--expect NAME=COLUMN`.

**Outputs.** A scored candidate table (text), and/or CSV/JSON with every
candidate.

**Options.**

| Option | Meaning |
| --- | --- |
| `--manifest PATH` | CSV manifest providing expected values per artifact |
| `--path-column NAME` | manifest column holding artifact paths (default: try `output_path`, `path`, `file`, `filename`) |
| `--expect NAME=COLUMN` | compare decoded values against a manifest column (repeatable), e.g. `--expect count=token_count` |
| `--widths LIST` | comma list of byte widths (default `1,2,4,8`) |
| `--endian LIST` | comma list of endianness `le,be` (default `le,be`) |
| `--signedness LIST` | comma list `unsigned,signed` (default `unsigned,signed`) |
| `--min-match-ratio FLOAT` | min ratio of files an expected value must match to be reported (default `1.0`) |
| `--top N` | limit the text table to the top N candidates |
| `--csv PATH` | write all candidates as CSV |
| `--json PATH` | write all candidates as JSON |
| `--no-text` | suppress the human-readable text table |
| `--offset-start N` | first offset to scan (default `0`) |
| `--offset-end N` | stop offset, exclusive (default shortest file length) |
| `--stride N` | offset step (default `1`) |
| `--timestamp-min YYYY-MM-DD` | plausible timestamp lower bound (default `2000-01-01`) |
| `--timestamp-max YYYY-MM-DD` | plausible timestamp upper bound (default `2100-01-01`) |

**Candidate types.** The strongest are `expected:<name>` (decoded values exactly
match a manifest column you named with `--expect`) and `file_size` (match the
file's own size, always available). Weaker, structural candidates include
`unix_time`, `offset_absolute`, `size_or_length_candidate`,
`offset_to_payload_candidate`, `constant`, `zero`, `monotonic_increasing`,
`small_integer`, and `low_variance`. Only offsets where a classifier fires are
reported; the raw exhaustive scan is never dumped. `--top` limits the text table
only - CSV and JSON always contain every candidate.

**Example.**

```sh
# In /tmp/odd, the manifest has a "count" column; ask which offset encodes it:
fieldscan odd_*.bin --manifest manifest.csv --path-column output_path \
          --expect count=count --top 8
```

```
fieldscan: 4 file(s), scanned offsets 0..18, 353 candidate(s)
offset  width  endian  signed    type            score  matches  values  note
0x0004  2      be      signed    expected:count  1.00   4/4      1..4    exact match to manifest column count
0x0004  2      be      unsigned  expected:count  1.00   4/4      1..4    exact match to manifest column count
0x0005  1      be      signed    expected:count  1.00   4/4      1..4    exact match to manifest column count
...
```

Offset `0x0004`, width 2, big-endian, is the strongest reading - exactly the
big-endian count this corpus uses. Note that several offsets and widths can match
a small corpus coincidentally (a 1-byte read at `0x0005` also matches the values
1..4); this is exactly why `fieldscan` output is evidence, not proof.

**Caveats.** A small corpus produces many coincidental matches. Strongest
evidence is an exact match to a manifest column or to `file_size` across all
files. Confirm a candidate by varying the corresponding input axis and checking
that the same offset tracks it.

**Relationships.** Run `fieldscan` after `offsetstats`/`bindiffmap` locate
low-variance regions. Confirm a candidate with `bindelta`/`maskdiff`, then encode
it in a `layoutcheck` spec.

### 6.6 payloadscan

**Purpose.** Find where the bytes of an input artifact appear inside a related
output artifact - copied verbatim, after a header, truncated, split, repeated, or
re-encoded as hex or base64.

**Inputs.** Input/output pairs, supplied via repeatable `--pair INPUT:OUTPUT`
and/or a `--manifest`.

**Outputs.** A match table and ranked candidates (text), and/or CSV/JSON.

**Options.**

Input selection:

| Option | Meaning |
| --- | --- |
| `--pair INPUT:OUTPUT` | an input/output pair (repeatable) |
| `--manifest MANIFEST` | CSV manifest of input/output paths |
| `--input-column INPUT_COLUMN` | manifest column holding input paths |
| `--output-column OUTPUT_COLUMN` | manifest column holding output paths |

Scanning:

| Option | Meaning |
| --- | --- |
| `--min-run MIN_RUN` | minimum match length in bytes (default `4`) |
| `--max-matches-per-pair MAX_MATCHES_PER_PAIR` | cap matches recorded per pair (default `1000`) |
| `--scan-raw` / `--no-scan-raw` | scan for raw byte matches |
| `--scan-hex` / `--no-scan-hex` | scan for hex-encoded input |
| `--scan-base64` / `--no-scan-base64` | scan for base64-encoded input |
| `--case-insensitive-hex` | match hex encodings regardless of case |

Output:

| Option | Meaning |
| --- | --- |
| `--top TOP` | limit rows in the text match table |
| `--csv CSV` | write flat match rows to this CSV path |
| `--json JSON` | write structured results to this JSON path |
| `--no-text` | suppress the human-readable text output |

**Candidate types.** `raw_payload_at_fixed_offset`, `input_prefix_truncated`,
`input_split_by_delimiter`, `delimiter_omitted`, `payload_repeated`,
`hex_encoded_payload`, `base64_encoded_payload`, and `no_payload_found`.

**Example.**

```sh
# An input copied verbatim after an 8-byte header:
printf 'hello world payload' > in.bin
printf 'HDR1\x00\x00\x00\x00hello world payload' > out.bin
payloadscan --pair in.bin:out.bin
```

```
pair  encoding  in_off  out_off  len  note
in    raw       0x0000  0x0008   19   full input appears at output[0x8:0x1b]

candidate                    support  confidence  details
raw_payload_at_fixed_offset  1/1      high        full input appears verbatim in output
```

**Caveats.** Short matches are coincidental in any non-trivial corpus; keep
`--min-run` at 4 or higher (lower it only when deliberately hunting a tiny
payload). Hex encoding doubles length, so a 4-byte payload needs an 8-character
hex run to register. Exit status is `0` whether or not anything matched (no match
is not an error); `2` on a usage or I/O error.

**Relationships.** Use `payloadscan` to answer "where did the payload go?" after
`bindiffmap`/`mapranges` show a stable header followed by an input-tracking
region. Pair it with `offsetstats` (is the surrounding region stable?) and
`fieldscan` (is there a nearby length field?), then record the hypothesis in
`layoutcheck`.

### 6.7 maskdiff

**Purpose.** Compare binary artifacts while ignoring byte ranges you mark as
noisy (timestamps, counters, checksums, reserved fields), and report whether the
files are equal once those ranges are ignored, plus any remaining differences.

**Inputs.** Two or more files (positional), or files compared against a
`--baseline`, or all files `--pairwise`. Mask ranges via `--mask` and/or
`--mask-file`.

**Outputs.** A per-comparison report (text), and/or CSV/JSON.

**Options.**

| Option | Meaning |
| --- | --- |
| `--mask RANGE` | byte range to mask, e.g. `0x08:0x0c`, `0x20:+4`, `100:120`, `0x2f` (repeatable) |
| `--mask-file PATH` | file of ranges, one per line, with optional labels |
| `--mask-byte HEX` | replacement byte for normalize mode (default `0x00`) |
| `--mode {wildcard,normalize}` | `wildcard` ignores masked bytes; `normalize` replaces them with `--mask-byte` (default `wildcard`) |
| `--baseline PATH` | compare every positional file against this baseline |
| `--pairwise` | compare all positional files pairwise |
| `--max-diffs N` | max unmasked diff hunks to print per comparison |
| `--context N` | bytes of context around remaining diffs (default `0`) |
| `--csv PATH` | write a CSV summary |
| `--json PATH` | write structured JSON |
| `--no-text` | suppress the human-readable text output |

**Range syntax.** Half-open `[start, end)`, offsets in decimal or hex:
`START:END` masks `START` through `END-1`; `START:+LEN` masks `LEN` bytes from
`START`; a bare `OFFSET` masks the single byte at `OFFSET`. A range may extend
past a short file; the overshoot is clipped and noted. Overlapping and adjacent
masks are merged.

A `--mask-file` is one range per line; blank lines and `#` comments are ignored,
and an optional trailing label is carried into JSON/CSV - so masks discovered by
`fieldscan` can be reused.

**Size handling.** When file sizes differ, the common prefix is compared under
the masks and the longer file's tail bytes count as differences unless a mask
covers them; the size difference is reported either way.

**Example.**

```sh
# Two files that differ only in a 4-byte field at 0x04:
printf 'CHK1\x11\x22\x33\x44PAYLOAD' > a.bin
printf 'CHK1\xaa\xbb\xcc\xddPAYLOAD' > b.bin
maskdiff a.bin b.bin --mask 0x04:0x08
```

```
maskdiff: 1 comparison(s), 1 equal after masking, 0 different
Comparison: a.bin vs b.bin
Mode: wildcard
Masks:
  0x00000004..0x00000008
Result: equal after masking

Bytes differing only inside masked ranges: 4
Unmasked differences: 0 byte(s) in 0 hunk(s)
```

The result confirms the two files are identical once the masked field is ignored
- evidence that the masked range explains all the differences.

**Caveats.** `maskdiff` proves only that the selected ranges explain the selected
differences, not what any masked field means. Exit status is `0` whether or not
the files are equal after masking; `2` on a usage or I/O error.

**Relationships.** Use `maskdiff` to confirm a noisy-field hypothesis from
`fieldscan`/`bindelta`: mask the suspected field and check that the remaining
differences are what you expect.

### 6.8 offsetstats

**Purpose.** The broad statistical first look at a corpus: per offset, report how
each byte position behaves (presence, uniqueness, zero/printable ratios,
entropy, a heuristic class), and optionally collapse adjacent like-behaving
offsets into labeled ranges.

**Inputs.** Binary files (positional).

**Outputs.** A summary header, an optional range table (`--ranges`), and an
"interesting offsets" table (text); and/or CSV/JSON with the complete per-offset
data.

**Options.**

| Option | Meaning |
| --- | --- |
| `--offset-start N` | first offset to analyze (default `0`) |
| `--offset-end N` | stop offset, exclusive (default longest file length) |
| `--mode {common,union}` | `common` = only offsets present in all files; `union` = all observed offsets (default `common`) |
| `--ranges` | emit a summary of adjacent like-behaving ranges |
| `--range-key {class,stability,zero,printable}` | how adjacent offsets are grouped into ranges (default `class`) |
| `--min-range-len N` | drop ranges shorter than N bytes (default `1`) |
| `--top N` | limit text tables to the top N rows |
| `--csv PATH` | write all per-offset rows as CSV |
| `--json PATH` | write summary, offsets, and ranges as JSON |
| `--no-text` | suppress the human-readable text output |

**Classification.** Each offset is labeled `stable` (one value across all files;
`stable_zero` if that value is 0), `mostly_stable`/`mostly_zero`/
`mostly_printable` (the corresponding ratio is at least 0.95), `high_variance`
(high entropy or many distinct values), `low_variance` (low entropy but not
stable), `printable`, or `absent`. These are heuristic labels, never semantic
claims.

**Length handling.** `common` mode considers only offsets present in every file
(capped at the shortest length) - best for fixed headers. `union` mode considers
every offset present in at least one file (up to the longest); files too short
for an offset count toward its `missing_count`.

**Example.**

```sh
# In /tmp/odd:
offsetstats odd_*.bin --ranges
```

```
Ranges:
range           len  class             zero%  print%  entropy     preview/note
0x0000..0x0004  4    stable            0      100     0.00..0.00  4f 44 44 01
0x0004..0x0005  1    stable_zero       100    0       0.00..0.00  reserved/padding candidate
0x0005..0x0006  1    high_variance     0      0       2.00..2.00
0x0006..0x0007  1    stable_zero       100    0       0.00..0.00  reserved/padding candidate
0x0007..0x0009  2    mostly_printable  0      100     2.00..2.00
0x0009..0x000b  2    stable_printable  0      100     0.00..0.00  " j"
...
```

In one command this shows the fixed `ODD` header, a reserved zero byte, a
high-variance byte, and a printable region - a fast orientation before reaching
for the exact tools.

**Caveats.** A single-file run is trivially "all stable" and says so. Labels are
statistical hints. Exit status is `2` on a usage or I/O error, `0` otherwise.

**Relationships.** `offsetstats --ranges` is often the very first command you
run. Take stable spans to `mapranges`/`bindiffmap` and noisy spans to
`fieldscan`/`payloadscan`.

### 6.9 layoutcheck

**Purpose.** Validate a JSON layout specification you wrote against one or more
sample files, reporting per file whether it parsed cleanly and exactly where it
failed - and optionally export an overlay for the `multihex` viewer.

**Inputs.** Binary sample files (positional) and a layout spec via `--layout`.

**Outputs.** A per-file validation report (text), and/or CSV/JSON, and/or an
overlay (`--overlay-out`).

**Options.**

| Option | Meaning |
| --- | --- |
| `--layout PATH` | JSON layout spec file |
| `--csv PATH` | write a CSV summary (`-` for stdout) |
| `--json PATH` | write structured JSON (`-` for stdout) |
| `--overlay-out PATH` | write a `layout-overlay-v1` JSON overlay for the single input file (`-` for stdout); loadable by `multihex` |
| `--no-text` | suppress the human-readable text output |
| `--strict` | require parsing to end exactly at EOF |
| `--allow-trailing` | allow trailing bytes after the parsed layout |
| `--max-errors N` | max errors recorded per file (default `20`) |
| `--dump-fields` | include parsed field values in text/JSON output |
| `--offset-base {hex,dec}` | render offsets as hex or decimal (default `hex`) |

The layout spec format - field types, constraints, references, and the `end`
rule - is described in detail in
[Layout and Overlay Reference](#8-layout-and-overlay-reference). `--strict` and
`--allow-trailing` override whatever `end` rule the spec declares.

**Example.**

```sh
# In /tmp/odd, the shipped layout.json describes the ODD format:
layoutcheck odd_*.bin --layout layout.json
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

`final` is where parsing stopped (here exactly each file's size) and `records` is
how many repeat iterations ran. The real value of `layoutcheck` is in its
failures: when a file does not fit, it reports the failing field's path, offset,
and expected-vs-actual, pointing you straight at the wrong assumption. See
[validating-layouts.md](workflows/validating-layouts.md) for worked failure
diagnostics.

**Exit status.** `0` when every file passes, `1` when any file fails validation,
`2` on a usage or configuration error (bad layout, unreadable input).

**Relationships.** `layoutcheck` is the hypothesis-testing step. Build the spec
from candidates found by `fieldscan`/`payloadscan`/`offsetstats`, then export an
overlay (`--overlay-out`) so `multihex` can show the structure over the bytes.

### 6.10 Planned tools (not yet available)

`TOOLS.md` sketches several tools that do not exist yet and must not be invoked:
`scalarmap` (correlate integer fields with known scalars), `fieldprobe`
(systematically mutate inputs and summarize affected output regions), `structscan`
(scan for strings, zero runs, and repeated records), `hexsummary`/`bytehist`
(single-file first-look summaries and byte histograms), and `layoutdump`/
`layoutxdiff` (overlay-oriented helpers). These are listed only so you know they
are future ideas, not current commands. See
[TOOLS.md](../TOOLS.md#planned--not-yet-implemented) for the roadmap.

---

## 7. Output Conventions

The tools share a small set of output conventions. Knowing them once saves
re-reading them per tool.

### 7.1 Human-readable text and `--no-text`

By default every analysis tool prints a human-readable report to stdout: a
summary line, then one or more tables. When you only want machine-readable
output (for scripting, or to avoid clutter when also writing CSV/JSON), pass
`--no-text` to suppress the report. Status lines that confirm what was written
may still appear on stderr.

### 7.2 CSV output

Tools that produce tabular results accept `--csv PATH` to write a CSV. The CSV
always contains the complete result set, even when `--top` limited the text
table or `--no-text` suppressed it. Several tools render offsets in CSV with both
decimal and hex columns. For `layoutcheck`, `fieldscan`, `payloadscan`,
`maskdiff`, and `offsetstats`, the CSV column sets are documented in each tool's
entry in [TOOLS.md](../TOOLS.md). `layoutcheck` accepts `-` as the path to write
the CSV to stdout.

### 7.3 JSON output

Tools that produce structured results accept `--json PATH`. JSON output is the
most complete form: for example `fieldscan` and `payloadscan` JSON include every
candidate and per-pair detail, `offsetstats` JSON is `{summary, offsets,
ranges}`, and `layoutcheck` JSON is `{layout, summary, files}` (with per-field
detail when combined with `--dump-fields`). `mapranges`, `layoutcheck`,
`fieldscan`, `payloadscan`, `maskdiff`, and `offsetstats` all support JSON;
`layoutcheck` accepts `-` for stdout.

### 7.4 Offset bases and exit codes

Offsets are shown in hexadecimal by default. `offsetstats` (in its CSV) provides
both bases; `layoutcheck` and `fieldscan`-adjacent tools that render offsets in
text accept `--offset-base dec` where noted.

Exit codes follow a consistent `cmp`-style convention, though the exact set
varies by tool:

| Tool | `0` | `1` | `2` |
| --- | --- | --- | --- |
| `bindelta` | identical | differences found | error |
| `layoutcheck` | all files valid | a file failed validation | usage/spec error |
| `maskdiff` | (always, whether equal or not) | - | usage/I/O error |
| `payloadscan` | (always, match or not) | - | usage/I/O error |
| `offsetstats` | (normal) | - | usage/I/O error |

For `maskdiff`, `payloadscan`, and `offsetstats`, "no difference found" or "no
match found" is not an error - they exit `0` and report the absence in their
output. Reserve `2` handling in scripts for genuine failures.

---

## 8. Layout and Overlay Reference

This section covers the two structured-description formats `bintools` uses: the
*layout spec* you write to describe a format, and the *overlay* `layoutcheck`
exports to annotate one file.

### 8.1 Writing a layout spec

A layout spec is a JSON document with a top-level default `endian`, an ordered
`fields` list, and an `end` rule. Here is the spec for the example ODD format
(shipped as `/tmp/odd/layout.json`):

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

**Field types.**

| `type` | Meaning | Options |
| --- | --- | --- |
| `u8` `u16` `u32` `u64` | unsigned integer | `equals`, `min`, `max`, per-field `endian` |
| `i8` `i16` `i32` `i64` | signed integer | `equals`, `min`, `max`, per-field `endian` |
| `bytes` | raw bytes | one of `length`, `length_from`, or `value_hex` |
| `string` | text | `value` (required), `encoding` (default `ascii`) |
| `padding` | filler | `align` *or* `length`, plus optional `value` (default `0`) |
| `repeat` | record loop | `count_from` (a prior field), nested `fields` |

**Constraints and references.**

- `equals` / `min` / `max` assert an integer field's value.
- `value_hex` asserts exact bytes for a `bytes` field (and fixes its length).
- `endian` overrides the layout default for one field (`"little"` or `"big"`).
- `length_from` makes a `bytes` field take its length from a previously parsed
  integer.
- `count_from` makes a `repeat` run that many times, reading the count from a
  prior field.
- `offset` is optional; it anchors where a field is expected to start (useful for
  catching drift). Nested fields inside a `repeat` flow sequentially. References
  resolve in the current record scope first, then the enclosing/global scope.

**End rule.** `"end": { "mode": "eof" }` (the default) requires the parse to
consume the file exactly. `"end": { "mode": "allow_trailing" }` permits leftover
bytes. The CLI flags `--strict` and `--allow-trailing` override whatever the spec
says. Use `--strict` when you want to be sure your layout accounts for every
byte, and `--allow-trailing` when records are followed by data you are not
modeling yet.

For worked examples of reading failure diagnostics - missing fields, size
mismatches, constraint failures, strict-EOF versus allowed trailing - see
[validating-layouts.md](workflows/validating-layouts.md).

### 8.2 The layout-overlay-v1 format

An overlay is a JSON document describing a *single* file. `layoutcheck
--overlay-out PATH sample.bin` writes one (use `-` for stdout, and note that an
overlay describes one file, so exactly one input is required). The exported
overlay for `odd_0.bin` begins:

```json
{
  "schema": {
    "name": "bintools.layout-overlay",
    "version": 1
  },
  "name": "odd",
  "source_file": "odd_0.bin",
  "source_size": 18,
  "source_sha256": "6dd0b4e0b3ac3124b9e51d889722e0d529c835543ae414bb7afe080a1bde50fc",
  "ranges": [
    {
      "path": "magic",
      "offset": 0,
      "label": "magic",
      "length": 3,
      "kind": "identifier",
      "type": "bytes",
      "expected_hex": "4f4444",
      "raw_hex_preview": "4f4444",
      "status": "ok"
    }
  ]
}
```

Each parsed field becomes a `range` carrying its `offset`, `length`, dotted
`path` (such as `records[0].payload`), a `type` from the overlay's vocabulary
(`u8`, `u16le`/`u16be`, `u32le`/`u32be`, `u64le`/`u64be`, `bytes`, `ascii`,
`utf8`), a `decoded` value where available, a short `raw_hex_preview`, and a
`status` of `ok`, `error`, or `unchecked`. Validation failures also appear as
machine-readable `diagnostics`. The overlay is written even when validation finds
errors, as long as the ranges still resolve, so a failing check still produces a
useful, loadable overlay.

Signed integer fields (`i8`/`i16`/`i32`/`i64`) have no dedicated overlay type in
version 1; they are exported with `type: "bytes"` while still including their
`decoded` value.

This section summarizes the format. The full schema - every field, the type,
kind, status, path, and diagnostics vocabularies, and the compatibility rules -
is specified in [docs/layout-overlay-v1.md](layout-overlay-v1.md). Do not rely on
this summary for the exact schema; the linked document is authoritative.

### 8.3 Relationship to the multihex viewer

The overlay format exists to feed a separate, sibling project: **multihex**, a
file viewer and comparator (not an inference tool). multihex displays one or more
binary files, compares them byte by byte, and can load an overlay to color and
label byte ranges as you inspect a file. Exporting an overlay from `layoutcheck`
and loading it into multihex lets you *see* a validated layout over the actual
bytes.

The two projects share the `bintools.layout-overlay` v1 format; multihex keeps a
byte-identical copy of the specification. multihex is versioned independently of
`bintools`, so for its installation and its exact command-line flag for loading
an overlay, consult the multihex repository:
<https://github.com/mrphilcox/multihex>. The general flow is:

```sh
layoutcheck --layout layout.json sample.bin --overlay-out sample.overlay.json
# then load sample.overlay.json into multihex alongside sample.bin
```

A worked overlay-export example lives in
[generating-overlays.md](workflows/generating-overlays.md).

---

## 9. Example Workflows

These workflows show the tools working together. They use the `/tmp/odd` corpus
from [section 3.4](#34-your-first-command) unless noted. Each one is short on
purpose; the full, narrated end-to-end walkthrough is
[unknown-format-walkthrough.md](workflows/unknown-format-walkthrough.md).

### 9.1 Comparing related artifacts

To separate fixed structure from per-file data across a corpus, build an equality
map and collapse it into spans:

```sh
bindiffmap --mode eq     odd_*.bin -o stable.eq
bindiffmap --mode values odd_*.bin -o stable.values
mapranges stable.eq --ref stable.values
```

The span list (shown in [section 6.3](#63-mapranges)) immediately distinguishes
the stable `ODD` header from the variable payload regions. See
[comparing-related-files.md](workflows/comparing-related-files.md).

### 9.2 Finding stable and variable regions

For a fast statistical orientation before building maps, use `offsetstats`:

```sh
offsetstats odd_*.bin --ranges
```

This labels each region (stable, stable_zero, high_variance, printable) in one
command - see [section 6.8](#68-offsetstats). Use it to decide where to point the
exact tools.

### 9.3 Identifying candidate fields

When you have a known value recorded in a manifest, ask `fieldscan` where it is
encoded:

```sh
fieldscan odd_*.bin --manifest manifest.csv --path-column output_path \
          --expect count=count --top 8
```

The strongest candidate (offset `0x0004`, 2-byte big-endian) is the count field -
see [section 6.5](#65-fieldscan). Confirm it by varying the count and re-checking.

### 9.4 Locating embedded payloads

To find where input bytes landed in an output, give `payloadscan` the pair:

```sh
payloadscan --pair in.bin:out.bin
```

It reports the offset and length of the copied payload and a ranked candidate -
see [section 6.6](#66-payloadscan). With many pairs, use `--manifest` instead of
repeated `--pair`.

### 9.5 Building a layout specification

Once you have candidate fields, write them down as a layout spec (the JSON in
[section 8.1](#81-writing-a-layout-spec)): magic bytes, a version, the count
field, the noisy field, padding, and a `repeat` of length-prefixed records. Start
with just the fixed header and add fields as each one parses.

### 9.6 Validating a layout specification

Run the spec across the whole corpus and read the first failure:

```sh
layoutcheck odd_*.bin --layout layout.json
```

A clean pass is shown in [section 6.9](#69-layoutcheck). When a file fails,
`layoutcheck` names the failing field, its offset, and expected-vs-actual. Tighten
with `equals`/`min`/`max`/`value_hex`, then switch to `--strict` once you believe
you have modeled every byte. See
[validating-layouts.md](workflows/validating-layouts.md).

### 9.7 Generating and exporting overlays

Export a validated layout as an overlay so multihex can display it:

```sh
layoutcheck --layout layout.json odd_0.bin --overlay-out odd_0.overlay.json
```

Because an overlay describes one file, give exactly one input. See
[section 8.2](#82-the-layout-overlay-v1-format) and
[generating-overlays.md](workflows/generating-overlays.md).

### 9.8 Shell pipeline integration

The tools are built to compose in shell scripts:

- They take corpora as positional arguments, so wildcards (`odd_*.bin`) work
  directly.
- `--no-text` plus `--csv`/`--json` (or `--json -`) makes output easy to pipe
  into `jq`, a spreadsheet, or another tool without an intermediate file.
- Exit codes make `bindelta` and `layoutcheck` usable as gates. For example,
  once a layout stabilizes, `layoutcheck --layout spec.json samples/*.bin
  --no-text` returns non-zero if any sample stops fitting - a regression check
  you can drop into CI.

```sh
# Fail a script if any sample no longer matches the layout:
if ! layoutcheck --layout spec.json samples/*.bin --no-text; then
  echo "layout regression detected" >&2
  exit 1
fi
```

### 9.9 An end-to-end unknown-format walkthrough

The repository's
[unknown-format-walkthrough.md](workflows/unknown-format-walkthrough.md) ties all
of the above together on the ODD corpus, from raw samples through evidence,
hypothesis, validation, and overlay export, with real captured output at every
step. It is the best single document to read after this manual.

---

## 10. Testing and Verification Approach

`bintools` has three test layers plus two opt-in lanes. You do not need any of
this to *use* the tools, but it is useful to understand if you intend to
contribute or to trust the toolkit's regression coverage.

### 10.1 Test layers

- **Unit tests** (`tests/test_*.py`, run with `python3 -m pytest`) cover each
  tool's logic with exact byte assertions. These are fast and form the default
  test run.
- **Shell integration checks** (`scripts/integration/`, run with
  `scripts/integration/run_all.sh`) exercise the installed tools end to end
  against synthetic corpora. They are not collected by pytest. See
  [tests/integration/README.md](../tests/integration/README.md).
- **Example workflows** (`examples/workflows/`, run with
  `examples/workflows/run_all.sh`) generate small deterministic artifacts, run
  relevant tools, explain the evidence, and assert a few stable facts.

### 10.2 Opt-in stress and performance lanes

Two heavier lanes are deselected from the default run by pytest markers:

- The **stress lane** (`scripts/stress/run_all.sh`, marker `stress`) exercises
  the tools at scale to catch algorithmic blowups, memory pathologies, and hangs.
  Scale is env-driven (`BINTOOLS_STRESS_TIER=ci|local`). It is about survival
  under scale, not precise timing.
- The **performance lane** (`scripts/performance/run_all.sh`, marker
  `performance`) guards against complexity-class regressions - for example an
  O(n) path silently becoming O(n^2) - by measuring a tool at a base and a
  roughly 10x-larger input and asserting the runtime ratio did not jump a
  complexity class. Scale is env-driven (`BINTOOLS_PERF_SCALE=small|large`).

### 10.3 Running the full suite

```sh
python3 -m pytest                 # fast default lane
ruff check .                      # lint
scripts/run-full-test-suite.sh    # lint, pytest, coverage, integration
scripts/run-full-test-suite.sh --include-stress        # add the stress lane
scripts/run-full-test-suite.sh --include-performance   # add the performance lane
scripts/run-full-test-suite.sh --all                   # every opt-in lane
```

Coverage is configured in `pyproject.toml` (branch coverage with a `fail_under`
floor) and kept out of the default `pytest` invocation so the fast lane needs no
coverage plugin. See [README.md](../README.md#development) for the full
development section.

---

## 11. Troubleshooting

Most surprises come from the documented behaviors below rather than from bugs.

- **A `values` map shows `0x00` and I do not know if the offset is variable or
  genuinely zero.** This is the inherent ambiguity of `values` maps. Read the
  `values` map alongside an `eq` map (stable?) or a `zero` map (always zero?) to
  resolve it. See [section 4.4](#44-map-files).

- **`bindiffmap --pad` reports a trailing region as "always zero".** Padding
  short files synthesizes zero bytes, which `--mode zero` and `--mode values`
  then report as real zeros. Do not combine `--pad` with those modes unless you
  genuinely want missing trailing bytes treated as the pad byte. See
  [section 6.2](#62-bindiffmap).

- **`bindiffmap --mask` over-reports stability across batches.** `--mask` is a
  filter, not an accumulator: a byte stable within two batches can still differ
  between them. For correct cross-batch results, compare all files in one
  invocation or use `--accumulate`. `--mask` and `--accumulate` are mutually
  exclusive.

- **`bindelta` says the alignment is "noisy".** Alignment over binary data can
  invent structure around repeated bytes and zero runs. Treat noisy alignments as
  candidates, prefer the offset view, and confirm by varying one input axis at a
  time. For large files, alignment is skipped past `--max-align` (default
  2,000,000 bytes) and falls back to offset mode.

- **`fieldscan` returns hundreds of candidates.** A small corpus produces many
  coincidental matches. Trust exact matches to a manifest column or to
  `file_size` across all files first; use `--top` to focus the text table (CSV
  and JSON still hold every candidate). See [section 6.5](#65-fieldscan).

- **`payloadscan` finds nothing for a small payload.** Matches must be at least
  `--min-run` bytes (default 4), and hex encoding doubles the required run
  length. Lower `--min-run` deliberately for tiny payloads, accepting more
  coincidental matches. No match is not an error; the tool still exits `0`.

- **`maskdiff` reports tail bytes as differences.** When files differ in size,
  the longer file's trailing bytes count as differences unless a mask covers
  them. The size difference is always reported separately.

- **`layoutcheck --overlay-out` refuses multiple files.** An overlay describes a
  single file, so `--overlay-out` requires exactly one input. Run it once per
  file.

- **A `layoutcheck` failure does not say what is "wrong".** It cannot know
  semantics. It reports something concrete and true - which field, at which
  offset, expected versus actual. The chain of reasoning from that location to
  the real cause (for example, a wrong endianness making a count enormous) is
  yours. See [validating-layouts.md](workflows/validating-layouts.md).

- **A command is not found (`scalarmap`, `fieldprobe`, ...).** Those are planned,
  not implemented. The nine installed commands are listed in
  [section 1.1](#11-what-bintools-is).

---

## 12. Glossary

- **align mode** - `bindelta`'s mode for unequal-length files; expresses
  differences as `EQUAL`/`REPLACE`/`INSERT`/`DELETE` hunks. Inferential.
- **big-endian (`be`)** - byte order storing the most significant byte first.
  The bytes `01 00` decode to 256.
- **byte** - an 8-bit value, 0 to 255, often written `0x00`..`0xff`.
- **candidate** - a scored hypothesis from an inferential tool; evidence, not
  proof.
- **corpus** - a set of related binary files analyzed together.
- **delta** - the concrete set of differences between two files (`bindelta`).
- **endianness** - the byte order used to encode a multi-byte integer; see
  big-endian and little-endian.
- **exact tool** - a tool whose output is literally true of the input files
  (`bindiffmap`, `mapranges`, `maskdiff`, `layoutcheck`, and `bindelta` in offset
  mode).
- **eq map** - a `bindiffmap` map marking `0xff` where all inputs agree, `0x00`
  where they differ.
- **field** - a position in a file that encodes a single value; a scalar field
  encodes a single number.
- **fixed map** - a `bindiffmap` bit-level map where each 1 bit is identical
  across all inputs.
- **half-open range** - a range `[start, end)` that includes `start` and excludes
  `end`; `0x00..0x05` covers offsets 0 through 4.
- **hunk** - one region in an align-mode diff, labeled `EQUAL`, `REPLACE`,
  `INSERT`, or `DELETE`.
- **inferential tool** - a tool whose output is candidate evidence, not proof
  (`fieldscan`, `payloadscan`, `offsetstats`, and `bindelta` in align mode).
- **layout spec / layout** - a JSON document you write describing a format's
  fields, validated by `layoutcheck`.
- **little-endian (`le`)** - byte order storing the least significant byte first.
  The bytes `01 00` decode to 1.
- **manifest** - a CSV recording metadata about each sample (input, output,
  pattern, seed, size, ...).
- **map file** - a raw binary file, the length of the data it describes, where
  `0xff` means "signal" and `0x00` means "no signal".
- **mask** - byte ranges marked to be ignored during a `maskdiff` comparison.
- **offset (byte offset)** - the zero-based position of a byte in a file, often
  written in hex.
- **offset mode** - `bindelta`'s fixed-position comparison for equal-length
  files. Exact.
- **overlay** - a JSON document annotating a single file's byte ranges, exported
  by `layoutcheck --overlay-out` and loaded by multihex.
- **payload** - the meaningful input data carried inside a file, as opposed to
  surrounding structure.
- **signedness** - whether an integer field is unsigned (non-negative) or signed
  (two's complement, can be negative).
- **span** - a contiguous run of offsets sharing a label, produced by
  `mapranges`.
- **stable / variable** - a byte offset is stable if every file in the corpus has
  the same value there, variable otherwise.
- **values map** - a `bindiffmap` map storing the agreed byte where inputs agree,
  `0x00` elsewhere; ambiguous for genuine zeros.
- **width** - the number of bytes a scalar field occupies (1, 2, 4, or 8).
- **zero map** - a `bindiffmap` map marking `0xff` only where the byte is `0x00`
  in every file.

---

## 13. Cross-Reference Index

- **bindelta** - [6.4](#64-bindelta); concepts [4.11](#411-hunks-and-deltas);
  troubleshooting [11](#11-troubleshooting).
- **bindiffmap** - [6.2](#62-bindiffmap); concepts [4.3](#43-stability-stable-vs-variable-bytes),
  [4.4](#44-map-files); troubleshooting [11](#11-troubleshooting).
- **fieldscan** - [6.5](#65-fieldscan); concepts
  [4.6](#46-candidate-scalar-fields).
- **genbytes** - [6.1](#61-genbytes); concepts [4.2](#42-corpora-and-manifests).
- **layoutcheck** - [6.9](#69-layoutcheck); layout spec [8.1](#81-writing-a-layout-spec);
  overlay export [8.2](#82-the-layout-overlay-v1-format).
- **mapranges** - [6.3](#63-mapranges); concepts [4.5](#45-ranges-and-spans).
- **maskdiff** - [6.7](#67-maskdiff); concepts [4.8](#48-masks).
- **offsetstats** - [6.8](#68-offsetstats); concepts
  [4.3](#43-stability-stable-vs-variable-bytes).
- **payloadscan** - [6.6](#66-payloadscan); concepts [4.7](#47-payloads).
- **endianness, width, signedness** - [4.6](#46-candidate-scalar-fields).
- **exact vs. inferential** - [2.2](#22-exact-tools-vs-inferential-tools).
- **layout spec format** - [8.1](#81-writing-a-layout-spec).
- **overlay format** - [8.2](#82-the-layout-overlay-v1-format),
  [docs/layout-overlay-v1.md](layout-overlay-v1.md).
- **multihex** - [8.3](#83-relationship-to-the-multihex-viewer),
  <https://github.com/mrphilcox/multihex>.
- **output: CSV / JSON / exit codes** - [7](#7-output-conventions).
- **scope and non-goals** - [2.3](#23-what-bintools-does-not-do).
- **workflows** - [9](#9-example-workflows),
  [docs/workflows/](workflows/).
