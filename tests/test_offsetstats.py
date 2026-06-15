# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
import csv
import json
import struct

import pytest

from bintools import offsetstats


# ---------------------------------------------------------------------------
# Synthetic corpus (from the offsetstats spec)
#
#   0x00  char[4]  "TEST"        magic, constant printable
#   0x04  u32le    counter       small integer, varies per file
#   0x08  u32      zero          constant 0 (reserved/padding)
#   0x0c  char[4]  payload tail  printable but varies per file
# ---------------------------------------------------------------------------

def build_file(counter, tail):
    assert len(tail) == 4
    return b"TEST" + struct.pack("<I", counter) + struct.pack("<I", 0) + tail


def make_corpus(tmp_path, specs=None):
    if specs is None:
        specs = [(1, b"abcd"), (2, b"abce"), (3, b"abcf")]
    paths = []
    for i, (counter, tail) in enumerate(specs):
        path = tmp_path / ("sample_%d.bin" % i)
        path.write_bytes(build_file(counter, tail))
        paths.append(str(path))
    return paths


def run_json(tmp_path, argv_extra):
    """Run main() writing JSON, return the parsed payload dict."""
    out = tmp_path / "stats.json"
    argv = list(argv_extra) + ["--no-text", "--json", str(out)]
    offsetstats.main(argv)
    return json.loads(out.read_text())


def offset(payload, off):
    for o in payload["offsets"]:
        if o["offset"] == off:
            return o
    raise AssertionError("offset 0x%02x not in payload" % off)


# ---------------------------------------------------------------------------
# Unit tests for small helpers
# ---------------------------------------------------------------------------

def test_compute_entropy_zero_for_constant_column():
    from collections import Counter
    assert offsetstats.compute_entropy(Counter([5, 5, 5, 5]), 4) == 0.0
    assert offsetstats.compute_entropy(Counter(), 0) == 0.0


def test_compute_entropy_approaches_eight_for_uniform_bytes():
    from collections import Counter
    counts = Counter(range(256))
    assert offsetstats.compute_entropy(counts, 256) == pytest.approx(8.0)


def test_classify_offset_labels_constant_zero_as_stable_zero():
    s = offsetstats.compute_offset_stats(0, [0, 0, 0, 0], 4)
    offsetstats.classify_offset(s)
    assert s.classification == "stable_zero"


def test_classify_offset_labels_constant_nonzero_as_stable():
    s = offsetstats.compute_offset_stats(0, [0x4D, 0x4D, 0x4D], 3)
    offsetstats.classify_offset(s)
    assert s.classification == "stable"


def test_classify_offset_marks_absent_when_no_values_present():
    s = offsetstats.compute_offset_stats(0, [], 4)
    offsetstats.classify_offset(s)
    assert s.classification == "absent"


@pytest.mark.parametrize(("values", "expected", "note_substr"), [
    # >95% zero but not constant -> padding-like
    ([0] * 20 + [5], "mostly_zero", "padding-like"),
    # dominant non-zero, non-printable value -> mostly_stable
    ([0x80] * 20 + [0x81], "mostly_stable", "dominant value 0x80"),
    # low entropy, small magnitude -> small integer-like
    ([1] * 8 + [2, 3], "low_variance", "small integer-like"),
    # low entropy, large non-printable values -> few distinct values
    ([0x80] * 8 + [0x90, 0xA0], "low_variance", "few distinct values"),
])
def test_classify_offset_secondary_labels(values, expected, note_substr):
    s = offsetstats.compute_offset_stats(0, values, len(values))
    offsetstats.classify_offset(s)
    assert s.classification == expected
    assert note_substr in s.notes


def test_classify_offset_printable_hint_below_mostly_cutoff():
    # 80% printable (>= PRINTABLE_HINT, < MOSTLY_RATIO), moderate entropy.
    values = [0x41, 0x42, 0x43, 0x44] * 4 + [0x01] * 4
    s = offsetstats.compute_offset_stats(0, values, len(values))
    offsetstats.classify_offset(s)
    assert s.classification == "printable"
    assert "often printable" in s.notes


def test_classify_offset_fallback_uses_unique_count():
    # Non-printable, mid entropy, unique below the high-variance ratio: the final
    # else picks low/high variance purely on the distinct-value count.
    few = offsetstats.compute_offset_stats(0, [0x80, 0x81, 0x82, 0x83] * 4, 16)
    offsetstats.classify_offset(few)
    assert few.classification == "low_variance"

    many = offsetstats.compute_offset_stats(0, [0x80, 0x81, 0x82, 0x83, 0x84] * 4, 20)
    offsetstats.classify_offset(many)
    assert many.classification == "high_variance"


