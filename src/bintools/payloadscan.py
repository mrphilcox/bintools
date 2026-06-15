#!/usr/bin/env python3
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""payloadscan -- find where input bytes appear in related output artifacts.

Given pairs of related input/output binary artifacts (an encoder's input and
its file, an API request body and the serialized response, a packet payload and
a capture record), payloadscan locates where the *input* bytes show up inside
the *output*: copied verbatim, copied after a fixed header, truncated to a
prefix, split into records with delimiters dropped, repeated, or transformed
into a simple encoding (ASCII hex or base64).

This is an INFERENTIAL tool. Individual raw matches are exact (the bytes really
are equal), but everything payloadscan concludes across pairs -- "payload at a
fixed offset", "prefix truncated", "delimiter omitted" -- is EVIDENCE, not
proof. It does not parse file formats or prove semantics on its own; confirm
with the other tools (fieldscan, bindelta, bindiffmap, mapranges) and by
varying one input axis at a time.

What it does:
  * Accept input/output pairs via repeatable --pair INPUT:OUTPUT or a manifest.
  * Find maximal raw byte runs from the input that appear in the output
    (length >= --min-run), deterministically and without drowning repetitive
    data in overlapping matches.
  * Optionally scan for hex-lower / hex-upper / base64 encodings of the input.
  * Detect prefix preservation and truncation.
  * Report gaps between adjacent payload matches (omitted delimiters, framing).
  * Aggregate recurring output offsets and emit ranked candidate observations.
  * Emit a human-readable table, CSV, and/or JSON.

What it does NOT do: full file-format parsing, compression/encryption/checksum
detection, semantic decoding, running targets, or generating corpora.

Pure standard library. No third-party dependencies.

Exit status:
    0  ran successfully (matches may or may not have been found)
    2  usage or I/O error
"""

import argparse
import base64
import csv
import json
import os
import sys
from collections import Counter
from dataclasses import dataclass, field

DEFAULT_INPUT_COLUMNS = ("input_path", "input", "infile", "source_path")
DEFAULT_OUTPUT_COLUMNS = ("output_path", "output", "outfile", "artifact_path")

# How many bytes of context to show in hex/ASCII previews.
PREVIEW_BYTES = 16

# Column order shared by the match text table, CSV, and JSON match objects.
MATCH_FIELDS = [
    "pair_id", "encoding", "input_path", "output_path", "input_offset",
    "output_offset", "length", "input_end", "output_end", "input_hex_preview",
    "output_hex_preview", "input_ascii_preview", "output_ascii_preview", "note",
]

CANDIDATE_FIELDS = [
    "candidate_type", "pair_count", "support_ratio", "details", "confidence",
]


def warn(msg):
    print("payloadscan: warning: " + msg, file=sys.stderr)


def die(msg):
    print("payloadscan: error: " + msg, file=sys.stderr)
    sys.exit(2)


def read_bytes(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError as e:
        die("cannot read %r: %s" % (path, e))


# ---------------------------------------------------------------------------
# Data model


@dataclass
class Match:
    encoding: str           # raw | hex-lower | hex-upper | base64
    input_offset: int       # offset within the (possibly encoded) input
    output_offset: int
    length: int
    note: str = ""

    @property
    def input_end(self):
        return self.input_offset + self.length

    @property
    def output_end(self):
        return self.output_offset + self.length


@dataclass
class Gap:
    gap_input_len: int
    gap_output_len: int
    gap_input_hex: str
    gap_output_hex: str
    gap_interpretation: str


@dataclass
class Pair:
    pair_id: str
    input_path: str
    output_path: str
    input_data: bytes
    output_data: bytes
    matches: list = field(default_factory=list)
    gaps: list = field(default_factory=list)
    flags: dict = field(default_factory=dict)

    @property
    def input_size(self):
        return len(self.input_data)

    @property
    def output_size(self):
        return len(self.output_data)


# ---------------------------------------------------------------------------
# Previews


def hex_preview(data, start, length):
    chunk = data[start:start + min(length, PREVIEW_BYTES)]
    s = " ".join("%02x" % b for b in chunk)
    if length > PREVIEW_BYTES:
        s += " ..."
    return s


def ascii_preview(data, start, length):
    chunk = data[start:start + min(length, PREVIEW_BYTES)]
    s = "".join(chr(b) if 0x20 <= b <= 0x7E else "." for b in chunk)
    if length > PREVIEW_BYTES:
        s += "..."
    return s


# ---------------------------------------------------------------------------
# Pair resolution


def parse_pairs(items):
    """Parse repeatable --pair INPUT:OUTPUT options into [(input, output)]."""
    out = []
    for item in items or []:
        parts = item.split(":")
        if len(parts) != 2 or not parts[0] or not parts[1]:
            die("bad --pair %r (expected INPUT:OUTPUT with one ':'; for paths "
                "containing ':' use --manifest)" % item)
        out.append((parts[0], parts[1]))
    return out


def load_pairs_from_manifest(path, input_column, output_column):
    """Read a manifest CSV and return [(input_path, output_path)].

    Columns are resolved from explicit --input-column / --output-column, else
    the first present of the DEFAULT_*_COLUMNS lists. Paths are interpreted
    relative to the manifest's directory unless absolute. Blank rows are
    skipped with a warning.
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

    in_col = _resolve_column(
        fieldnames, input_column, DEFAULT_INPUT_COLUMNS, "input", path)
    out_col = _resolve_column(
        fieldnames, output_column, DEFAULT_OUTPUT_COLUMNS, "output", path)

    manifest_dir = os.path.dirname(os.path.abspath(path))
    pairs = []
    for i, row in enumerate(rows):
        in_raw = (row.get(in_col) or "").strip()
        out_raw = (row.get(out_col) or "").strip()
        if not in_raw and not out_raw:
            continue
        if not in_raw or not out_raw:
            warn("manifest row %d has a missing %s path; skipping"
                 % (i + 1, "input" if not in_raw else "output"))
            continue
        pairs.append((_resolve_path(in_raw, manifest_dir),
                      _resolve_path(out_raw, manifest_dir)))
    return pairs


