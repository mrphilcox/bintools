# TODO

Outstanding follow-ups from the size/layout assumption audit
(`/tmp/bintools-size-assumption-audit.md`, 2026-06-08).

Audit result: no category-A tool-logic bugs were found. The implementation is
generally byte-oriented and width-agnostic where it matters. Remaining work is
test coverage and documentation/example bias cleanup so future changes do not
slide back toward one prior synthetic layout.



## Medium Priority

- [ ] **F2 - add non-u32 scalar fixtures.** Current full-layout and fieldscan
  fixtures vary magic length, but scalar fields are still mostly u32. Add
  positive coverage so width 4 is not the only exercised scalar path:
  - `tests/test_layoutcheck.py::test_scalar_fields_support_u8_u16_u64` using a
    compact header such as `{u8 version, u16 count, u64 size}`; assert parsed
    values and end-at-EOF.
  - One additional signed scalar beyond the existing `i8` coverage.
  - `tests/test_fieldscan.py::test_u16_count_field_detected` with a manifest
    expected value and a width-2 `expected:count` candidate.
  - `tests/test_fieldscan.py::test_u64_size_field_detected` with a positive
    width-8 detection path.

- [ ] **F3 - parametrize padding/alignment coverage.** `layoutcheck` supports
  arbitrary positive `align`, but tests mainly exercise `align: 4`. Add a
  parametrized padding test over `align in {1, 2, 8}` plus explicit-length
  padding, with the cursor at a non-multiple offset; assert computed pad length
  and mismatch offset.

## Low Priority


- [ ] **F4 - add big-endian derived-length coverage.** Bare big-endian scalars
  are covered, but length-prefix and repeat fixtures are little-endian. Add:
  - a `"endian": "big"` length-prefixed payload test;
  - a big-endian count-driven repeat test proving `length_from` and
    `count_from` are endian-correct end to end.

- [ ] **F5 - add unaligned payload-offset coverage.** Existing fixtures place
  bodies at 4-aligned offsets such as 4 or 16. Add a layoutcheck case whose
  payload or records start at an unaligned offset, for example a 3-byte magic
  followed by a `u16` length at offset 3 and payload at offset 5.

- [ ] **F8-related example balance - add one contrasting binary generator or
  prompt.** Existing concrete generator fixtures such as `LPF1` and `OTBL` are
  acceptable, but many use 4-byte magic and u32 fields. Add or revise one
  generator prompt/example to use a 1- or 2-byte magic with a `u8`/`u16` length
  or count, or explicitly document that each generator is one arbitrary fixture.

- [ ] **Tiny-payload `payloadscan` note/test (optional).** `payloadscan` has a
  configurable `--min-run` default of 4 to suppress coincidental matches. Add a
  docs note or test showing `--min-run 1` or `--min-run 2` when investigating
  tiny copied headers or payloads.

## Suggested Test Names

- `tests/test_layoutcheck.py::test_scalar_fields_support_u8_u16_u64`
- `tests/test_layoutcheck.py::test_count_driven_repeat_big_endian`
- `tests/test_layoutcheck.py::test_length_prefixed_payload_big_endian`
- `tests/test_layoutcheck.py::test_padding_alignment_parametrized`
- `tests/test_layoutcheck.py::test_payload_at_unaligned_offset`
- `tests/test_fieldscan.py::test_u16_count_field_detected`
- `tests/test_fieldscan.py::test_u64_size_field_detected`
- `tests/test_maskdiff.py::test_one_byte_flag_mask`
- `tests/test_maskdiff.py::test_two_byte_unaligned_counter_mask`
- `tests/test_maskdiff.py::test_eight_byte_timestamp_mask`
- `tests/test_offsetstats.py::test_range_summary_tracks_one_byte_magic`
- `tests/test_offsetstats.py::test_range_summary_tracks_five_byte_magic_without_u32_tail`
- `tests/test_payloadscan.py::test_min_run_can_find_two_byte_payload_when_requested`

## Safe / Intentional Findings

- `fieldscan` intentionally supports widths `1,2,4,8`, both endiannesses, and
  signed/unsigned scans through user-configurable CLI options.
- `layoutcheck` intentionally maps scalar type names (`u8`, `u16`, `u32`,
  `u64`, signed variants) to their byte sizes; this is the feature contract,
  not a hidden format assumption.
- `layoutcheck` derives `bytes` length from explicit `length`, `length_from`,
  or the byte count of `value_hex`; magic length is not hard-coded.
- `bindiffmap`, `bindelta`, `mapranges`, `maskdiff`, and `offsetstats` operate
  on bytes, ranges, maps, or diffs rather than parsed format fields.
- BMP/WAV constants in example generators are inherent to those concrete file
  formats, not toolkit-wide assumptions.

## Verification Baseline

- Audit baseline: `python3 -m pytest` -> 227 passed.
- Audit baseline: `ruff check .` -> clean.
- No tool behavior changes are required for the outstanding items above.