@pytest.mark.parametrize(("values", "range_key", "expected"), [
    ([0, 0, 0], "stability", "stable"),
    ([1, 2, 3], "stability", "variable"),
    ([0, 0, 0], "zero", "zero"),
    ([0x41, 0x42, 0x43], "zero", "nonzero"),
    ([0x41, 0x42, 0x43, 0x44], "printable", "printable"),
    ([0x80, 0x81, 0x82, 0x83], "printable", "nonprintable"),
])
def test_range_key_groups_offsets_by_facet(values, range_key, expected):
    s = offsetstats.compute_offset_stats(0, values, len(values))
    offsetstats.classify_offset(s)
    assert offsetstats._range_key(s, range_key) == expected


# ---------------------------------------------------------------------------
# CLI guard rails
# ---------------------------------------------------------------------------

def test_main_requires_input_files():
    with pytest.raises(SystemExit) as exc:
        offsetstats.main([])
    assert exc.value.code == 2


def test_missing_file_exits_two(tmp_path):
    with pytest.raises(SystemExit) as exc:
        offsetstats.main([str(tmp_path / "nope.bin")])
    assert exc.value.code == 2


# ---------------------------------------------------------------------------
# Required behavioral cases
# ---------------------------------------------------------------------------

def test_stable_magic_bytes_classified_stable(tmp_path):
    paths = make_corpus(tmp_path)
    payload = run_json(tmp_path, paths)
    for off in range(0, 4):
        o = offset(payload, off)
        assert o["classification"] == "stable"
        assert o["unique_count"] == 1
    # The magic decodes as printable "TEST".
    assert offset(payload, 0)["most_common_value"] == ord("T")
    assert offset(payload, 0)["printable_ratio"] == 1.0


def test_stable_zero_bytes_classified_stable_zero(tmp_path):
    paths = make_corpus(tmp_path)
    payload = run_json(tmp_path, paths)
    for off in range(0x08, 0x0c):
        o = offset(payload, off)
        assert o["classification"] == "stable_zero"
        assert o["zero_ratio"] == 1.0


def test_variable_payload_has_higher_unique_and_entropy(tmp_path):
    paths = make_corpus(tmp_path)
    payload = run_json(tmp_path, paths)
    counter = offset(payload, 0x04)         # varies 1,2,3
    magic = offset(payload, 0x00)           # constant
    assert counter["unique_count"] > magic["unique_count"]
    assert counter["entropy"] > magic["entropy"]
    # The last payload byte varies (d/e/f).
    tail = offset(payload, 0x0f)
    assert tail["unique_count"] == 3


def test_printable_payload_has_high_printable_ratio(tmp_path):
    paths = make_corpus(tmp_path)
    payload = run_json(tmp_path, paths)
    for off in range(0x0c, 0x10):
        assert offset(payload, off)["printable_ratio"] == 1.0


def test_variable_length_files_common_mode(tmp_path):
    # A short file truncates the common-mode analysis window.
    paths = make_corpus(tmp_path)
    short = tmp_path / "short.bin"
    short.write_bytes(b"TEST\x09")          # only 5 bytes
    payload = run_json(tmp_path, paths + [str(short)] + ["--mode", "common"])
    # common mode stops at the shortest length (5), so only 0x00..0x04 appear.
    offsets = [o["offset"] for o in payload["offsets"]]
    assert offsets == [0, 1, 2, 3, 4]
    # Every analyzed offset is present in all 4 files.
    for o in payload["offsets"]:
        assert o["present_count"] == 4
        assert o["missing_count"] == 0


def test_variable_length_files_union_mode_counts_missing(tmp_path):
    paths = make_corpus(tmp_path)        # 3 files, 16 bytes each
    short = tmp_path / "short.bin"
    short.write_bytes(b"TEST\x09")       # 4th file, 5 bytes
    payload = run_json(tmp_path, ["--mode", "union"] + paths + [str(short)])
    # union mode reaches the longest file (16 bytes).
    assert offset(payload, 0x0f)["offset"] == 0x0f
    # Past the short file's end, it is counted as missing.
    tail = offset(payload, 0x0c)
    assert tail["present_count"] == 3
    assert tail["missing_count"] == 1
    assert tail["total_files"] == 4
    assert "missing in 1/4 files" in tail["notes"]


def test_empty_files_do_not_crash(tmp_path):
    empty = tmp_path / "empty.bin"
    empty.write_bytes(b"")
    payload = run_json(tmp_path, [str(empty)])
    assert payload["offsets"] == []
    assert payload["summary"]["file_count"] == 1


