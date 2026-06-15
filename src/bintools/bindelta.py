#!/usr/bin/env python3
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""bindelta - concrete byte-level diff between binary files (v1).

Where bindiffmap aggregates a whole corpus into a stability *map* (which byte
positions are fixed vs. input-derived), bindelta does the opposite job: it
shows the *concrete* changes between one BASE file and one or more other files.

v1 has two diff engines:

  * offset mode  -- fixed-position comparison. base[i] vs new[i]. Fast and
    exact, but a single inserted or deleted byte shifts everything after it,
    so offset mode reports "everything changed after 0x40" for what is really
    an 8-byte insertion.

  * align mode   -- alignment-aware comparison built on difflib's
    SequenceMatcher (autojunk=False). Produces a hunk model
    (EQUAL / REPLACE / INSERT / DELETE) so an insertion reads as
    "8 bytes inserted at 0x40; tail re-aligns afterward" instead of a wall of
    changes.

  * auto         -- equal lengths -> offset; unequal lengths -> align.

Honesty is the point. Alignment over binary data can match coincidentally
repeated bytes and invent structure that is not there, so bindelta scores
each alignment as `clean` or `noisy`, prints the hunk inventory, and prints a
disagreement report contrasting the offset view with the aligned view. A delta
is *evidence* about field layout, not proof; meaning is inferred by varying
inputs one axis at a time and watching which hunks track which axis.

Pure standard library. No third-party dependencies.

Exit status (cmp-style, so it composes in pipelines/agents):
    0  all comparisons identical
    1  at least one comparison found differences
    2  error (bad args, unreadable file, etc.)
