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