def _resolve_column(fieldnames, explicit, defaults, what, path):
    if explicit:
        if explicit not in fieldnames:
            die("manifest %r has no %s column %r (columns: %s)"
                % (path, what, explicit, ", ".join(fieldnames)))
        return explicit
    resolved = next((c for c in defaults if c in fieldnames), None)
    if resolved is None:
        die("could not find an %s column in manifest %r; tried %s. "
            "Use --%s-column." % (what, path, ", ".join(defaults), what))
    return resolved


def _resolve_path(cell, manifest_dir):
    return cell if os.path.isabs(cell) else os.path.join(manifest_dir, cell)


def build_pairs(raw_pairs):
    """Read every (input, output) path pair into a Pair, with unique ids."""
    pairs = []
    used_ids = {}
    for input_path, output_path in raw_pairs:
        base = os.path.splitext(os.path.basename(input_path))[0] or "pair"
        n = used_ids.get(base, 0)
        used_ids[base] = n + 1
        pair_id = base if n == 0 else "%s#%d" % (base, n + 1)
        pairs.append(Pair(
            pair_id=pair_id,
            input_path=input_path,
            output_path=output_path,
            input_data=read_bytes(input_path),
            output_data=read_bytes(output_path),
        ))
    return pairs


# ---------------------------------------------------------------------------
# Matching


def find_raw_matches(inp, out, min_run, max_matches, encoding="raw", note=""):
    """Find maximal non-overlapping runs of `inp` appearing in `out`.

    Builds an index of `min_run`-byte input windows, then scans the output
    left to right. At each output position it picks the candidate input offset
    that extends to the longest equal run (ties broken by smallest input
    offset), records that match, and advances past it in the output. Consuming
    the matched output region keeps repetitive data (all-zero, all-'A') from
    producing thousands of overlapping matches.
    """
    matches = []
    if min_run < 1 or len(inp) < min_run or len(out) < min_run:
        return matches

    index = {}
    for i in range(len(inp) - min_run + 1):
        index.setdefault(inp[i:i + min_run], []).append(i)

    o = 0
    limit = len(out) - min_run
    while o <= limit:
        candidates = index.get(out[o:o + min_run])
        if not candidates:
            o += 1
            continue
        best_i, best_len = -1, 0
        for i in candidates:
            length = _extend(inp, i, out, o, min_run)
            if length > best_len:
                best_i, best_len = i, length
        matches.append(Match(encoding, best_i, o, best_len, note))
        if len(matches) >= max_matches:
            break
        o += best_len
    return matches