"""

import argparse
import difflib
import os
import sys

# Tunables (overridable on the CLI where it matters for correctness).
DEFAULT_MIN_ANCHOR = 4          # equal runs shorter than this are weak anchors
NOISE_MAX_CHANGES = 8           # more change-hunks than this leans "noisy"
DEFAULT_MAX_ALIGN = 2_000_000   # skip alignment above this size (difflib cost)

# Hunk kinds.
EQUAL = "EQUAL"
REPLACE = "REPLACE"
INSERT = "INSERT"
DELETE = "DELETE"


# ----------------------------------------------------------------------------
# I/O helpers
# ----------------------------------------------------------------------------

def read_file(path):
    """Read a file fully as bytes, or exit(2) with a clear message."""
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except OSError as exc:
        die("cannot read %r: %s" % (path, exc.strerror or exc))


def die(msg):
    sys.stderr.write("bindelta: error: %s\n" % msg)
    sys.exit(2)


def warn(msg):
    sys.stderr.write("bindelta: warning: %s\n" % msg)


# ----------------------------------------------------------------------------
# Color
# ----------------------------------------------------------------------------

class Palette:
    """ANSI helpers; all no-ops when color is disabled."""

    def __init__(self, enabled):
        self.enabled = enabled

    def diff(self, s):
        return "\033[31m%s\033[0m" % s if self.enabled else s   # red (base)

    def add(self, s):
        return "\033[32m%s\033[0m" % s if self.enabled else s   # green (new)

    def dim(self, s):
        return "\033[2m%s\033[0m" % s if self.enabled else s    # context


def want_color(mode):
    if mode == "always":
        return True
    if mode == "never":
        return False
    return sys.stdout.isatty()   # auto


# ----------------------------------------------------------------------------
# Hunk model
# ----------------------------------------------------------------------------

class Hunk:
    """A single aligned region. base[b0:b1] corresponds to new[n0:n1]."""

    __slots__ = ("kind", "b0", "b1", "n0", "n1")

    def __init__(self, kind, b0, b1, n0, n1):
        self.kind = kind
        self.b0, self.b1 = b0, b1
        self.n0, self.n1 = n0, n1

    @property
    def blen(self):
        return self.b1 - self.b0

    @property
    def nlen(self):
        return self.n1 - self.n0


# ----------------------------------------------------------------------------
# Rendering primitives
# ----------------------------------------------------------------------------

def printable(b):
    return chr(b) if 0x20 <= b <= 0x7E else "."


def hex_cell(b, changed, pal, role):
    """Render one byte as a 2-char hex cell, colored if changed."""
    if b is None:
        return pal.dim("--")
    cell = "%02x" % b
    if not changed:
        return cell
    return pal.add(cell) if role == "new" else pal.diff(cell)


def render_run(base, other, lo, hi, width, pal, show_ascii, show_xor,
               changed_set):
    """Render half-open window [lo, hi) of an OFFSET comparison as aligned
    base/new dumps. Used only by offset mode, where positions correspond
    one-to-one. `changed_set` holds absolute offsets that actually differ so
    --context bytes are not falsely colored. Out-of-range bytes -> "--".
    """
    lines = []
    for start in range(lo, hi, width):
        end = min(start + width, hi)
        idxs = list(range(start, end))

        def cells(buf, role):
            out = []
            for i in idxs:
                b = buf[i] if i < len(buf) else None
                out.append(hex_cell(b, i in changed_set, pal, role))
            out += ["  "] * (width - len(idxs))
            return " ".join(out)

        def ascii_gutter(buf):
            chars = []
            for i in idxs:
                chars.append(printable(buf[i]) if i < len(buf) else " ")
            chars += [" "] * (width - len(idxs))
            return "|%s|" % "".join(chars)

        off = "0x%08x" % start
        b_line = "  base %s  %s" % (off, cells(base, "base"))
        if show_ascii:
            b_line += "  " + ascii_gutter(base)
        lines.append(b_line)

        n_line = "  new  %s  %s" % (" " * len(off), cells(other, "new"))
        if show_ascii:
            n_line += "  " + ascii_gutter(other)
        lines.append(n_line)

        if show_xor:
            xcells = []
            for i in idxs:
                bb = base[i] if i < len(base) else None
                ob = other[i] if i < len(other) else None
                if bb is None or ob is None:
                    xcells.append(pal.dim("--"))
                else:
                    x = bb ^ ob
                    xcells.append(pal.diff("%02x" % x) if x else "%02x" % x)
            xcells += ["  "] * (width - len(idxs))
            lines.append("  xor  %s  %s" % (" " * len(off), " ".join(xcells)))
        lines.append("")
    return lines


def dump_slice(buf, start, end, role, args, pal, prefix="  "):
    """Render buf[start:end] as a hex+ASCII dump, coloring every cell by role.
    Used by align mode where base and new slices are dumped independently
    (their lengths need not match). role: 'base'|'new'|'equal'.
    """
    lines = []
    for s in range(start, end, args.width):
        e = min(s + args.width, end)
        idxs = range(s, e)
        cells = []
        for i in idxs:
            cell = "%02x" % buf[i]
            if role == "base":
                cell = pal.diff(cell)
            elif role == "new":
                cell = pal.add(cell)
            elif role == "equal":
                cell = pal.dim(cell)
            cells.append(cell)
        cells += ["  "] * (args.width - (e - s))
        line = "%s0x%08x  %s" % (prefix, s, " ".join(cells))
        if args.ascii:
            g = "".join(printable(buf[i]) for i in idxs)
            g += " " * (args.width - (e - s))
            line += "  |%s|" % g
        lines.append(line)
    return lines


# ----------------------------------------------------------------------------
# Offset engine
# ----------------------------------------------------------------------------

def find_changed(base, other, compare_len):
    """Sorted offsets in [0, compare_len) where bytes differ. Positions past a
    buffer's end read as 0x00 (only reachable under --pad)."""
    changed = []
    for i in range(compare_len):
        bb = base[i] if i < len(base) else 0
        ob = other[i] if i < len(other) else 0
        if bb != ob:
            changed.append(i)
    return changed


def group_runs(changed):
    """Collapse a sorted offset list into [lo, hi) contiguous runs."""
    runs = []
    for off in changed:
        if runs and off == runs[-1][1]:
            runs[-1][1] = off + 1
        else:
            runs.append([off, off + 1])
    return [(lo, hi) for lo, hi in runs]


def merge_windows(windows):
    """Merge overlapping/adjacent [lo, hi) windows (used for --context)."""
    if not windows:
        return []
    windows = sorted(windows)
    merged = [list(windows[0])]
    for lo, hi in windows[1:]:
        if lo <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])
    return [(lo, hi) for lo, hi in merged]


# ----------------------------------------------------------------------------
# Align engine
# ----------------------------------------------------------------------------

