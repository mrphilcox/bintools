# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
import base64
import csv
import json

import pytest

from bintools import payloadscan


def write(tmp_path, name, data):
    p = tmp_path / name
    p.write_bytes(data)
    return str(p)


def run(argv):
    with pytest.raises(SystemExit) as exc:
        payloadscan.main(argv)
    return exc.value.code


# --------------------------------------------------------------------------- #
# 1. full raw input at a fixed output offset


def test_full_input_appears_at_fixed_offset(tmp_path, capsys):
    inp = write(tmp_path, "in.bin", b"hello")
    out = write(tmp_path, "out.bin", b"HEAD" + b"hello" + b"\x00\x00")
    js = tmp_path / "r.json"
    assert run(["--no-text", "--json", str(js), "--pair", "%s:%s" % (inp, out)]) == 0
    data = json.loads(js.read_text())
    raw = [m for m in data["pairs"][0]["matches"] if m["encoding"] == "raw"]
    assert raw[0]["input_offset"] == "0x0000"
    assert raw[0]["output_offset"] == "0x0004"
    assert raw[0]["length"] == 5
    assert data["pairs"][0]["flags"]["full_input_match"] is True
    types = {c["candidate_type"] for c in data["aggregate"]["candidates"]}
    assert "raw_payload_at_fixed_offset" in types


# --------------------------------------------------------------------------- #
# 2. prefix appears but is truncated


def test_prefix_truncation_detected(tmp_path):
    inp = write(tmp_path, "in.bin", b"A" * 300)
    out = write(tmp_path, "out.bin", b"HEAD" + b"A" * 255)
    js = tmp_path / "r.json"
    assert run(["--no-text", "--json", str(js), "--pair", "%s:%s" % (inp, out)]) == 0
    data = json.loads(js.read_text())
    pair = data["pairs"][0]
    raw = [m for m in pair["matches"] if m["encoding"] == "raw"]
    assert raw[0]["length"] == 255
    assert pair["flags"]["prefix_match"] is True
    assert pair["flags"]["longest_ends_before_input_end"] is True
    types = {c["candidate_type"] for c in data["aggregate"]["candidates"]}
    assert "input_prefix_truncated" in types


# --------------------------------------------------------------------------- #
# 3. split payload with a delimiter byte omitted


def test_split_with_omitted_delimiter(tmp_path):
    # Two 4-byte tokens separated by a 0x20 space in the input; the output
    # keeps both tokens but drops the space.
    inp = write(tmp_path, "in.bin", b"AAAA" + b"\x20" + b"BBBB")
    out = write(tmp_path, "out.bin", b"HD" + b"AAAA" + b"BBBB")
    js = tmp_path / "r.json"
    assert run(["--min-run", "4", "--no-text", "--json", str(js),
                "--pair", "%s:%s" % (inp, out)]) == 0
    data = json.loads(js.read_text())
    pair = data["pairs"][0]
    raw = [m for m in pair["matches"] if m["encoding"] == "raw"]
    assert len(raw) == 2
    gap = pair["gaps"][0]
    assert gap["gap_input_len"] == 1
    assert gap["gap_output_len"] == 0
    assert "0x20" in gap["gap_interpretation"]
    types = {c["candidate_type"] for c in data["aggregate"]["candidates"]}
    assert "delimiter_omitted" in types
    assert "input_split_by_delimiter" in types


# --------------------------------------------------------------------------- #
# 4. repetitive data does not explode into many matches


def test_repetitive_data_does_not_explode(tmp_path):
    inp = write(tmp_path, "in.bin", b"A" * 100)
    out = write(tmp_path, "out.bin", b"A" * 100)
    js = tmp_path / "r.json"
    assert run(["--no-text", "--json", str(js), "--pair", "%s:%s" % (inp, out)]) == 0
    data = json.loads(js.read_text())
    raw = [m for m in data["pairs"][0]["matches"] if m["encoding"] == "raw"]
    # One maximal match, not hundreds of overlapping ones.
    assert len(raw) == 1
    assert raw[0]["length"] == 100


# --------------------------------------------------------------------------- #
# 5. hex-encoded input is detected


def test_hex_encoded_payload_detected(tmp_path):
    payload = b"\xde\xad\xbe\xef\x01\x02"
    inp = write(tmp_path, "in.bin", payload)
    out = write(tmp_path, "out.bin", b"PRE" + payload.hex().encode("ascii"))
    js = tmp_path / "r.json"
    assert run(["--no-scan-raw", "--no-text", "--json", str(js),
                "--pair", "%s:%s" % (inp, out)]) == 0
    data = json.loads(js.read_text())
    enc = {m["encoding"] for m in data["pairs"][0]["matches"]}
    assert "hex-lower" in enc
    types = {c["candidate_type"] for c in data["aggregate"]["candidates"]}
    assert "hex_encoded_payload" in types


