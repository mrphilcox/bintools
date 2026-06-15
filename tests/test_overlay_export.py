# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Unit tests for bintools.overlay_export (layout-overlay-v1 export).

These call build_layout_overlay directly against a real layoutcheck parse so we
exercise the resolved field tree, then validate the result with the package
validator both structurally and file-aware. The fixture deliberately avoids
fixed-width assumptions (3-byte magic, big-endian u16, an unaligned u32) so a
hidden hard-coded magic/header/scalar width would surface.
"""

import json
import struct

from bintools import layoutcheck
from bintools.layout_overlay_v1 import validate
from bintools.overlay_export import build_layout_overlay, write_layout_overlay


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def overlay_for(tmp_path, layout_doc, data):
    """Parse `data` against `layout_doc` and return (overlay, result)."""
    lp = tmp_path / "layout.json"
    lp.write_text(json.dumps(layout_doc))
    layout = layoutcheck.load_layout(str(lp))
    result = layoutcheck.parse_file("sample.bin", data, layout,
                                    layout.end_mode, 20)
    return build_layout_overlay(layout, result, data), result


def by_path(overlay):
    return {r["path"]: r for r in overlay["ranges"]}


# An intentionally irregular format: 3-byte ASCII magic, a big-endian u16 count,
# a signed i16, an unaligned little-endian u64, an ascii string, alignment
# padding, then count-driven records of (u8 length, payload).
ODD_LAYOUT = {
    "name": "odd_fmt",
    "endian": "little",
    "fields": [
        {"name": "magic", "type": "bytes", "offset": 0, "value_hex": "464d54"},
        {"name": "count", "type": "u16", "endian": "big", "offset": 3},
        {"name": "sig", "type": "i16", "offset": 5, "equals": -2},
        {"name": "big", "type": "u64", "offset": 7, "equals": 2 ** 60},
        {"name": "name", "type": "string", "offset": 15, "value": "hi"},
        {"name": "pad", "type": "padding", "align": 4},
        {"name": "records", "type": "repeat", "count_from": "count", "fields": [
            {"name": "length", "type": "u8"},
            {"name": "payload", "type": "bytes", "length_from": "length"},
        ]},
    ],
    "end": {"mode": "eof"},
}


def make_odd(count=2, sig=-2, big=2 ** 60, magic=b"FMT", payloads=(b"a", b"bc")):
    out = magic
    out += struct.pack(">H", count)
    out += struct.pack("<h", sig)
    out += struct.pack("<Q", big)
    out += b"hi"
    # cursor is at 17; align(4) -> 3 pad bytes to reach 20.
    rem = len(out) % 4
    out += b"\x00" * ((4 - rem) % 4)
    for p in payloads:
        out += struct.pack("<B", len(p)) + p
    return out


# ---------------------------------------------------------------------------
# Schema identity + validation
# ---------------------------------------------------------------------------

def test_schema_name_and_version(tmp_path):
    overlay, _ = overlay_for(tmp_path, ODD_LAYOUT, make_odd())
    assert overlay["schema"] == {"name": "bintools.layout-overlay", "version": 1}
    assert overlay["name"] == "odd_fmt"


def test_structural_validation_is_clean(tmp_path):
    overlay, _ = overlay_for(tmp_path, ODD_LAYOUT, make_odd())
    r = validate(overlay)
    assert r.ok
    assert [d.code for d in r.diagnostics] == []


def test_file_aware_validation_is_clean(tmp_path):
    data = make_odd()
    overlay, _ = overlay_for(tmp_path, ODD_LAYOUT, data)
    r = validate(overlay, data)
    assert r.ok
    assert [d.code for d in r.diagnostics] == []


def test_source_metadata_matches_file(tmp_path):
    import hashlib
    data = make_odd()
    overlay, _ = overlay_for(tmp_path, ODD_LAYOUT, data)
    assert overlay["source_size"] == len(data)
    assert overlay["source_sha256"] == hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# Paths, offsets, lengths
# ---------------------------------------------------------------------------

def test_paths_are_present_and_unique(tmp_path):
    overlay, _ = overlay_for(tmp_path, ODD_LAYOUT, make_odd())
    paths = [r["path"] for r in overlay["ranges"]]
    assert all(paths)
    assert len(paths) == len(set(paths))
    # Repeat records get indexed paths; the container itself is not a range.
    assert "records[0].length" in paths
    assert "records[1].payload" in paths
    assert "records" not in paths


def test_offsets_and_lengths_are_correct(tmp_path):
    overlay, _ = overlay_for(tmp_path, ODD_LAYOUT, make_odd())
    ranges = by_path(overlay)
    assert (ranges["magic"]["offset"], ranges["magic"]["length"]) == (0, 3)
    assert (ranges["count"]["offset"], ranges["count"]["length"]) == (3, 2)
    assert (ranges["sig"]["offset"], ranges["sig"]["length"]) == (5, 2)
    assert (ranges["big"]["offset"], ranges["big"]["length"]) == (7, 8)
    # records start at offset 20 (after 3 alignment-pad bytes).
    assert ranges["records[0].length"]["offset"] == 20


# ---------------------------------------------------------------------------
# Type mapping
# ---------------------------------------------------------------------------

def test_type_mapping_respects_endianness_and_width(tmp_path):
    overlay, _ = overlay_for(tmp_path, ODD_LAYOUT, make_odd())
    ranges = by_path(overlay)
    assert ranges["count"]["type"] == "u16be"      # explicit big-endian override
    assert ranges["big"]["type"] == "u64le"        # layout default little-endian
    assert ranges["records[0].length"]["type"] == "u8"
    assert ranges["name"]["type"] == "ascii"
    assert ranges["pad"]["type"] == "bytes"


def test_signed_int_maps_to_bytes_with_signed_decoded(tmp_path):
    overlay, _ = overlay_for(tmp_path, ODD_LAYOUT, make_odd())
    sig = by_path(overlay)["sig"]
    assert sig["type"] == "bytes"
    assert sig["kind"] == "integer"
    assert sig["decoded"] == -2


def test_kind_detects_count_and_length_references(tmp_path):
    overlay, _ = overlay_for(tmp_path, ODD_LAYOUT, make_odd())
    ranges = by_path(overlay)
    assert ranges["count"]["kind"] == "count"
    assert ranges["records[0].length"]["kind"] == "length"
    assert ranges["magic"]["kind"] == "identifier"


def test_large_u64_decoded_as_string(tmp_path):
    overlay, _ = overlay_for(tmp_path, ODD_LAYOUT, make_odd())
    big = by_path(overlay)["big"]
    assert big["decoded"] == str(2 ** 60)
    assert isinstance(big["decoded"], str)


# ---------------------------------------------------------------------------
# Status mapping
# ---------------------------------------------------------------------------

def test_status_ok_for_checked_field(tmp_path):
    overlay, _ = overlay_for(tmp_path, ODD_LAYOUT, make_odd())
    ranges = by_path(overlay)
    assert ranges["magic"]["status"] == "ok"     # value_hex checked
    assert ranges["big"]["status"] == "ok"        # equals checked
    assert ranges["pad"]["status"] == "ok"        # padding always checked


def test_status_unchecked_for_unconstrained_field(tmp_path):
    overlay, _ = overlay_for(tmp_path, ODD_LAYOUT, make_odd())
    ranges = by_path(overlay)
    # count has no equals/min/max, so nothing was actually validated.
    assert ranges["count"]["status"] == "unchecked"


def test_status_error_and_diagnostic_on_mismatch(tmp_path):
    # Wrong magic + wrong signed value: both ranges resolve, both fail.
    data = make_odd(sig=5, magic=b"ZZZ")
    overlay, _ = overlay_for(tmp_path, ODD_LAYOUT, data)
    ranges = by_path(overlay)
    assert ranges["magic"]["status"] == "error"
    assert ranges["sig"]["status"] == "error"
    codes = {(d["code"], d.get("path")) for d in overlay["diagnostics"]}
    assert ("value-mismatch", "magic") in codes
    assert ("value-mismatch", "sig") in codes
    # An overlay with errors is still loadable.
    assert validate(overlay, data).ok


# ---------------------------------------------------------------------------
# Raw byte previews
# ---------------------------------------------------------------------------

def test_preview_is_lowercase_hex(tmp_path):
    overlay, _ = overlay_for(tmp_path, ODD_LAYOUT, make_odd())
    magic = by_path(overlay)["magic"]
    assert magic["raw_hex_preview"] == "464d54"
    assert magic["raw_hex_preview"] == magic["raw_hex_preview"].lower()


def test_preview_capped_for_large_ranges(tmp_path):
    layout = {
        "name": "blob", "endian": "little",
        "fields": [
            {"name": "len", "type": "u8", "offset": 0},
            {"name": "body", "type": "bytes", "length_from": "len"},
        ],
        "end": {"mode": "eof"},
    }
    data = bytes([100]) + bytes(100)           # body is 100 bytes > 64-byte cap
    overlay, _ = overlay_for(tmp_path, layout, data)
    body = by_path(overlay)["body"]
    assert body["length"] == 100
    assert "raw_hex_preview" not in body
    # Still valid (no preview to disagree with the file).
    assert validate(overlay, data).ok


def test_zero_length_range_carries_no_preview(tmp_path):
    layout = {
        "name": "z", "endian": "little",
        "fields": [
            {"name": "len", "type": "u8", "offset": 0},
            {"name": "body", "type": "bytes", "length_from": "len"},
        ],
        "end": {"mode": "eof"},
    }
    data = bytes([0])                          # empty payload -> zero-length range
    overlay, _ = overlay_for(tmp_path, layout, data)
    body = by_path(overlay)["body"]
    assert body["length"] == 0
    assert "raw_hex_preview" not in body
    assert "expected_hex" not in body
    r = validate(overlay, data)
    assert r.ok
    assert [d.code for d in r.diagnostics] == []


# ---------------------------------------------------------------------------
# Writer
# ---------------------------------------------------------------------------

def test_write_layout_overlay_roundtrips(tmp_path):
    overlay, _ = overlay_for(tmp_path, ODD_LAYOUT, make_odd())
    out = tmp_path / "overlay.json"
    write_layout_overlay(overlay, str(out))
    assert json.loads(out.read_text()) == overlay


def test_write_layout_overlay_stdout(tmp_path, capsys):
    overlay, _ = overlay_for(tmp_path, ODD_LAYOUT, make_odd())
    write_layout_overlay(overlay, "-")
    printed = capsys.readouterr().out
    assert json.loads(printed) == overlay
