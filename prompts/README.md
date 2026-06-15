# Prompts

This directory contains reusable prompts for coding agents working with the
`bintools` toolkit for examining, comparing, and experimenting with binary
files and byte streams.

The prompts are repository assets, not Python package modules. They are meant
to help generate deterministic sample target programs and, later, repeatable
analysis or review workflows around toolkit outputs.

## Directories

- `templates/`: shared prompt fragments and common contracts.
- `test-data-generators/`: format-specific prompts for generating simple target
  programs used as examples and validation fixtures.
- `analysis/`: placeholder for prompts that investigate unknown binary formats.
- `review-tools/`: placeholder for prompts that review generated tools,
  examples, or analysis output.

Generated sample target programs should live under `examples/generators/`, not
under `src/bintools/`.

## Generator Contract

Generated validation programs should:

- read input from stdin
- require exactly one output path argument, `argv[1]`
- write generated output only to that path
- keep stdout empty on success
- write diagnostics and usage errors to stderr
- use only the Python standard library
- produce deterministic output

Generated outputs must not include timestamps, randomness, hostnames, usernames,
filesystem paths, locale-dependent formatting, current dates, or other
environment-dependent metadata.
