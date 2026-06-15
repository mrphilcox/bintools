# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Stress offsetstats (O(L x F): per-offset Counter/variance/entropy x files).

Deep-and-wide corpus to confirm the per-offset aggregation survives, emits one
row per analyzed offset, stays within a memory bound relative to the corpus,
is deterministic, and does not grow super-linearly as file length doubles.
"""

import pytest

import _helpers as h
from bintools import offsetstats

pytestmark = pytest.mark.stress


def _run_to_csv(files, csv_out):
    argv = ["--no-text", "--csv", str(csv_out)] + list(files)
    assert h.run_main(offsetstats.main, argv) == 0


def test_offsetstats_survives_deep_corpus(tmp_path):
    sc = h.scale()
    files = h.gen_corpus(tmp_path / "corpus", sc.N, sc.L)
    csv_out = tmp_path / "stats.csv"

    sample = h.measure(lambda: _run_to_csv(files, csv_out))

    # Equal-length files in common mode -> exactly one row per offset 0..L.
    rows = csv_out.read_text().splitlines()
    assert len(rows) - 1 == sc.L

    # Determinism: identical corpus -> byte-identical CSV.
    csv2 = tmp_path / "stats2.csv"
    _run_to_csv(files, csv2)
    assert csv_out.read_bytes() == csv2.read_bytes()

    # Memory bounded relative to the loaded corpus (N x L) plus the O(L) list
    # of per-offset stats objects. The generous constant catches a quadratic
    # blowup or full-corpus duplication without tripping on object overhead.
    corpus_bytes = sc.N * sc.L
    assert sample.peak < 64 * corpus_bytes + 1_000_000

    h.record("offsetstats", sc, sample, "N=%d L=%d" % (sc.N, sc.L))


def test_offsetstats_scales_subquadratically_in_length(tmp_path):
    sc = h.scale()
    n = max(4, sc.N // 4)  # keep the doubling cheap; length is the axis here

    def elapsed_for(length):
        d = tmp_path / ("len_%d" % length)
        files = h.gen_corpus(d, n, length)
        out = d / "stats.csv"
        return h.measure(lambda: _run_to_csv(files, out)).elapsed

    base = sc.L
    t_base = elapsed_for(base)
    t_double = elapsed_for(2 * base)
    h.assert_subquadratic(t_base, t_double)