def _extend(inp, i, out, o, min_run):
    """Length of the equal run starting at inp[i] / out[o] (>= min_run)."""
    n = min_run
    max_n = min(len(inp) - i, len(out) - o)
    while n < max_n and inp[i + n] == out[o + n]:
        n += 1
    return n


def find_encoded_matches(inp, out, min_run, max_matches, scan_hex, scan_base64,
                         case_insensitive_hex):
    """Scan for hex-lower / hex-upper / base64 encodings of `inp` in `out`."""
    matches = []
    if not inp:
        return matches
    if scan_hex:
        lower = inp.hex().encode("ascii")
        upper = lower.upper()
        if case_insensitive_hex:
            matches += find_raw_matches(
                lower, out.lower(), min_run, max_matches, "hex-lower",
                "offset within hex encoding (case-insensitive)")
        else:
            matches += find_raw_matches(
                lower, out, min_run, max_matches, "hex-lower",
                "offset within hex encoding")
            matches += find_raw_matches(
                upper, out, min_run, max_matches, "hex-upper",
                "offset within hex encoding")
    if scan_base64:
        b64 = base64.b64encode(inp)
        matches += find_raw_matches(
            b64, out, min_run, max_matches, "base64",
            "offset within base64 encoding")
    return matches


def dedupe_matches(matches):
    """Drop matches fully contained (input and output) within a longer one."""
    ordered = sorted(matches, key=lambda m: (
        m.encoding, -m.length, m.input_offset, m.output_offset))
    kept = []
    for m in ordered:
        contained = any(
            k.encoding == m.encoding
            and k.input_offset <= m.input_offset and m.input_end <= k.input_end
            and k.output_offset <= m.output_offset and m.output_end <= k.output_end
            and not (k.input_offset == m.input_offset
                     and k.output_offset == m.output_offset
                     and k.length == m.length)
            for k in kept)
        if not contained:
            kept.append(m)
    return sort_matches(kept)


def sort_matches(matches):
    """Rank: length desc, then input offset asc, then output offset asc."""
    return sorted(matches, key=lambda m: (
        -m.length, m.input_offset, m.output_offset))


# ---------------------------------------------------------------------------
# Per-pair analysis


def analyze_gaps(pair):
    """Describe gaps between adjacent raw matches in input order."""
    raw = sorted((m for m in pair.matches if m.encoding == "raw"),
                 key=lambda m: (m.input_offset, m.output_offset))
    gaps = []
    for cur, nxt in zip(raw, raw[1:]):
        gi = nxt.input_offset - cur.input_end
        go = nxt.output_offset - cur.output_end
        if gi <= 0 and go <= 0:
            continue
        gi_hex = hex_preview(pair.input_data, cur.input_end, gi) if gi > 0 else ""
        go_hex = hex_preview(pair.output_data, cur.output_end, go) if go > 0 else ""
        gaps.append(Gap(gi, go, gi_hex, go_hex,
                        _interpret_gap(pair, cur, gi, go)))
    return gaps


def _interpret_gap(pair, cur, gi, go):
    if gi > 0 and go <= 0:
        if gi == 1:
            b = pair.input_data[cur.input_end]
            return ("candidate omitted delimiter: input byte 0x%02x at offset "
                    "%d absent between adjacent payload matches"
                    % (b, cur.input_end))
        return "input gap of %d bytes absent from output" % gi
    if gi <= 0 and go > 0:
        return ("output gap of %d bytes contains probable framing/padding bytes"
                % go)
    return ("input gap = %d, output gap = %d (lengths differ; framing or "
            "length-field bytes)" % (gi, go))