_TAG_TO_KIND = {
    "equal": EQUAL,
    "replace": REPLACE,
    "delete": DELETE,   # present in base (a), absent from new (b)
    "insert": INSERT,   # present in new (b), absent from base (a)
}


def align_hunks(base, other):
    """Run SequenceMatcher(autojunk=False) and return a list of Hunk objects.
    base is sequence a (i indices), other is sequence b (j indices)."""
    sm = difflib.SequenceMatcher(a=base, b=other, autojunk=False)
    out = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        out.append(Hunk(_TAG_TO_KIND[tag], i1, i2, j1, j2))
    return out


def summarize_hunks(hunks):
    """Return (counts dict, inserted, deleted, replaced_base) byte tallies."""
    counts = {EQUAL: 0, REPLACE: 0, INSERT: 0, DELETE: 0}
    inserted = deleted = replaced = 0
    for h in hunks:
        counts[h.kind] += 1
        if h.kind == INSERT:
            inserted += h.nlen
        elif h.kind == DELETE:
            deleted += h.blen
        elif h.kind == REPLACE:
            replaced += max(h.blen, h.nlen)
    return counts, inserted, deleted, replaced


def classify_alignment(hunks, min_anchor):
    """Return ('clean'|'noisy', metrics). 'noisy' means the alignment leans on
    many tiny equal anchors and may be coincidental rather than structural."""
    changes = [h for h in hunks if h.kind != EQUAL]
    equals = [h for h in hunks if h.kind == EQUAL and h.blen > 0]
    strong = [h for h in equals if h.blen >= min_anchor]
    weak = [h for h in equals if h.blen < min_anchor]
    metrics = {
        "changes": len(changes),
        "strong_anchors": len(strong),
        "weak_anchors": len(weak),
    }
    if not changes:
        return "clean", metrics
    noisy = (
        len(changes) > NOISE_MAX_CHANGES
        or (len(weak) >= max(1, len(strong)) and len(changes) >= 3)
    )
    return ("noisy" if noisy else "clean"), metrics


# ----------------------------------------------------------------------------
# Narrative + disagreement
# ----------------------------------------------------------------------------

def hunk_counts_line(counts):
    return "%d INSERT, %d DELETE, %d REPLACE, %d EQUAL" % (
        counts[INSERT], counts[DELETE], counts[REPLACE], counts[EQUAL])


def narrative_lines(hunks, label):
    """A short plain-language read of the alignment."""
    if label == "noisy":
        return ["-> alignment is noisy; do NOT read these as clean edits "
                "(see disagreement report)."]
    changes = [h for h in hunks if h.kind != EQUAL]
    if not changes:
        return ["-> identical."]
    parts = []
    indel = False
    for h in changes:
        if h.kind == INSERT:
            indel = True
            parts.append("%d byte(s) inserted at base 0x%x (new 0x%x)"
                         % (h.nlen, h.b0, h.n0))
        elif h.kind == DELETE:
            indel = True
            parts.append("%d byte(s) deleted at base 0x%x (new 0x%x)"
                         % (h.blen, h.b0, h.n0))
        else:  # REPLACE
            parts.append("%d->%d byte(s) replaced at base 0x%x (new 0x%x)"
                         % (h.blen, h.nlen, h.b0, h.n0))
    tail = ""
    if indel and hunks and hunks[-1].kind == EQUAL and hunks[-1].blen > 0:
        tail = "; tail re-aligns afterward"
    return ["-> " + "; ".join(parts) + tail + "."]


