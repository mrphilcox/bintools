# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
import csv
import json
import struct

import pytest

from bintools import layoutcheck


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def write(tmp_path, name, data):
    path = tmp_path / name
    path.write_bytes(data)
    return str(path)


def write_layout(tmp_path, doc, name="layout.json"):
    path = tmp_path / name
    path.write_text(json.dumps(doc))
    return str(path)


def run(tmp_path, layout_doc, data, extra=None, name="sample.bin"):
    """Run layoutcheck on one in-memory sample, returning the JSON result dict."""
    layout_path = write_layout(tmp_path, layout_doc)
    sample = write(tmp_path, name, data)
    out = tmp_path / "out.json"
    argv = ["--layout", layout_path, sample, "--no-text", "--json", str(out)]
    argv += extra or []
    try:
        layoutcheck.main(argv)
        code = 0
    except SystemExit as e:
        code = e.code
    return json.loads(out.read_text()), code


def first_file(result):
    return result["files"][0]


# Synthetic binary-test "TEST" record format:
#   0x00  "TEST"
#   0x04  u32le record_count
#   0x08  u32le timestamp
#   0x0c  u32le reserved == 0
#   records: u32le length, payload[length], zero pad to 4-byte boundary
TEST_LAYOUT = {
    "name": "bin_out",
    "endian": "little",
    "fields": [
        {"name": "magic", "type": "bytes", "offset": 0, "value_hex": "54455354"},
        {"name": "record_count", "type": "u32", "offset": 4},
        {"name": "timestamp", "type": "u32", "offset": 8},
        {"name": "reserved", "type": "u32", "offset": 12, "equals": 0},
        {"name": "records", "type": "repeat", "offset": 16,
         "count_from": "record_count", "fields": [
             {"name": "length", "type": "u32"},
             {"name": "payload", "type": "bytes", "length_from": "length"},
             {"name": "padding", "type": "padding", "align": 4, "value": 0},
         ]},
    ],
    "end": {"mode": "eof"},
}


def make_record(payload):
    body = struct.pack("<I", len(payload)) + payload
    pad = (-len(body)) % 4
    return body + b"\x00" * pad


def make_file(payloads, count=None, timestamp=123456, reserved=0):
    if count is None:
        count = len(payloads)
    out = b"TEST" + struct.pack("<III", count, timestamp, reserved)
    for p in payloads:
        out += make_record(p)
    return out


# ---------------------------------------------------------------------------
# 1-2. Magic / fixed bytes
# ---------------------------------------------------------------------------

def test_text_output_lists_files_and_dumps_fields(tmp_path, capsys):
    data = make_file([b"hi", b"world"])
    layout_path = write_layout(tmp_path, TEST_LAYOUT)
    sample = write(tmp_path, "sample.bin", data)

    try:
        layoutcheck.main(["--layout", layout_path, sample, "--dump-fields"])
        code = 0
    except SystemExit as e:
        code = e.code

    out = capsys.readouterr().out
    assert code == 0
    assert "layout: bin_out" in out
    assert "files: 1" in out
    assert "ok: 1" in out
    assert "failed: 0" in out
    assert "OK  " in out
    # Field dump covers scalars, repeat records, payload bytes, and padding.
    assert "record_count @" in out
    assert "records: repeat count=2" in out
    assert "padding) len=" in out


def test_text_output_reports_per_file_errors(tmp_path, capsys):
    # reserved must equal 0; set it to a non-zero value so the file fails.
    data = make_file([b"hi"], reserved=1)
    layout_path = write_layout(tmp_path, TEST_LAYOUT)
    sample = write(tmp_path, "bad.bin", data)

    with pytest.raises(SystemExit) as exc:
        layoutcheck.main(["--layout", layout_path, sample])

    out = capsys.readouterr().out
    assert exc.value.code == 1
    assert "failed: 1" in out
    assert "FAIL" in out
    assert "errors=1" in out
    assert "reserved" in out


