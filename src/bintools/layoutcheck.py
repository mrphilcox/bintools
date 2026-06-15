#!/usr/bin/env python3
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""layoutcheck -- validate a hypothesized binary layout against sample files.

Once the discovery tools have suggested a structure -- fieldscan flags a u32 at
0x04, payloadscan shows the body starts at 0x14, offsetstats says 0x00..0x03 is
a stable "TEST" -- you still have to prove the guess holds. layoutcheck takes a
small declarative layout spec and a set of sample files and answers, per file:
does it parse cleanly, do the fixed/magic/reserved bytes match, do length and
count fields agree with the bytes that follow, and does parsing land exactly on
EOF? It reports precisely where each sample fails.

This tool produces EVIDENCE, not a verdict. It checks whether samples FIT a
layout you wrote; it does NOT discover the layout and does NOT prove semantic
meaning. Pair it with fieldscan / payloadscan (candidate fields), offsetstats /
bindiffmap / mapranges (stability), and maskdiff / bindelta (byte diffs).

What it does:
  * Validate one or more binary files against a JSON layout spec.
  * Fixed bytes/magic/reserved, scalar integers (u8..u64 / i8..i64, little or
    big endian), with equals / min / max checks.
  * Length-prefixed payloads (length_from) and count-driven records (count_from).
  * Padding/alignment checks (align to a boundary or an explicit length).
  * Report per-file pass/fail with exact mismatch offsets, and whether parsing
    ends at EOF or leaves trailing bytes.
  * Emit human-readable text, CSV, and JSON.

What it does NOT do: discover layouts, evaluate arbitrary expressions, handle
conditionals/compression/checksums, run targets, or generate corpora/reports.

Layout spec (JSON; only JSON is supported in v1 -- no third-party deps):

    {
      "name": "bin_out",
      "endian": "little",
      "fields": [
        {"name": "magic", "type": "bytes", "offset": 0, "value_hex": "54455354"},
        {"name": "record_count", "type": "u32", "offset": 4},
        {"name": "reserved", "type": "u32", "offset": 12, "equals": 0},
        {"name": "records", "type": "repeat", "count_from": "record_count",
         "fields": [
           {"name": "length", "type": "u32"},
           {"name": "payload", "type": "bytes", "length_from": "length"},
           {"name": "padding", "type": "padding", "align": 4, "value": 0}
         ]}
      ],
      "end": {"mode": "eof"}
    }

Pure standard library. No third-party dependencies.

Exit status:
    0  every file validated successfully
    1  one or more files failed layout validation
    2  usage or configuration error (bad layout, no/unreadable inputs)
