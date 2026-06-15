# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Performance guard for bindiffmap across corpus width.

The eq map is O(L x N): for each of L offsets it tests agreement across all N
buffers. Corpus width N is the axis here (file length stays fixed), so scaling N
by ~10x should scale runtime by ~10x, not ~100x.

Completion is validated by the emitted map: its size must equal the (fixed) file
length, proving the full corpus was processed rather than silently truncated.
"""

import pytest

import _perf_helpers as h
from bintools import bindiffmap

pytestmark = pytest.mark.performance

# Fixed per-file length so N is the only axis that varies.
_FIXED_L = 16 * 1024


def _elapsed_for(out_dir, count):
    files = h.gen_corpus(out_dir, count, _FIXED_L)
    map_out = out_dir / "map.bin"
    argv = ["--mode", "eq", "-o", str(map_out), *files]
    t = h.time_best(lambda: h.run_main(bindiffmap.main, argv))
    # The map covers every offset of the aligned (equal-length) corpus.
    assert map_out.stat().st_size == _FIXED_L
    return t


def test_bindiffmap_scales_linearly_in_corpus_width(tmp_path):
    sc = h.scale()
    n_base = sc.N_base
    n_big = sc.N_big
    size_ratio = n_big / n_base

    t_base = _elapsed_for(tmp_path / "base", n_base)
    t_big = _elapsed_for(tmp_path / "big", n_big)

    ratio, budget = h.assert_scale_relative(t_base, t_big, size_ratio, tool="bindiffmap")
    h.record("bindiffmap", sc, t_base, t_big, ratio, budget,
             "N %d->%d" % (n_base, n_big))