def test_simple_magic_layout_passes(tmp_path):
    layout = {"name": "m", "fields": [
        {"name": "magic", "type": "bytes", "offset": 0, "value_hex": "54455354"}],
        "end": {"mode": "allow_trailing"}}
    result, code = run(tmp_path, layout, b"TEST")
    assert code == 0
    assert first_file(result)["ok"] is True


def test_wrong_magic_fails_with_offset(tmp_path):
    layout = {"name": "m", "fields": [
        {"name": "magic", "type": "bytes", "offset": 0, "value_hex": "54455354"}]}
    result, code = run(tmp_path, layout, b"TESX")
    assert code == 1
    f = first_file(result)
    assert f["ok"] is False
    err = f["errors"][0]
    assert err["offset"] == 0
    assert err["field"] == "magic"
    assert err["expected"] == "54455354"
    assert err["actual"] == "54455358"


@pytest.mark.parametrize(("magic", "value_hex"), [
    (b"\x7f", "7f"),
    (b"BM", "424d"),
    (b"GIF", "474946"),
    (b"HELLO", "48454c4c4f"),
    (b"LONGMAG!", "4c4f4e474d414721"),
])
def test_magic_bytes_value_hex_supports_non_four_byte_lengths(
        tmp_path, magic, value_hex):
    layout = {"name": "m", "fields": [
        {"name": "magic", "type": "bytes", "offset": 0, "value_hex": value_hex}],
        "end": {"mode": "allow_trailing"}}
    result, code = run(tmp_path, layout, magic + b"trailing")
    assert code == 0
    assert first_file(result)["ok"] is True


def test_non_four_byte_magic_mismatch_reports_full_hex(tmp_path):
    layout = {"name": "m", "fields": [
        {"name": "magic", "type": "bytes", "offset": 0,
         "value_hex": "474946"}]}
    result, code = run(tmp_path, layout, b"GIX")
    assert code == 1
    err = first_file(result)["errors"][0]
    assert err["offset"] == 0
    assert err["field"] == "magic"
    assert err["expected"] == "474946"
    assert err["actual"] == "474958"


# ---------------------------------------------------------------------------
# 3-5. Scalars and value validation
# ---------------------------------------------------------------------------

def test_u32_little_endian_scalar(tmp_path):
    layout = {"name": "s", "endian": "little", "fields": [
        {"name": "n", "type": "u32", "offset": 0}],
        "end": {"mode": "allow_trailing"}}
    result, _ = run(tmp_path, layout, struct.pack("<I", 0x01020304), ["--dump-fields"])
    assert first_file(result)["fields"][0]["value"] == 0x01020304


def test_u32_big_endian_scalar(tmp_path):
    layout = {"name": "s", "endian": "big", "fields": [
        {"name": "n", "type": "u32", "offset": 0}],
        "end": {"mode": "allow_trailing"}}
    result, _ = run(tmp_path, layout, struct.pack(">I", 0x01020304), ["--dump-fields"])
    assert first_file(result)["fields"][0]["value"] == 0x01020304


def test_field_endian_override(tmp_path):
    layout = {"name": "s", "endian": "little", "fields": [
        {"name": "n", "type": "u16", "offset": 0, "endian": "big"}],
        "end": {"mode": "allow_trailing"}}
    result, _ = run(tmp_path, layout, b"\x01\x02", ["--dump-fields"])
    assert first_file(result)["fields"][0]["value"] == 0x0102


def test_equals_min_max_validation(tmp_path):
    layout = {"name": "s", "fields": [
        {"name": "a", "type": "u8", "offset": 0, "equals": 7},
        {"name": "b", "type": "u8", "offset": 1, "min": 10},
        {"name": "c", "type": "u8", "offset": 2, "max": 5}],
        "end": {"mode": "allow_trailing"}}
    ok, code = run(tmp_path, layout, bytes([7, 10, 5]))
    assert code == 0 and first_file(ok)["ok"] is True

    bad, code = run(tmp_path, layout, bytes([8, 9, 6]))
    assert code == 1
    msgs = {e["field"] for e in first_file(bad)["errors"]}
    assert msgs == {"a", "b", "c"}


