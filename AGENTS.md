# Repository Guidelines

## Project Structure & Module Organization

This is a small Python package for binary format analysis tools. Source code
lives in `src/bintools/`: `bindiffmap.py` builds byte/bit stability maps, and
`mapranges.py` summarizes maps into labeled spans. Tests live in `tests/` and
mirror the tool modules with files such as `test_bindiffmap.py`. User-facing
usage notes are in `TOOLS.md`; longer planning notes are in
`binary_format_toolkit_roadmap.md`.

## Build, Test, and Development Commands

- `python3 -m pip install -e .[dev]`: install the package locally with pytest
  and Ruff.
- `PYTHONPATH=src python3 -m bintools.bindiffmap --help`: run `bindiffmap`
  from a checkout without installing.
- `PYTHONPATH=src python3 -m bintools.mapranges --help`: run `mapranges`
  from a checkout without installing.
- `python3 -m pytest`: run the test suite using the `pyproject.toml` pytest
  configuration.
- `ruff check .`: lint source and tests.

## Coding Style & Naming Conventions

Use Python 3.10+ and standard-library dependencies unless a new dependency is
clearly justified. Follow the existing module style: four-space indentation,
small functions, explicit argument names, and straightforward CLI parsing with
`argparse`. Name test functions descriptively, for example
`test_apply_mask_zeroes_offsets_beyond_mask_length`. Keep command-line tool
entrypoints as `main(argv=None)` so tests can call them directly.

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
behavior, update `TOOLS.md`, tests, and package metadata together.