"""

import argparse
import csv
import json
import sys
from dataclasses import dataclass, field

from bintools.overlay_export import build_layout_overlay, write_layout_overlay

# (size in bytes, signed) for each scalar type name.
SCALAR_TYPES = {
    "u8": (1, False), "u16": (2, False), "u32": (4, False), "u64": (8, False),
    "i8": (1, True), "i16": (2, True), "i32": (4, True), "i64": (8, True),
}
VALID_TYPES = set(SCALAR_TYPES) | {"bytes", "string", "padding", "repeat"}
VALID_ENDIAN = ("little", "big")

# CSV columns -- one flat row per file. Shared with the JSON flat summary.
FIELDS = [
    "path", "size", "ok", "error_count", "warning_count", "final_offset",
    "trailing_bytes", "fields_parsed", "records_parsed", "first_error",
]


def warn(msg):
    print("layoutcheck: warning: " + msg, file=sys.stderr)


def die(msg):
    print("layoutcheck: error: " + msg, file=sys.stderr)
    sys.exit(2)


class LayoutError(Exception):
    """Raised while validating the layout spec; turned into a die() by main."""


class _Halt(Exception):
    """Internal: a structural failure (EOF, bad reference) stops this file."""


# ---------------------------------------------------------------------------
# Layout spec data model + validation
# ---------------------------------------------------------------------------

@dataclass
class FieldSpec:
    name: str
    type: str
    offset: int = None
    endian: str = None
    # scalar
    equals: int = None
    minimum: int = None
    maximum: int = None
    # bytes / string
    length: int = None
    length_from: str = None
    value_hex: str = None
    value: str = None          # expected text (string fields)
    encoding: str = "ascii"
    # padding
    align: int = None
    pad_value: int = 0
    # repeat
    count_from: str = None
    fields: list = field(default_factory=list)


@dataclass
class Layout:
    name: str
    endian: str
    fields: list
    end_mode: str


def _require(cond, msg):
    if not cond:
        raise LayoutError(msg)


def _opt_int(obj, key, where):
    if key not in obj:
        return None
    v = obj[key]
    _require(isinstance(v, int) and not isinstance(v, bool),
             "%s: %r must be an integer" % (where, key))
    return v


def _build_field(obj, where):
    _require(isinstance(obj, dict), "%s must be an object" % where)
    name = obj.get("name")
    _require(isinstance(name, str) and name, "%s: missing field name" % where)
    where = "field %r" % name
    ftype = obj.get("type")
    _require(isinstance(ftype, str), "%s: missing field type" % where)
    _require(ftype in VALID_TYPES,
             "%s: unknown type %r (expected one of %s)"
             % (where, ftype, ", ".join(sorted(VALID_TYPES))))

    spec = FieldSpec(name=name, type=ftype)
    spec.offset = _opt_int(obj, "offset", where)
    _require(spec.offset is None or spec.offset >= 0,
             "%s: offset must be >= 0" % where)
    if "endian" in obj:
        _require(obj["endian"] in VALID_ENDIAN,
                 "%s: endian must be 'little' or 'big'" % where)
        spec.endian = obj["endian"]

    if ftype in SCALAR_TYPES:
        spec.equals = _opt_int(obj, "equals", where)
        spec.minimum = _opt_int(obj, "min", where)
        spec.maximum = _opt_int(obj, "max", where)
    elif ftype == "bytes":
        spec.length = _opt_int(obj, "length", where)
        if "length_from" in obj:
            _require(isinstance(obj["length_from"], str),
                     "%s: length_from must be a field name" % where)
            spec.length_from = obj["length_from"]
        if "value_hex" in obj:
            spec.value_hex = _parse_hex(obj["value_hex"], where)
        _require(spec.length is not None or spec.length_from is not None
                 or spec.value_hex is not None,
                 "%s: bytes field needs length, length_from, or value_hex"
                 % where)
    elif ftype == "string":
        _require(isinstance(obj.get("value"), str),
                 "%s: string field needs a 'value'" % where)
        spec.value = obj["value"]
        spec.encoding = obj.get("encoding", "ascii")
        try:
            spec.value.encode(spec.encoding)
        except (LookupError, UnicodeError) as e:
            raise LayoutError("%s: bad encoding/value: %s" % (where, e))
    elif ftype == "padding":
        spec.length = _opt_int(obj, "length", where)
        spec.align = _opt_int(obj, "align", where)
        _require(spec.length is not None or spec.align is not None,
                 "%s: padding field needs 'align' or 'length'" % where)
        _require(spec.align is None or spec.align > 0,
                 "%s: align must be > 0" % where)
        pv = _opt_int(obj, "value", where)
        spec.pad_value = 0 if pv is None else pv
        _require(0 <= spec.pad_value <= 255,
                 "%s: padding value must be 0..255" % where)
    elif ftype == "repeat":
        _require(isinstance(obj.get("count_from"), str),
                 "%s: repeat field needs 'count_from'" % where)
        spec.count_from = obj["count_from"]
        sub = obj.get("fields")
        _require(isinstance(sub, list) and sub,
                 "%s: repeat field needs a non-empty 'fields' list" % where)
        spec.fields = [_build_field(f, "%s -> nested field" % where)
                       for f in sub]
    return spec


def validate_layout_spec(doc):
    """Turn a parsed JSON document into a Layout, raising LayoutError on error."""
    _require(isinstance(doc, dict), "layout must be a JSON object")
    name = doc.get("name", "layout")
    _require(isinstance(name, str), "layout 'name' must be a string")
    endian = doc.get("endian", "little")
    _require(endian in VALID_ENDIAN, "layout endian must be 'little' or 'big'")
    raw_fields = doc.get("fields")
    _require(isinstance(raw_fields, list) and raw_fields,
             "layout needs a non-empty 'fields' list")
    fields = [_build_field(f, "field #%d" % i) for i, f in enumerate(raw_fields)]

    end_mode = "eof"
    if "end" in doc:
        end = doc["end"]
        _require(isinstance(end, dict), "'end' must be an object")
        end_mode = end.get("mode", "eof")
        _require(end_mode in ("eof", "allow_trailing"),
                 "end mode must be 'eof' or 'allow_trailing'")
    return Layout(name=name, endian=endian, fields=fields, end_mode=end_mode)


def _parse_hex(text, where):
    _require(isinstance(text, str), "%s: value_hex must be a string" % where)
    cleaned = text.strip().replace(" ", "")
    try:
        bytes.fromhex(cleaned)
    except ValueError:
        raise LayoutError("%s: value_hex %r is not valid hex" % (where, text))
    return cleaned


def load_layout(path):
    try:
        with open(path, "r") as f:
            raw = f.read()
    except OSError as e:
        die("cannot read layout %r: %s" % (path, e))
    try:
        doc = json.loads(raw)
    except json.JSONDecodeError as e:
        die("layout %r is not valid JSON: %s" % (path, e))
    if path.endswith((".yaml", ".yml")):
        warn("%r parsed as JSON; YAML is not supported in this version" % path)
    try:
        return validate_layout_spec(doc)
    except LayoutError as e:
        die("invalid layout %r: %s" % (path, e))


# ---------------------------------------------------------------------------
# Validation result data model
# ---------------------------------------------------------------------------

@dataclass
class ValError:
    field_path: str
    offset: int
    message: str = ""
    expected: str = ""
    actual: str = ""
    repeat_index: int = None

    def describe(self):
        if self.expected != "" or self.actual != "":
            detail = "expected %s, got %s" % (self.expected, self.actual)
            return "%s: %s" % (self.message, detail) if self.message else detail
        return self.message


@dataclass
class FileResult:
    path: str
    size: int
    ok: bool = True
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    final_offset: int = 0
    trailing_bytes: int = 0
    fields_parsed: int = 0
    records_parsed: int = 0
    fields: list = field(default_factory=list)


# ---------------------------------------------------------------------------
# Parser / validator engine
# ---------------------------------------------------------------------------

class ParseContext:
    def __init__(self, buf, layout, max_errors):
        self.buf = buf
        self.cursor = 0
        self.endian = layout.endian
        self.max_errors = max_errors
        self.errors = []
        self.warnings = []
        self.scopes = [{}]          # scope stack; [0] is global
        self.fields_parsed = 0
        self.records_parsed = 0
        self.truncated = False
        self.halted = False


def record_error(ctx, path, offset, message="", expected="", actual="",
                 repeat_index=None):
    if len(ctx.errors) < ctx.max_errors:
        ctx.errors.append(ValError(path, offset, message, str(expected),
                                   str(actual), repeat_index))
    else:
        ctx.truncated = True


def resolve_reference(name, ctx, path, offset, repeat_index):
    """Look up a previously parsed integer field, innermost scope first."""
    for scope in reversed(ctx.scopes):
        if name in scope:
            val = scope[name]
            if not isinstance(val, int) or isinstance(val, bool):
                record_error(ctx, path, offset,
                             "reference %r is not an integer" % name,
                             repeat_index=repeat_index)
                raise _Halt
            return val
    record_error(ctx, path, offset, "reference to unknown field %r" % name,
                 repeat_index=repeat_index)
    raise _Halt


def _check_eof(ctx, path, offset, need, repeat_index):
    if offset + need > len(ctx.buf):
        avail = max(0, len(ctx.buf) - offset)
        record_error(ctx, path, offset, "read past EOF",
                     expected="%d byte(s)" % need,
                     actual="%d available" % avail, repeat_index=repeat_index)
        raise _Halt


def parse_scalar(spec, ctx, path, repeat_index):
    size, signed = SCALAR_TYPES[spec.type]
    start = ctx.cursor
    _check_eof(ctx, path, start, size, repeat_index)
    endian = spec.endian or ctx.endian
    val = int.from_bytes(ctx.buf[start:start + size], endian, signed=signed)
    ctx.cursor += size
    ctx.scopes[-1][spec.name] = val
    if spec.equals is not None and val != spec.equals:
        record_error(ctx, path, start, expected=spec.equals, actual=val,
                     repeat_index=repeat_index)
    if spec.minimum is not None and val < spec.minimum:
        record_error(ctx, path, start, "below min",
                     expected=">= %d" % spec.minimum, actual=val,
                     repeat_index=repeat_index)
    if spec.maximum is not None and val > spec.maximum:
        record_error(ctx, path, start, "above max",
                     expected="<= %d" % spec.maximum, actual=val,
                     repeat_index=repeat_index)
    return {"name": spec.name, "offset": start, "type": spec.type, "value": val}


def parse_bytes(spec, ctx, path, repeat_index):
    start = ctx.cursor
    expected = bytes.fromhex(spec.value_hex) if spec.value_hex else None
    if spec.length is not None:
        length = spec.length
    elif spec.length_from is not None:
        length = resolve_reference(spec.length_from, ctx, path, start,
                                   repeat_index)
    else:
        length = len(expected)
    if length < 0:
        record_error(ctx, path, start, "negative length", actual=length,
                     repeat_index=repeat_index)
        raise _Halt
    _check_eof(ctx, path, start, length, repeat_index)
    data = ctx.buf[start:start + length]
    ctx.cursor += length
    ctx.scopes[-1][spec.name] = data
    if expected is not None and data != expected:
        record_error(ctx, path, start, expected=expected.hex(),
                     actual=data.hex(), repeat_index=repeat_index)
    return {"name": spec.name, "offset": start, "type": "bytes",
            "length": length, "value_hex": data.hex()}


def parse_string(spec, ctx, path, repeat_index):
    start = ctx.cursor
    expected = spec.value.encode(spec.encoding)
    length = len(expected)
    _check_eof(ctx, path, start, length, repeat_index)
    data = ctx.buf[start:start + length]
    ctx.cursor += length
    ctx.scopes[-1][spec.name] = data
    if data != expected:
        try:
            got = data.decode(spec.encoding)
        except UnicodeError:
            got = data.hex()
        record_error(ctx, path, start, expected=repr(spec.value),
                     actual=repr(got), repeat_index=repeat_index)
    return {"name": spec.name, "offset": start, "type": "string",
            "length": length, "value": spec.value}


def parse_padding(spec, ctx, path, repeat_index):
    start = ctx.cursor
    if spec.length is not None:
        length = spec.length
    else:
        rem = start % spec.align
        length = (spec.align - rem) % spec.align
    _check_eof(ctx, path, start, length, repeat_index)
    data = ctx.buf[start:start + length]
    ctx.cursor += length
    for i, b in enumerate(data):
        if b != spec.pad_value:
            record_error(ctx, path, start + i, "padding byte mismatch",
                         expected="%02x" % spec.pad_value, actual="%02x" % b,
                         repeat_index=repeat_index)
            break
    return {"name": spec.name, "offset": start, "type": "padding",
            "length": length}


def parse_repeat(spec, ctx, path, repeat_index):
    start = ctx.cursor
    count = resolve_reference(spec.count_from, ctx, path, start, repeat_index)
    if count < 0:
        record_error(ctx, path, start, "negative repeat count", actual=count,
                     repeat_index=repeat_index)
        raise _Halt
    records = []
    for idx in range(count):
        before = ctx.cursor
        ctx.scopes.append({})
        try:
            rec = parse_fields(spec.fields, ctx, "%s[%d]." % (path, idx), idx)
        finally:
            ctx.scopes.pop()
        ctx.records_parsed += 1
        records.append(rec)
        if ctx.cursor == before:
            # Zero-width records would loop forever on an attacker-set count.
            record_error(ctx, path, ctx.cursor,
                         "repeat record %d consumed 0 bytes" % idx,
                         repeat_index=idx)
            raise _Halt
    return {"name": spec.name, "offset": start, "type": "repeat",
            "count": count, "records": records}


_DISPATCH = {"bytes": parse_bytes, "string": parse_string,
             "padding": parse_padding, "repeat": parse_repeat}


def parse_field(spec, ctx, path_prefix, repeat_index):
    path = path_prefix + spec.name
    if spec.offset is not None:
        if spec.offset > len(ctx.buf):
            record_error(ctx, path, spec.offset, "offset past EOF",
                         expected="<= %d" % len(ctx.buf), actual=spec.offset,
                         repeat_index=repeat_index)
            raise _Halt
        if spec.offset < ctx.cursor:
            ctx.warnings.append(
                "%s: offset 0x%x moves backward from 0x%x"
                % (path, spec.offset, ctx.cursor))
        ctx.cursor = spec.offset
    if spec.type in SCALAR_TYPES:
        result = parse_scalar(spec, ctx, path, repeat_index)
    else:
        result = _DISPATCH[spec.type](spec, ctx, path, repeat_index)
    if spec.type != "repeat":
        ctx.fields_parsed += 1
    return result


def parse_fields(specs, ctx, path_prefix, repeat_index):
    out = []
    for spec in specs:
        out.append(parse_field(spec, ctx, path_prefix, repeat_index))
    return out


def parse_file(path, buf, layout, end_mode, max_errors):
    ctx = ParseContext(buf, layout, max_errors)
    try:
        fields = parse_fields(layout.fields, ctx, "", None)
    except _Halt:
        ctx.halted = True
        fields = []

    final = ctx.cursor
    trailing = len(buf) - final
    if not ctx.halted and trailing > 0 and end_mode == "eof":
        record_error(ctx, "<end>", final, "trailing bytes after layout",
                     expected="EOF at 0x%x" % final,
                     actual="%d trailing byte(s)" % trailing)
    if ctx.truncated:
        ctx.warnings.append("errors truncated at --max-errors=%d" % max_errors)

    return FileResult(
        path=path, size=len(buf), ok=not ctx.errors, errors=ctx.errors,
        warnings=ctx.warnings, final_offset=final, trailing_bytes=trailing,
        fields_parsed=ctx.fields_parsed, records_parsed=ctx.records_parsed,
        fields=fields,
    )


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

def fmt_off(offset, base):
    return "0x%08x" % offset if base == "hex" else str(offset)


def _first_error(result, base):
    if not result.errors:
        return ""
    e = result.errors[0]
    return "%s %s: %s" % (fmt_off(e.offset, base), e.field_path, e.describe())


def write_text(layout, results, base, dump, stream=None):
    stream = stream or sys.stdout
    ok = sum(1 for r in results if r.ok)
    print("layout: %s" % layout.name, file=stream)
    print("files: %d" % len(results), file=stream)
    print("ok: %d" % ok, file=stream)
    print("failed: %d" % (len(results) - ok), file=stream)
    print("", file=stream)
    for r in results:
        status = "OK  " if r.ok else "FAIL"
        line = "%s   %s  size=%d  final=%s  records=%d" % (
            status, r.path, r.size, fmt_off(r.final_offset, base),
            r.records_parsed)
        if not r.ok:
            line += "  errors=%d" % len(r.errors)
        print(line, file=stream)

    for r in results:
        if r.ok and not dump:
            continue
        if not r.errors and not r.warnings and not dump:
            continue
        print("", file=stream)
        print("%s:" % r.path, file=stream)
        for e in r.errors:
            tag = "" if e.repeat_index is None else " [record %d]" % e.repeat_index
            print("  %s %s: %s%s" % (fmt_off(e.offset, base), e.field_path,
                                     e.describe(), tag), file=stream)
        for w in r.warnings:
            print("  note: %s" % w, file=stream)
        if dump:
            _dump_fields_text(r.fields, base, stream, "  ")


def _dump_fields_text(fields, base, stream, indent):
    for fld in fields:
        if fld["type"] == "repeat":
            print("%s%s: repeat count=%d" % (indent, fld["name"], fld["count"]),
                  file=stream)
            for idx, rec in enumerate(fld["records"]):
                print("%s  [%d]" % (indent, idx), file=stream)
                _dump_fields_text(rec, base, stream, indent + "    ")
        elif fld["type"] == "padding":
            print("%s%s @ %s (padding) len=%d" % (
                indent, fld["name"], fmt_off(fld["offset"], base),
                fld["length"]), file=stream)
        else:
            val = fld.get("value")
            if val is None and "value_hex" in fld:
                val = fld["value_hex"]
            print("%s%s @ %s (%s) = %s" % (
                indent, fld["name"], fmt_off(fld["offset"], base),
                fld["type"], val), file=stream)


def _flat_row(result, base):
    return {
        "path": result.path,
        "size": result.size,
        "ok": "yes" if result.ok else "no",
        "error_count": len(result.errors),
        "warning_count": len(result.warnings),
        "final_offset": fmt_off(result.final_offset, base),
        "trailing_bytes": result.trailing_bytes,
        "fields_parsed": result.fields_parsed,
        "records_parsed": result.records_parsed,
        "first_error": _first_error(result, base),
    }


def write_csv(results, path, base):
    if path == "-":
        w = csv.DictWriter(sys.stdout, fieldnames=FIELDS, lineterminator="\n")
        w.writeheader()
        for r in results:
            w.writerow(_flat_row(r, base))
        return
    try:
        with open(path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
            w.writeheader()
            for r in results:
                w.writerow(_flat_row(r, base))
    except OSError as e:
        die("cannot write CSV %r: %s" % (path, e))


def _error_json(e):
    return {
        "field": e.field_path,
        "offset": e.offset,
        "message": e.message,
        "expected": e.expected,
        "actual": e.actual,
        "repeat_index": e.repeat_index,
    }


def write_json(layout, results, path, dump):
    ok = sum(1 for r in results if r.ok)
    files = []
    for r in results:
        entry = {
            "path": r.path,
            "size": r.size,
            "ok": r.ok,
            "final_offset": r.final_offset,
            "trailing_bytes": r.trailing_bytes,
            "fields_parsed": r.fields_parsed,
            "records_parsed": r.records_parsed,
            "errors": [_error_json(e) for e in r.errors],
            "warnings": r.warnings,
        }
        if dump:
            entry["fields"] = r.fields
        files.append(entry)
    payload = {
        "layout": {"name": layout.name},
        "summary": {"file_count": len(results), "ok": ok,
                    "failed": len(results) - ok},
        "files": files,
    }
    text = json.dumps(payload, indent=2)
    if path == "-":
        print(text)
        return
    try:
        with open(path, "w") as f:
            f.write(text + "\n")
    except OSError as e:
        die("cannot write JSON %r: %s" % (path, e))


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def build_parser():
    p = argparse.ArgumentParser(
        prog="layoutcheck",
        description="Validate a hypothesized binary layout against sample files.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="layoutcheck checks whether samples FIT a layout you wrote; it "
               "does not discover the layout or prove semantic meaning. Pair it "
               "with fieldscan, payloadscan, offsetstats, maskdiff, bindelta, "
               "bindiffmap, and mapranges.",
    )
    p.add_argument("files", nargs="*", help="binary sample files to validate")
    p.add_argument("--layout", metavar="PATH", help="JSON layout spec file")
    p.add_argument("--csv", metavar="PATH",
                   help="write a CSV summary ('-' for stdout)")
    p.add_argument("--json", metavar="PATH",
                   help="write structured JSON ('-' for stdout)")
    p.add_argument("--overlay-out", metavar="PATH",
                   help="write a layout-overlay-v1 JSON overlay for the single "
                        "input file ('-' for stdout); loadable by multihex, see "
                        "docs/layout-overlay-v1.md")
    p.add_argument("--no-text", action="store_true",
                   help="suppress the human-readable text output")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--strict", action="store_true",
                   help="require parsing to end exactly at EOF")
    g.add_argument("--allow-trailing", action="store_true",
                   help="allow trailing bytes after the parsed layout")
    p.add_argument("--max-errors", type=int, default=20, metavar="N",
                   help="max errors recorded per file (default: %(default)s)")
    p.add_argument("--dump-fields", action="store_true",
                   help="include parsed field values in text/JSON output")
    p.add_argument("--offset-base", choices=("hex", "dec"), default="hex",
                   help="render offsets as hex or decimal (default: %(default)s)")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)

    if not args.layout:
        die("a layout spec is required (--layout PATH)")
    if not args.files:
        die("no input files given")
    if args.max_errors < 1:
        die("--max-errors must be >= 1")
    if args.overlay_out and len(args.files) != 1:
        die("--overlay-out needs exactly one input file (got %d); an overlay "
            "describes a single binary" % len(args.files))

    layout = load_layout(args.layout)

    end_mode = layout.end_mode
    if args.strict:
        end_mode = "eof"
    elif args.allow_trailing:
        end_mode = "allow_trailing"

    results = []
    bufs = []
    for path in args.files:
        try:
            with open(path, "rb") as f:
                buf = f.read()
        except OSError as e:
            die("cannot read %r: %s" % (path, e))
        bufs.append(buf)
        results.append(parse_file(path, buf, layout, end_mode, args.max_errors))

    if args.overlay_out:
        overlay = build_layout_overlay(layout, results[0], bufs[0])
        try:
            write_layout_overlay(overlay, args.overlay_out)
        except OSError as e:
            die("cannot write overlay %r: %s" % (args.overlay_out, e))
    if args.csv:
        write_csv(results, args.csv, args.offset_base)
    if args.json:
        write_json(layout, results, args.json, args.dump_fields)
    if not args.no_text:
        write_text(layout, results, args.offset_base, args.dump_fields)

    ok = sum(1 for r in results if r.ok)
    print("layoutcheck: %d file(s), %d ok, %d failed"
          % (len(results), ok, len(results) - ok), file=sys.stderr)
    if ok != len(results):
        sys.exit(1)


if __name__ == "__main__":
    main()