def test_uppercase_hex_detected(tmp_path):
    payload = b"\xde\xad\xbe\xef\x01\x02"
    inp = write(tmp_path, "in.bin", payload)
    out = write(tmp_path, "out.bin", b"PRE" + payload.hex().upper().encode("ascii"))
    js = tmp_path / "r.json"
    assert run(["--no-scan-raw", "--no-text", "--json", str(js),
                "--pair", "%s:%s" % (inp, out)]) == 0
    data = json.loads(js.read_text())
    enc = {m["encoding"] for m in data["pairs"][0]["matches"]}
    assert "hex-upper" in enc


# --------------------------------------------------------------------------- #
# 6. base64-encoded input is detected


def test_base64_encoded_payload_detected(tmp_path):
    payload = b"hello world payload"
    inp = write(tmp_path, "in.bin", payload)
    out = write(tmp_path, "out.bin", b"PRE" + base64.b64encode(payload))
    js = tmp_path / "r.json"
    assert run(["--no-scan-raw", "--no-text", "--json", str(js),
                "--pair", "%s:%s" % (inp, out)]) == 0
    data = json.loads(js.read_text())
    enc = {m["encoding"] for m in data["pairs"][0]["matches"]}
    assert "base64" in enc
    types = {c["candidate_type"] for c in data["aggregate"]["candidates"]}
    assert "base64_encoded_payload" in types


# --------------------------------------------------------------------------- #
# 7. manifest input/output columns work


def test_manifest_pairs(tmp_path):
    in1 = tmp_path / "a_in.bin"
    out1 = tmp_path / "a_out.bin"
    in1.write_bytes(b"hello")
    out1.write_bytes(b"HEAD" + b"hello")
    manifest = tmp_path / "manifest.csv"
    with open(manifest, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["input_path", "output_path"])
        # Paths relative to the manifest directory.
        w.writerow(["a_in.bin", "a_out.bin"])
    js = tmp_path / "r.json"
    assert run(["--no-text", "--json", str(js), "--manifest", str(manifest)]) == 0
    data = json.loads(js.read_text())
    assert data["aggregate"]["total_pairs"] == 1
    raw = [m for m in data["pairs"][0]["matches"] if m["encoding"] == "raw"]
    assert raw and raw[0]["length"] == 5


def test_manifest_custom_columns(tmp_path):
    (tmp_path / "a.bin").write_bytes(b"hello")
    (tmp_path / "b.bin").write_bytes(b"xxhello")
    manifest = tmp_path / "manifest.csv"
    with open(manifest, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["src", "dst"])
        w.writerow(["a.bin", "b.bin"])
    js = tmp_path / "r.json"
    assert run(["--no-text", "--json", str(js), "--manifest", str(manifest),
                "--input-column", "src", "--output-column", "dst"]) == 0
    data = json.loads(js.read_text())
    assert data["aggregate"]["total_pairs"] == 1


# --------------------------------------------------------------------------- #
# 8. CSV output has the expected columns


def test_csv_output_columns(tmp_path):
    inp = write(tmp_path, "in.bin", b"hello")
    out = write(tmp_path, "out.bin", b"HEAD" + b"hello")
    csv_path = tmp_path / "m.csv"
    assert run(["--no-text", "--csv", str(csv_path),
                "--pair", "%s:%s" % (inp, out)]) == 0
    with open(csv_path, newline="") as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == payloadscan.MATCH_FIELDS
        rows = list(reader)
    assert rows
    assert rows[0]["pair_id"] == "in"


# --------------------------------------------------------------------------- #
# 9. JSON output is parseable with the documented shape


def test_json_output_shape(tmp_path):
    inp = write(tmp_path, "in.bin", b"hello")
    out = write(tmp_path, "out.bin", b"HEAD" + b"hello")
    js = tmp_path / "r.json"
    assert run(["--no-text", "--json", str(js),
                "--pair", "%s:%s" % (inp, out)]) == 0
    data = json.loads(js.read_text())
    assert set(data) == {"pairs", "aggregate"}
    assert data["aggregate"]["total_pairs"] == 1
    assert "candidates" in data["aggregate"]
    pair = data["pairs"][0]
    assert set(pair) >= {"pair_id", "input_path", "output_path",
                         "input_size", "output_size", "matches", "gaps", "flags"}


# --------------------------------------------------------------------------- #
# 10. empty files do not crash


