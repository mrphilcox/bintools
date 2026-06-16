# bintools integration tests

These integration tests generate small synthetic corpora and run the bintools
CLI tools over them. They are intended to validate toolchain behavior and output
contracts. They are **not** run by pytest by default and do **not** depend on
historical corpora.

> The corpora here are generic and synthetic on purpose. Any earlier
> exercise-specific corpus (e.g. an old `binary-test` sample set) and its magic
> values are intentionally **excluded** -- the tools must be shown to work in
> general, not against one canonical format.

## How they differ from the pytest unit tests

| | pytest unit tests (`tests/test_*.py`) | integration tests (here) |
|---|---|---|
| Runner | `python3 -m pytest` | plain shell scripts |
| Scope | one function / module in isolation | tools run end-to-end over a corpus |
| Data | tiny in-memory fixtures | generated + handcrafted binary corpora |
| Collected by pytest? | yes | no (no `test_` prefix; not imported) |

The scripts assert on real output contracts -- exact maps, CSV headers and
rows, JSON shape, field classifications, candidate types, diagnostics, and exit
codes -- not merely that a command ran.

## Layout

```
tests/integration/
  generators/            # reusable, stdlib-only fixture builders
    make_fmt1_corpus.py  #   generic "FMT1" corpus + layout + manifest + malformed files
    make_odd_corpus.py   #   odd-shaped fixture (3-byte magic, unaligned u32, big-endian u16)
    make_payload_pairs.py#   raw/encoded/repeated/no-match pairs for payloadscan
  expected/              # optional golden references (kept minimal)

scripts/integration/
  lib.sh                 # shared shell helpers (sourced by every script)
  run_all.sh             # deterministic orchestrator + executable preflight
  run_pipeline.sh        # genbytes -> bindiffmap -> mapranges (+ bindelta)
  run_fieldscan.sh
  run_payloadscan.sh
  run_maskdiff.sh
  run_offsetstats.sh
  run_layoutcheck.sh
```

The corpora are deliberately generic. There is no "canonical" format: the FMT1
fixture uses a 4-byte magic and 2-byte record alignment, while the odd fixture
uses a 3-byte magic, an unaligned `u32`, and a big-endian `u16` -- specifically
to stop the tools (and us) from assuming every format is 4-byte/u32/4-aligned.

## Coverage highlights

- The core pipeline checks deterministic `genbytes` corpus output, exact
  `bindiffmap` maps, accumulated maps, `mapranges` labels/content, and
  `bindelta` exit-code behavior.
- Payload scanning covers raw, truncated, split, binary, hex, base64, repeated,
  no-match, manifest, and custom-column flows.
- Layout, field, offset, and mask scripts exercise richer CLI options such as
  dumped fields, decimal CSV offsets, scan windows, range grouping, baseline,
  pairwise, normalize mode, tail masking, CSV row semantics, malformed
  length/count references, and empty/minimal files.

## Running

Run everything:

```sh
scripts/integration/run_all.sh
```

Run a single tool's tests:

```sh
scripts/integration/run_maskdiff.sh
```

`run_all.sh` discovers scripts in deterministic filename order and requires
each discovered `run_*.sh` script to be executable. It stops at the first
failing script by default. To run them all and get a summary regardless:

```sh
CONTINUE_ON_FAIL=1 scripts/integration/run_all.sh
```

The summary distinguishes three outcomes per script -- `ok`, `skip` (its tool
was unavailable), and `FAIL(n)` -- and ends with an `N ok, M skipped, K failed`
tally. A skip never stops the run; only a real failure does.

## Tool availability

Each script resolves its tool either as an installed console script (on `PATH`)
or, failing that, as a module run from the source checkout
(`python3 -m bintools.<tool>` with `PYTHONPATH=src`, set automatically by
`lib.sh`). If neither is available the script prints `SKIP: <tool> is not
installed` and exits 0, so a branch missing a tool degrades cleanly instead of
failing mysteriously. Run under `run_all.sh`, that same skip is reported as a
distinct `skip` in the summary rather than counted as a pass.

## Generated data and debugging

Each script builds its corpus in a fresh `mktemp` directory that is deleted on
exit. To keep it for inspection:

```sh
KEEP_WORK=1 scripts/integration/run_layoutcheck.sh
```

With `KEEP_WORK=1` the script prints its work directory and leaves it in place.
A script that **fails an assertion also retains its work dir** automatically and
prints the path (`-- work dir retained for debugging: ...`), so you can inspect
the corpus that triggered the failure without having to re-run with `KEEP_WORK`.
Nothing is ever written into the repository tree, so generated corpora are never
accidentally committed.

## Adding a fixture or generator

Generators live in `generators/` and are plain stdlib-only scripts that take an
output directory and write fixtures into it:

1. Add `generators/make_<thing>.py` with a `main(argv)` that reads
   `argv[0]` as `OUTPUT_DIR`, `mkdir`s it, and writes `.bin` files (plus any
   `manifest.csv` / `layout.json` a script needs).
2. Keep it **generic and varied** -- do not hard-code a single canonical shape.
   The existing pair (`make_fmt1_corpus.py` is conventional; `make_odd_corpus.py`
   is deliberately a 3-byte magic, unaligned `u32`, big-endian `u16`) exists so
   the tools are exercised against more than one layout. New fixtures should add
   variety (different widths, endianness, alignment, or sizes), not re-assert the
   FMT1 shape.
3. From a script, build it with the `gen` helper: `gen make_<thing>.py "$DIR"`.

## Adding a new tool script

1. Add `scripts/integration/run_<tool>.sh`, starting from an existing one.
2. `source lib.sh`, call `require_tool_or_skip <tool>` and
   `TOOL="$(tool_cmd <tool>)"`.
3. `setup_workdir`, build a corpus (reuse a generator or add one under
   `generators/`), run the tool, and assert on its outputs with the `assert_*`
   (`assert_eq`, `assert_json_valid`, `assert_contains`, `assert_csv_has_column`,
   ...), `json_check`, and `csv_check` helpers.
4. End with `finish`. `run_all.sh` discovers `run_*.sh` automatically.

## Continuous integration

GitHub Actions runs these integration checks on pull requests and pushes to
`main` after installing the package and development dependencies from a clean
checkout. The automatic CI path runs:

```sh
python3 -m pip install -e .[dev]
python3 -m pytest
ruff check .
scripts/integration/run_all.sh
```

The full CI workflow runs pytest through the coverage script, so the command
sequence in the workflow is `ruff check .`, `scripts/coverage/run_coverage.sh`,
and `scripts/integration/run_all.sh`. Stress checks are separate manual and
scheduled workflow runs, and performance checks are manual only.
