#!/usr/bin/env python3
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""maskdiff -- compare binary artifacts while ignoring known noisy ranges.

Two related artifacts often differ only in a handful of volatile fields: a
timestamp, a sequence counter, a checksum, a reserved region. maskdiff answers
the question "are these files identical once I ignore those bytes, and what
differences remain?" You supply byte ranges to mask -- on the command line or
in a mask file -- and maskdiff reports, per comparison, whether the files are
equal after masking and exactly which unmasked bytes still differ.

This is an EXACT tool. It reports literal byte facts about the files you give
it. It does NOT infer what a masked field means. maskdiff proves only that the
selected ranges explain the selected differences; pair it with fieldscan and
payloadscan (to find candidate noisy fields) and with bindelta / bindiffmap /
mapranges (to confirm structure).

What it does:
  * Compare two files, or many files against a --baseline, or all files
    --pairwise.
  * Mask byte ranges given as --mask RANGE (repeatable) and/or --mask-file.
  * wildcard mode (default): masked bytes are ignored for equality.
    normalize mode: masked bytes are replaced with --mask-byte, then compared.
  * Report sizes, equal-after-mask, unmasked diff count, masked diff/equal
    counts, and the remaining diff hunks.
  * Emit human-readable text, CSV, and JSON.

What it does NOT do: checksum discovery, file-format parsing, running targets,
generating corpora, writing normalized files, or prose reports.

Range syntax (offsets decimal or hex, ranges half-open [start, end)):
    START:END       mask bytes START through END-1
    START:+LEN      mask LEN bytes starting at START
    OFFSET          mask the single byte at OFFSET

Pure standard library. No third-party dependencies.

Exit status:
    0  ran successfully (files may or may not be equal after masking)
    2  usage or I/O error