def test_empty_files(tmp_path, capsys):
    inp = write(tmp_path, "in.bin", b"")
    out = write(tmp_path, "out.bin", b"")
    assert run(["--pair", "%s:%s" % (inp, out)]) == 0
    captured = capsys.readouterr()
    assert "no input bytes located" in captured.out


def test_empty_output_only(tmp_path):
    inp = write(tmp_path, "in.bin", b"hello")
    out = write(tmp_path, "out.bin", b"")
    js = tmp_path / "r.json"
    assert run(["--no-text", "--json", str(js),
                "--pair", "%s:%s" % (inp, out)]) == 0
    data = json.loads(js.read_text())
    assert data["pairs"][0]["matches"] == []


# --------------------------------------------------------------------------- #
# 11. no-match case reports cleanly


def test_no_match_reports_cleanly(tmp_path, capsys):
    inp = write(tmp_path, "in.bin", b"abcdefgh")
    out = write(tmp_path, "out.bin", b"ZZZZZZZZ")
    assert run(["--pair", "%s:%s" % (inp, out)]) == 0
    captured = capsys.readouterr()
    assert "no input bytes located" in captured.out
    assert captured.err == ""


def test_no_payload_candidate_emitted(tmp_path):
    inp = write(tmp_path, "in.bin", b"abcdefgh")
    out = write(tmp_path, "out.bin", b"ZZZZZZZZ")
    js = tmp_path / "r.json"
    assert run(["--no-text", "--json", str(js),
                "--pair", "%s:%s" % (inp, out)]) == 0
    data = json.loads(js.read_text())
    types = {c["candidate_type"] for c in data["aggregate"]["candidates"]}
    assert "no_payload_found" in types


# --------------------------------------------------------------------------- #
# 12. binary data with NUL and high bytes


def test_binary_nul_and_high_bytes(tmp_path):
    payload = b"\x00\x80\xff"
    inp = write(tmp_path, "in.bin", payload)
    out = write(tmp_path, "out.bin", b"XX" + payload)
    js = tmp_path / "r.json"
    assert run(["--min-run", "3", "--no-text", "--json", str(js),
                "--pair", "%s:%s" % (inp, out)]) == 0
    data = json.loads(js.read_text())
    raw = [m for m in data["pairs"][0]["matches"] if m["encoding"] == "raw"]
    assert raw[0]["length"] == 3
    assert raw[0]["output_offset"] == "0x0002"


# --------------------------------------------------------------------------- #
# CLI validation / edge handling


def test_no_pairs_is_error(capsys):
    assert run([]) == 2
    assert "no input pairs" in capsys.readouterr().err


def test_bad_pair_syntax_is_error(capsys):
    assert run(["--pair", "onlyonepath"]) == 2
    assert "bad --pair" in capsys.readouterr().err


def test_min_run_validation(capsys):
    assert run(["--min-run", "0", "--pair", "a:b"]) == 2
    assert "--min-run" in capsys.readouterr().err


def test_missing_input_file_is_error(tmp_path, capsys):
    out = write(tmp_path, "out.bin", b"hello")
    assert run(["--pair", "%s:%s" % (str(tmp_path / "nope.bin"), out)]) == 2
    assert "cannot read" in capsys.readouterr().err


def test_repeated_payload_candidate(tmp_path):
    # Input region appears twice in the output -> payload_repeated.
    inp = write(tmp_path, "in.bin", b"WXYZ")
    out = write(tmp_path, "out.bin", b"WXYZ" + b"..." + b"WXYZ")
    js = tmp_path / "r.json"
    assert run(["--no-text", "--json", str(js),
                "--pair", "%s:%s" % (inp, out)]) == 0
    data = json.loads(js.read_text())
    raw = [m for m in data["pairs"][0]["matches"] if m["encoding"] == "raw"]
    assert len(raw) == 2
    types = {c["candidate_type"] for c in data["aggregate"]["candidates"]}
    assert "payload_repeated" in types


def test_duplicate_input_basenames_get_unique_ids(tmp_path):
    d1 = tmp_path / "d1"
    d2 = tmp_path / "d2"
    d1.mkdir()
    d2.mkdir()
    (d1 / "in.bin").write_bytes(b"hello")
    (d1 / "out.bin").write_bytes(b"HDhello")
    (d2 / "in.bin").write_bytes(b"world")
    (d2 / "out.bin").write_bytes(b"HDworld")
    js = tmp_path / "r.json"
    assert run([
        "--no-text", "--json", str(js),
        "--pair", "%s:%s" % (d1 / "in.bin", d1 / "out.bin"),
        "--pair", "%s:%s" % (d2 / "in.bin", d2 / "out.bin"),
    ]) == 0
    data = json.loads(js.read_text())
    ids = {p["pair_id"] for p in data["pairs"]}
    assert len(ids) == 2