def disagreement_lines(offset_changed, compare_len, align_avail, hunks, label,
                       min_anchor, align_reason=None):
    """Contrast the offset view with the aligned view, honestly."""
    lines = ["offset vs align:"]
    if not align_avail:
        if align_reason == "pad":
            lines.append("  aligned view not computed under --pad (an offset "
                         "diagnostic mode); offset view only.")
        elif align_reason == "disabled":
            lines.append("  aligned view disabled (--max-align 0); "
                         "offset view only.")
        else:
            lines.append("  aligned view unavailable (files exceed "
                         "--max-align); offset view only.")
        return lines

    counts, inserted, deleted, replaced = summarize_hunks(hunks)
    indel = inserted + deleted

    if label == "noisy":
        lines.append("  offset view:  %d/%d byte(s) differ in the compared "
                     "region" % (offset_changed, compare_len))
        lines.append("  align view:   %s  (anchored on many short equal runs)"
                     % hunk_counts_line(counts))
        lines.append("  -> alignment may be coincidental over repeated bytes; "
                     "do not trust it as a")
        lines.append("     clean insertion/deletion. Prefer the offset view, "
                     "or confirm structure by")
        lines.append("     varying one input axis at a time.")
        return lines

    if indel == 0:
        lines.append("  both views agree: changes are in-place; no "
                     "insertion/deletion detected.")
        return lines

    # Clean alignment with at least one indel.
    lines.append("  offset view:  %d/%d byte(s) differ in the compared region"
                 % (offset_changed, compare_len))
    lines.append("  align view:   %d inserted, %d deleted, %d replaced "
                 "(%s)" % (inserted, deleted, replaced,
                           hunk_counts_line(counts)))
    # Is the large offset diff explained by a shift?
    if offset_changed > replaced + max(min_anchor, indel):
        lines.append("  -> the large offset diff is mostly a shift artifact; "
                     "trust the aligned view.")
    else:
        lines.append("  -> indel appears localized (little downstream shift); "
                     "both views are modest.")
    return lines


# ----------------------------------------------------------------------------
# Detailed renderers
# ----------------------------------------------------------------------------

def render_offset_detail(base, other, changed, runs, compare_len, args, pal):
    """Detailed offset-mode body (runs / per-byte), plus tail report."""
    if not changed:
        print("  -> identical over compared region.")
        report_tail(base, other, compare_len, args, pal)
        return

    changed_set = set(changed)

    if args.quiet:
        shown = runs if args.limit == 0 else runs[:args.limit]
        for lo, hi in shown:
            print("  @ 0x%08x..0x%08x  len=%d" % (lo, hi - 1, hi - lo))
        if args.limit and len(runs) > args.limit:
            print("  ... %d more run(s) suppressed by --limit"
                  % (len(runs) - args.limit))
        report_tail(base, other, compare_len, args, pal)
        return

    if args.bytes:
        shown = changed if args.limit == 0 else changed[:args.limit]
        for off in shown:
            bb = base[off] if off < len(base) else None
            ob = other[off] if off < len(other) else None
            bs = "--" if bb is None else "%02x" % bb
            os_ = "--" if ob is None else "%02x" % ob
            extra = ""
            if args.xor and bb is not None and ob is not None:
                extra = "  xor=%02x" % (bb ^ ob)
            print("  0x%08x  %s -> %s   |%s->%s|%s"
                  % (off, pal.diff(bs), pal.add(os_),
                     printable(bb) if bb is not None else " ",
                     printable(ob) if ob is not None else " ", extra))
        if args.limit and len(changed) > args.limit:
            print("  ... %d more byte(s) suppressed by --limit"
                  % (len(changed) - args.limit))
    else:
        if args.context:
            windows = [(max(0, lo - args.context),
                        min(compare_len, hi + args.context))
                       for lo, hi in runs]
            windows = merge_windows(windows)
        else:
            windows = runs
        shown = windows if args.limit == 0 else windows[:args.limit]
        for lo, hi in shown:
            ndiff = sum(1 for i in range(lo, hi) if i in changed_set)
            print("  @ 0x%08x..0x%08x  len=%d  (%d differ)"
                  % (lo, hi - 1, hi - lo, ndiff))
            for line in render_run(base, other, lo, hi, args.width, pal,
                                   args.ascii, args.xor, changed_set):
                print(line)
        if args.limit and len(windows) > args.limit:
            print("  ... %d more region(s) suppressed by --limit"
                  % (len(windows) - args.limit))

    report_tail(base, other, compare_len, args, pal)


def report_tail(base, other, compare_len, args, pal):
    """Offset-mode: describe trailing bytes that exist in only one file."""
    if args.pad:
        return
    blen, olen = len(base), len(other)
    if blen == olen:
        return
    longer, lname = (other, "new") if olen > blen else (base, "base")
    extra = len(longer) - compare_len
    print("  tail:      %d byte(s) past 0x%x exist only in %s (uncompared)"
          % (extra, compare_len, lname))
    if not args.quiet:
        end = (compare_len + extra if args.limit == 0
               else min(compare_len + extra, compare_len + args.limit))
        for line in dump_slice(longer, compare_len, end, "new", args, pal,
                               prefix="    "):
            print(line)


