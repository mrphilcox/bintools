# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
import csv
import json
import struct

import pytest

from bintools import maskdiff


# ---------------------------------------------------------------------------
# Synthetic record helper
#
#   0x00  char[4]  "TEST"
#   0x04  u32le    count
#   0x08  u32le    timestamp   (the noisy field)
#   0x0c  char[4]  "RSVD"
#   0x10  u8[]     payload
# ---------------------------------------------------------------------------

def build_record(count, ts, payload=b"payload"):
    return (b"TEST" + struct.pack("<I", count) + struct.pack("<I", ts)
            + b"RSVD" + payload)


def write(tmp_path, name, data):
    path = tmp_path / name
    path.write_bytes(data)
    return str(path)


def run_json(tmp_path, argv):
    out = tmp_path / "result.json"
    maskdiff.main(list(argv) + ["--no-text", "--json", str(out)])
    return json.loads(out.read_text())


# ---------------------------------------------------------------------------
# Unit tests: range + mask parsing
# ---------------------------------------------------------------------------

def test_parse_range_supports_all_three_forms():
    assert maskdiff.parse_range("8:12") == (8, 12)
    assert maskdiff.parse_range("32:+16") == (32, 48)
    assert maskdiff.parse_range("0x08") == (8, 9)


def test_parse_range_accepts_hex_and_decimal():
    assert maskdiff.parse_range("0x08:0x0c") == (8, 12)
    assert maskdiff.parse_range("0x20:+4") == (32, 36)
    assert maskdiff.parse_range("100:120") == (100, 120)


@pytest.mark.parametrize("spec", ["", "8:", ":8", "10:5", "5:+-3", "0x0g",
                                  "-1", "abc"])
def test_parse_range_rejects_malformed(spec):
    with pytest.raises(SystemExit) as exc:
        maskdiff.parse_range(spec)
    assert exc.value.code == 2


def test_merge_masks_coalesces_overlapping_and_adjacent():
    masks = [maskdiff.Mask(0, 4), maskdiff.Mask(2, 6),   # overlap -> 0:6
             maskdiff.Mask(6, 8),                         # adjacent -> 0:8
             maskdiff.Mask(20, 24)]                        # separate
    assert maskdiff.merge_masks(masks) == [(0, 8), (20, 24)]


def test_merge_masks_drops_zero_length():
    assert maskdiff.merge_masks([maskdiff.Mask(4, 4)]) == []


# ---------------------------------------------------------------------------
# Mask file loading
# ---------------------------------------------------------------------------

def test_load_mask_file_handles_comments_blanks_and_labels(tmp_path):
    path = tmp_path / "masks.txt"
    path.write_text(
        "# timestamp\n"
        "0x08:0x0c timestamp\n"
        "\n"
        "0x20:+4 checksum_candidate\n"
        "0x2f noisy_flag\n"
    )
    masks = maskdiff.load_mask_file(str(path))
    assert [(m.start, m.end, m.label) for m in masks] == [
        (8, 12, "timestamp"),
        (32, 36, "checksum_candidate"),
        (47, 48, "noisy_flag"),
    ]


def test_load_mask_file_rejects_malformed_line(tmp_path):
    path = tmp_path / "masks.txt"
    path.write_text("0x08:0x0c ok\nthis is not a range\n")
    with pytest.raises(SystemExit) as exc:
        maskdiff.load_mask_file(str(path))
    assert exc.value.code == 2


# ---------------------------------------------------------------------------
# Core comparison behavior
# ---------------------------------------------------------------------------

def test_identical_files_equal_without_masks(tmp_path):
    a = write(tmp_path, "a.bin", build_record(1, 1000))
    b = write(tmp_path, "b.bin", build_record(1, 1000))
    [cmp] = run_json(tmp_path, [a, b])["comparisons"]
    assert cmp["equal_after_mask"] is True
    assert cmp["unmasked_diff_count"] == 0
    assert cmp["masked_diff_count"] == 0


def test_difference_only_inside_mask_is_equal(tmp_path):
    # Timestamps chosen so all four little-endian bytes differ.
    a = write(tmp_path, "a.bin", build_record(1, 0x01020304))
    b = write(tmp_path, "b.bin", build_record(1, 0x05060708))
    data = run_json(tmp_path, [a, b, "--mask", "0x08:+4"])
    [cmp] = data["comparisons"]
    assert cmp["equal_after_mask"] is True
    assert cmp["masked_diff_count"] == 4
    assert cmp["unmasked_diff_count"] == 0


@pytest.mark.parametrize("magic", [b"BM", b"GIF", b"HELLO", b"LONGMAG!"])
def test_timestamp_mask_offset_follows_non_four_byte_magic_prefix(
        tmp_path, magic):
    def record(ts):
        return (magic + struct.pack("<I", 1) + struct.pack("<I", ts)
                + b"RSVD" + b"payload")

    a = write(tmp_path, "a.bin", record(0x01020304))
    b = write(tmp_path, "b.bin", record(0x05060708))
    timestamp_offset = len(magic) + 4
    data = run_json(tmp_path, [
        a, b, "--mask", "%d:+4" % timestamp_offset])
    [cmp] = data["comparisons"]
    assert cmp["equal_after_mask"] is True
    assert cmp["masked_diff_count"] == 4
    assert cmp["unmasked_diff_count"] == 0


