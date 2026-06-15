# TODO

Outstanding follow-ups for `bintools`. Most open items come from the size/layout
assumption audit (`/tmp/bintools-size-assumption-audit.md`, 2026-06-08), which
found **no category-A tool-logic bugs** — the implementation is byte-oriented and
width-agnostic where it matters. The remaining work is test-coverage and
example/doc bias cleanup so future changes do not slide back toward one prior
synthetic layout. Items are grouped by horizon: **Current focus → Near-term →
Medium-term → Someday → Done or superseded**.

## Current focus

_(Nothing in flight. The items below are ready to pick up.)_

## Near-term

- [ ] **F2 — add non-`u32` scalar fixtures.** Current full-layout and fieldscan
  fixtures vary magic length, but scalar fields are still mostly `u32`. Add
  positive coverage so width 4 is not the only exercised scalar path:
  - `tests/test_layoutcheck.py::test_scalar_fields_support_u8_u16_u64` using a
    compact header such as `{u8 version, u16 count, u64 size}`; assert parsed
    values and end-at-EOF.
  - one additional signed scalar beyond the existing `i8` coverage.
  - `tests/test_fieldscan.py::test_u16_count_field_detected` with a manifest
    expected value and a width-2 `expected:count` candidate.
  - `tests/test_fieldscan.py::test_u64_size_field_detected` with a positive
    width-8 detection path.
- [ ] **F3 — parametrize padding/alignment coverage.** `layoutcheck` supports
  arbitrary positive `align`, but tests mainly exercise `align: 4`. Add a
  parametrized padding test over `align in {1, 2, 8}` plus explicit-length
  padding, with the cursor at a non-multiple offset; assert computed pad length
  and mismatch offset.

## Medium-term

- [ ] **F4 — add big-endian derived-length coverage.** Bare big-endian scalars
  are covered, but length-prefix and repeat fixtures are little-endian. Add a
  `"endian": "big"` length-prefixed payload test, and a big-endian count-driven
  repeat test proving `length_from`/`count_from` are endian-correct end to end.
- [ ] **F5 — add unaligned payload-offset coverage.** Existing fixtures place
  bodies at 4-aligned offsets such as 4 or 16. Add a layoutcheck case whose
  payload or records start at an unaligned offset (e.g. a 3-byte magic, a `u16`
  length at offset 3, payload at offset 5).
- [ ] **F8 — balance example generators.** Concrete generator fixtures such as
  `LPF1` and `OTBL` are acceptable, but many use a 4-byte magic and `u32` fields.
  Add or revise one generator/prompt to use a 1- or 2-byte magic with a
  `u8`/`u16` length or count. _(Partly addressed 2026-06-10: `examples/generators/README.md`
  now lists the generators as arbitrary fixtures, and the workflow docs use the
  non-canonical `make_odd_corpus` fixture — 3-byte magic, `u16be` count, unaligned
  `u32`. A code-side small-magic generator is still open.)_
- [ ] **Tiny-payload `payloadscan` note/test (optional).** `payloadscan`'s
  `--min-run` defaults to 4 to suppress coincidental matches. Add a docs note or
  test showing `--min-run 1`/`2` when investigating tiny copied headers/payloads.

Suggested test names for the above (one place to grep when picking these up):
`test_scalar_fields_support_u8_u16_u64`, `test_count_driven_repeat_big_endian`,
`test_length_prefixed_payload_big_endian`, `test_padding_alignment_parametrized`,
`test_payload_at_unaligned_offset`, `test_u16_count_field_detected`,
`test_u64_size_field_detected`, `test_one_byte_flag_mask`,
`test_two_byte_unaligned_counter_mask`, `test_eight_byte_timestamp_mask`,
`test_range_summary_tracks_one_byte_magic`,
`test_range_summary_tracks_five_byte_magic_without_u32_tail`,
`test_min_run_can_find_two_byte_payload_when_requested`.

## Someday

- [ ] **Future tools** (sketched, not scheduled — see `TOOLS.md` "Planned"):
  `scalarmap`, `fieldprobe`, `structscan`, `hexsummary`/`bytehist`, and the
  overlay-oriented `layoutdump`/`layoutxdiff` hinted in
  `docs/layout-overlay-v1.md`. Keep bintools a toolkit of focused utilities, not
  a framework.
- [ ] **Signed-integer overlay types.** `layout-overlay-v1` exports unsigned/raw
  types only; signed fields are exported conservatively today. A future revision
  could add `i8`/`i16`/`i32`/`i64`. This is a **shared-schema change** — coordinate
  with multihex (the consumer) and keep both copies of `layout_overlay_v1.py`
  byte-identical; decide v1-extension vs. v2 bump.

## Done or superseded

- [x] Size/layout assumption audit (2026-06-08): no category-A tool-logic bugs;
      width-agnostic behavior confirmed. The open items above are the follow-ups.
- [x] User-facing documentation pass (2026-06-10): added `docs/workflows/`
      (unknown-format walkthrough, comparing related files, validating layouts,
      generating overlays) with real captured output; reframed `TOOLS.md` around
      the question each tool answers; added a runnable first-workflow + Workflows
      links to `README.md`; fixed the stale `examples/generators/README.md`.