def render_align_detail(base, other, hunks, label, args, pal):
    """Detailed align-mode body: dump change hunks, summarize equal hunks."""
    if label == "noisy":
        print("  (alignment is noisy; showing hunks as candidates only —"
              " see disagreement report)")
        print()
    n = len(hunks)
    shown_changes = 0
    for idx, h in enumerate(hunks):
        if h.kind == EQUAL:
            if args.show_equal and h.blen > 0:
                print("  @ EQUAL    base 0x%08x..0x%08x  new 0x%08x..0x%08x  "
                      "len=%d" % (h.b0, h.b1 - 1, h.n0, h.n1 - 1, h.blen))
                for line in dump_slice(base, h.b0, h.b1, "equal", args, pal):
                    print(line)
            else:
                print("  @ EQUAL    base 0x%08x..0x%08x  new 0x%08x..0x%08x  "
                      "len=%d" % (h.b0, max(h.b0, h.b1 - 1),
                                  h.n0, max(h.n0, h.n1 - 1), h.blen))
            continue

        if args.limit and shown_changes >= args.limit:
            continue
        shown_changes += 1

        # optional flanking context from neighboring EQUAL hunks
        ctx_before = ctx_after = None
        if args.context:
            if idx > 0 and hunks[idx - 1].kind == EQUAL:
                p = hunks[idx - 1]
                ctx_before = (max(p.b0, p.b1 - args.context), p.b1,
                              max(p.n0, p.n1 - args.context), p.n1)
            if idx + 1 < n and hunks[idx + 1].kind == EQUAL:
                q = hunks[idx + 1]
                ctx_after = (q.b0, min(q.b1, q.b0 + args.context),
                             q.n0, min(q.n1, q.n0 + args.context))

        if h.kind == REPLACE:
            print("  @ REPLACE  base 0x%08x..0x%08x (len=%d)  ->  "
                  "new 0x%08x..0x%08x (len=%d)"
                  % (h.b0, h.b1 - 1, h.blen, h.n0, h.n1 - 1, h.nlen))
            _emit_ctx(base, other, ctx_before, "before", args, pal)
            for line in dump_slice(base, h.b0, h.b1, "base", args, pal):
                print(line)
            for line in dump_slice(other, h.n0, h.n1, "new", args, pal):
                print(line)
            if args.xor and h.blen == h.nlen and h.blen > 0:
                for line in _xor_lines(base, other, h, args, pal):
                    print(line)
            _emit_ctx(base, other, ctx_after, "after", args, pal)
        elif h.kind == INSERT:
            print("  @ INSERT   new 0x%08x..0x%08x  len=%d  (at base 0x%08x)"
                  % (h.n0, h.n1 - 1, h.nlen, h.b0))
            _emit_ctx(base, other, ctx_before, "before", args, pal)
            for line in dump_slice(other, h.n0, h.n1, "new", args, pal):
                print(line)
            _emit_ctx(base, other, ctx_after, "after", args, pal)
        elif h.kind == DELETE:
            print("  @ DELETE   base 0x%08x..0x%08x  len=%d  (at new 0x%08x)"
                  % (h.b0, h.b1 - 1, h.blen, h.n0))
            _emit_ctx(base, other, ctx_before, "before", args, pal)
            for line in dump_slice(base, h.b0, h.b1, "base", args, pal):
                print(line)
            _emit_ctx(base, other, ctx_after, "after", args, pal)

    changes = sum(1 for h in hunks if h.kind != EQUAL)
    if args.limit and changes > args.limit:
        print("  ... %d more change-hunk(s) suppressed by --limit"
              % (changes - args.limit))


def _emit_ctx(base, other, ctx, where, args, pal):
    if not ctx:
        return
    b0, b1, n0, n1 = ctx
    print("    context (%s, base 0x%x..0x%x / new 0x%x..0x%x):"
          % (where, b0, b1 - 1, n0, n1 - 1))
    for line in dump_slice(base, b0, b1, "equal", args, pal, prefix="    "):
        print(line)


