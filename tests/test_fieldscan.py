# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
import csv
import json
import struct

import pytest

from bintools import fieldscan


# ---------------------------------------------------------------------------
# Synthetic corpus
#
#   0x00  char[4]  "TEST"
#   0x04  u32le    count          (varies per file)
#   0x08  u32le    timestamp      (plausible Unix time)
#   0x0c  u32le    file_size      (== total length)
#   0x10  u32be    marker         (== count, but big-endian)
#   0x14  u32      zero           (constant 0)
#   0x18  u8[]     payload        (0xAA padding, variable length)
# ---------------------------------------------------------------------------

TS_BASE = 1_780_000_000  # mid-2026


def build_file(count, ts, payload_len):
    size = 24 + payload_len
    data = b"TEST"
    data += struct.pack("<I", count)
    data += struct.pack("<I", ts)
    data += struct.pack("<I", size)
    data += struct.pack(">I", count)   # big-endian copy of count
    data += struct.pack("<I", 0)       # constant zero field
    data += bytes([0xAA]) * payload_len
    assert len(data) == size
    return data


def make_corpus(tmp_path, write_manifest=False, bad_count=False,
                wrong_count=False):
    specs = [(10, 4), (20, 8), (30, 12), (40, 16)]
    paths = []
    rows = []
    for i, (count, payload_len) in enumerate(specs):
        path = tmp_path / ("sample_%d.bin" % i)
        path.write_bytes(build_file(count, TS_BASE + i, payload_len))
        paths.append(str(path))
        rows.append({"output_path": path.name, "count": str(count)})
    if bad_count:
        rows[1]["count"] = "N/A"        # non-integer -> treated as missing
    if wrong_count:
        rows[1]["count"] = "999"        # valid int, but disagrees with bytes
    manifest = None
    if write_manifest:
        manifest = tmp_path / "manifest.csv"
        with open(manifest, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["output_path", "count"],
                               lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
    return paths, (str(manifest) if manifest else None)


def run_json(tmp_path, argv_extra, manifest=None):
    """Run main() writing JSON, return the parsed candidate list."""
    out = tmp_path / "cands.json"
    argv = list(argv_extra) + ["--no-text", "--json", str(out)]
    fieldscan.main(argv)
    return json.loads(out.read_text())


def find(cands, **kw):
    return [c for c in cands
            if all(c.get(k) == v for k, v in kw.items())]


# ---------------------------------------------------------------------------
# Unit tests for small helpers
# ---------------------------------------------------------------------------

def test_decode_int_handles_endianness_signedness_and_short_buffers():
    data = bytes([0x00, 0x00, 0x00, 0x80])
    assert fieldscan.decode_int(data, 0, 4, "le", False) == 0x80000000
    assert fieldscan.decode_int(data, 0, 4, "le", True) == -2147483648
    assert fieldscan.decode_int(data, 0, 4, "be", False) == 0x80
    # Too short -> None, never an exception.
    assert fieldscan.decode_int(data, 2, 4, "le", False) is None
    assert fieldscan.decode_int(data, 0, 8, "le", False) is None


def test_parse_expect_opts_parses_and_rejects_bad_input():
    assert fieldscan.parse_expect_opts(["count=token_count", "len=size"]) == {
        "count": "token_count", "len": "size"}
    with pytest.raises(SystemExit) as exc:
        fieldscan.parse_expect_opts(["nocolumn"])
    assert exc.value.code == 2


def test_parse_date_parses_and_rejects_bad_input():
    assert fieldscan.parse_date("1970-01-01", "x") == 0
    with pytest.raises(SystemExit) as exc:
        fieldscan.parse_date("not-a-date", "x")
    assert exc.value.code == 2


@pytest.mark.parametrize("argv", [
    ["--widths", "3"],
    ["--endian", "middle"],
    ["--signedness", "maybe"],
    ["--stride", "0"],
    ["--min-match-ratio", "2"],
])
def test_main_rejects_bad_options(tmp_path, argv):
    paths, _ = make_corpus(tmp_path)
    with pytest.raises(SystemExit) as exc:
        fieldscan.main(argv + paths)
    assert exc.value.code == 2


def test_main_requires_input_files():
    with pytest.raises(SystemExit) as exc:
        fieldscan.main([])
    assert exc.value.code == 2


# ---------------------------------------------------------------------------
# Required behavioral cases
# ---------------------------------------------------------------------------

def test_little_endian_count_field_detected(tmp_path):
    paths, manifest = make_corpus(tmp_path, write_manifest=True)
    cands = run_json(tmp_path,
                     ["--manifest", manifest, "--expect", "count=count"] + paths,
                     manifest=manifest)
    hits = find(cands, offset=0x04, width=4, endian="le",
                signedness="unsigned", candidate_type="expected:count")
    assert hits and hits[0]["score"] == 1.0
    assert hits[0]["matches"] == 4 and hits[0]["total"] == 4


@pytest.mark.parametrize("magic", [b"BM", b"GIF", b"HELLO", b"LONGMAG!"])
def test_count_field_detection_follows_non_four_byte_magic_prefix(
        tmp_path, magic):
    specs = [(10, 4), (20, 8), (30, 12), (40, 16)]
    paths = []
    rows = []
    for i, (count, payload_len) in enumerate(specs):
        size = len(magic) + 20 + payload_len
        data = magic
        data += struct.pack("<I", count)
        data += struct.pack("<I", TS_BASE + i)
        data += struct.pack("<I", size)
        data += struct.pack(">I", count)
        data += struct.pack("<I", 0)
        data += bytes([0xAA]) * payload_len
        path = tmp_path / ("sample_%d.bin" % i)
        path.write_bytes(data)
        paths.append(str(path))
        rows.append({"output_path": path.name, "count": str(count)})

    manifest = tmp_path / "manifest.csv"
    with open(manifest, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["output_path", "count"],
                           lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    cands = run_json(tmp_path, [
        "--manifest", str(manifest), "--expect", "count=count"] + paths)
    hits = find(cands, offset=len(magic), width=4, endian="le",
                signedness="unsigned", candidate_type="expected:count")
    assert hits and hits[0]["matches"] == 4 and hits[0]["total"] == 4
    if len(magic) != 4:
        assert not find(cands, offset=0x04, width=4, endian="le",
                        signedness="unsigned",
                        candidate_type="expected:count")


def test_big_endian_field_not_reported_as_little_endian(tmp_path):
    paths, manifest = make_corpus(tmp_path, write_manifest=True)
    cands = run_json(tmp_path,
                     ["--manifest", manifest, "--expect", "count=count"] + paths)
    # The big-endian u32 copy at 0x10 matches as BE, never as LE.
    assert find(cands, offset=0x10, width=4, candidate_type="expected:count",
                endian="be")
    assert not find(cands, offset=0x10, width=4, candidate_type="expected:count",
                    endian="le")
    # And the LE u32 count at 0x04 matches only as LE.
    assert find(cands, offset=0x04, width=4, candidate_type="expected:count",
                endian="le")
    assert not find(cands, offset=0x04, width=4, candidate_type="expected:count",
                    endian="be")


def test_timestamp_field_detected(tmp_path):
    paths, _ = make_corpus(tmp_path)
    cands = run_json(tmp_path, paths)
    hits = find(cands, offset=0x08, endian="le", candidate_type="unix_time")
    assert hits and hits[0]["score"] >= 0.9


def test_file_size_field_detected(tmp_path):
    paths, _ = make_corpus(tmp_path)
    cands = run_json(tmp_path, paths)
    hits = find(cands, offset=0x0c, endian="le", candidate_type="file_size")
    assert hits and hits[0]["score"] == 1.0
    assert hits[0]["expected_name"] == "file_size"


def test_constant_zero_reported_but_ranked_below_strong_matches(tmp_path):
    paths, _ = make_corpus(tmp_path)
    cands = run_json(tmp_path, paths)
    types = [c["candidate_type"] for c in cands]
    assert "zero" in types
    # JSON is emitted in ranked order; a strong file_size match precedes any zero.
    first_strong = next(i for i, c in enumerate(cands)
                        if c["candidate_type"] == "file_size")
    first_zero = next(i for i, c in enumerate(cands)
                      if c["candidate_type"] == "zero")
    assert first_strong < first_zero
    assert cands[0]["score"] >= cands[first_zero]["score"]


def test_variable_length_files_do_not_crash(tmp_path):
    paths, _ = make_corpus(tmp_path)
    # Mix in a file far shorter than the widest scan width.
    tiny = tmp_path / "tiny.bin"
    tiny.write_bytes(b"\x01\x02")
    cands = run_json(tmp_path, paths + [str(tiny)])
    assert isinstance(cands, list)  # ran to completion


def test_csv_output_has_expected_columns(tmp_path):
    paths, _ = make_corpus(tmp_path)
    out = tmp_path / "cands.csv"
    fieldscan.main(["--no-text", "--csv", str(out)] + paths)
    with open(out, newline="") as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == fieldscan.FIELDS
        rows = list(reader)
    assert rows  # at least one candidate
    assert rows[0]["offset"].startswith("0x")


def test_json_output_is_parseable_list_of_objects(tmp_path):
    paths, _ = make_corpus(tmp_path)
    out = tmp_path / "cands.json"
    fieldscan.main(["--no-text", "--json", str(out)] + paths)
    payload = json.loads(out.read_text())
    assert isinstance(payload, list) and payload
    assert "candidate_type" in payload[0]
    assert payload[0]["offset_hex"].startswith("0x")


def test_manifest_expected_values_work(tmp_path):
    paths, manifest = make_corpus(tmp_path, write_manifest=True)
    # No --path-column: should auto-detect 'output_path'.
    cands = run_json(tmp_path,
                     ["--manifest", manifest, "--expect", "count=count"] + paths)
    assert find(cands, candidate_type="expected:count", offset=0x04)


def test_non_integer_manifest_values_handled_cleanly(tmp_path, capsys):
    paths, manifest = make_corpus(tmp_path, write_manifest=True, bad_count=True)
    out = tmp_path / "cands.json"
    # Must not raise; the bad cell is treated as missing.
    fieldscan.main(["--manifest", manifest, "--expect", "count=count",
                    "--no-text", "--json", str(out)] + paths)
    err = capsys.readouterr().err
    assert "non-integer" in err
    cands = json.loads(out.read_text())
    # The non-integer cell is excluded from comparison, so the count field still
    # matches across the remaining 3 files without any false positives.
    assert isinstance(cands, list)
    hits = find(cands, offset=0x04, width=4, candidate_type="expected:count",
                endian="le")
    assert hits and hits[0]["matches"] == 3 and hits[0]["total"] == 3


def test_low_min_match_ratio_surfaces_partial_matches(tmp_path):
    # One file's manifest count is a valid integer that disagrees with the bytes.
    paths, manifest = make_corpus(tmp_path, write_manifest=True, wrong_count=True)
    # At the default ratio (1.0) the 3/4 match is suppressed...
    strict = run_json(tmp_path,
                      ["--manifest", manifest, "--expect", "count=count"] + paths)
    assert not find(strict, offset=0x04, width=4,
                    candidate_type="expected:count", endian="le")
    # ...but a lower threshold surfaces it.
    cands = run_json(tmp_path,
                     ["--manifest", manifest, "--expect", "count=count",
                      "--min-match-ratio", "0.5"] + paths)
    hits = find(cands, offset=0x04, width=4, candidate_type="expected:count",
                endian="le")
    assert hits and hits[0]["matches"] == 3 and hits[0]["total"] == 4


def test_unmatched_manifest_row_warns(tmp_path, capsys):
    paths, manifest = make_corpus(tmp_path, write_manifest=True)
    # Drop one file from the positional args so its manifest row is unmatched.
    fieldscan.main(["--manifest", manifest, "--expect", "count=count",
                    "--no-text"] + paths[:-1])
    err = capsys.readouterr().err
    assert "matched no input file" in err


def test_text_table_renders_and_respects_top(tmp_path, capsys):
    paths, _ = make_corpus(tmp_path)
    fieldscan.main(["--top", "3"] + paths)
    out = capsys.readouterr().out
    assert "offset" in out and "type" in out and "score" in out
    # Header + at most 3 rows + a "more" line.
    body = [ln for ln in out.splitlines() if ln.startswith("0x")]
    assert len(body) <= 3
