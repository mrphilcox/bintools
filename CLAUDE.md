# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```sh
# Install with dev dependencies (pytest + ruff)
python3 -m pip install -e .[dev]

# Run all tests
python3 -m pytest

# Run a single test
python3 -m pytest tests/test_bindiffmap.py::test_function_name

# Lint
ruff check .

# Run tools from a checkout without installing
PYTHONPATH=src python3 -m bintools.genbytes --help
PYTHONPATH=src python3 -m bintools.bindiffmap --help
PYTHONPATH=src python3 -m bintools.mapranges --help
PYTHONPATH=src python3 -m bintools.bindelta --help
```

## Architecture

Four independent CLI tools installed via `pyproject.toml` `[project.scripts]`, each living in `src/bintools/<tool>.py` with a `main(argv=None)` entrypoint so tests can call them directly.

**Analysis pipeline order:**

1. `genbytes` — generates deterministic binary inputs and a `manifest.csv` corpus. Never runs the target; a separate runner executes the target per manifest row and writes outputs.
2. `bindiffmap` — ingests many output files and emits raw byte "map" files encoding stability per offset (`eq`, `values`, `zero`, `and`, `or`, `fixed` modes). Supports `--accumulate` for incremental batch processing.
3. `mapranges` — reads a map file and collapses it into labeled contiguous spans (STABLE/VARIABLE/PARTIAL). `--ref` adds hex/ASCII content to invariant spans.
4. `bindelta` — compares one base binary against one or more comparison files. Auto-selects fixed-offset or alignment-aware diff based on file length equality.

Map files are raw binary: `0xff` = signal (stable/zero/set), `0x00` = no signal. A `values` map is ambiguous: `0x00` means either "variable" or "stable and genuinely zero" — always pair it with `eq` or `zero` map.

## Coding Conventions

- Python 3.10+, stdlib only (no runtime third-party dependencies).
- Each tool module is self-contained with `argparse` CLI and `main(argv=None)`.
- Test functions use descriptive names like `test_apply_mask_zeroes_offsets_beyond_mask_length`. Use `tmp_path` for file I/O. Prefer exact byte assertions so behavioral changes are visible.
- When changing a tool's CLI or output format, update `README.md`, `TOOLS.md`, tests, and `pyproject.toml` together.
- Files under `prompts/` and `examples/generators/` are assets/fixtures, not installed package commands.
- Commits use short imperative subjects and include a signed-off trailer (`git commit -s`).
- Do not commit virtual environments, generated binary corpora, or cache directories.