def test_signed_scalar(tmp_path):
    layout = {"name": "s", "fields": [
        {"name": "n", "type": "i8", "offset": 0}],
        "end": {"mode": "allow_trailing"}}
    result, _ = run(tmp_path, layout, b"\xff", ["--dump-fields"])
    assert first_file(result)["fields"][0]["value"] == -1


# ---------------------------------------------------------------------------
# 6. Length-prefixed payloads
# ---------------------------------------------------------------------------

def test_length_prefixed_payload(tmp_path):
    layout = {"name": "lp", "endian": "little", "fields": [
        {"name": "length", "type": "u32", "offset": 0},
        {"name": "payload", "type": "bytes", "length_from": "length"}]}
    data = struct.pack("<I", 3) + b"abc"
    result, code = run(tmp_path, layout, data)
    assert code == 0
    assert first_file(result)["ok"] is True
    assert first_file(result)["trailing_bytes"] == 0


# ---------------------------------------------------------------------------
# 7. Count-driven repeats (+ the full TEST fixture)
# ---------------------------------------------------------------------------

def test_count_driven_repeat(tmp_path):
    data = make_file([b"a", b"b"])
    result, code = run(tmp_path, TEST_LAYOUT, data)
    f = first_file(result)
    assert code == 0
    assert f["ok"] is True
    assert f["final_offset"] == len(data)
    assert f["trailing_bytes"] == 0
    assert f["records_parsed"] == 2


def test_repeat_count_mismatch_reports_repeat_index(tmp_path):
    # Claim 3 records but provide only 2 -> EOF inside record index 2.
    data = make_file([b"a", b"b"], count=3)
    result, code = run(tmp_path, TEST_LAYOUT, data)
    assert code == 1
    errs = first_file(result)["errors"]
    assert errs[0]["repeat_index"] == 2


# ---------------------------------------------------------------------------
# 8-9. Padding
# ---------------------------------------------------------------------------

def test_zero_padding_to_alignment(tmp_path):
    layout = {"name": "p", "endian": "little", "fields": [
        {"name": "length", "type": "u32", "offset": 0},
        {"name": "payload", "type": "bytes", "length_from": "length"},
        {"name": "pad", "type": "padding", "align": 4, "value": 0}]}
    data = struct.pack("<I", 1) + b"a" + b"\x00\x00\x00"
    result, code = run(tmp_path, layout, data)
    assert code == 0 and first_file(result)["ok"] is True


def test_padding_mismatch_fails_at_offset(tmp_path):
    layout = {"name": "p", "endian": "little", "fields": [
        {"name": "length", "type": "u32", "offset": 0},
        {"name": "payload", "type": "bytes", "length_from": "length"},
        {"name": "pad", "type": "padding", "align": 4, "value": 0}]}
    data = struct.pack("<I", 1) + b"a" + b"\x00\x01\x00"
    result, code = run(tmp_path, layout, data)
    assert code == 1
    err = first_file(result)["errors"][0]
    assert err["field"] == "pad"
    assert err["offset"] == 6  # 4 (len) + 1 (payload) + 1 (first good pad byte)
    assert err["message"] == "padding byte mismatch"


def test_explicit_length_padding(tmp_path):
    layout = {"name": "p", "fields": [
        {"name": "pad", "type": "padding", "offset": 0, "length": 4, "value": 0}]}
    ok, code = run(tmp_path, layout, b"\x00\x00\x00\x00")
    assert code == 0 and first_file(ok)["ok"] is True


# ---------------------------------------------------------------------------
# 10. EOF
# ---------------------------------------------------------------------------

def test_read_past_eof_fails_cleanly(tmp_path):
    layout = {"name": "e", "fields": [
        {"name": "n", "type": "u32", "offset": 0}]}
    result, code = run(tmp_path, layout, b"\x01\x02")
    assert code == 1
    assert first_file(result)["errors"][0]["message"] == "read past EOF"


def test_empty_file_fails_against_nonempty_layout(tmp_path):
    layout = {"name": "e", "fields": [
        {"name": "magic", "type": "bytes", "offset": 0, "value_hex": "54455354"}]}
    result, code = run(tmp_path, layout, b"")
    assert code == 1
    assert first_file(result)["ok"] is False