def test_difference_outside_mask_is_different(tmp_path):
    a = write(tmp_path, "a.bin", build_record(1, 1000, b"abcd"))
    b = write(tmp_path, "b.bin", build_record(1, 2000, b"abce"))
    data = run_json(tmp_path, [a, b, "--mask", "0x08:+4"])
    [cmp] = data["comparisons"]
    assert cmp["equal_after_mask"] is False
    assert cmp["unmasked_diff_count"] == 1
    assert len(cmp["diff_hunks"]) == 1
    # payload starts at 0x10, "abcd" vs "abce" differs in the last byte (0x13).
    assert cmp["diff_hunks"][0]["offset"] == 0x13


def test_multiple_masks_apply_together(tmp_path):
    # count and timestamp both differ in all four bytes.
    a = write(tmp_path, "a.bin", build_record(0x11111111, 0x22222222))
    b = write(tmp_path, "b.bin", build_record(0x33333333, 0x44444444))
    data = run_json(tmp_path, [a, b, "--mask", "0x04:+4", "--mask", "0x08:+4"])
    [cmp] = data["comparisons"]
    assert cmp["equal_after_mask"] is True
    assert cmp["masked_diff_count"] == 8  # 4 count bytes + 4 timestamp bytes


def test_worked_example_header_payload(tmp_path):
    a = write(tmp_path, "a.bin", b"HEADER" + b"abcd")
    b = write(tmp_path, "b.bin", b"HEADER" + b"abce")
    data = run_json(tmp_path, [a, b, "--mask", "0x00:+6"])
    [cmp] = data["comparisons"]
    assert cmp["equal_after_mask"] is False
    assert cmp["unmasked_diff_count"] == 1
    assert cmp["diff_hunks"][0]["offset"] == 9


# ---------------------------------------------------------------------------
# Size differences and tail handling
# ---------------------------------------------------------------------------

def test_different_sizes_report_size_difference(tmp_path):
    a = write(tmp_path, "a.bin", b"ABCD")
    b = write(tmp_path, "b.bin", b"ABCDEF")
    [cmp] = run_json(tmp_path, [a, b])["comparisons"]
    assert cmp["size_difference"] == 2
    assert cmp["equal_after_mask"] is False
    assert any("sizes differ" in n for n in cmp["notes"])


def test_tail_covered_by_mask_is_ignored(tmp_path):
    a = write(tmp_path, "a.bin", b"ABCD")
    b = write(tmp_path, "b.bin", b"ABCDEF")
    # Mask the two extra tail bytes (offsets 4,5).
    [cmp] = run_json(tmp_path, [a, b, "--mask", "4:6"])["comparisons"]
    assert cmp["equal_after_mask"] is True
    assert cmp["unmasked_diff_count"] == 0
    assert cmp["masked_diff_count"] == 2


def test_tail_not_covered_is_unmasked_diff(tmp_path):
    a = write(tmp_path, "a.bin", b"ABCD")
    b = write(tmp_path, "b.bin", b"ABCDEF")
    [cmp] = run_json(tmp_path, [a, b])["comparisons"]
    assert cmp["unmasked_diff_count"] == 2
    assert cmp["diff_hunks"][0]["offset"] == 4


# ---------------------------------------------------------------------------
# Baseline / pairwise
# ---------------------------------------------------------------------------

def test_baseline_compares_each_file(tmp_path):
    base = write(tmp_path, "base.bin", build_record(1, 1000))
    s1 = write(tmp_path, "s1.bin", build_record(1, 2000))   # ts differs
    s2 = write(tmp_path, "s2.bin", build_record(1, 1000, b"PAYLOADX"))  # payload differs
    data = run_json(tmp_path, ["--baseline", base, s1, s2, "--mask", "0x08:+4"])
    comps = data["comparisons"]
    assert len(comps) == 2
    assert comps[0]["equal_after_mask"] is True
    assert comps[1]["equal_after_mask"] is False


def test_pairwise_compares_all_pairs(tmp_path):
    a = write(tmp_path, "a.bin", b"ABCD")
    b = write(tmp_path, "b.bin", b"ABCD")
    c = write(tmp_path, "c.bin", b"ABCE")
    comps = run_json(tmp_path, ["--pairwise", a, b, c])["comparisons"]
    assert len(comps) == 3  # ab, ac, bc


def test_max_diffs_caps_hunks(tmp_path):
    a = write(tmp_path, "a.bin", b"\x00\xff\x00\xff\x00\xff")
    b = write(tmp_path, "b.bin", b"\x01\xff\x01\xff\x01\xff")
    [cmp] = run_json(tmp_path, [a, b, "--max-diffs", "1"])["comparisons"]
    assert len(cmp["diff_hunks"]) == 1
    assert cmp["unmasked_diff_count"] == 3  # count is unaffected by the cap
    assert any("max-diffs" in n for n in cmp["notes"])