def summarize_pair(pair):
    """Compute per-pair flags and attach prefix/truncation notes."""
    raw = [m for m in pair.matches if m.encoding == "raw"]
    flags = {
        "has_raw_match": bool(raw),
        "full_input_match": False,
        "prefix_match": False,
        "longest_starts_at_input_0": False,
        "longest_ends_before_input_end": False,
        "has_hex_match": any(m.encoding.startswith("hex") for m in pair.matches),
        "has_base64_match": any(m.encoding == "base64" for m in pair.matches),
        "input_zero_output_offset": None,
    }
    size = pair.input_size
    for m in raw:
        if m.input_offset == 0 and size and m.length == size:
            flags["full_input_match"] = True
        elif m.input_offset == 0 and m.length < size:
            flags["prefix_match"] = True

    at_zero = [m for m in raw if m.input_offset == 0]
    if at_zero:
        flags["input_zero_output_offset"] = max(
            at_zero, key=lambda m: m.length).output_offset

    if raw:
        longest = max(raw, key=lambda m: m.length)
        flags["longest_starts_at_input_0"] = longest.input_offset == 0
        flags["longest_ends_before_input_end"] = (
            size > 0 and longest.input_end < size)
        if longest.input_offset == 0 and longest.length < size:
            longest.note = (
                "raw prefix match: input[0:%d] appears at output[0x%x:0x%x]; "
                "input appears truncated at %d bytes"
                % (longest.length, longest.output_offset, longest.output_end,
                   longest.length))
        elif longest.input_offset == 0 and size and longest.length == size:
            longest.note = ("full input appears at output[0x%x:0x%x]"
                            % (longest.output_offset, longest.output_end))
    pair.flags = flags


# ---------------------------------------------------------------------------
# Aggregate analysis


def _confidence(ratio):
    if ratio >= 0.8:
        return "high"
    if ratio >= 0.4:
        return "medium"
    return "low"


def summarize_aggregate(pairs):
    """Cross-pair counts, recurring offsets, and candidate observations."""
    total = len(pairs)
    out_offsets = Counter()
    in_offsets = Counter()
    lengths = Counter()
    counts = {
        "pairs_with_raw_match": 0,
        "pairs_with_full_input_match": 0,
        "pairs_with_prefix_match": 0,
        "pairs_with_hex_match": 0,
        "pairs_with_base64_match": 0,
    }
    repeated_pairs = 0
    truncated_pairs = 0
    delimiter_pairs = 0
    split_pairs = 0

    for p in pairs:
        f = p.flags
        counts["pairs_with_raw_match"] += f["has_raw_match"]
        counts["pairs_with_full_input_match"] += f["full_input_match"]
        counts["pairs_with_prefix_match"] += f["prefix_match"]
        counts["pairs_with_hex_match"] += f["has_hex_match"]
        counts["pairs_with_base64_match"] += f["has_base64_match"]
        if f["prefix_match"] and f["longest_ends_before_input_end"]:
            truncated_pairs += 1
        if f["input_zero_output_offset"] is not None:
            out_offsets[f["input_zero_output_offset"]] += 1
        raw = [m for m in p.matches if m.encoding == "raw"]
        for m in raw:
            in_offsets[m.input_offset] += 1
            lengths[m.length] += 1
        seen_in = Counter(m.input_offset for m in raw)
        if any(c > 1 for c in seen_in.values()):
            repeated_pairs += 1
        if len(raw) >= 2:
            split_pairs += 1
        if any(g.gap_input_len == 1 and g.gap_output_len <= 0 for g in p.gaps):
            delimiter_pairs += 1

    candidates = _build_candidates(
        total, counts, out_offsets, repeated_pairs, truncated_pairs,
        delimiter_pairs, split_pairs)

    return {
        "total_pairs": total,
        **counts,
        "common_output_offsets": _counter_list(out_offsets),
        "common_input_offsets": _counter_list(in_offsets),
        "most_common_match_lengths": [
            {"length": v, "pair_count": c} for v, c in lengths.most_common(10)],
        "candidates": candidates,
    }


def _counter_list(counter):
    return [{"offset": off, "offset_hex": "0x%04x" % off, "pair_count": c}
            for off, c in counter.most_common(10)]