def _xor_lines(base, other, h, args, pal):
    lines = []
    for s in range(0, h.blen, args.width):
        e = min(s + args.width, h.blen)
        cells = []
        for k in range(s, e):
            x = base[h.b0 + k] ^ other[h.n0 + k]
            cells.append(pal.diff("%02x" % x) if x else "%02x" % x)
        cells += ["  "] * (args.width - (e - s))
        lines.append("  xor  0x%08x  %s" % (h.b0 + s, " ".join(cells)))
    return lines


# ----------------------------------------------------------------------------
# Per-comparison driver
# ----------------------------------------------------------------------------

def resolve_mode(args, blen, olen):
    if args.mode != "auto":
        return args.mode
    return "offset" if blen == olen else "align"


def compare(base, base_name, other, other_name, args, pal):
    """Print a delta report for one (base, other) pair. Return True if differ."""
    blen, olen = len(base), len(other)
    mode = resolve_mode(args, blen, olen)

    # Offset stats are always computed (for the report and the cross-check).
    if args.pad:
        compare_len = max(blen, olen)
        if blen != olen:
            warn("padding shorter file to length 0x%x (%d) with 0x00; "
                 "padded positions are assumed zero, not observed"
                 % (compare_len, compare_len))
    else:
        compare_len = min(blen, olen)
    changed = find_changed(base, other, compare_len)
    runs = group_runs(changed)

    # Alignment is computed when feasible and relevant. align_reason records
    # *why* it is unavailable so the disagreement report can be honest.
    align_avail = False
    align_reason = None
    hunks = []
    label = "clean"
    if args.pad:
        align_reason = "pad"
    elif args.max_align == 0:
        align_reason = "disabled"
    elif max(blen, olen) > args.max_align:
        align_reason = "size"
    else:
        hunks = align_hunks(base, other)
        label, _metrics = classify_alignment(hunks, args.min_anchor)
        align_avail = True

    if not align_avail and mode == "align":
        # Wanted align but cannot; fall back to offset.
        if align_reason == "size":
            warn("files exceed --max-align (%d); falling back to offset mode "
                 "for %s" % (args.max_align, other_name))
        mode = "offset"
        fell_back = True
    else:
        fell_back = False

    # --- header ----------------------------------------------------------
    header = "%s  vs  %s" % (other_name, base_name)
    print("=" * len(header))
    print(header)
    print("=" * len(header))
    auto_note = ""
    if args.mode == "auto":
        if fell_back:
            auto_note = "   (auto: align, fell back to offset: exceeds --max-align)"
        elif blen == olen:
            auto_note = "   (auto: equal lengths -> offset)"
        else:
            auto_note = "   (auto: unequal lengths -> align)"
    print("  mode:       %s%s" % (mode, auto_note))
    print("  lengths:    base=0x%x (%d)   new=0x%x (%d)   [%s]"
          % (blen, blen, olen, olen, "EQUAL" if blen == olen else "DIFFER"))

    if align_avail:
        counts, ins, dele, repl = summarize_hunks(hunks)
        print("  alignment:  %s" % label)
        print("  hunks:      %s" % hunk_counts_line(counts))
        for line in narrative_lines(hunks, label):
            print("  " + line)

    if mode == "offset":
        pct = (100.0 * len(changed) / compare_len) if compare_len else 0.0
        print("  compared:   0x%x (%d) bytes%s"
              % (compare_len, compare_len,
                 "  (padded)" if args.pad and blen != olen
                 else ("  (truncate-to-shortest)" if blen != olen else "")))
        print("  changed:    %d byte(s) in %d run(s)  (%.2f%% of compared)"
              % (len(changed), len(runs), pct))

    # --- disagreement report --------------------------------------------
    print()
    for line in disagreement_lines(len(changed), compare_len, align_avail,
                                   hunks, label, args.min_anchor,
                                   align_reason):
        print("  " + line)
    print()

    # --- detailed body ---------------------------------------------------
    if mode == "offset":
        render_offset_detail(base, other, changed, runs, compare_len, args, pal)
        differs = bool(changed) or (blen != olen and not args.pad)
    else:
        if args.bytes:
            warn("--bytes applies to offset mode; ignored in align mode")
        render_align_detail(base, other, hunks, label, args, pal)
        differs = any(h.kind != EQUAL for h in hunks)

    print()
    return differs


# ----------------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------------

