# Repository Guidelines

## Project Structure & Module Organization

This is a small Python package of **nine** command-line tools for examining,
comparing, and experimenting with binary files and byte streams. Source code
lives in `src/bintools/`, one module per tool with a `main(argv=None)`
entrypoint:

- `genbytes.py` — deterministic inputs / manifested corpora
- `bindiffmap.py` — byte/bit stability maps across many samples
- `mapranges.py` — collapse a map into labeled spans
- `bindelta.py` — compare one base binary against changed binaries
- `fieldscan.py` — candidate scalar fields (counts/lengths/timestamps/offsets)
- `payloadscan.py` — where input bytes appear in output artifacts
- `maskdiff.py` — diff after masking known-noisy ranges
- `offsetstats.py` — per-offset / per-range statistics
- `layoutcheck.py` — validate a hypothesized layout against samples; with
  `--overlay-out` emit a `bintools.layout-overlay` v1 JSON file

Plus support modules `overlay_export.py` (builds the overlay JSON) and
`layout_overlay_v1.py` (the overlay schema validator). Tests live in `tests/` and
mirror the tool modules, with packaging coverage in `test_packaging.py` and
end-to-end shell checks under `scripts/integration/`.

User-facing usage notes are in `README.md` and `TOOLS.md` (the authoritative
per-tool reference); the overlay format is specified in
`docs/layout-overlay-v1.md`. `binary_format_toolkit_roadmap.md` is historical
design notes — `TOOLS.md` (current tools) and `TODO.md` (current backlog) are
authoritative. Agent-facing prompt assets live under `prompts/`. Deterministic
sample target programs live under `examples/generators/`; these examples are
validation fixtures, not installed package commands.

## Relationship to multihex, boundaries, and non-goals

`bintools` is the **evidence producer**: small, composable, scriptable tools that
report directly observed facts (and clearly-labelled candidates) from binary
samples. The sibling `multihex` project is the **visualization layer** (hex/diff
view, TUI/GUI, overlay display). `layoutcheck --overlay-out` is the seam: it
writes a `bintools.layout-overlay` v1 file that multihex *consumes* (loads,
validates, highlights) — multihex never authors or infers overlays.

`src/bintools/layout_overlay_v1.py` and `docs/layout-overlay-v1.md` are shared
with multihex and **must stay byte-identical** to the vendored copy there.

Non-goals: bintools stays a toolkit of focused command-line utilities — not a
full automated reverse-engineering framework, not a GUI, and not a format
database. Keep tools byte-oriented and width-agnostic.

**Do not overfit examples, fixtures, or docs to one binary format.** Binary
formats do not necessarily have a magic field, a fixed header size, 4-byte
alignment, `u32` fields, a fixed payload offset, or fixed endianness. Keep
coverage varied (short non-4-byte magics, unaligned offsets, non-`u32` scalars,
both endiannesses) — see `TODO.md`.

## Build, Test, and Development Commands

- `python3 -m pip install -e .[dev]`: install the package locally with pytest
  and Ruff.
- `PYTHONPATH=src python3 -m bintools.<tool> --help`: run any tool from a checkout
  without installing (`<tool>` is one of the nine above, e.g. `genbytes`,
  `layoutcheck`). Confirm `layoutcheck --help` shows `--overlay-out`.
- `python3 -m pytest`: run the test suite using the `pyproject.toml` pytest
  configuration.
- `ruff check .`: lint source and tests.
- `scripts/integration/run_all.sh`: end-to-end shell checks per tool (not
  collected by pytest).
- `scripts/run-full-test-suite.sh`: runs lint, pytest, and the integration
  suite in one command, with placeholders for not-yet-implemented coverage,
  stress, performance, and mutation layers.

## Coding Style & Naming Conventions

Use Python 3.10+ and standard-library dependencies unless a new dependency is
clearly justified. Follow the existing module style: four-space indentation,
small functions, explicit argument names, and straightforward CLI parsing with
`argparse`. Name test functions descriptively, for example
`test_apply_mask_zeroes_offsets_beyond_mask_length`. Keep command-line tool
entrypoints as `main(argv=None)` so tests can call them directly. Keep prompt
files and example generators separate from installed package modules unless a
change intentionally promotes them into package functionality.

## Testing Guidelines

Tests use pytest. Add focused unit tests for pure functions and use `tmp_path`
for file I/O or accumulator state. Prefer exact byte assertions for map outputs
so behavior changes are visible. Run `python3 -m pytest` and `ruff check .`
before committing.

## Commit & Pull Request Guidelines

Recent history uses short imperative or descriptive commit subjects, such as
`Reorganize Python sources into package layout` and `Add some initial tests`.
Keep commits scoped to one logical change and include a signed-off trailer with
`git commit -s`. Pull requests should describe the behavioral change, mention
tests run, and link any related issue or roadmap item. Include CLI examples
when changing user-facing commands or output.

## Agent-Specific Instructions

Do not commit virtual environments, generated caches, or sample binary outputs.
Leave unrelated worktree changes untouched. When moving tools or changing CLI
behavior, update `README.md`, `TOOLS.md`, tests, and package metadata together.
Do not treat files under `prompts/` or `examples/generators/` as console
scripts unless `pyproject.toml` is updated intentionally.