def test_context_widens_hunk_preview(tmp_path):
    a = write(tmp_path, "a.bin", b"AAAAXAAAA")
    b = write(tmp_path, "b.bin", b"AAAAYAAAA")
    [cmp] = run_json(tmp_path, [a, b, "--context", "2"])["comparisons"]
    hunk = cmp["diff_hunks"][0]
    # One differing byte plus 2 bytes of context on each side -> 5 hex cells.
    assert len(hunk["left_hex"].split()) == 5


# ---------------------------------------------------------------------------
# Output formats
# ---------------------------------------------------------------------------

def test_csv_output_has_expected_columns(tmp_path):
    a = write(tmp_path, "a.bin", build_record(1, 1000))
    b = write(tmp_path, "b.bin", build_record(1, 2000))
    out = tmp_path / "out.csv"
    maskdiff.main([a, b, "--mask", "0x08:+4", "--no-text", "--csv", str(out)])
    with open(out, newline="") as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == maskdiff.FIELDS
        rows = list(reader)
    assert len(rows) == 1
    assert rows[0]["equal_after_mask"] == "yes"


def test_json_output_structure(tmp_path):
    a = write(tmp_path, "a.bin", build_record(1, 1000))
    b = write(tmp_path, "b.bin", build_record(1, 2000))
    data = run_json(tmp_path, [a, b, "--mask", "0x08:+4"])
    assert data["mode"] == "wildcard"
    assert data["masks"] == [{"start": 8, "end": 12, "label": ""}]
    assert isinstance(data["comparisons"], list) and data["comparisons"]


def test_mask_file_labels_reach_json(tmp_path):
    a = write(tmp_path, "a.bin", build_record(1, 1000))
    b = write(tmp_path, "b.bin", build_record(1, 2000))
    mf = tmp_path / "masks.txt"
    mf.write_text("0x08:0x0c timestamp\n")
    data = run_json(tmp_path, [a, b, "--mask-file", str(mf)])
    assert data["masks"][0]["label"] == "timestamp"


def test_text_output_renders(tmp_path, capsys):
    a = write(tmp_path, "a.bin", build_record(1, 1000))
    b = write(tmp_path, "b.bin", build_record(1, 2000))
    maskdiff.main([a, b, "--mask", "0x08:+4"])
    out = capsys.readouterr().out
    assert "Comparison:" in out
    assert "equal after masking" in out


def test_normalize_mode_recorded(tmp_path):
    a = write(tmp_path, "a.bin", build_record(1, 1000))
    b = write(tmp_path, "b.bin", build_record(1, 2000))
    data = run_json(tmp_path, [a, b, "--mask", "0x08:+4",
                               "--mode", "normalize"])
    assert data["mode"] == "normalize"
    assert data["comparisons"][0]["equal_after_mask"] is True


# ---------------------------------------------------------------------------
# Edge cases and errors
# ---------------------------------------------------------------------------

def test_empty_files_do_not_crash(tmp_path):
    a = write(tmp_path, "a.bin", b"")
    b = write(tmp_path, "b.bin", b"")
    [cmp] = run_json(tmp_path, [a, b])["comparisons"]
    assert cmp["equal_after_mask"] is True
    assert cmp["left_size"] == 0 and cmp["right_size"] == 0


def test_single_file_without_mode_errors(tmp_path):
    a = write(tmp_path, "a.bin", b"ABCD")
    with pytest.raises(SystemExit) as exc:
        maskdiff.main([a])
    assert exc.value.code == 2


def test_no_files_errors():
    with pytest.raises(SystemExit) as exc:
        maskdiff.main([])
    assert exc.value.code == 2


def test_malformed_mask_range_errors(tmp_path):
    a = write(tmp_path, "a.bin", b"ABCD")
    b = write(tmp_path, "b.bin", b"ABCD")
    with pytest.raises(SystemExit) as exc:
        maskdiff.main([a, b, "--mask", "10:5"])
    assert exc.value.code == 2


def test_bad_mask_byte_errors(tmp_path):
    a = write(tmp_path, "a.bin", b"ABCD")
    b = write(tmp_path, "b.bin", b"ABCD")
    with pytest.raises(SystemExit) as exc:
        maskdiff.main([a, b, "--mask-byte", "0x100"])
    assert exc.value.code == 2


def test_out_of_bounds_mask_noted(tmp_path):
    a = write(tmp_path, "a.bin", b"ABCD")
    b = write(tmp_path, "b.bin", b"ABCE")
    [cmp] = run_json(tmp_path, [a, b, "--mask", "0:100"])["comparisons"]
    assert cmp["equal_after_mask"] is True  # the only diff is masked
    assert any("beyond file length" in n for n in cmp["notes"])
