# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Performance guard for fieldscan across the scanned offset range.

The scan is O(offsets x widths x endians x signs x N). With a fixed corpus width
the dominant axis is the number of offsets visited, so the probe scales the
scanned window (--offset-end) by ~10x and asserts runtime scaled by ~10x, not
~100x. Driving the window directly (rather than physical file size) keeps the
absolute work bounded while exercising the same nested loop.

Completion is validated by the CSV parsing and carrying candidate rows (random
data still yields scored candidates at every offset/width combination).
"""

import csv

import pytest

import _perf_helpers as h
from bintools import fieldscan

pytestmark = pytest.mark.performance

# Fixed, small corpus width so the scanned offset window is the only axis.
_FIXED_N = 6
_MAX_WIDTH = 8  # widest decode; files must extend past the last scanned offset


def _elapsed_for(out_dir, offsets):
    files = h.gen_corpus(out_dir, _FIXED_N, offsets + _MAX_WIDTH)
    csv_out = out_dir / "candidates.csv"
    argv = ["--no-text", "--offset-end", str(offsets), "--csv", str(csv_out), *files]

    def run():
        assert h.run_main(fieldscan.main, argv) == 0

    t = h.time_best(run)
    with open(csv_out, newline="") as fh:
        rows = list(csv.reader(fh))
    assert rows and rows[0][0] == "offset"  # header parsed
    assert len(rows) - 1 >= 1               # at least one candidate emitted
    return t


def test_fieldscan_scales_linearly_in_offset_range(tmp_path):
    sc = h.scale()
    # The scanned offset window is the cost axis; keep the big/base ratio of the
    # tier while bounding absolute work (16 decode combinations per offset).
    o_base = max(256, sc.L_base // 16)
    o_big = max(o_base * 10, sc.L_big // 16)
    size_ratio = o_big / o_base

    t_base = _elapsed_for(tmp_path / "base", o_base)
    t_big = _elapsed_for(tmp_path / "big", o_big)

    ratio, budget = h.assert_scale_relative(t_base, t_big, size_ratio, tool="fieldscan")
    h.record("fieldscan", sc, t_base, t_big, ratio, budget,
             "offsets %d->%d" % (o_base, o_big))