def _build_candidates(total, counts, out_offsets, repeated, truncated,
                      delimiter, split):
    cands = []

    def add(ctype, n, details):
        if n <= 0 or total == 0:
            return
        ratio = n / total
        cands.append({
            "candidate_type": ctype,
            "pair_count": n,
            "support_ratio": round(ratio, 3),
            "details": details,
            "confidence": _confidence(ratio),
        })

    add("raw_payload_at_fixed_offset", counts["pairs_with_full_input_match"],
        "full input appears verbatim in output")
    if out_offsets:
        off, n = out_offsets.most_common(1)[0]
        if n > 1:
            add("raw_payload_at_fixed_offset", n,
                "input start appears at output offset 0x%04x" % off)
    add("input_prefix_truncated", truncated,
        "longest raw match starts at input 0 but ends before input end")
    add("input_split_by_delimiter", split,
        "input appears as multiple separated raw payload regions")
    add("delimiter_omitted", delimiter,
        "single input byte absent between adjacent payload matches")
    add("payload_repeated", repeated,
        "an input region appears at multiple output offsets")
    add("hex_encoded_payload", counts["pairs_with_hex_match"],
        "input bytes appear hex-encoded in output")
    add("base64_encoded_payload", counts["pairs_with_base64_match"],
        "input bytes appear base64-encoded in output")

    # Pairs where neither raw nor encoded input bytes were located at all.
    no_payload = total - max(
        counts["pairs_with_raw_match"],
        counts["pairs_with_hex_match"],
        counts["pairs_with_base64_match"])
    if no_payload > 0:
        ratio = no_payload / total if total else 0
        cands.append({
            "candidate_type": "no_payload_found",
            "pair_count": no_payload,
            "support_ratio": round(ratio, 3),
            "details": "no raw or encoded input bytes located in output",
            "confidence": _confidence(ratio),
        })
    # Rank by the spec priority, then by support.
    priority = {
        "raw_payload_at_fixed_offset": 0,
        "input_prefix_truncated": 1,
        "input_split_by_delimiter": 2,
        "delimiter_omitted": 3,
        "payload_repeated": 4,
        "hex_encoded_payload": 5,
        "base64_encoded_payload": 6,
        "no_payload_found": 7,
    }
    cands.sort(key=lambda c: (priority.get(c["candidate_type"], 99),
                              -c["support_ratio"]))
    return cands


# ---------------------------------------------------------------------------
# Output writers


def _match_rows(pairs):
    """Flatten all matches across pairs into ranked rows for text/CSV."""
    rows = []
    for p in pairs:
        for m in p.matches:
            rows.append((p, m))
    rows.sort(key=lambda pm: (-pm[1].length, pm[0].pair_id,
                              pm[1].input_offset, pm[1].output_offset))
    return rows


def _flat_match(pair, m):
    inp, out = pair.input_data, pair.output_data
    # Encoded previews are over the encoded form, so only show output bytes.
    show_input = m.encoding == "raw"
    return {
        "pair_id": pair.pair_id,
        "encoding": m.encoding,
        "input_path": pair.input_path,
        "output_path": pair.output_path,
        "input_offset": "0x%04x" % m.input_offset,
        "output_offset": "0x%04x" % m.output_offset,
        "length": m.length,
        "input_end": "0x%04x" % m.input_end,
        "output_end": "0x%04x" % m.output_end,
        "input_hex_preview":
            hex_preview(inp, m.input_offset, m.length) if show_input else "",
        "output_hex_preview": hex_preview(out, m.output_offset, m.length),
        "input_ascii_preview":
            ascii_preview(inp, m.input_offset, m.length) if show_input else "",
        "output_ascii_preview": ascii_preview(out, m.output_offset, m.length),
        "note": m.note,
    }


def write_text(pairs, aggregate, top, stream=None):
    stream = stream or sys.stdout
    rows = _match_rows(pairs)
    if not rows:
        print("(no input bytes located in output)", file=stream)
    else:
        shown = rows if top is None else rows[:top]
        table = []
        for p, m in shown:
            table.append([
                p.pair_id,
                m.encoding,
                "0x%04x" % m.input_offset,
                "0x%04x" % m.output_offset,
                str(m.length),
                m.note,
            ])
        headers = ["pair", "encoding", "in_off", "out_off", "len", "note"]
        _print_table(headers, table, stream)
        if top is not None and len(rows) > top:
            print("... (%d more; see --csv/--json for all)"
                  % (len(rows) - top), file=stream)

    cands = aggregate["candidates"]
    if cands:
        print("", file=stream)
        ctable = [[
            c["candidate_type"],
            "%d/%d" % (c["pair_count"], aggregate["total_pairs"]),
            c["confidence"],
            c["details"],
        ] for c in cands]
        _print_table(["candidate", "support", "confidence", "details"],
                     ctable, stream)