- [x] **layoutcheck `--csv -` now means stdout** (2026-06-15), matching
      `--json -` and `--overlay-out -`. Updated `--csv` help text,
      `docs/workflows/validating-layouts.md`, and `TOOLS.md`, and added
      `test_csv_output_stdout`.
- [x] **Opt-in coverage measurement lane** (2026-06-15): added a `coverage`
      lane (`scripts/coverage/run_coverage.sh`) to the validation wrapper, with
      branch coverage and a `fail_under = 88` floor configured in
      `pyproject.toml`. Coverage stays out of the default `pytest` invocation
      and out of the runtime dependencies. Baseline measured at 85.16% combined
      line+branch; gap-filling tests for `layoutcheck`, `bindelta`, and
      `offsetstats` raised it to 88.73%. A 90%+ line stretch target remains
      (the per-fixture width/endian items above are the natural next step).
- [x] **Opt-in stress lane** (2026-06-15): added `tests/stress/` and
      `scripts/stress/run_all.sh`, registered a `stress` pytest marker, and
      deselected it from the default and coverage runs via
      `addopts = "-m 'not stress'"`. The lane exercises the super-linear tools
      at scale (payloadscan, bindelta align, offsetstats, bindiffmap; plus
      fieldscan, layoutcheck, and light smoke for the cheap tools) and asserts
      survival, scale-relative time/memory budgets, and determinism rather than
      golden output. Scale is env-driven (`BINTOOLS_STRESS_TIER=ci|local` plus
      `BINTOOLS_STRESS_L/_N/_P/_ALIGN`), with hard caps so it cannot fill a
      disk; corpora are generated deterministically via `genbytes` into temp
      dirs. Run it with `scripts/stress/run_all.sh` or the wrapper's
      `--include-stress`. Scope boundary: this lane is survival/resource bounds
      under scale only -- complexity-class regression guards live in the separate
      performance lane below, and malformed-input fuzzing/mutation testing
      remains a separate, open lane.
- [x] **Opt-in performance lane** (2026-06-15): added `tests/performance/` and
      `scripts/performance/run_all.sh`, registered a `performance` pytest marker,
      and deselected it from the default and coverage runs by extending the
      stress exclusion to `addopts = "-m 'not stress and not performance'"`. The
      lane guards the high-cost-dimension tools (bindelta align, bindiffmap,
      offsetstats, fieldscan, payloadscan) against complexity-class regressions:
      each test measures a tool at a base and a ~10x-larger input and asserts the
      runtime ratio did not jump a class (linear tools use a `size_ratio` budget;
      bindelta's inherently near-quadratic difflib path uses a `size_ratio**2`
      budget), backed by a uniform 120s hang ceiling. There are no absolute
      wall-clock assertions. Measurement is in-process best-of-N via
      `time.perf_counter` (stdlib only; no third-party perf dependency). Scale is
      env-driven (`BINTOOLS_PERF_SCALE=small|large`) with hard caps; corpora are
      generated deterministically via `genbytes` into temp dirs. The runner warns
      if `COVERAGE_PROCESS_START` is set, since coverage instrumentation distorts
      timings. Run it with `scripts/performance/run_all.sh` or the wrapper's
      `--include-performance`. The other four tools are deliberately skipped:
      `mapranges`/`maskdiff` are linear single passes, `layoutcheck`'s cost is the
      user's layout structure not input size, and `genbytes` is the I/O-bound
      fixture generator.

## Safe / intentional findings (reference)

- `fieldscan` intentionally supports widths `1,2,4,8`, both endiannesses, and
  signed/unsigned scans through user-configurable CLI options.
- `layoutcheck` intentionally maps scalar type names (`u8`, `u16`, `u32`, `u64`,
  signed variants) to their byte sizes; this is the feature contract, not a
  hidden format assumption. It derives `bytes` length from explicit `length`,
  `length_from`, or the byte count of `value_hex`; magic length is not hard-coded.
- `bindiffmap`, `bindelta`, `mapranges`, `maskdiff`, and `offsetstats` operate on
  bytes, ranges, maps, or diffs rather than parsed format fields.
- BMP/WAV/PPM constants in example generators are inherent to those concrete file
  formats, not toolkit-wide assumptions.

## Verification baseline

- Run `python3 -m pytest` and `ruff check .` before committing; both should pass
  clean.  None of the outstanding items above require tool behavior changes.
- To check coverage, run `python3 -m coverage run -m pytest && python3 -m
  coverage report` (requires the `[dev]` extra); the run fails if coverage drops
  below the configured `fail_under` floor.
- The opt-in stress lane is excluded from the two commands above by the `stress`
  marker. Run it explicitly with `scripts/stress/run_all.sh` (CI-default tier)
  or `BINTOOLS_STRESS_TIER=local scripts/stress/run_all.sh` for a heavier soak.
- The opt-in performance lane is likewise excluded by the `performance` marker.
  Run it explicitly with `scripts/performance/run_all.sh` (small tier) or
  `BINTOOLS_PERF_SCALE=large scripts/performance/run_all.sh` for a heavier soak.
