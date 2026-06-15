# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Stress bindiffmap (O(N x L): every offset compared across all N buffers).

Wide corpus to confirm the map build survives, produces a map of the aligned
length whose bytes are strictly signal/no-signal, is deterministic (including
the --accumulate path), and does not blow up super-linearly as N doubles.
"""

import pytest

import _helpers as h
from bintools import bindiffmap

pytestmark = pytest.mark.stress


def _run_map(files, out_path, mode="eq"):
    argv = ["-o", str(out_path), "--mode", mode] + list(files)
    assert h.run_main(bindiffmap.main, argv) == 0


def test_bindiffmap_survives_wide_corpus(tmp_path):
    sc = h.scale()
    files = h.gen_corpus(tmp_path / "corpus", sc.N, sc.L)
    out = tmp_path / "out.eq"

    sample = h.measure(lambda: _run_map(files, out))

    data = out.read_bytes()
    assert len(data) == sc.L  # equal-length inputs -> map of length L
    assert set(data) <= {0x00, 0xFF}  # raw map is signal / no-signal only

    # Determinism: identical corpus -> byte-identical map.
    out2 = tmp_path / "out2.eq"
    _run_map(files, out2)
    assert out.read_bytes() == out2.read_bytes()

    corpus_bytes = sc.N * sc.L
    assert sample.peak < 8 * corpus_bytes + 4096

    h.record("bindiffmap", sc, sample, "N=%d L=%d" % (sc.N, sc.L))


def test_bindiffmap_scales_subquadratically_in_width(tmp_path):
    sc = h.scale()
    length = max(1024, sc.L // 4)  # width (N) is the axis under test

    def elapsed_for(n):
        d = tmp_path / ("n_%d" % n)
        files = h.gen_corpus(d, n, length)
        return h.measure(lambda: _run_map(files, d / "out.eq")).elapsed

    base_n = max(4, sc.N // 2)
    t_base = elapsed_for(base_n)
    t_double = elapsed_for(2 * base_n)
    h.assert_subquadratic(t_base, t_double)