def test_all_empty_files_do_not_crash(tmp_path):
    paths = []
    for i in range(3):
        p = tmp_path / ("e%d.bin" % i)
        p.write_bytes(b"")
        paths.append(str(p))
    payload = run_json(tmp_path, paths)
    assert payload["offsets"] == []


def test_csv_output_has_expected_columns(tmp_path):
    paths = make_corpus(tmp_path)
    out = tmp_path / "stats.csv"
    offsetstats.main(["--no-text", "--csv", str(out)] + paths)
    with open(out, newline="") as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == offsetstats.CSV_FIELDS
        rows = list(reader)
    assert len(rows) == 16
    assert rows[0]["offset_hex"] == "0x0000"
    assert rows[0]["most_common_value_hex"] == "0x54"


def test_json_output_is_parseable_with_summary_offsets_ranges(tmp_path):
    paths = make_corpus(tmp_path)
    payload = run_json(tmp_path, ["--ranges"] + paths)
    assert set(payload) == {"summary", "offsets", "ranges"}
    assert payload["summary"]["mode"] == "common"
    assert payload["offsets"][0]["offset_hex"] == "0x0000"
    assert isinstance(payload["ranges"], list) and payload["ranges"]


def test_range_summary_collapses_adjacent_stable_bytes(tmp_path):
    paths = make_corpus(tmp_path)
    payload = run_json(tmp_path, ["--ranges"] + paths)
    ranges = payload["ranges"]
    # The magic collapses into one stable_printable range previewing "TEST".
    magic = [r for r in ranges if r["start"] == 0 and r["end"] == 4]
    assert magic and magic[0]["classification"] == "stable_printable"
    assert magic[0]["stable_preview_ascii"] == "TEST"
    # The counter's high bytes (0x05..0x07) are also constant zero, so they
    # merge with the zero field into one stable_zero range 0x05..0x0c.
    zero = [r for r in ranges if r["start"] == 0x05 and r["end"] == 0x0c]
    assert zero and zero[0]["classification"] == "stable_zero"


@pytest.mark.parametrize("magic", [b"BM", b"GIF", b"HELLO", b"LONGMAG!"])
def test_range_summary_tracks_non_four_byte_magic_prefix(tmp_path, magic):
    paths = []
    for i, (counter, tail) in enumerate([(1, b"abcd"), (2, b"abce"),
                                         (3, b"abcf")]):
        path = tmp_path / ("sample_%d.bin" % i)
        path.write_bytes(
            magic + struct.pack("<I", counter) + struct.pack("<I", 0) + tail)
        paths.append(str(path))

    payload = run_json(tmp_path, ["--ranges"] + paths)
    ranges = payload["ranges"]
    magic_range = [
        r for r in ranges
        if r["start"] == 0 and r["end"] == len(magic)
    ]
    assert magic_range
    assert magic_range[0]["classification"] == "stable_printable"
    assert magic_range[0]["stable_preview_ascii"] == magic.decode("ascii")

    counter = offset(payload, len(magic))
    first_magic = offset(payload, 0)
    assert counter["unique_count"] > first_magic["unique_count"]


def test_offset_start_and_end_limit_the_window(tmp_path):
    paths = make_corpus(tmp_path)
    payload = run_json(tmp_path, ["--offset-start", "4", "--offset-end", "8"]
                       + paths)
    offsets = [o["offset"] for o in payload["offsets"]]
    assert offsets == [4, 5, 6, 7]
    assert payload["summary"]["offset_start"] == 4
    assert payload["summary"]["offset_end"] == 8


def test_single_file_runs_and_reports_limited_evidence(tmp_path, capsys):
    paths = make_corpus(tmp_path, specs=[(1, b"abcd")])
    offsetstats.main(paths)
    out = capsys.readouterr().out
    assert "single file" in out
    # With one file every offset is trivially stable.
    payload = run_json(tmp_path, paths)
    assert all(o["present_ratio"] == 1.0 for o in payload["offsets"])
    assert offset(payload, 0x04)["classification"].startswith("stable")


def test_duplicate_files_are_all_stable(tmp_path):
    p = tmp_path / "a.bin"
    p.write_bytes(build_file(7, b"wxyz"))
    payload = run_json(tmp_path, [str(p), str(p), str(p)])
    # Identical files -> every offset is stable.
    assert all(o["classification"].startswith("stable") or
               o["unique_count"] == 1 for o in payload["offsets"])


def test_text_output_renders_ranges_and_interesting_offsets(tmp_path, capsys):
    paths = make_corpus(tmp_path)
    offsetstats.main(["--ranges"] + paths)
    out = capsys.readouterr().out
    assert "Files: 3" in out
    assert "Mode: common" in out
    assert "Ranges:" in out
    assert "TEST" in out
    assert "Interesting offsets:" in out