# ---------------------------------------------------------------------------
# 11-12. Trailing bytes / end mode
# ---------------------------------------------------------------------------

def test_trailing_bytes_fail_in_eof_mode(tmp_path):
    layout = {"name": "t", "fields": [
        {"name": "magic", "type": "bytes", "offset": 0, "value_hex": "54455354"}],
        "end": {"mode": "eof"}}
    result, code = run(tmp_path, layout, b"TEST____")
    assert code == 1
    f = first_file(result)
    assert f["trailing_bytes"] == 4
    assert f["errors"][0]["field"] == "<end>"


def test_trailing_bytes_pass_with_allow_trailing(tmp_path):
    layout = {"name": "t", "fields": [
        {"name": "magic", "type": "bytes", "offset": 0, "value_hex": "54455354"}],
        "end": {"mode": "eof"}}
    result, code = run(tmp_path, layout, b"TEST____", ["--allow-trailing"])
    assert code == 0
    assert first_file(result)["ok"] is True


def test_strict_overrides_allow_trailing_layout(tmp_path):
    layout = {"name": "t", "fields": [
        {"name": "magic", "type": "bytes", "offset": 0, "value_hex": "54455354"}],
        "end": {"mode": "allow_trailing"}}
    result, code = run(tmp_path, layout, b"TEST____", ["--strict"])
    assert code == 1
    assert first_file(result)["trailing_bytes"] == 4


# ---------------------------------------------------------------------------
# 13-14. Output formats
# ---------------------------------------------------------------------------

def test_json_output_is_parseable(tmp_path):
    result, _ = run(tmp_path, TEST_LAYOUT, make_file([b"a", b"b"]))
    assert result["summary"]["file_count"] == 1
    assert result["summary"]["ok"] == 1
    assert result["layout"]["name"] == "bin_out"


def test_csv_output_has_expected_columns(tmp_path):
    layout_path = write_layout(tmp_path, TEST_LAYOUT)
    sample = write(tmp_path, "sample.bin", make_file([b"a"]))
    csv_path = tmp_path / "out.csv"
    layoutcheck.main(["--layout", layout_path, sample, "--no-text",
                      "--csv", str(csv_path)])
    lines = csv_path.read_text().splitlines()
    assert lines[0].split(",") == layoutcheck.FIELDS
    assert lines[1].startswith(sample)


def test_csv_output_stdout(tmp_path, capsys):
    layout_path = write_layout(tmp_path, TEST_LAYOUT)
    sample = write(tmp_path, "sample.bin", make_file([b"a"]))
    code = None
    try:
        layoutcheck.main(["--layout", layout_path, sample, "--no-text",
                          "--csv", "-"])
        code = 0
    except SystemExit as e:
        code = e.code
    lines = capsys.readouterr().out.splitlines()
    assert code == 0
    assert lines[0].split(",") == layoutcheck.FIELDS
    assert lines[1].startswith(sample)
    assert not (tmp_path / "-").exists()


def test_offset_base_dec_in_csv(tmp_path):
    layout = {"name": "e", "fields": [
        {"name": "n", "type": "u32", "offset": 0}]}
    layout_path = write_layout(tmp_path, layout)
    sample = write(tmp_path, "s.bin", b"\x01\x02")
    csv_path = tmp_path / "out.csv"
    try:
        layoutcheck.main(["--layout", layout_path, sample, "--no-text",
                          "--offset-base", "dec", "--csv", str(csv_path)])
    except SystemExit:
        pass
    rows = list(csv.DictReader(csv_path.open()))
    assert rows[0]["final_offset"] == "0"


def test_dump_fields_includes_records(tmp_path):
    result, _ = run(tmp_path, TEST_LAYOUT, make_file([b"a", b"b"]),
                    ["--dump-fields"])
    fields = first_file(result)["fields"]
    repeat = [f for f in fields if f["type"] == "repeat"][0]
    assert repeat["count"] == 2
    assert len(repeat["records"]) == 2
    assert repeat["records"][0][0]["value"] == 1  # length field of record 0


# ---------------------------------------------------------------------------
# 15-16. Layout / reference errors (exit code 2)
# ---------------------------------------------------------------------------