"""

import argparse
import csv
import json
import sys
from dataclasses import dataclass, field

# Column order shared by the CSV writer and the flat JSON comparison summary.
FIELDS = [
    "left_path", "right_path", "left_size", "right_size", "mode",
    "equal_after_mask", "unmasked_diff_count", "masked_diff_count",
    "masked_equal_count", "masked_ranges_applied", "size_difference", "notes",
]


def warn(msg):
    print("maskdiff: warning: " + msg, file=sys.stderr)


def die(msg):
    print("maskdiff: error: " + msg, file=sys.stderr)
    sys.exit(2)


def read_bytes(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError as e:
        die("cannot read %r: %s" % (path, e))


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class Mask:
    """A half-open byte range [start, end) with an optional label."""
    start: int
    end: int
    label: str = ""

    @property
    def length(self):
        return self.end - self.start


@dataclass
class Hunk:
    """A contiguous run of unmasked differing offsets."""
    offset: int
    length: int
    left_hex: str
    right_hex: str
    left_ascii: str
    right_ascii: str


@dataclass
class Comparison:
    left_path: str
    right_path: str
    left_size: int
    right_size: int
    mode: str
    equal_after_mask: bool = False
    unmasked_diff_count: int = 0
    masked_diff_count: int = 0
    masked_equal_count: int = 0
    masked_ranges_applied: int = 0
    size_difference: int = 0
    notes: list = field(default_factory=list)
    diff_hunks: list = field(default_factory=list)


# ---------------------------------------------------------------------------
# Range + mask parsing
# ---------------------------------------------------------------------------

def _parse_int(tok, what):
    try:
        return int(tok, 0)  # accepts 8, 0x08, 0o..., 0b...
    except ValueError:
        die("bad %s %r (%r is not an integer)" % (what, tok, tok))


def parse_range(text):
    """Parse a range spec into (start, end). Half-open [start, end).

    Forms: START:END, START:+LEN, or a bare OFFSET (single byte).
    """
    text = text.strip()
    if not text:
        die("empty range")
    if ":" not in text:
        start = _parse_int(text, "range offset")
        if start < 0:
            die("bad range %r (offset must be >= 0)" % text)
        return start, start + 1

    start_tok, end_tok = text.split(":", 1)
    start_tok, end_tok = start_tok.strip(), end_tok.strip()
    if not start_tok or not end_tok:
        die("bad range %r (expected START:END or START:+LEN)" % text)
    start = _parse_int(start_tok, "range start")
    if end_tok.startswith("+"):
        length = _parse_int(end_tok[1:].strip(), "range length")
        if length < 0:
            die("bad range %r (length must be >= 0)" % text)
        end = start + length
    else:
        end = _parse_int(end_tok, "range end")
    if start < 0:
        die("bad range %r (start must be >= 0)" % text)
    if end < start:
        die("bad range %r (end %d < start %d)" % (text, end, start))
    return start, end


def parse_masks(specs):
    """Parse repeatable --mask RANGE specs into a list of unlabeled Masks."""
    masks = []
    for spec in specs or []:
        start, end = parse_range(spec)
        masks.append(Mask(start, end))
    return masks


def load_mask_file(path):
    """Parse a mask file into a list of labeled Masks.

    Blank lines and lines starting with '#' are ignored. The first
    whitespace-delimited field is the range; the rest of the line is an
    optional label/comment carried into output.
    """
    masks = []
    try:
        with open(path, "r") as f:
            lines = f.readlines()
    except OSError as e:
        die("cannot read mask file %r: %s" % (path, e))
    for lineno, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        spec = parts[0]
        label = parts[1].strip() if len(parts) > 1 else ""
        try:
            start, end = parse_range(spec)
        except SystemExit:
            die("bad mask file %r line %d: %r" % (path, lineno, raw.rstrip()))
        masks.append(Mask(start, end, label))
    return masks


def merge_masks(masks):
    """Coalesce overlapping and adjacent ranges into minimal (start, end) spans.

    Used internally for the masked-position membership test. Zero-length masks
    contribute nothing and are dropped here (the original labeled list is kept
    separately for reporting).
    """
    spans = sorted((m.start, m.end) for m in masks if m.end > m.start)
    merged = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def is_masked(offset, merged):
    """True if offset falls inside any merged span. Linear scan; spans are few."""
    for start, end in merged:
        if start <= offset < end:
            return True
        if offset < start:
            break
    return False


# ---------------------------------------------------------------------------
# Rendering primitives
# ---------------------------------------------------------------------------

def printable(b):
    return chr(b) if 0x20 <= b <= 0x7E else "."


def format_hex_ascii(buf, start, end):
    """Return (hex, ascii) for buf[start:end]; absent bytes render as -- / space."""
    hexs = []
    chars = []
    for i in range(start, end):
        if i < len(buf):
            hexs.append("%02x" % buf[i])
            chars.append(printable(buf[i]))
        else:
            hexs.append("--")
            chars.append(" ")
    return " ".join(hexs), "".join(chars)


# ---------------------------------------------------------------------------
# Comparison
# ---------------------------------------------------------------------------

def find_diff_hunks(left, right, merged, context, max_diffs):
    """Group consecutive unmasked differing offsets into hunks.

    A run is broken by any equal or masked offset. context adds surrounding
    bytes to each hunk's hex preview; max_diffs caps the number of hunks.
    """
    maxlen = max(len(left), len(right))
    runs = []
    run_start = None
    for i in range(maxlen):
        differs = False
        if is_masked(i, merged):
            differs = False
        else:
            lb = left[i] if i < len(left) else None
            rb = right[i] if i < len(right) else None
            differs = lb != rb
        if differs:
            if run_start is None:
                run_start = i
        elif run_start is not None:
            runs.append((run_start, i))
            run_start = None
    if run_start is not None:
        runs.append((run_start, maxlen))

    hunks = []
    for run_start, run_end in runs:
        lo = max(0, run_start - context)
        hi = min(maxlen, run_end + context)
        left_hex, left_ascii = format_hex_ascii(left, lo, hi)
        right_hex, right_ascii = format_hex_ascii(right, lo, hi)
        hunks.append(Hunk(
            offset=run_start,
            length=run_end - run_start,
            left_hex=left_hex,
            right_hex=right_hex,
            left_ascii=left_ascii,
            right_ascii=right_ascii,
        ))
    truncated = False
    if max_diffs is not None and len(hunks) > max_diffs:
        hunks = hunks[:max_diffs]
        truncated = True
    return hunks, len(runs), truncated


def compare_pair(left_path, right_path, left, right, masks, merged, mode,
                 context, max_diffs):
    """Compare two byte buffers under the given masks and return a Comparison.

    wildcard and normalize modes produce the same equal-after-mask result, since
    masked offsets are excluded from the comparison either way; the mode is
    recorded for the caller and as the basis for future normalized-file output.
    """
    left_size, right_size = len(left), len(right)
    n = min(left_size, right_size)
    maxlen = max(left_size, right_size)

    cmp = Comparison(
        left_path=left_path,
        right_path=right_path,
        left_size=left_size,
        right_size=right_size,
        mode=mode,
        size_difference=right_size - left_size,
    )

    for i in range(n):
        if left[i] != right[i]:
            if is_masked(i, merged):
                cmp.masked_diff_count += 1
            # unmasked diffs are tallied from the hunks below
        elif is_masked(i, merged):
            cmp.masked_equal_count += 1

    # Tail bytes exist in only the longer file. Masked tail bytes are ignored
    # (counted as masked diffs); unmasked tail bytes are real differences.
    for i in range(n, maxlen):
        if is_masked(i, merged):
            cmp.masked_diff_count += 1

    hunks, run_count, truncated = find_diff_hunks(
        left, right, merged, context, max_diffs)
    cmp.diff_hunks = hunks
    cmp.unmasked_diff_count = sum(
        1 for i in range(maxlen)
        if not is_masked(i, merged)
        and (left[i] if i < left_size else None)
            != (right[i] if i < right_size else None))
    cmp.equal_after_mask = cmp.unmasked_diff_count == 0
    cmp.masked_ranges_applied = sum(
        1 for m in masks if m.start < maxlen and m.end > m.start)

    if cmp.size_difference != 0:
        cmp.notes.append("sizes differ by %d byte(s)" % abs(cmp.size_difference))
    out_of_bounds = [m for m in masks if m.end > maxlen and m.end > m.start]
    if out_of_bounds:
        cmp.notes.append(
            "%d mask range(s) extend beyond file length %d"
            % (len(out_of_bounds), maxlen))
    if truncated:
        cmp.notes.append(
            "%d of %d unmasked hunk(s) shown (--max-diffs)"
            % (len(hunks), run_count))
    return cmp


# ---------------------------------------------------------------------------
# Comparison planning
# ---------------------------------------------------------------------------

def build_comparisons(files, baseline, pairwise):
    """Return a list of (left_path, right_path) pairs to compare."""
    if baseline:
        if not files:
            die("--baseline needs at least one file to compare against")
        return [(baseline, f) for f in files]
    if pairwise:
        if len(files) < 2:
            die("--pairwise needs at least two files")
        pairs = []
        for i in range(len(files)):
            for j in range(i + 1, len(files)):
                pairs.append((files[i], files[j]))
        return pairs
    if len(files) == 2:
        return [(files[0], files[1])]
    if len(files) < 2:
        die("need two files, or use --baseline / --pairwise")
    die("%d files given; use --baseline or --pairwise to compare more than two"
        % len(files))


def run_comparisons(pairs, masks, merged, mode, context, max_diffs):
    """Compare every pair, caching file reads so repeats are not re-read."""
    cache = {}

    def load(path):
        if path not in cache:
            cache[path] = read_bytes(path)
        return cache[path]

    results = []
    for left_path, right_path in pairs:
        left, right = load(left_path), load(right_path)
        results.append(compare_pair(
            left_path, right_path, left, right, masks, merged, mode,
            context, max_diffs))
    return results


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

def render_masks_text(masks):
    lines = []
    for m in masks:
        line = "  0x%08x..0x%08x" % (m.start, m.end)
        if m.label:
            line += "  " + m.label
        lines.append(line)
    return lines


def write_text(results, masks, mode, stream=None):
    stream = stream or sys.stdout
    multi = len(results) > 1
    for idx, cmp in enumerate(results):
        if idx:
            print("", file=stream)
        print("Comparison: %s vs %s" % (cmp.left_path, cmp.right_path),
              file=stream)
        print("Mode: %s" % cmp.mode, file=stream)
        if masks:
            print("Masks:", file=stream)
            for line in render_masks_text(masks):
                print(line, file=stream)
        if cmp.equal_after_mask:
            print("Result: equal after masking", file=stream)
        else:
            print("Result: different after masking", file=stream)
        print("", file=stream)
        if cmp.size_difference:
            print("Sizes: left=%d right=%d (differ by %d)"
                  % (cmp.left_size, cmp.right_size, cmp.size_difference),
                  file=stream)
        print("Bytes differing only inside masked ranges: %d"
              % cmp.masked_diff_count, file=stream)
        print("Unmasked differences: %d byte(s) in %d hunk(s)"
              % (cmp.unmasked_diff_count, len(cmp.diff_hunks)), file=stream)
        for h in cmp.diff_hunks:
            print("", file=stream)
            print("0x%08x: (%d byte(s))" % (h.offset, h.length), file=stream)
            print("  left : %s  |%s|" % (h.left_hex, h.left_ascii), file=stream)
            print("  right: %s  |%s|" % (h.right_hex, h.right_ascii),
                  file=stream)
        for note in cmp.notes:
            print("note: %s" % note, file=stream)

    if multi:
        print("", file=stream)
        _write_summary_table(results, stream)


def _write_summary_table(results, stream):
    headers = ["left", "right", "equal_after_mask", "unmasked_diffs",
               "masked_diffs"]
    rows = []
    for cmp in results:
        rows.append([
            cmp.left_path,
            cmp.right_path,
            "yes" if cmp.equal_after_mask else "no",
            str(cmp.unmasked_diff_count),
            str(cmp.masked_diff_count),
        ])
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

    print(fmt(headers), file=stream)
    for r in rows:
        print(fmt(r), file=stream)


def _flat_row(cmp):
    return {
        "left_path": cmp.left_path,
        "right_path": cmp.right_path,
        "left_size": cmp.left_size,
        "right_size": cmp.right_size,
        "mode": cmp.mode,
        "equal_after_mask": "yes" if cmp.equal_after_mask else "no",
        "unmasked_diff_count": cmp.unmasked_diff_count,
        "masked_diff_count": cmp.masked_diff_count,
        "masked_equal_count": cmp.masked_equal_count,
        "masked_ranges_applied": cmp.masked_ranges_applied,
        "size_difference": cmp.size_difference,
        "notes": "; ".join(cmp.notes),
    }


def write_csv(results, path):
    try:
        with open(path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
            w.writeheader()
            for cmp in results:
                w.writerow(_flat_row(cmp))
    except OSError as e:
        die("cannot write CSV %r: %s" % (path, e))


def _comparison_json(cmp):
    return {
        "left_path": cmp.left_path,
        "right_path": cmp.right_path,
        "left_size": cmp.left_size,
        "right_size": cmp.right_size,
        "mode": cmp.mode,
        "equal_after_mask": cmp.equal_after_mask,
        "unmasked_diff_count": cmp.unmasked_diff_count,
        "masked_diff_count": cmp.masked_diff_count,
        "masked_equal_count": cmp.masked_equal_count,
        "masked_ranges_applied": cmp.masked_ranges_applied,
        "size_difference": cmp.size_difference,
        "notes": cmp.notes,
        "diff_hunks": [
            {
                "offset": h.offset,
                "length": h.length,
                "left_hex": h.left_hex,
                "right_hex": h.right_hex,
                "left_ascii": h.left_ascii,
                "right_ascii": h.right_ascii,
            }
            for h in cmp.diff_hunks
        ],
    }


def write_json(results, masks, mode, path):
    payload = {
        "mode": mode,
        "masks": [
            {"start": m.start, "end": m.end, "label": m.label} for m in masks
        ],
        "comparisons": [_comparison_json(cmp) for cmp in results],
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
        prog="maskdiff",
        description="Compare binary artifacts while ignoring masked byte ranges.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="maskdiff reports EXACT byte facts. It proves only that the "
               "selected ranges explain the selected differences, not the "
               "meaning of any field. Pair it with fieldscan, payloadscan, "
               "bindelta, bindiffmap, and mapranges.",
    )
    p.add_argument("files", nargs="*", help="binary files to compare")
    p.add_argument("--mask", action="append", metavar="RANGE",
                   help="byte range to mask, e.g. 0x08:0x0c, 0x20:+4, 100:120, "
                        "0x2f (repeatable)")
    p.add_argument("--mask-file", metavar="PATH",
                   help="file of ranges, one per line, with optional labels")
    p.add_argument("--mask-byte", default="0x00", metavar="HEX",
                   help="replacement byte for normalize mode (default: %(default)s)")
    p.add_argument("--mode", choices=("wildcard", "normalize"),
                   default="wildcard",
                   help="wildcard ignores masked bytes; normalize replaces them "
                        "with --mask-byte (default: %(default)s)")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--baseline", metavar="PATH",
                   help="compare every positional file against this baseline")
    g.add_argument("--pairwise", action="store_true",
                   help="compare all positional files pairwise")
    p.add_argument("--max-diffs", type=int, default=None, metavar="N",
                   help="max unmasked diff hunks to print per comparison")
    p.add_argument("--context", type=int, default=0, metavar="N",
                   help="bytes of context around remaining diffs (default: 0)")
    p.add_argument("--csv", metavar="PATH", help="write a CSV summary")
    p.add_argument("--json", metavar="PATH", help="write structured JSON")
    p.add_argument("--no-text", action="store_true",
                   help="suppress the human-readable text output")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)

    if args.context < 0:
        die("--context must be >= 0")
    if args.max_diffs is not None and args.max_diffs < 0:
        die("--max-diffs must be >= 0")
    # Validated now as a CLI contract; consumed by future normalized output.
    mask_byte = _parse_int(args.mask_byte, "--mask-byte")
    if not 0 <= mask_byte <= 255:
        die("--mask-byte must be 0..255")

    masks = parse_masks(args.mask)
    if args.mask_file:
        masks += load_mask_file(args.mask_file)
    merged = merge_masks(masks)

    pairs = build_comparisons(args.files, args.baseline, args.pairwise)
    results = run_comparisons(pairs, masks, merged, args.mode,
                              args.context, args.max_diffs)

    if args.csv:
        write_csv(results, args.csv)
    if args.json:
        write_json(results, masks, args.mode, args.json)
    if not args.no_text:
        write_text(results, masks, args.mode)

    equal = sum(1 for c in results if c.equal_after_mask)
    print("maskdiff: %d comparison(s), %d equal after masking, %d different"
          % (len(results), equal, len(results) - equal), file=sys.stderr)


if __name__ == "__main__":
    main()
