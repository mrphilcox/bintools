#!/usr/bin/env python3
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""overlay_export -- turn a layoutcheck result into a layout-overlay-v1 document.

layoutcheck validates a binary against a declarative layout and, as a side
effect, resolves a concrete offset/length/type/value for every field it parsed.
This module reshapes that resolved field tree into a `bintools.layout-overlay`
version 1 JSON document (see docs/layout-overlay-v1.md) so that multihex -- which
already consumes such overlays -- can annotate the same binary.

The overlay is a *concrete resolved annotation for one file*. It is intentionally
conservative: it never invents structure layoutcheck did not parse, marks a range
`ok` only when layoutcheck actually checked a constraint, and pushes validation
failures into machine-readable diagnostics.

Pure standard library. No third-party dependencies.
"""

import hashlib
import json

SCHEMA_NAME = "bintools.layout-overlay"
SCHEMA_VERSION = 1

# (size in bytes, signed) for each layoutcheck scalar type, mirroring
# layoutcheck.SCALAR_TYPES. Kept local so this module has no import cycle with
# the tool that calls it.
SCALAR_TYPES = {
    "u8": (1, False), "u16": (2, False), "u32": (4, False), "u64": (8, False),
    "i8": (1, True), "i16": (2, True), "i32": (4, True), "i64": (8, True),
}

# Largest integer a JSON consumer can hold without precision loss; bigger values
# are emitted as strings per the schema's SHOULD.
_JSON_INT_SAFE_MAX = (1 << 53) - 1

# Only emit a raw byte preview for small ranges so overlays stay compact.
_PREVIEW_MAX = 64

# layoutcheck scalar name + endian -> recognized layout-overlay-v1 unsigned type.
_UNSIGNED_TYPE = {
    ("u8", "little"): "u8", ("u8", "big"): "u8",
    ("u16", "little"): "u16le", ("u16", "big"): "u16be",
    ("u32", "little"): "u32le", ("u32", "big"): "u32be",
    ("u64", "little"): "u64le", ("u64", "big"): "u64be",
}

# Error message (as emitted by layoutcheck) -> stable diagnostic code. An empty
# message is the bare equals mismatch.
_ERROR_CODES = {
    "": "value-mismatch",
    "read past EOF": "read-past-eof",
    "below min": "value-below-min",
    "above max": "value-above-max",
    "padding byte mismatch": "padding-mismatch",
    "trailing bytes after layout": "trailing-bytes",
    "offset past EOF": "offset-past-eof",
    "negative length": "negative-length",
    "negative repeat count": "negative-repeat-count",
}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def build_layout_overlay(layout, result, data):
    """Build a layout-overlay-v1 dict for one checked file.

    `layout` is the parsed Layout (for endianness + which fields carried a
    constraint), `result` is the FileResult from layoutcheck.parse_file, and
    `data` is the raw bytes of the file (for previews + source hashing).
    """
    error_paths = {e.field_path for e in result.errors}
    ref_count, ref_len = _reference_names(layout.fields)

    ranges = []
    _walk_fields(layout.fields, result.fields, "", ranges, data,
                 layout.endian, error_paths, ref_count, ref_len)

    overlay = {
        "schema": {"name": SCHEMA_NAME, "version": SCHEMA_VERSION},
        "name": layout.name,
        "source_file": result.path,
        "source_size": len(data),
        "source_sha256": hashlib.sha256(data).hexdigest(),
        "ranges": ranges,
        "diagnostics": _build_diagnostics(result),
    }
    return overlay


def write_layout_overlay(overlay, path_or_stdout):
    """Write `overlay` as pretty JSON; '-' writes to stdout."""
    text = json.dumps(overlay, indent=2)
    if path_or_stdout == "-":
        print(text)
        return
    with open(path_or_stdout, "w") as f:
        f.write(text + "\n")


# ---------------------------------------------------------------------------
# Field tree -> ranges
# ---------------------------------------------------------------------------

def _reference_names(specs):
    """Collect field names referenced by count_from / length_from anywhere."""
    counts, lengths = set(), set()

    def visit(fields):
        for spec in fields:
            if spec.count_from:
                counts.add(spec.count_from)
            if spec.length_from:
                lengths.add(spec.length_from)
            if spec.fields:
                visit(spec.fields)

    visit(specs)
    return counts, lengths


def _walk_fields(specs, fields, prefix, ranges, data, endian,
                 error_paths, ref_count, ref_len):
    # `fields` (resolved) mirrors `specs` in order; zip truncates safely if a
    # parse halted before the whole spec list was consumed.
    for spec, fld in zip(specs, fields):
        path = prefix + spec.name
        if spec.type == "repeat":
            # A repeat is a derived group, not a range; descend into records.
            for idx, record in enumerate(fld.get("records", [])):
                _walk_fields(spec.fields, record, "%s[%d]." % (path, idx),
                             ranges, data, endian, error_paths,
                             ref_count, ref_len)
            continue
        ranges.append(_make_range(spec, fld, path, data, endian,
                                  error_paths, ref_count, ref_len))


def _make_range(spec, fld, path, data, endian, error_paths,
                ref_count, ref_len):
    offset = fld["offset"]
    rng = {"path": path, "offset": offset, "label": spec.name}

    otype, length, kind, decoded, expected_hex = _interpret(
        spec, fld, endian, ref_count, ref_len)

    rng["length"] = length
    rng["kind"] = kind
    rng["type"] = otype
    if decoded is not None:
        rng["decoded"] = decoded
    if expected_hex is not None and length > 0:
        rng["expected_hex"] = expected_hex
    preview = _preview(data, offset, length)
    if preview is not None:
        rng["raw_hex_preview"] = preview
    rng["status"] = _status(spec, path, error_paths)
    return rng


def _interpret(spec, fld, endian, ref_count, ref_len):
    """Return (overlay_type, length, kind, decoded, expected_hex)."""
    t = spec.type
    if t in SCALAR_TYPES:
        size, signed = SCALAR_TYPES[t]
        field_endian = spec.endian or endian
        value = fld["value"]
        kind = _scalar_kind(spec.name, ref_count, ref_len)
        decoded = _encode_int(value)
        expected_hex = None
        if spec.equals is not None:
            expected_hex = int(spec.equals).to_bytes(size, field_endian,
                                                      signed=signed).hex()
        # Signed integers have no v1 type; fall back to bytes but keep the value.
        otype = "bytes" if signed else _UNSIGNED_TYPE[(t, field_endian)]
        return otype, size, kind, decoded, expected_hex

    if t == "bytes":
        length = fld["length"]
        kind = "identifier" if spec.value_hex else "bytes"
        expected_hex = spec.value_hex.lower() if spec.value_hex else None
        return "bytes", length, kind, None, expected_hex

    if t == "string":
        length = fld["length"]
        otype = _text_type(spec.encoding)
        expected_hex = spec.value.encode(spec.encoding).hex()
        return otype, length, "ascii", _decode_text(spec.value), expected_hex

    if t == "padding":
        length = fld["length"]
        expected_hex = (bytes([spec.pad_value]) * length).hex()
        return "bytes", length, "padding", None, expected_hex

    # Should not happen (all layoutcheck types handled); be conservative.
    return "bytes", fld.get("length", 0), "bytes", None, None


def _scalar_kind(name, ref_count, ref_len):
    if name in ref_count:
        return "count"
    if name in ref_len:
        return "length"
    return "integer"


def _text_type(encoding):
    enc = (encoding or "").lower().replace("-", "").replace("_", "")
    if enc in ("ascii", "usascii"):
        return "ascii"
    if enc in ("utf8",):
        return "utf8"
    return "bytes"


def _decode_text(value):
    # The expected text is what layoutcheck compares against; show it as-is.
    return value


def _encode_int(value):
    if isinstance(value, int) and not (-_JSON_INT_SAFE_MAX
                                       <= value <= _JSON_INT_SAFE_MAX):
        return str(value)
    return value


def _preview(data, offset, length):
    if length <= 0 or length > _PREVIEW_MAX:
        return None
    if offset < 0 or offset + length > len(data):
        return None
    return data[offset:offset + length].hex()


def _status(spec, path, error_paths):
    if path in error_paths:
        return "error"
    return "ok" if _is_checked(spec) else "unchecked"


def _is_checked(spec):
    if spec.type in SCALAR_TYPES:
        return (spec.equals is not None or spec.minimum is not None
                or spec.maximum is not None)
    if spec.type == "bytes":
        return spec.value_hex is not None
    if spec.type in ("string", "padding"):
        return True
    return False


# ---------------------------------------------------------------------------
# Diagnostics
# ---------------------------------------------------------------------------

def _build_diagnostics(result):
    diags = []
    for e in result.errors:
        diag = {
            "severity": "error",
            "code": _error_code(e.message),
            "message": e.describe(),
            "offset": e.offset,
        }
        # `<end>` and similar synthetic paths are not valid overlay paths.
        if e.field_path and not e.field_path.startswith("<"):
            diag["path"] = e.field_path
        diags.append(diag)
    for w in result.warnings:
        diags.append({
            "severity": "warning",
            "code": _warning_code(w),
            "message": w,
        })
    return diags


def _error_code(message):
    if message in _ERROR_CODES:
        return _ERROR_CODES[message]
    if message.startswith("repeat record"):
        return "zero-width-record"
    return "layout-error"


def _warning_code(message):
    if "moves backward" in message:
        return "offset-backward"
    if "truncated" in message:
        return "errors-truncated"
    return "layout-warning"
