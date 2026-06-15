#!/usr/bin/env python3
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""fieldscan -- find candidate scalar fields at fixed offsets across a corpus.

Given many related binary artifacts (samples from an unknown format, protocol
dumps, API payload bodies, extracted packet payloads), fieldscan scans every
fixed offset, decodes the bytes there as integers under a range of widths,
endianness, and signedness, and reports offsets whose decoded values look
*meaningful*: a record count, a length, the file size, a Unix timestamp, an
offset/pointer into the file, or a constant.

This is an INFERENTIAL tool. It produces EVIDENCE, not conclusions. Every row
is a candidate with a heuristic score and a human-readable note. fieldscan does
not prove a field's semantics on its own; treat its output as hypotheses to
validate with the exact tools (bindiffmap, bindelta, mapranges) and with domain
knowledge.

What it does:
  * Scan offsets [--offset-start, --offset-end) at a configurable --stride.
  * Decode each offset as widths {1,2,4,8} x endian {le,be} x sign {u,s}.
  * Cross-check decoded values against expected series:
      - the built-in file_size of each artifact (always available)
      - manifest columns named via --expect NAME=COLUMN
  * Classify offsets as plausible timestamps, offsets/sizes, constants,
    zeros, monotonic counters, or low-variance / small-integer fields.
  * Rank candidates and emit a text table, CSV, and/or JSON.

What it does NOT do: full file-format parsing, nested structures, variable
record inference, checksum discovery, running targets, or generating corpora.

Only offsets where a classifier fires are reported -- the raw cartesian scan is
not dumped. --top limits the text table only; CSV/JSON always contain every
candidate.

Pure standard library. No third-party dependencies.

Exit status:
    0  ran successfully (candidates may or may not have been found)
    2  usage or I/O error
