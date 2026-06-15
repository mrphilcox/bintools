# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Performance guard for offsetstats across corpus width.

Per-offset aggregation (Counter, variance, entropy) is O(L x N). The stress lane
already probes the L axis; here N (number of files) is scaled by ~10x with the
file length fixed, so runtime should scale by ~10x, not ~100x.

Completion is validated by the CSV: one row per analyzed offset means the row
count equals the fixed file length.
"""

import pytest

import _perf_helpers as h
from bintools import offsetstats

pytestmark = pytest.mark.performance

# Fixed per-file length so N is the only axis that varies.
_FIXED_L = 8 * 1024


def _elapsed_for(out_dir, count):
    files = h.gen_corpus(out_dir, count, _FIXED_L)
    csv_out = out_dir / "stats.csv"
    argv = ["--no-text", "--csv", str(csv_out), *files]

    def run():
        assert h.run_main(offsetstats.main, argv) == 0

    t = h.time_best(run)
    # Equal-length corpus -> exactly one row per offset (plus the header).
    rows = csv_out.read_text().splitlines()
    assert len(rows) - 1 == _FIXED_L
    return t


def test_offsetstats_scales_linearly_in_corpus_width(tmp_path):
    sc = h.scale()
    n_base = sc.N_base
    n_big = sc.N_big
    size_ratio = n_big / n_base

    t_base = _elapsed_for(tmp_path / "base", n_base)
    t_big = _elapsed_for(tmp_path / "big", n_big)

    ratio, budget = h.assert_scale_relative(t_base, t_big, size_ratio, tool="offsetstats")
    h.record("offsetstats", sc, t_base, t_big, ratio, budget,
             "N %d->%d" % (n_base, n_big))