def _print_table(headers, rows, stream):
    widths = [len(h) for h in headers]
    for r in rows:
        for i, cell in enumerate(r):
            widths[i] = max(widths[i], len(cell))

    def fmt(cells):
        out = []
        for i, cell in enumerate(cells):
            out.append(cell if i == len(cells) - 1 else cell.ljust(widths[i]))
        return "  ".join(out).rstrip()

    print(fmt(headers), file=stream)
    for r in rows:
        print(fmt(r), file=stream)


def write_csv(pairs, path):
    try:
        with open(path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=MATCH_FIELDS, lineterminator="\n")
            w.writeheader()
            for p, m in _match_rows(pairs):
                w.writerow(_flat_match(p, m))
    except OSError as e:
        die("cannot write CSV %r: %s" % (path, e))


def write_json(pairs, aggregate, path):
    payload = {
        "pairs": [{
            "pair_id": p.pair_id,
            "input_path": p.input_path,
            "output_path": p.output_path,
            "input_size": p.input_size,
            "output_size": p.output_size,
            "flags": p.flags,
            "matches": [_flat_match(p, m) for m in sort_matches(p.matches)],
            "gaps": [vars(g) for g in p.gaps],
        } for p in pairs],
        "aggregate": aggregate,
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


def build_parser():
    p = argparse.ArgumentParser(
        prog="payloadscan",
        description="Find where input bytes appear in related output artifacts.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    src = p.add_argument_group("input selection")
    src.add_argument("--pair", action="append", metavar="INPUT:OUTPUT",
                     help="an input/output pair (repeatable)")
    src.add_argument("--manifest", help="CSV manifest of input/output paths")
    src.add_argument("--input-column",
                     help="manifest column holding input paths")
    src.add_argument("--output-column",
                     help="manifest column holding output paths")

    scan = p.add_argument_group("scanning")
    scan.add_argument("--min-run", type=int, default=4,
                      help="minimum match length in bytes (default: 4)")
    scan.add_argument("--max-matches-per-pair", type=int, default=1000,
                      help="cap matches recorded per pair (default: 1000)")
    scan.add_argument("--scan-raw", action=argparse.BooleanOptionalAction,
                      default=True, help="scan for raw byte matches")
    scan.add_argument("--scan-hex", action=argparse.BooleanOptionalAction,
                      default=True, help="scan for hex-encoded input")
    scan.add_argument("--scan-base64", action=argparse.BooleanOptionalAction,
                      default=True, help="scan for base64-encoded input")
    scan.add_argument("--case-insensitive-hex", action="store_true",
                      help="match hex encodings regardless of case")

    out = p.add_argument_group("output")
    out.add_argument("--top", type=int, default=None,
                     help="limit rows in the text match table")
    out.add_argument("--csv", help="write flat match rows to this CSV path")
    out.add_argument("--json", help="write structured results to this JSON path")
    out.add_argument("--no-text", action="store_true",
                     help="suppress the human-readable text output")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)

    if args.min_run < 1:
        die("--min-run must be >= 1")
    if args.max_matches_per_pair < 1:
        die("--max-matches-per-pair must be >= 1")
    if not args.pair and not args.manifest:
        die("no input pairs: use --pair INPUT:OUTPUT or --manifest")

    raw_pairs = parse_pairs(args.pair)
    if args.manifest:
        raw_pairs += load_pairs_from_manifest(
            args.manifest, args.input_column, args.output_column)
    if not raw_pairs:
        die("no input/output pairs resolved")

    pairs = build_pairs(raw_pairs)

    for p in pairs:
        matches = []
        if args.scan_raw:
            matches += find_raw_matches(
                p.input_data, p.output_data, args.min_run,
                args.max_matches_per_pair)
        matches += find_encoded_matches(
            p.input_data, p.output_data, args.min_run,
            args.max_matches_per_pair, args.scan_hex, args.scan_base64,
            args.case_insensitive_hex)
        p.matches = dedupe_matches(matches)
        p.gaps = analyze_gaps(p)
        summarize_pair(p)

    aggregate = summarize_aggregate(pairs)

    if not args.no_text:
        write_text(pairs, aggregate, args.top)
    if args.csv:
        write_csv(pairs, args.csv)
    if args.json:
        write_json(pairs, aggregate, args.json)

    sys.exit(0)


if __name__ == "__main__":
    main()