"""

import argparse
import csv
import datetime as _dt
import json
import os
import sys

ALLOWED_WIDTHS = (1, 2, 4, 8)
ALLOWED_ENDIANS = ("le", "be")
ALLOWED_SIGNS = ("unsigned", "signed")
DEFAULT_PATH_COLUMNS = ("output_path", "path", "file", "filename")

# Column order shared by the text table, CSV, and JSON objects.
FIELDS = [
    "offset", "width", "endian", "signedness", "candidate_type", "score",
    "matches", "total", "match_ratio", "expected_name", "min_value",
    "max_value", "unique_count", "examples", "notes",
]


def warn(msg):
    print("fieldscan: warning: " + msg, file=sys.stderr)


def die(msg):
    print("fieldscan: error: " + msg, file=sys.stderr)
    sys.exit(2)


def read_bytes(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError as e:
        die("cannot read %r: %s" % (path, e))


# ---------------------------------------------------------------------------
# Argument parsing helpers
# ---------------------------------------------------------------------------

def parse_expect_opts(items):
    """Parse repeatable --expect NAME=COLUMN options into {name: column}."""
    table = {}
    for item in items or []:
        if "=" not in item:
            die("bad --expect %r (expected NAME=COLUMN, e.g. count=token_count)"
                % item)
        name, column = item.split("=", 1)
        name, column = name.strip(), column.strip()
        if not name or not column:
            die("bad --expect %r (NAME and COLUMN must both be non-empty)"
                % item)
        table[name] = column
    return table


def parse_int_list(s, allowed, what):
    """Parse a comma list of ints (e.g. --widths 1,2,4,8) restricted to allowed."""
    out = []
    for tok in s.split(","):
        tok = tok.strip()
        if not tok:
            continue
        try:
            val = int(tok, 0)
        except ValueError:
            die("bad --%s %r (%r is not an integer)" % (what, s, tok))
        if val not in allowed:
            die("bad --%s %r (allowed: %s)"
                % (what, s, ",".join(str(a) for a in allowed)))
        if val not in out:
            out.append(val)
    if not out:
        die("--%s is empty" % what)
    return out


def parse_str_list(s, allowed, what):
    """Parse a comma list of tokens restricted to an allowed set."""
    out = []
    for tok in s.split(","):
        tok = tok.strip()
        if not tok:
            continue
        if tok not in allowed:
            die("bad --%s %r (allowed: %s)" % (what, s, ",".join(allowed)))
        if tok not in out:
            out.append(tok)
    if not out:
        die("--%s is empty" % what)
    return out


def parse_date(s, what):
    """Parse a YYYY-MM-DD date into a UTC Unix timestamp (seconds)."""
    try:
        d = _dt.datetime.strptime(s, "%Y-%m-%d")
    except ValueError:
        die("bad --%s %r (expected YYYY-MM-DD)" % (what, s))
    return int(d.replace(tzinfo=_dt.timezone.utc).timestamp())


# ---------------------------------------------------------------------------
# Manifest + artifact loading
# ---------------------------------------------------------------------------

def load_manifest(path, path_column, expect_map):
    """Read the manifest CSV and return (rows, resolved_path_column).

    rows is a list of dicts as read by csv.DictReader. The resolved path column
    is `path_column` if given, else the first of DEFAULT_PATH_COLUMNS present.
    Validates that every expected column actually exists.
    """
    try:
        with open(path, newline="") as f:
            reader = csv.DictReader(f)
            fieldnames = reader.fieldnames or []
            rows = list(reader)
    except OSError as e:
        die("cannot read manifest %r: %s" % (path, e))

    if not fieldnames:
        die("manifest %r has no header row" % path)

    if path_column:
        if path_column not in fieldnames:
            die("manifest has no path column %r (columns: %s)"
                % (path_column, ", ".join(fieldnames)))
        resolved = path_column
    else:
        resolved = next((c for c in DEFAULT_PATH_COLUMNS if c in fieldnames),
                        None)
        if resolved is None:
            die("could not find a path column in manifest; tried %s. "
                "Use --path-column." % ", ".join(DEFAULT_PATH_COLUMNS))

    for name, column in expect_map.items():
        if column not in fieldnames:
            die("--expect %s=%s: column %r not in manifest (columns: %s)"
                % (name, column, column, ", ".join(fieldnames)))

    return rows, resolved


def _coerce_int(text):
    """Parse a manifest cell as an int, or return None if it is not one."""
    if text is None:
        return None
    text = text.strip()
    if not text:
        return None
    try:
        return int(text, 0)
    except ValueError:
        try:
            # Tolerate integral floats like "256.0".
            f = float(text)
        except ValueError:
            return None
        return int(f) if f.is_integer() else None


def _match_rows_to_files(paths, rows, path_column, manifest_dir):
    """Build {file_path: manifest_row} by matching manifest path cells to files.

    Match on exact path, manifest-relative path, and basename. Warn on files
    with no row and on rows with no existing file.
    """
    by_abs = {}
    by_base = {}
    for row in rows:
        cell = (row.get(path_column) or "").strip()
        if not cell:
            continue
        candidates = {cell, os.path.normpath(os.path.join(manifest_dir, cell))}
        for c in candidates:
            by_abs.setdefault(os.path.normpath(c), row)
        by_base.setdefault(os.path.basename(cell), row)

    matched = {}
    used = set()
    for path in paths:
        norm = os.path.normpath(path)
        row = by_abs.get(norm) or by_base.get(os.path.basename(path))
        if row is None:
            warn("no manifest row matched file %r" % path)
            continue
        matched[path] = row
        used.add(id(row))

    for row in rows:
        cell = (row.get(path_column) or "").strip()
        if cell and id(row) not in used:
            warn("manifest row %r matched no input file" % cell)

    return matched


def collect_artifacts(paths, manifest_path, path_column, expect_map):
    """Load every input file plus its built-in metadata and expected values.

    Returns a list of artifact dicts:
        {index, path, data, file_size, mtime_unix, expected:{name:int|None}}
    The built-in 'file_size' expected series is always present.
    """
    rows = []
    resolved_col = None
    matched = {}
    if manifest_path:
        rows, resolved_col = load_manifest(manifest_path, path_column, expect_map)
        manifest_dir = os.path.dirname(os.path.abspath(manifest_path))
        matched = _match_rows_to_files(paths, rows, resolved_col, manifest_dir)

    bad_columns = set()
    artifacts = []
    for index, path in enumerate(paths):
        data = read_bytes(path)
        try:
            mtime = int(os.path.getmtime(path))
        except OSError:
            mtime = None
        expected = {"file_size": len(data)}
        row = matched.get(path)
        for name, column in expect_map.items():
            value = None
            if row is not None:
                raw = row.get(column)
                value = _coerce_int(raw)
                if value is None and raw not in (None, "") and column not in bad_columns:
                    warn("manifest column %r has non-integer value %r; "
                         "treating such cells as missing" % (column, raw))
                    bad_columns.add(column)
            expected[name] = value
        artifacts.append({
            "index": index,
            "path": path,
            "data": data,
            "file_size": len(data),
            "mtime_unix": mtime,
            "expected": expected,
        })
    return artifacts


# ---------------------------------------------------------------------------
# Decoding + scanning
# ---------------------------------------------------------------------------

def decode_int(data, offset, width, endian, signed):
    """Decode an integer at offset, or None if the buffer is too short."""
    if offset < 0 or offset + width > len(data):
        return None
    byteorder = "little" if endian == "le" else "big"
    return int.from_bytes(data[offset:offset + width], byteorder, signed=signed)


def scan_fields(artifacts, offsets, widths, endians, signs):
    """Decode every (offset,width,endian,sign) combo across all artifacts.

    Yields a series dict per combo that decoded in at least one file:
        {offset,width,endian,signedness, values, decoded_count,
         min, max, unique_count, examples}
    values is parallel to artifacts (None where the file was too short).
    """
    series_list = []
    for offset in offsets:
        for width in widths:
            for endian in endians:
                for sign in signs:
                    signed = sign == "signed"
                    values = [decode_int(a["data"], offset, width, endian, signed)
                              for a in artifacts]
                    present = [v for v in values if v is not None]
                    if not present:
                        continue
                    uniq = sorted(set(present))
                    series_list.append({
                        "offset": offset,
                        "width": width,
                        "endian": endian,
                        "signedness": sign,
                        "values": values,
                        "decoded_count": len(present),
                        "min": min(present),
                        "max": max(present),
                        "unique_count": len(uniq),
                        "examples": uniq[:5],
                    })
    return series_list


# ---------------------------------------------------------------------------
# Candidate construction
# ---------------------------------------------------------------------------

def _new_candidate(series, candidate_type, score, notes, matches=None,
                   total=None, match_ratio=None, expected_name=None):
    return {
        "offset": series["offset"],
        "width": series["width"],
        "endian": series["endian"],
        "signedness": series["signedness"],
        "candidate_type": candidate_type,
        "score": round(float(score), 3),
        "matches": matches,
        "total": total,
        "match_ratio": None if match_ratio is None else round(match_ratio, 3),
        "expected_name": expected_name,
        "min_value": series["min"],
        "max_value": series["max"],
        "unique_count": series["unique_count"],
        "examples": series["examples"],
        "notes": notes,
    }


def classify_expected_matches(series, artifacts, min_ratio):
    """Emit a candidate per expected series the decoded values match well enough."""
    out = []
    # Gather the set of expected names from the first artifact (all share keys).
    names = list(artifacts[0]["expected"].keys()) if artifacts else []
    for name in names:
        matches = 0
        total = 0
        for value, art in zip(series["values"], artifacts):
            exp = art["expected"].get(name)
            if value is None or exp is None:
                continue
            total += 1
            if value == exp:
                matches += 1
        if total == 0:
            continue
        ratio = matches / total
        if ratio < min_ratio:
            continue
        # file_size is a built-in; manifest columns are user-named.
        kind = "file_size" if name == "file_size" else "expected:%s" % name
        if ratio >= 1.0:
            score = 1.0
            if name == "file_size":
                note = "exact match to built-in file_size across all files"
            else:
                note = "exact match to manifest column %s" % name
        else:
            score = 0.6 + 0.39 * ratio
            note = "matches %s in %d/%d files" % (name, matches, total)
        out.append(_new_candidate(
            series, kind, score, note, matches=matches, total=total,
            match_ratio=ratio, expected_name=name))
    return out


def classify_timestamps(series, ts_min, ts_max):
    """Emit a unix_time candidate if values plausibly fall in the date window."""
    if series["width"] not in (4, 8) or series["signedness"] != "unsigned":
        return []
    present = [v for v in series["values"] if v is not None]
    if not present:
        return []
    in_range = sum(1 for v in present if ts_min <= v <= ts_max)
    ratio = in_range / len(present)
    if ratio < 0.5:
        return []
    score = 0.7 + 0.25 * ratio
    lo = _dt.datetime.fromtimestamp(series["min"], _dt.timezone.utc)
    note = "plausible Unix timestamp (%d/%d in range, e.g. %s)" % (
        in_range, len(present), lo.strftime("%Y-%m-%d"))
    return [_new_candidate(series, "unix_time", score, note,
                           matches=in_range, total=len(present),
                           match_ratio=ratio)]


def classify_offsets(series, artifacts):
    """Emit a conservative offset/size candidate if values fit within each file."""
    if series["signedness"] != "unsigned":
        return []
    fits = 0
    total = 0
    equals_size = 0
    for value, art in zip(series["values"], artifacts):
        if value is None:
            continue
        total += 1
        size = art["file_size"]
        if value <= size:
            fits += 1
        if value == size:
            equals_size += 1
    if total == 0 or fits != total:
        return []
    # Pure file_size equality is handled by classify_expected_matches; skip the
    # degenerate "every value is 0" and tiny-range cases that fit any file.
    if series["max"] == 0:
        return []
    if series["unique_count"] <= 1:
        return []
    if equals_size == total:
        subtype = "size_or_length_candidate"
        note = "value always equals file size (length candidate)"
        score = 0.6
    elif series["max"] < 16 and series["unique_count"] <= 2:
        # A lot of tiny integers technically fit; keep these weak.
        subtype = "offset_to_payload_candidate"
        note = "small value within file bounds (weak offset candidate)"
        score = 0.35
    else:
        subtype = "offset_absolute"
        note = "values are valid offsets into corresponding files"
        score = 0.5
    return [_new_candidate(series, subtype, score, note,
                           matches=fits, total=total, match_ratio=1.0)]


def classify_structural(series):
    """Emit constant / zero / monotonic / low-variance / small-int candidates."""
    out = []
    present = [v for v in series["values"] if v is not None]
    if not present:
        return out
    uniq = series["unique_count"]
    vmin, vmax = series["min"], series["max"]

    if uniq == 1:
        if vmin == 0:
            out.append(_new_candidate(series, "zero", 0.25,
                                      "constant zero across all files"))
        else:
            score = 0.45 if 0 <= vmin < 65536 else 0.3
            out.append(_new_candidate(series, "constant", score,
                                      "constant value %d across all files" % vmin))
        return out  # constant: no point also calling it low-variance

    # Monotonic increasing by artifact index (ignoring gaps from short files).
    strictly_increasing = all(
        a < b for a, b in zip(present, present[1:]))
    if strictly_increasing and len(present) >= 3:
        out.append(_new_candidate(series, "monotonic_increasing", 0.45,
                                  "values strictly increase with sample index"))

    if 0 <= vmin and vmax < 256:
        out.append(_new_candidate(series, "small_integer", 0.4,
                                  "small non-negative integer (0..255)"))
    elif uniq <= max(2, len(present) // 4) and vmin >= 0:
        out.append(_new_candidate(series, "low_variance", 0.3,
                                  "low-variance field (%d distinct values)" % uniq))
    return out


def rank_candidates(candidates):
    """Sort strongest-first; stable on (offset, width, endian, signedness)."""
    return sorted(
        candidates,
        key=lambda c: (-c["score"], c["offset"], c["width"], c["endian"],
                       c["signedness"]),
    )


def build_candidates(series_list, artifacts, min_ratio, ts_min, ts_max):
    """Run every classifier over the scan and return ranked candidates."""
    candidates = []
    for series in series_list:
        candidates.extend(classify_expected_matches(series, artifacts, min_ratio))
        candidates.extend(classify_timestamps(series, ts_min, ts_max))
        candidates.extend(classify_offsets(series, artifacts))
        candidates.extend(classify_structural(series))
    return rank_candidates(candidates)


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

def _values_col(cand):
    lo, hi = cand["min_value"], cand["max_value"]
    return "%d" % lo if lo == hi else "%d..%d" % (lo, hi)


def write_text(candidates, top, stream=None):
    stream = stream or sys.stdout
    if not candidates:
        print("(no candidate fields found)", file=stream)
        return
    shown = candidates if top is None else candidates[:top]
    rows = []
    for c in shown:
        matches = "" if c["matches"] is None else "%d/%d" % (c["matches"], c["total"])
        rows.append([
            "0x%04x" % c["offset"],
            str(c["width"]),
            c["endian"],
            "signed" if c["signedness"] == "signed" else "unsigned",
            c["candidate_type"],
            "%.2f" % c["score"],
            matches,
            _values_col(c),
            c["notes"],
        ])
    headers = ["offset", "width", "endian", "signed", "type", "score",
               "matches", "values", "note"]
    widths = [len(h) for h in headers]
    for r in rows:
        for i, cell in enumerate(r):
            widths[i] = max(widths[i], len(cell))
    # The trailing note column is left unpadded to avoid trailing whitespace.
    def fmt(cells):
        out = []
        for i, cell in enumerate(cells):
            if i == len(cells) - 1:
                out.append(cell)
            else:
                out.append(cell.ljust(widths[i]))
        return "  ".join(out).rstrip()
    print(fmt(headers), file=stream)
    for r in rows:
        print(fmt(r), file=stream)
    if top is not None and len(candidates) > top:
        print("... (%d more; see --csv/--json for all)"
              % (len(candidates) - top), file=stream)


def _flat_row(cand):
    row = {}
    for key in FIELDS:
        val = cand.get(key)
        if key == "offset":
            row[key] = "0x%04x" % val
        elif key == "examples":
            row[key] = ";".join(str(v) for v in (val or []))
        elif val is None:
            row[key] = ""
        else:
            row[key] = val
    return row


def write_csv(candidates, path):
    try:
        with open(path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
            w.writeheader()
            for c in candidates:
                w.writerow(_flat_row(c))
    except OSError as e:
        die("cannot write CSV %r: %s" % (path, e))


def write_json(candidates, path):
    payload = []
    for c in candidates:
        obj = {k: c.get(k) for k in FIELDS}
        obj["offset_hex"] = "0x%04x" % c["offset"]
        payload.append(obj)
    text = json.dumps(payload, indent=2)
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
        prog="fieldscan",
        description="Find candidate scalar fields at fixed offsets across a "
                    "corpus of related binaries.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="fieldscan reports EVIDENCE, not conclusions. Each row is a "
               "scored candidate; validate semantics with bindiffmap, "
               "bindelta, and mapranges.",
    )
    p.add_argument("files", nargs="*", help="binary artifact files to scan")
    p.add_argument("--manifest", metavar="PATH",
                   help="CSV manifest providing expected values per artifact")
    p.add_argument("--path-column", metavar="NAME",
                   help="manifest column holding artifact paths "
                        "(default: try %s)" % ", ".join(DEFAULT_PATH_COLUMNS))
    p.add_argument("--expect", action="append", metavar="NAME=COLUMN",
                   help="compare decoded values against a manifest column "
                        "(repeatable), e.g. --expect count=token_count")
    p.add_argument("--widths", default="1,2,4,8", metavar="LIST",
                   help="comma list of byte widths (default: %(default)s)")
    p.add_argument("--endian", default="le,be", metavar="LIST",
                   help="comma list of endianness le,be (default: %(default)s)")
    p.add_argument("--signedness", default="unsigned,signed", metavar="LIST",
                   help="comma list unsigned,signed (default: %(default)s)")
    p.add_argument("--min-match-ratio", type=float, default=1.0, metavar="FLOAT",
                   help="min ratio of files an expected value must match to be "
                        "reported (default: %(default)s)")
    p.add_argument("--top", type=int, metavar="N",
                   help="limit the text table to the top N candidates")
    p.add_argument("--csv", metavar="PATH", help="write all candidates as CSV")
    p.add_argument("--json", metavar="PATH", help="write all candidates as JSON")
    p.add_argument("--no-text", action="store_true",
                   help="suppress the human-readable text table")
    p.add_argument("--offset-start", type=int, default=0, metavar="N",
                   help="first offset to scan (default: %(default)s)")
    p.add_argument("--offset-end", type=int, default=None, metavar="N",
                   help="stop offset, exclusive (default: shortest file length)")
    p.add_argument("--stride", type=int, default=1, metavar="N",
                   help="offset step (default: %(default)s)")
    p.add_argument("--timestamp-min", default="2000-01-01", metavar="YYYY-MM-DD",
                   help="plausible timestamp lower bound (default: %(default)s)")
    p.add_argument("--timestamp-max", default="2100-01-01", metavar="YYYY-MM-DD",
                   help="plausible timestamp upper bound (default: %(default)s)")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)

    if not args.files:
        die("no input files given")

    widths = parse_int_list(args.widths, ALLOWED_WIDTHS, "widths")
    endians = parse_str_list(args.endian, ALLOWED_ENDIANS, "endian")
    signs = parse_str_list(args.signedness, ALLOWED_SIGNS, "signedness")
    expect_map = parse_expect_opts(args.expect)

    if args.stride < 1:
        die("--stride must be >= 1")
    if not 0.0 <= args.min_match_ratio <= 1.0:
        die("--min-match-ratio must be between 0.0 and 1.0")
    ts_min = parse_date(args.timestamp_min, "timestamp-min")
    ts_max = parse_date(args.timestamp_max, "timestamp-max")
    if ts_min > ts_max:
        die("--timestamp-min is after --timestamp-max")

    artifacts = collect_artifacts(args.files, args.manifest, args.path_column,
                                  expect_map)

    shortest = min(a["file_size"] for a in artifacts)
    longest = max(a["file_size"] for a in artifacts)
    end = args.offset_end if args.offset_end is not None else shortest
    if end > longest:
        warn("--offset-end %d is beyond the longest file (%d bytes)"
             % (end, longest))
    start = args.offset_start
    if start < 0:
        die("--offset-start must be >= 0")
    if start >= end:
        warn("offset range is empty (start=%d >= end=%d); nothing to scan"
             % (start, end))
    offsets = range(start, end, args.stride)

    series_list = scan_fields(artifacts, offsets, widths, endians, signs)
    candidates = build_candidates(series_list, artifacts, args.min_match_ratio,
                                  ts_min, ts_max)

    if args.csv:
        write_csv(candidates, args.csv)
    if args.json:
        write_json(candidates, args.json)
    if not args.no_text:
        write_text(candidates, args.top)

    print("fieldscan: %d file(s), scanned offsets %d..%d, %d candidate(s)"
          % (len(artifacts), start, end, len(candidates)), file=sys.stderr)


if __name__ == "__main__":
    main()
