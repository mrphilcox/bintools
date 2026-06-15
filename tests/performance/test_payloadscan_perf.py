# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Performance guard for payloadscan across file size.

Raw window matching is O(Lin x Lout) in the worst case; a regression in the index
or extend loop would show as super-linear growth in file size. With a fixed,
small number of pairs the per-file length is the axis: scaling L by ~10x should
scale runtime by ~10x, not ~100x.

Completion is validated by the CSV: every pair has a planted run longer than the
match threshold, so each pair must contribute at least one match row.
"""

import csv

import pytest

import _perf_helpers as h
from bintools import payloadscan

pytestmark = pytest.mark.performance

_PAIRS = 3
_PLANT_LEN = 256
_MIN_RUN = "16"


def _pairs_argv(pairs, csv_out):
    argv = ["--no-text", "--min-run", _MIN_RUN, "--csv", str(csv_out)]
    for ip, op in pairs:
        argv += ["--pair", "%s:%s" % (ip, op)]
    return argv


def _elapsed_for(out_dir, length):
    out_dir.mkdir(parents=True, exist_ok=True)
    pairs = []
    for i in range(_PAIRS):
        ip = out_dir / ("in_%d.bin" % i)
        op = out_dir / ("out_%d.bin" % i)
        h.make_payload_pair(ip, op, seed=i, in_len=length, out_len=length,
                            plant_len=_PLANT_LEN)
        pairs.append((ip, op))
    csv_out = out_dir / "matches.csv"
    argv = _pairs_argv(pairs, csv_out)

    def run():
        assert h.run_main(payloadscan.main, argv) == 0

    t = h.time_best(run)
    with open(csv_out, newline="") as fh:
        rows = list(csv.reader(fh))
    # Header plus at least one planted-payload match per pair.
    assert len(rows) - 1 >= _PAIRS
    return t


def test_payloadscan_scales_linearly_in_file_size(tmp_path):
    sc = h.scale()
    l_base = sc.L_base
    l_big = sc.L_big
    size_ratio = l_big / l_base

    t_base = _elapsed_for(tmp_path / "base", l_base)
    t_big = _elapsed_for(tmp_path / "big", l_big)

    ratio, budget = h.assert_scale_relative(t_base, t_big, size_ratio, tool="payloadscan")
    h.record("payloadscan", sc, t_base, t_big, ratio, budget,
             "L %d->%d" % (l_base, l_big))