def test_invalid_json_layout_returns_usage_error(tmp_path):
    layout_path = tmp_path / "bad.json"
    layout_path.write_text("{ this is not json ")
    sample = write(tmp_path, "s.bin", b"TEST")
    with pytest.raises(SystemExit) as exc:
        layoutcheck.main(["--layout", str(layout_path), sample, "--no-text"])
    assert exc.value.code == 2


def test_unknown_field_type_returns_usage_error(tmp_path):
    layout = {"name": "x", "fields": [
        {"name": "f", "type": "u33", "offset": 0}]}
    layout_path = write_layout(tmp_path, layout)
    sample = write(tmp_path, "s.bin", b"TEST")
    with pytest.raises(SystemExit) as exc:
        layoutcheck.main(["--layout", layout_path, sample, "--no-text"])
    assert exc.value.code == 2


def test_boolean_offset_returns_usage_error(tmp_path):
    layout = {"name": "x", "fields": [
        {"name": "f", "type": "u8", "offset": False}]}
    layout_path = write_layout(tmp_path, layout)
    sample = write(tmp_path, "s.bin", b"\x00")
    with pytest.raises(SystemExit) as exc:
        layoutcheck.main(["--layout", layout_path, sample, "--no-text"])
    assert exc.value.code == 2


def test_padding_value_must_be_a_byte(tmp_path):
    layout = {"name": "x", "fields": [
        {"name": "pad", "type": "padding", "offset": 0,
         "length": 1, "value": 256}]}
    layout_path = write_layout(tmp_path, layout)
    sample = write(tmp_path, "s.bin", b"\x00")
    with pytest.raises(SystemExit) as exc:
        layoutcheck.main(["--layout", layout_path, sample, "--no-text"])
    assert exc.value.code == 2


def test_bytes_field_without_length_returns_usage_error(tmp_path):
    layout = {"name": "x", "fields": [{"name": "f", "type": "bytes", "offset": 0}]}
    layout_path = write_layout(tmp_path, layout)
    sample = write(tmp_path, "s.bin", b"TEST")
    with pytest.raises(SystemExit) as exc:
        layoutcheck.main(["--layout", layout_path, sample, "--no-text"])
    assert exc.value.code == 2


def test_missing_reference_reports_error(tmp_path):
    layout = {"name": "x", "endian": "little", "fields": [
        {"name": "payload", "type": "bytes", "length_from": "nope", "offset": 0}]}
    result, code = run(tmp_path, layout, b"abcd")
    assert code == 1
    err = first_file(result)["errors"][0]
    assert "unknown field" in err["message"]


def test_non_integer_reference_reports_error(tmp_path):
    # length_from points at a bytes field, which holds bytes, not an int.
    layout = {"name": "x", "endian": "little", "fields": [
        {"name": "tag", "type": "bytes", "offset": 0, "length": 2},
        {"name": "payload", "type": "bytes", "length_from": "tag"}]}
    result, code = run(tmp_path, layout, b"abcd")
    assert code == 1
    assert "not an integer" in first_file(result)["errors"][0]["message"]


# ---------------------------------------------------------------------------
# String fields
# ---------------------------------------------------------------------------

def test_string_field_validation(tmp_path):
    layout = {"name": "s", "fields": [
        {"name": "magic", "type": "string", "offset": 0, "value": "TEST"}],
        "end": {"mode": "allow_trailing"}}
    ok, code = run(tmp_path, layout, b"TEST!!")
    assert code == 0 and first_file(ok)["ok"] is True

    bad, code = run(tmp_path, layout, b"WOOF!!")
    assert code == 1 and first_file(bad)["errors"][0]["field"] == "magic"


# ---------------------------------------------------------------------------
# CLI usage errors
# ---------------------------------------------------------------------------

def test_no_layout_is_usage_error(tmp_path):
    sample = write(tmp_path, "s.bin", b"TEST")
    with pytest.raises(SystemExit) as exc:
        layoutcheck.main([sample])
    assert exc.value.code == 2