def build_parser():
    p = argparse.ArgumentParser(
        prog="bindelta",
        description="Concrete byte-level diff between binary files. First file "
                    "is the BASE; every other file is compared against it. "
                    "auto picks offset for equal-length files and "
                    "alignment-aware diffing for unequal-length files.",
        epilog="A delta is evidence about field layout, not proof. Alignment "
               "over binary data can match coincidentally; trust 'clean' "
               "alignments and confirm 'noisy' ones by varying one input axis "
               "at a time.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("base", metavar="BASE", help="reference file")
    p.add_argument("others", metavar="FILE", nargs="+",
                   help="one or more files to delta against BASE")

    eng = p.add_argument_group("diff engine")
    eng.add_argument("--mode", choices=("auto", "offset", "align"),
                     default="auto",
                     help="auto (default): equal lengths -> offset, unequal "
                          "-> align. offset: fixed-position. align: "
                          "alignment-aware hunk model.")
    eng.add_argument("--min-anchor", type=int, default=DEFAULT_MIN_ANCHOR,
                     metavar="N",
                     help="equal runs shorter than N bytes count as weak "
                          "alignment anchors when judging clean/noisy "
                          "(default %d)" % DEFAULT_MIN_ANCHOR)
    eng.add_argument("--max-align", type=int, default=DEFAULT_MAX_ALIGN,
                     metavar="N",
                     help="skip alignment for files larger than N bytes "
                          "(difflib cost); falls back to offset "
                          "(default %(default)d). Pass 0 to disable "
                          "alignment entirely for all files regardless "
                          "of size.")
    eng.add_argument("--pad", action="store_true",
                     help="DIAGNOSTIC: force offset comparison over the full "
                          "length, treating missing bytes of the shorter file "
                          "as 0x00 (warns). Not the default way to handle "
                          "unequal lengths -- that is align mode.")

    fmt = p.add_argument_group("output format")
    fmt.add_argument("--bytes", action="store_true",
                     help="offset mode: one line per differing byte "
                          "(default: collapse contiguous bytes into runs)")
    fmt.add_argument("--context", type=int, default=0, metavar="N",
                     help="show N bytes of unchanged context around each "
                          "change (default 0)")
    fmt.add_argument("--xor", action="store_true",
                     help="also show byte-wise (base ^ new) where positions "
                          "align; a constant XOR hints at a counter/increment")
    fmt.add_argument("--show-equal", action="store_true",
                     help="align mode: also dump the bytes of EQUAL hunks "
                          "(default: summarize them on one line)")
    fmt.add_argument("--width", type=int, default=16, metavar="N",
                     help="bytes per dump line (default 16)")
    fmt.add_argument("--no-ascii", dest="ascii", action="store_false",
                     help="suppress the ASCII gutter")
    fmt.add_argument("--quiet", action="store_true",
                     help="offset mode: run offsets only, no byte dumps")
    fmt.add_argument("--limit", type=int, default=0, metavar="N",
                     help="cap change regions/bytes/hunks shown per "
                          "comparison; 0 = no limit (default)")
    fmt.add_argument("--color", choices=("auto", "always", "never"),
                     default="auto",
                     help="colorize changed bytes (default auto: on if TTY)")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)

    if args.width < 1:
        die("--width must be >= 1")
    if args.context < 0:
        die("--context must be >= 0")
    if args.limit < 0:
        die("--limit must be >= 0")
    if args.min_anchor < 1:
        die("--min-anchor must be >= 1")
    if args.max_align < 0:
        die("--max-align must be >= 0 (use 0 to disable alignment entirely)")

    if args.pad and args.mode == "align":
        die("--pad is a diagnostic for offset comparison and cannot be "
            "combined with --mode align")
    if args.pad and args.mode == "auto":
        warn("--pad selected: using offset comparison over the full padded "
             "length instead of alignment")
        args.mode = "offset"

    pal = Palette(want_color(args.color))

    base = read_file(args.base)
    base_name = os.path.basename(args.base) or args.base

    any_diff = False
    for other_path in args.others:
        other = read_file(other_path)
        other_name = os.path.basename(other_path) or other_path
        if compare(base, base_name, other, other_name, args, pal):
            any_diff = True

    sys.exit(1 if any_diff else 0)


if __name__ == "__main__":
    main()
