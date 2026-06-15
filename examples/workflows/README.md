# Example Workflows

Runnable, self-narrating examples that show how the `bintools` commands are used
**together** to inspect a generated artifact, gather evidence, and validate a
simple hypothesis. There is one workflow per program in
[`examples/generators/`](../generators/).

Each workflow:

1. creates its own temporary working directory,
2. generates small, deterministic input,
3. runs the matching generator to produce one or more artifacts,
4. runs the `bintools` commands that actually teach something about *that*
   artifact (not every tool in every workflow),
5. prints a short human-readable explanation of what each command's evidence
   means,
6. asserts a few stable, machine-checkable facts,
7. cleans up on success (override with `KEEP_WORK=1`),
8. skips cleanly if a required tool is not installed,
9. exits nonzero on a real failure.

They are useful both as **documentation you can run** and as lightweight
**smoke / regression checks**.

## What these are *not*

These workflows are deliberately not a re-run of any single prior
reverse-engineering exercise, and they do not assume every format has a magic
number, a 4-byte header, fixed-width scalar fields, a fixed payload offset,
4-byte alignment, a checksum, a timestamp, or a count field. `bintools` makes
none of those assumptions.

Where a workflow checks for a magic value or signature (`CHK1`, `OTBL`, `LPF1`,
`RLE1`, `BM`, `RIFF`/`WAVE`, `P6`) that is a property **of that specific sample
generator or file format**, stated as such — not a property of `bintools`. The
text formats (CSV, JSON, SVG) have no magic and no fixed-width fields, and their
workflows say so explicitly.

## How they relate to the other test layers

| Layer | Location | What it covers | Speed |
|---|---|---|---|
| Unit tests | `tests/test_*.py` (pytest) | each tool's logic, in-process, byte-exact | fast |
| Integration checks | `scripts/integration/` | per-tool shell checks against a synthetic `FMT1` corpus | medium |
| **Example workflows** | **`examples/workflows/`** | **end-to-end: generator output → bintools evidence → validated hypothesis, per example generator** | medium |

The example workflows reuse the integration harness
(`scripts/integration/lib.sh`) for PASS/FAIL/SKIP and assertions, but they are
**not** collected by pytest (they live under `examples/`, not `tests/`) and are
**not** run by `scripts/integration/run_all.sh`. Run them explicitly.

## Running

Run everything:

```sh
examples/workflows/run_all.sh                    # stop on first failure
CONTINUE_ON_FAIL=1 examples/workflows/run_all.sh # run all, then summarize
```

Run a single workflow:

```sh
examples/workflows/checksum/run.sh
```

Keep the generated artifacts for inspection (otherwise removed on a clean pass):

```sh
KEEP_WORK=1 examples/workflows/checksum/run.sh
# -- KEEP_WORK=1: keeping work dir /tmp/tmp.XXXXXX
```

A failing workflow always retains its work dir and prints the path, regardless of
`KEEP_WORK`.

These workflows run from a plain checkout (the harness adds `src/` to
`PYTHONPATH`) and also use installed console scripts if present.

## Reading the results

- **PASS** — an assertion held.
- **FAIL** — an assertion did not hold; the workflow exits nonzero and keeps its
  work dir.
- **SKIP** — a required `bintools` tool is not available. `run_all.sh` counts
  skips separately and keeps going; a standalone run exits 0 on skip (a missing
  tool is not a failure).

## Which commands each workflow demonstrates

| Workflow | Generator | bintools commands | Headline evidence |
|---|---|---|---|
| [`csv_vowels`](csv_vowels/) | `make_csv_vowels.py` | `payloadscan` | consonant fragments copied verbatim into a valid CSV |
| [`json_text`](json_text/) | `make_json_text.py` | `payloadscan` | input line fragments appear inside a valid JSON envelope |
| [`svg_text`](svg_text/) | `make_svg_text.py` | `payloadscan` | input text embedded after a fixed SVG preamble |
| [`ppm_from_bytes`](ppm_from_bytes/) | `make_ppm_from_bytes.py` | `payloadscan`, `offsetstats` | bytes copied verbatim after a stable ASCII header |
| [`bmp_from_bytes`](bmp_from_bytes/) | `make_bmp_from_bytes.py` | `layoutcheck`, `offsetstats` | fixed BMP header validates; payload is *transformed*, not copied |
| [`wav_from_bytes`](wav_from_bytes/) | `make_wav_from_bytes.py` | `layoutcheck`, `payloadscan` | canonical 44-byte WAV header; samples copied verbatim |
| [`lenpref`](lenpref/) | `make_lenpref.py` | `layoutcheck`, `fieldscan`, `payloadscan` | length field tracks payload size; payload after an 8-byte header |
| [`offset_table`](offset_table/) | `make_offset_table.py` | `layoutcheck`, `fieldscan`, `payloadscan` | `OTBL` header + offset/length table; record bytes verbatim |
| [`checksum`](checksum/) | `make_checksum.py` | `layoutcheck`, `maskdiff` | masking the checksum trailer isolates the real content diff |
| [`rle`](rle/) | `make_rle.py` | `layoutcheck`, `fieldscan` | repetitive input compresses to a few runs; `original_length` tracks input size |

Several binary workflows also export a `layout-overlay-v1` JSON document with
`layoutcheck --overlay-out` and validate it with the package validator, the same
format the sibling **multihex** viewer loads.