def test_no_input_files_is_usage_error(tmp_path):
    layout_path = write_layout(tmp_path, TEST_LAYOUT)
    with pytest.raises(SystemExit) as exc:
        layoutcheck.main(["--layout", layout_path])
    assert exc.value.code == 2


def test_max_errors_caps_recorded_errors(tmp_path):
    # Every byte is wrong padding; cap reporting at 2.
    layout = {"name": "p", "fields": [
        {"name": "pad", "type": "padding", "offset": 0, "length": 1, "value": 0},
        {"name": "pad2", "type": "padding", "offset": 1, "length": 1, "value": 0},
        {"name": "pad3", "type": "padding", "offset": 2, "length": 1, "value": 0}]}
    result, code = run(tmp_path, layout, b"\x01\x01\x01", ["--max-errors", "2"])
    assert code == 1
    f = first_file(result)
    assert len(f["errors"]) == 2
    assert any("truncated" in w for w in f["warnings"])


# ---------------------------------------------------------------------------
# --overlay-out (layout-overlay-v1 export)
# ---------------------------------------------------------------------------

def run_overlay(tmp_path, layout_doc, data, extra=None, name="sample.bin"):
    """Run layoutcheck with --overlay-out and return (overlay_dict, exit_code)."""
    layout_path = write_layout(tmp_path, layout_doc)
    sample = write(tmp_path, name, data)
    out = tmp_path / "overlay.json"
    argv = ["--layout", layout_path, sample, "--no-text",
            "--overlay-out", str(out)] + (extra or [])
    try:
        layoutcheck.main(argv)
        code = 0
    except SystemExit as e:
        code = e.code
    return json.loads(out.read_text()), code


def test_overlay_out_writes_valid_overlay(tmp_path):
    from bintools.layout_overlay_v1 import validate
    data = make_file([b"a", b"bc"])
    overlay, code = run_overlay(tmp_path, TEST_LAYOUT, data)
    assert code == 0
    assert overlay["schema"] == {"name": "bintools.layout-overlay", "version": 1}
    # Structural and file-aware validation both clean.
    assert validate(overlay).ok
    r = validate(overlay, data)
    assert r.ok
    assert [d.code for d in r.diagnostics] == []
    paths = {rng["path"]: rng for rng in overlay["ranges"]}
    assert paths["magic"]["status"] == "ok"
    assert "records[0].length" in paths


def test_overlay_out_stdout(tmp_path, capsys):
    from bintools.layout_overlay_v1 import validate
    data = make_file([b"x"])
    layout_path = write_layout(tmp_path, TEST_LAYOUT)
    sample = write(tmp_path, "s.bin", data)
    layoutcheck.main(["--layout", layout_path, sample, "--no-text",
                      "--overlay-out", "-"])
    overlay = json.loads(capsys.readouterr().out)
    assert validate(overlay, data).ok


def test_overlay_out_rejects_multiple_files(tmp_path):
    layout_path = write_layout(tmp_path, TEST_LAYOUT)
    a = write(tmp_path, "a.bin", make_file([b"a"]))
    b = write(tmp_path, "b.bin", make_file([b"b"]))
    out = tmp_path / "overlay.json"
    with pytest.raises(SystemExit) as exc:
        layoutcheck.main(["--layout", layout_path, a, b, "--no-text",
                          "--overlay-out", str(out)])
    assert exc.value.code == 2
    assert not out.exists()


def test_overlay_out_on_failed_layout_still_useful(tmp_path):
    from bintools.layout_overlay_v1 import validate
    # Corrupt the magic so validation fails but parsing still resolves ranges.
    data = bytearray(make_file([b"a"]))
    data[0:4] = b"XXXX"
    overlay, code = run_overlay(tmp_path, TEST_LAYOUT, bytes(data))
    assert code == 1                                   # validation failed
    paths = {rng["path"]: rng for rng in overlay["ranges"]}
    assert paths["magic"]["status"] == "error"
    codes = {(d["code"], d.get("path")) for d in overlay["diagnostics"]}
    assert ("value-mismatch", "magic") in codes
    # Overlay is still structurally + file-aware loadable.
    assert validate(overlay, bytes(data)).ok
