#!/usr/bin/env python3
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""mapranges -- collapse a bindiffmap map file into contiguous labeled spans.

bindiffmap emits a byte-for-byte map the same length as the corpus samples.
For an `eq` mask, 0xFF marks offsets that agree across every sample (stable)
and 0x00 marks offsets that vary. `mapranges` turns that flat map into its
run-length structure: contiguous spans that share a classification. The
result is a format-spec skeleton an agent can reason over structurally
instead of eyeballing byte soup.

This is an EXACT tool. It reports what the map literally contains -- the
spans and, with --ref, the invariant bytes inside stable spans. It does not
infer field meaning; that is the job of inferential tools like fieldscan and
layoutcheck.

Map conventions (defaults match bindiffmap's `eq` mask):
    0xFF -> STABLE     (all samples agreed at this offset)
    0x00 -> VARIABLE   (samples disagreed)
    other -> PARTIAL   (e.g. a `fixed` bit-stability map: some bits stable)

For non-`eq` maps, remap with --label (e.g. a `zero` map:
--label 0xff=ZERO --label 0x00=NONZERO).

Spans are coalesced by LABEL, not by exact byte value, so a bit-level map's
0xF0 and 0xC0 bytes both merge into one PARTIAL span. PARTIAL spans report
the range of stable-bit counts they cover; use offsetstats for per-offset
detail.
"""

import argparse
import json
import sys

DEFAULT_LABELS = {0xFF: "STABLE", 0x00: "VARIABLE"}
DEFAULT_OTHER = "PARTIAL"


def warn(msg):
    print("mapranges: warning: " + msg, file=sys.stderr)


def die(msg):
    print("mapranges: error: " + msg, file=sys.stderr)
    sys.exit(2)


def popcount(b):
    return b.bit_count()


def read_bytes(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError as e:
        die("cannot read %r: %s" % (path, e))


def parse_label_opts(items):
    """Parse --label VALUE=NAME options into {int: name}."""
    table = {}
    for item in items or []:
        if "=" not in item:
            die("bad --label %r (expected VALUE=NAME, e.g. 0xff=STABLE)" % item)
        key, name = item.split("=", 1)
        key, name = key.strip(), name.strip()
        if not name:
            die("bad --label %r (empty label name)" % item)
        try:
            val = int(key, 0)  # accepts 0xff, 255, 0o..., 0b...
        except ValueError:
            die("bad --label %r (value %r is not an integer)" % (item, key))
        if not 0 <= val <= 255:
            die("bad --label %r (value must be 0..255)" % item)
        table[val] = name
    return table


def build_spans(data, labels, other_label):
    """Coalesce consecutive bytes sharing the same label into spans."""
    spans = []
    n = len(data)
    i = 0
    while i < n:
        lab = labels.get(data[i], other_label)
        j = i + 1
        while j < n and labels.get(data[j], other_label) == lab:
            j += 1
        span = {"start": i, "end": j - 1, "end_exclusive": j, "length": j - i,
                "label": lab}
        if lab == other_label:
            counts = [popcount(b) for b in data[i:j]]
            span["bits_min"], span["bits_max"] = min(counts), max(counts)
        spans.append(span)
        i = j
    return spans


def hexdump(byts):
    return " ".join("%02x" % b for b in byts)


def asciidump(byts):
    return "".join(chr(b) if 0x20 <= b <= 0x7E else "." for b in byts)


def attach_content(spans, ref, invariant_labels, show_variable):
    """Slice reference bytes into spans.

    Stable (invariant) spans get their bytes unconditionally -- those ARE the
    invariant. Other spans get bytes only if show_variable is set, and they
    are flagged as a single sample's value that varies, never an invariant.
    """
    reflen = len(ref)
    for span in spans:
        is_inv = span["label"] in invariant_labels
        if not is_inv and not show_variable:
            continue
        start, end = span["start"], span["end"]
        avail_end = min(end, reflen - 1)
        if avail_end < start:
            span["content_note"] = "ref-truncated"
            continue
        chunk = ref[start:avail_end + 1]
        span["content_hex"] = hexdump(chunk)
        span["content_ascii"] = asciidump(chunk)
        span["varies"] = not is_inv
        if avail_end < end:
            span["content_note"] = "ref-truncated"


def summarize(spans):
    agg = {}
    for s in spans:
        a = agg.setdefault(s["label"], {"spans": 0, "bytes": 0})
        a["spans"] += 1
        a["bytes"] += s["length"]
    return agg


def render_text(map_file, length, ref_file, spans, agg, max_hex, full_hex,
                no_summary):
    out = []
    if not no_summary:
        out.append("# map: %s  length=%d bytes" % (map_file, length))
        if ref_file:
            out.append("# ref: %s" % ref_file)
        parts = ["%s: %d spans / %d bytes" % (lab, a["spans"], a["bytes"])
                 for lab, a in sorted(agg.items())]
        out.append("# spans: %d  (%s)" % (len(spans), ", ".join(parts)))
        out.append("")

    if not spans:
        out.append("(empty map)")
        return "\n".join(out)

    labw = max(len(s["label"]) for s in spans)
    for s in spans:
        line = "0x%08x..0x%08x  %-*s  len=%d" % (
            s["start"], s["end_exclusive"], labw, s["label"], s["length"])
        if "bits_min" in s:
            if s["bits_min"] == s["bits_max"]:
                line += "  bits=%d" % s["bits_min"]
            else:
                line += "  bits=%d..%d" % (s["bits_min"], s["bits_max"])
        if "content_hex" in s:
            shown = s["content_hex"].split()
            ascii_shown = s["content_ascii"]
            if not full_hex and len(shown) > max_hex:
                extra = len(shown) - max_hex
                hx = " ".join(shown[:max_hex])
                asc = ascii_shown[:max_hex]
                tail = "  ... (+%d more)" % extra
            else:
                hx, asc, tail = " ".join(shown), ascii_shown, ""
            line += "  %s  |%s|%s" % (hx, asc, tail)
            if s.get("varies"):
                line += "  (sample value, varies)"
        if s.get("content_note") == "ref-truncated":
            line += "  (ref truncated)"
        out.append(line)
    return "\n".join(out)


def render_json(map_file, length, ref_file, spans, agg):
    return json.dumps({
        "map_file": map_file,
        "length": length,
        "ref_file": ref_file,
        "labels": agg,
        "spans": spans,
    }, indent=2)


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="mapranges",
        description="Collapse a bindiffmap map into contiguous labeled spans.")
    p.add_argument("map", help="map file produced by bindiffmap (e.g. out.eq)")
    p.add_argument("--ref", metavar="FILE",
                   help="reference sample, or a bindiffmap --mode values map "
                        "when used with an eq-compatible mask (stable-zero "
                        "bytes are unambiguous only when the mask confirms "
                        "stability)")
    p.add_argument("--label", action="append", metavar="VALUE=NAME",
                   help="map a byte value to a label (repeatable); "
                        "e.g. 0xff=ZERO. Defaults: 0xff=STABLE, 0x00=VARIABLE")
    p.add_argument("--default-label", default=DEFAULT_OTHER, metavar="NAME",
                   help="label for byte values not covered by --label "
                        "(default: %(default)s)")
    p.add_argument("--invariant-labels", default="STABLE", metavar="A,B",
                   help="comma-separated labels treated as invariant content "
                        "(default: %(default)s)")
    p.add_argument("--show-variable-bytes", action="store_true",
                   help="with --ref, also show bytes of non-invariant spans, "
                        "tagged as a single varying sample")
    p.add_argument("--max-hex", type=int, default=16, metavar="N",
                   help="max bytes of inline hex per span (default: %(default)s)")
    p.add_argument("--full-hex", action="store_true",
                   help="show full hex for every span (no truncation)")
    p.add_argument("--no-summary", action="store_true",
                   help="omit the summary header (text mode)")
    p.add_argument("--json", action="store_true", help="emit JSON")
    args = p.parse_args(argv)

    if args.max_hex < 1:
        die("--max-hex must be >= 1")

    labels = dict(DEFAULT_LABELS)
    user_labels = parse_label_opts(args.label)
    if user_labels:
        # An explicit --label set replaces the defaults rather than merging,
        # so a remapped map (e.g. `zero`) does not silently inherit STABLE.
        labels = user_labels
    other = args.default_label
    invariant = {x.strip() for x in args.invariant_labels.split(",") if x.strip()}

    data = read_bytes(args.map)
    length = len(data)
    spans = build_spans(data, labels, other)

    if args.ref:
        ref = read_bytes(args.ref)
        if len(ref) != length:
            warn("ref length %d != map length %d; using min for content"
                 % (len(ref), length))
        attach_content(spans, ref, invariant, args.show_variable_bytes)

    agg = summarize(spans)
    if args.json:
        print(render_json(args.map, length, args.ref, spans, agg))
    else:
        print(render_text(args.map, length, args.ref, spans, agg,
                          args.max_hex, args.full_hex, args.no_summary))


if __name__ == "__main__":
    main()
