#!/usr/bin/env python3
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""offsetstats -- per-offset and per-range statistics across a binary corpus.

Given many related binary artifacts (samples from an unknown format, protocol
dumps, API payload bodies, serialized request/response pairs, extracted packet
payloads), offsetstats reads every file offset-by-offset and reports how each
byte position behaves across the corpus: is it stable, always zero, usually
printable ASCII, low- or high-variance? It then optionally collapses adjacent
offsets that behave alike into labeled ranges (stable headers, zero/reserved
areas, printable strings, noisy payloads).

This is the broad statistical first look. It produces EVIDENCE, not conclusions.
Every classification is a heuristic statistical label -- "stable", "stable_zero",
"high_variance" -- and never a claim about a field's semantic meaning. Use it to
find regions worth investigating, then test specific hypotheses with the other
tools:
  * bindiffmap / mapranges -- exact stability maps and spans
  * bindelta              -- pairwise differences
  * fieldscan             -- candidate scalar fields
  * maskdiff              -- masked comparisons
  * payloadscan           -- where input bytes appear in output

What it does:
  * Scan offsets [--offset-start, --offset-end) across every file.
  * Per offset: present/missing counts, unique count, min/max, most-common
    value, zero/printable/control ratios, byte sum, mean, variance, and Shannon
    entropy over the byte values.
  * Classify each offset heuristically (stable, stable_zero, mostly_zero,
    mostly_printable, mostly_stable, high_variance, low_variance, printable,
    absent, ...).
  * Optionally collapse adjacent like-behaving offsets into ranges (--ranges).
  * Emit a human-readable summary, CSV, and/or JSON.

What it does NOT do: full file-format parsing, semantic field proof, checksum
discovery, running targets, generating corpora, or prose report generation.

Length handling: --mode common (default) analyzes only offsets present in every
file -- best for fixed headers. --mode union analyzes every offset present in at
least one file, counting shorter files as "missing" past their end and computing
stats from the present bytes only.

Pure standard library. No third-party dependencies.

Exit status:
    0  ran successfully
    2  usage or I/O error
