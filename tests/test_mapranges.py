# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
import json

import pytest

from bintools import mapranges


def test_parse_label_opts_accepts_repeated_integer_mappings():
    assert mapranges.parse_label_opts(["0xff=ZERO", "0=NONZERO"]) == {
        0xFF: "ZERO",
        0x00: "NONZERO",
    }


def test_parse_label_opts_exits_for_bad_labels():
    with pytest.raises(SystemExit) as exc:
        mapranges.parse_label_opts(["0xff="])

    assert exc.value.code == 2


def test_build_spans_coalesces_by_label_and_reports_partial_bit_counts():
    spans = mapranges.build_spans(
        bytes([0xFF, 0xFF, 0x00, 0xF0, 0xC0, 0x00]),
        mapranges.DEFAULT_LABELS,
        mapranges.DEFAULT_OTHER,
    )

    assert spans == [
        {"start": 0, "end": 1, "end_exclusive": 2, "length": 2, "label": "STABLE"},
        {"start": 2, "end": 2, "end_exclusive": 3, "length": 1, "label": "VARIABLE"},
        {
            "start": 3,
            "end": 4,
            "end_exclusive": 5,
            "length": 2,
            "label": "PARTIAL",
            "bits_min": 2,
            "bits_max": 4,
        },
        {"start": 5, "end": 5, "end_exclusive": 6, "length": 1, "label": "VARIABLE"},
    ]


def test_attach_content_includes_invariant_bytes_by_default():
    spans = mapranges.build_spans(
        bytes([0xFF, 0xFF, 0x00]),
        mapranges.DEFAULT_LABELS,
        mapranges.DEFAULT_OTHER,
    )

    mapranges.attach_content(spans, b"ABC", {"STABLE"}, show_variable=False)

    assert spans[0]["content_hex"] == "41 42"
    assert spans[0]["content_ascii"] == "AB"
    assert spans[0]["varies"] is False
    assert "content_hex" not in spans[1]


def test_attach_content_can_include_variable_sample_bytes():
    spans = mapranges.build_spans(
        bytes([0xFF, 0x00, 0x00]),
        mapranges.DEFAULT_LABELS,
        mapranges.DEFAULT_OTHER,
    )

    mapranges.attach_content(spans, b"ABC", {"STABLE"}, show_variable=True)

    assert spans[1]["content_hex"] == "42 43"
    assert spans[1]["content_ascii"] == "BC"
    assert spans[1]["varies"] is True


def test_render_json_contains_summary_and_spans():
    spans = mapranges.build_spans(b"\xff\x00", mapranges.DEFAULT_LABELS, mapranges.DEFAULT_OTHER)
    rendered = mapranges.render_json("sample.eq", 2, None, spans, mapranges.summarize(spans))

    doc = json.loads(rendered)
    assert doc["map_file"] == "sample.eq"
    assert doc["length"] == 2
    assert doc["labels"] == {
        "STABLE": {"spans": 1, "bytes": 1},
        "VARIABLE": {"spans": 1, "bytes": 1},
    }


def test_main_writes_text_output_for_map_file(tmp_path, capsys):
    map_path = tmp_path / "sample.eq"
    map_path.write_bytes(bytes([0xFF, 0x00, 0x00]))

    mapranges.main([str(map_path), "--no-summary"])

    captured = capsys.readouterr()
    assert "0x00000000..0x00000001  STABLE" in captured.out
    assert "0x00000001..0x00000003  VARIABLE" in captured.out


def test_main_explicit_labels_replace_defaults(tmp_path, capsys):
    map_path = tmp_path / "zero.map"
    map_path.write_bytes(bytes([0xFF, 0x00]))

    mapranges.main([
        str(map_path),
        "--label",
        "0xff=ZERO",
        "--default-label",
        "OTHER",
        "--no-summary",
    ])

    captured = capsys.readouterr()
    assert "ZERO" in captured.out
    assert "OTHER" in captured.out
    assert "STABLE" not in captured.out
    assert "VARIABLE" not in captured.out


def test_main_warns_and_marks_truncated_ref_content(tmp_path, capsys):
    map_path = tmp_path / "sample.eq"
    ref_path = tmp_path / "sample.values"
    map_path.write_bytes(bytes([0xFF, 0xFF, 0xFF]))
    ref_path.write_bytes(b"A")

    mapranges.main([str(map_path), "--ref", str(ref_path), "--no-summary"])

    captured = capsys.readouterr()
    assert "mapranges: warning: ref length 1 != map length 3" in captured.err
    assert "41  |A|  (ref truncated)" in captured.out


def test_main_can_emit_json(tmp_path, capsys):
    map_path = tmp_path / "sample.eq"
    map_path.write_bytes(bytes([0xFF, 0x00]))

    mapranges.main([str(map_path), "--json"])

    captured = capsys.readouterr()
    doc = json.loads(captured.out)
    assert doc["length"] == 2
    assert doc["labels"]["STABLE"] == {"spans": 1, "bytes": 1}
    assert doc["spans"][1]["label"] == "VARIABLE"


def test_render_text_truncates_hex_unless_full_hex_is_enabled():
    spans = mapranges.build_spans(b"\xff" * 5, mapranges.DEFAULT_LABELS,
                                  mapranges.DEFAULT_OTHER)
    mapranges.attach_content(spans, b"ABCDE", {"STABLE"}, show_variable=False)
    agg = mapranges.summarize(spans)

    truncated = mapranges.render_text("sample.eq", 5, None, spans, agg,
                                      max_hex=2, full_hex=False,
                                      no_summary=True)
    full = mapranges.render_text("sample.eq", 5, None, spans, agg,
                                 max_hex=2, full_hex=True,
                                 no_summary=True)

    assert "41 42  |AB|  ... (+3 more)" in truncated
    assert "41 42 43 44 45  |ABCDE|" in full


def test_main_rejects_zero_max_hex(tmp_path):
    map_path = tmp_path / "sample.eq"
    map_path.write_bytes(b"\xff")

    with pytest.raises(SystemExit) as exc:
        mapranges.main([str(map_path), "--max-hex", "0"])

    assert exc.value.code == 2