"""

import argparse
import csv
import json
import math
import sys
from collections import Counter
from dataclasses import dataclass, field

# Thresholds for the heuristic classifier. Documented and intentionally simple;
# these are statistical labels only, never semantic claims.
MOSTLY_RATIO = 0.95          # most_common / zero / printable "mostly" cutoff
HIGH_ENTROPY = 6.0           # bits; >= this looks noisy / payload-like
LOW_ENTROPY = 1.0            # bits; <= this (and not stable) is low-variance
HIGH_VARIANCE_UNIQUE = 0.5   # unique_count / present_count >= this is high-var
PRINTABLE_HINT = 0.75        # printable_ratio >= this (but < MOSTLY) -> printable

MODES = ("common", "union")
RANGE_KEYS = ("class", "stability", "zero", "printable")

# Column order shared by the CSV writer and the JSON per-offset objects.
FIELDS = [
    "offset", "present_count", "missing_count", "total_files", "present_ratio",
    "unique_count", "min_value", "max_value", "most_common_value",
    "most_common_count", "most_common_ratio", "zero_count", "zero_ratio",
    "nonzero_count", "printable_count", "printable_ratio",
    "ascii_control_count", "ascii_control_ratio", "byte_sum", "mean_value",
    "variance", "entropy", "classification", "notes",
]

# CSV adds decimal+hex companions for byte values; keep the order explicit.
CSV_FIELDS = [
    "offset", "offset_hex", "present_count", "missing_count", "total_files",
    "present_ratio", "unique_count", "min_value", "min_value_hex", "max_value",
    "max_value_hex", "most_common_value_dec", "most_common_value_hex",
    "most_common_count", "most_common_ratio", "zero_count", "zero_ratio",
    "nonzero_count", "printable_count", "printable_ratio",
    "ascii_control_count", "ascii_control_ratio", "byte_sum", "mean_value",
    "variance", "entropy", "classification", "notes",
]


def warn(msg):
    print("offsetstats: warning: " + msg, file=sys.stderr)


def die(msg):
    print("offsetstats: error: " + msg, file=sys.stderr)
    sys.exit(2)


def read_bytes(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError as e:
        die("cannot read %r: %s" % (path, e))


def is_printable(b):
    """True if b is a printable ASCII byte (0x20..0x7e)."""
    return 0x20 <= b <= 0x7E


def is_control(b):
    """True if b is an ASCII control byte (0x00..0x1f or 0x7f)."""
    return b < 0x20 or b == 0x7F


def hexdump(byts):
    return " ".join("%02x" % b for b in byts)


def asciidump(byts):
    return "".join(chr(b) if is_printable(b) else "." for b in byts)


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------

def compute_entropy(counts, n):
    """Shannon entropy in bits over a byte-value distribution.

    counts maps byte value -> occurrences; n is the total. Returns 0.0 for an
    empty or constant column and approaches 8.0 for a uniform spread of bytes.
    """
    if n <= 0:
        return 0.0
    h = 0.0
    for c in counts.values():
        if c:
            p = c / n
            h -= p * math.log2(p)
    return h


@dataclass
class OffsetStats:
    offset: int
    present_count: int
    missing_count: int
    total_files: int
    present_ratio: float
    unique_count: int
    min_value: int | None
    max_value: int | None
    most_common_value: int | None
    most_common_count: int
    most_common_ratio: float
    zero_count: int
    zero_ratio: float
    nonzero_count: int
    printable_count: int
    printable_ratio: float
    ascii_control_count: int
    ascii_control_ratio: float
    byte_sum: int
    mean_value: float
    variance: float
    entropy: float
    classification: str = ""
    notes: str = ""


def compute_offset_stats(offset, values, total_files):
    """Compute every per-offset statistic from the present byte values.

    values is the list of bytes present at this offset (files too short to reach
    the offset are simply absent from the list). total_files is the corpus size,
    used for present/missing accounting.
    """
    present = len(values)
    missing = total_files - present
    present_ratio = present / total_files if total_files else 0.0

    if present == 0:
        return OffsetStats(
            offset=offset, present_count=0, missing_count=missing,
            total_files=total_files, present_ratio=present_ratio,
            unique_count=0, min_value=None, max_value=None,
            most_common_value=None, most_common_count=0, most_common_ratio=0.0,
            zero_count=0, zero_ratio=0.0, nonzero_count=0, printable_count=0,
            printable_ratio=0.0, ascii_control_count=0, ascii_control_ratio=0.0,
            byte_sum=0, mean_value=0.0, variance=0.0, entropy=0.0)

    counts = Counter(values)
    mc_value, mc_count = counts.most_common(1)[0]
    zero_count = counts.get(0, 0)
    printable_count = sum(c for v, c in counts.items() if is_printable(v))
    control_count = sum(c for v, c in counts.items() if is_control(v))
    byte_sum = sum(values)
    mean = byte_sum / present
    variance = sum((v - mean) ** 2 for v in values) / present

    return OffsetStats(
        offset=offset,
        present_count=present,
        missing_count=missing,
        total_files=total_files,
        present_ratio=present_ratio,
        unique_count=len(counts),
        min_value=min(counts),
        max_value=max(counts),
        most_common_value=mc_value,
        most_common_count=mc_count,
        most_common_ratio=mc_count / present,
        zero_count=zero_count,
        zero_ratio=zero_count / present,
        nonzero_count=present - zero_count,
        printable_count=printable_count,
        printable_ratio=printable_count / present,
        ascii_control_count=control_count,
        ascii_control_ratio=control_count / present,
        byte_sum=byte_sum,
        mean_value=mean,
        variance=variance,
        entropy=compute_entropy(counts, present),
    )


def classify_offset(s):
    """Assign a heuristic classification + note. Statistical labels only.

    Checked in priority order so the strongest signal wins. See module-level
    threshold constants for the cutoffs.
    """
    if s.present_count == 0:
        s.classification = "absent"
        s.notes = "no file reaches this offset"
        return s

    note_bits = []
    if s.missing_count > 0:
        note_bits.append("missing in %d/%d files" %
                         (s.missing_count, s.total_files))

    if s.unique_count == 1:
        if s.most_common_value == 0:
            s.classification = "stable_zero"
            note_bits.append("reserved/padding candidate")
        elif is_printable(s.most_common_value):
            s.classification = "stable"
            note_bits.append("constant printable %r" %
                             chr(s.most_common_value))
        else:
            s.classification = "stable"
            note_bits.append("constant 0x%02x" % s.most_common_value)
    elif s.zero_ratio >= MOSTLY_RATIO:
        s.classification = "mostly_zero"
        note_bits.append("padding-like")
    elif s.printable_ratio >= MOSTLY_RATIO:
        s.classification = "mostly_printable"
        note_bits.append("text-like")
    elif s.most_common_ratio >= MOSTLY_RATIO:
        s.classification = "mostly_stable"
        note_bits.append("dominant value 0x%02x (%.0f%%)" %
                         (s.most_common_value, 100 * s.most_common_ratio))
    elif (s.entropy >= HIGH_ENTROPY or
          s.unique_count >= max(2, HIGH_VARIANCE_UNIQUE * s.present_count)):
        s.classification = "high_variance"
        note_bits.append("payload-like/noisy")
    elif s.entropy <= LOW_ENTROPY:
        s.classification = "low_variance"
        if 0 <= s.max_value < 16:
            note_bits.append("small integer-like")
        else:
            note_bits.append("few distinct values")
    elif s.printable_ratio >= PRINTABLE_HINT:
        s.classification = "printable"
        note_bits.append("often printable")
    else:
        s.classification = "low_variance" if s.unique_count <= 4 else "high_variance"

    s.notes = "; ".join(note_bits)
    return s


def build_offset_stats(datas, start, end, mode):
    """Compute OffsetStats for every offset in [start, end) under the mode.

    common mode: only offsets present in every file (capped at shortest length).
    union mode: every offset up to the longest file; shorter files count as
    missing past their end and contribute nothing to that column.
    """
    total = len(datas)
    lengths = [len(d) for d in datas]
    shortest = min(lengths)
    if mode == "common":
        end = min(end, shortest)
    stats = []
    for offset in range(start, end):
        values = [d[offset] for d in datas if offset < len(d)]
        s = compute_offset_stats(offset, values, total)
        classify_offset(s)
        stats.append(s)
    return stats


# ---------------------------------------------------------------------------
# Range summaries
# ---------------------------------------------------------------------------

@dataclass
class RangeStats:
    start: int
    end: int                 # exclusive
    length: int
    classification: str
    present_ratio_min: float
    present_ratio_max: float
    unique_count_min: int
    unique_count_max: int
    entropy_min: float
    entropy_max: float
    zero_ratio_min: float
    zero_ratio_max: float
    printable_ratio_min: float
    printable_ratio_max: float
    stable_preview_hex: str = ""
    stable_preview_ascii: str = ""
    notes: str = ""
    members: list = field(default_factory=list)


def _range_key(s, range_key):
    """Coarse grouping key for collapsing adjacent offsets into ranges."""
    if range_key == "class":
        return s.classification
    if range_key == "stability":
        return "stable" if s.classification in ("stable", "stable_zero") else "variable"
    if range_key == "zero":
        return "zero" if s.classification in ("stable_zero", "mostly_zero") else "nonzero"
    if range_key == "printable":
        return "printable" if s.classification in (
            "mostly_printable", "printable") else "nonprintable"
    return s.classification


def summarize_ranges(stats_list, range_key, min_range_len):
    """Collapse adjacent offsets sharing a coarse key into RangeStats records."""
    ranges = []
    group = []
    cur_key = None
    for s in stats_list:
        key = _range_key(s, range_key)
        # Offsets must be contiguous as well as share a key.
        contiguous = group and s.offset == group[-1].offset + 1
        if group and key == cur_key and contiguous:
            group.append(s)
        else:
            if group:
                ranges.append(_make_range(group, range_key))
            group = [s]
            cur_key = key
    if group:
        ranges.append(_make_range(group, range_key))
    return [r for r in ranges if r.length >= min_range_len]


def _make_range(group, range_key):
    start = group[0].offset
    end = group[-1].offset + 1
    classification = _range_label(group, range_key)
    r = RangeStats(
        start=start,
        end=end,
        length=end - start,
        classification=classification,
        present_ratio_min=min(s.present_ratio for s in group),
        present_ratio_max=max(s.present_ratio for s in group),
        unique_count_min=min(s.unique_count for s in group),
        unique_count_max=max(s.unique_count for s in group),
        entropy_min=min(s.entropy for s in group),
        entropy_max=max(s.entropy for s in group),
        zero_ratio_min=min(s.zero_ratio for s in group),
        zero_ratio_max=max(s.zero_ratio for s in group),
        printable_ratio_min=min(s.printable_ratio for s in group),
        printable_ratio_max=max(s.printable_ratio for s in group),
        members=group,
    )
    _attach_range_preview(r, group)
    return r


def _range_label(group, range_key):
    """Pick a readable range label.

    For the default class key, a uniformly-classified run keeps that label; a
    fully-stable printable run is promoted to stable_printable. Otherwise the
    coarse key is used.
    """
    classes = {s.classification for s in group}
    if len(classes) == 1:
        only = next(iter(classes))
        if only == "stable" and all(s.printable_ratio >= MOSTLY_RATIO for s in group):
            return "stable_printable"
        return only
    return _range_key(group[0], range_key)


def _attach_range_preview(r, group):
    """For stable ranges, record the invariant bytes as hex + ASCII preview."""
    if r.classification not in ("stable", "stable_zero", "stable_printable"):
        return
    if any(s.unique_count != 1 for s in group):
        return
    invariant = bytes(s.most_common_value for s in group)
    r.stable_preview_hex = hexdump(invariant)
    r.stable_preview_ascii = asciidump(invariant)
    if r.classification == "stable_printable":
        r.notes = '"%s"' % r.stable_preview_ascii
    elif r.classification == "stable_zero":
        r.notes = "reserved/padding candidate"


# ---------------------------------------------------------------------------
# Output: text
# ---------------------------------------------------------------------------

def _interesting_offsets(stats_list):
    """Pick offsets worth showing in the per-offset text table.

    Stable-printable, stable-zero, high-entropy, mostly-stable-but-not-stable,
    and (union mode) offsets with missing data. Kept in offset order.
    """
    out = []
    for s in stats_list:
        c = s.classification
        if c in ("stable", "stable_zero", "high_variance", "mostly_stable",
                 "mostly_printable", "mostly_zero"):
            out.append(s)
        elif s.missing_count > 0 and c != "absent":
            out.append(s)
    return out


def _pad_table(headers, rows):
    """Render an aligned table; the trailing column is left unpadded."""
    widths = [len(h) for h in headers]
    for r in rows:
        for i, cell in enumerate(r):
            widths[i] = max(widths[i], len(cell))

    def fmt(cells):
        out = []
        for i, cell in enumerate(cells):
            if i == len(cells) - 1:
                out.append(cell)
            else:
                out.append(cell.ljust(widths[i]))
        return "  ".join(out).rstrip()

    lines = [fmt(headers)]
    lines.extend(fmt(r) for r in rows)
    return lines


def write_text(summary, stats_list, ranges, top, stream=None):
    stream = stream or sys.stdout
    out = []
    out.append("Files: %d" % summary["file_count"])
    out.append("Mode: %s" % summary["mode"])
    out.append("Offsets analyzed: 0x%04x..0x%04x" %
               (summary["offset_start"], summary["offset_end"]))
    if summary["file_count"] == 1:
        out.append("Note: single file -- limited evidence "
                   "(every offset is trivially 'stable').")
    out.append("")

    if not stats_list:
        out.append("(no offsets to analyze)")
        print("\n".join(out), file=stream)
        return

    if ranges is not None:
        out.append("Ranges:")
        if not ranges:
            out.append("(no interesting ranges found)")
        else:
            shown = ranges if top is None else ranges[:top]
            rows = []
            for r in shown:
                preview = r.notes or (r.stable_preview_hex
                                      if r.stable_preview_hex else "")
                rows.append([
                    "0x%04x..0x%04x" % (r.start, r.end),
                    str(r.length),
                    r.classification,
                    "%.0f" % (100 * r.zero_ratio_max),
                    "%.0f" % (100 * r.printable_ratio_max),
                    "%.2f..%.2f" % (r.entropy_min, r.entropy_max),
                    preview,
                ])
            headers = ["range", "len", "class", "zero%", "print%", "entropy",
                       "preview/note"]
            out.extend(_pad_table(headers, rows))
            if top is not None and len(ranges) > top:
                out.append("... (%d more; see --csv/--json for all)" %
                           (len(ranges) - top))
        out.append("")

    interesting = _interesting_offsets(stats_list)
    out.append("Interesting offsets:")
    if not interesting:
        out.append("(none stood out)")
    else:
        shown = interesting if top is None else interesting[:top]
        rows = []
        for s in shown:
            mc = "" if s.most_common_value is None else "0x%02x" % s.most_common_value
            rows.append([
                "0x%04x" % s.offset,
                s.classification,
                "%d/%d" % (s.present_count, s.total_files),
                str(s.unique_count),
                mc,
                "%.0f" % (100 * s.zero_ratio),
                "%.0f" % (100 * s.printable_ratio),
                "%.2f" % s.entropy,
                s.notes,
            ])
        headers = ["offset", "class", "present", "uniq", "common", "zero%",
                   "print%", "entropy", "note"]
        out.extend(_pad_table(headers, rows))
        if top is not None and len(interesting) > top:
            out.append("... (%d more; see --csv/--json for all)" %
                       (len(interesting) - top))

    print("\n".join(out), file=stream)


# ---------------------------------------------------------------------------
# Output: CSV + JSON
# ---------------------------------------------------------------------------

def _round(x, n=4):
    return round(x, n)


def _csv_row(s):
    return {
        "offset": s.offset,
        "offset_hex": "0x%04x" % s.offset,
        "present_count": s.present_count,
        "missing_count": s.missing_count,
        "total_files": s.total_files,
        "present_ratio": _round(s.present_ratio),
        "unique_count": s.unique_count,
        "min_value": "" if s.min_value is None else s.min_value,
        "min_value_hex": "" if s.min_value is None else "0x%02x" % s.min_value,
        "max_value": "" if s.max_value is None else s.max_value,
        "max_value_hex": "" if s.max_value is None else "0x%02x" % s.max_value,
        "most_common_value_dec": ("" if s.most_common_value is None
                                  else s.most_common_value),
        "most_common_value_hex": ("" if s.most_common_value is None
                                  else "0x%02x" % s.most_common_value),
        "most_common_count": s.most_common_count,
        "most_common_ratio": _round(s.most_common_ratio),
        "zero_count": s.zero_count,
        "zero_ratio": _round(s.zero_ratio),
        "nonzero_count": s.nonzero_count,
        "printable_count": s.printable_count,
        "printable_ratio": _round(s.printable_ratio),
        "ascii_control_count": s.ascii_control_count,
        "ascii_control_ratio": _round(s.ascii_control_ratio),
        "byte_sum": s.byte_sum,
        "mean_value": _round(s.mean_value),
        "variance": _round(s.variance),
        "entropy": _round(s.entropy),
        "classification": s.classification,
        "notes": s.notes,
    }


def write_csv(path, stats_list):
    try:
        with open(path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=CSV_FIELDS, lineterminator="\n")
            w.writeheader()
            for s in stats_list:
                w.writerow(_csv_row(s))
    except OSError as e:
        die("cannot write CSV %r: %s" % (path, e))


def _json_offset(s):
    obj = {k: getattr(s, k) for k in FIELDS}
    obj["offset_hex"] = "0x%04x" % s.offset
    if s.most_common_value is not None:
        obj["most_common_hex"] = "0x%02x" % s.most_common_value
    else:
        obj["most_common_hex"] = None
    # Round the floats for stable, readable output.
    for k in ("present_ratio", "most_common_ratio", "zero_ratio",
              "printable_ratio", "ascii_control_ratio", "mean_value",
              "variance", "entropy"):
        obj[k] = _round(obj[k])
    return obj


def _json_range(r):
    return {
        "start": r.start,
        "end": r.end,
        "start_hex": "0x%04x" % r.start,
        "end_hex": "0x%04x" % r.end,
        "length": r.length,
        "classification": r.classification,
        "present_ratio_min": _round(r.present_ratio_min),
        "present_ratio_max": _round(r.present_ratio_max),
        "unique_count_min": r.unique_count_min,
        "unique_count_max": r.unique_count_max,
        "entropy_min": _round(r.entropy_min),
        "entropy_max": _round(r.entropy_max),
        "zero_ratio_min": _round(r.zero_ratio_min),
        "zero_ratio_max": _round(r.zero_ratio_max),
        "printable_ratio_min": _round(r.printable_ratio_min),
        "printable_ratio_max": _round(r.printable_ratio_max),
        "stable_preview_hex": r.stable_preview_hex,
        "stable_preview_ascii": r.stable_preview_ascii,
        "notes": r.notes,
    }


def write_json(path, summary, stats_list, ranges):
    payload = {
        "summary": summary,
        "offsets": [_json_offset(s) for s in stats_list],
        "ranges": [] if ranges is None else [_json_range(r) for r in ranges],
    }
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
        prog="offsetstats",
        description="Compute per-offset and per-range statistics across a "
                    "corpus of related binary files.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="offsetstats reports statistical behavior by offset. It does NOT "
               "prove semantic meaning. Use it with fieldscan, payloadscan, "
               "maskdiff, bindelta, bindiffmap, and mapranges.",
    )
    p.add_argument("files", nargs="*", help="binary artifact files to analyze")
    p.add_argument("--offset-start", type=int, default=0, metavar="N",
                   help="first offset to analyze (default: %(default)s)")
    p.add_argument("--offset-end", type=int, default=None, metavar="N",
                   help="stop offset, exclusive (default: longest file length)")
    p.add_argument("--mode", choices=MODES, default="common",
                   help="common = only offsets present in all files; "
                        "union = all observed offsets (default: %(default)s)")
    p.add_argument("--ranges", action="store_true",
                   help="emit a summary of adjacent like-behaving ranges")
    p.add_argument("--range-key", choices=RANGE_KEYS, default="class",
                   help="how adjacent offsets are grouped into ranges "
                        "(default: %(default)s)")
    p.add_argument("--min-range-len", type=int, default=1, metavar="N",
                   help="drop ranges shorter than N bytes (default: %(default)s)")
    p.add_argument("--top", type=int, metavar="N",
                   help="limit text tables to the top N rows")
    p.add_argument("--csv", metavar="PATH", help="write all per-offset rows as CSV")
    p.add_argument("--json", metavar="PATH",
                   help="write summary, offsets, and ranges as JSON")
    p.add_argument("--no-text", action="store_true",
                   help="suppress the human-readable text output")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)

    if not args.files:
        die("no input files given")
    if args.offset_start < 0:
        die("--offset-start must be >= 0")
    if args.min_range_len < 1:
        die("--min-range-len must be >= 1")

    datas = [read_bytes(path) for path in args.files]
    total = len(datas)
    longest = max(len(d) for d in datas)

    start = args.offset_start
    end = args.offset_end if args.offset_end is not None else longest
    if args.offset_end is not None and end > longest:
        warn("--offset-end %d is beyond the longest file (%d bytes)"
             % (end, longest))
    if start >= end:
        warn("offset range is empty (start=%d >= end=%d); nothing to analyze"
             % (start, end))
    if start >= longest and longest > 0:
        warn("--offset-start %d is beyond every file (longest is %d bytes)"
             % (start, longest))

    stats_list = build_offset_stats(datas, start, end, args.mode)
    analyzed_end = start + len(stats_list)  # common mode may cap below `end`

    ranges = None
    if args.ranges:
        ranges = summarize_ranges(stats_list, args.range_key, args.min_range_len)

    summary = {
        "file_count": total,
        "mode": args.mode,
        "offset_start": start,
        "offset_end": analyzed_end,
    }

    if args.csv:
        write_csv(args.csv, stats_list)
    if args.json:
        write_json(args.json, summary, stats_list, ranges)
    if not args.no_text:
        write_text(summary, stats_list, ranges, args.top)

    print("offsetstats: %d file(s), mode %s, analyzed offsets %d..%d (%d offsets)"
          % (total, args.mode, start, analyzed_end, len(stats_list)),
          file=sys.stderr)


if __name__ == "__main__":
    main()
