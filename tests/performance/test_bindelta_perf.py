# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Performance guard for bindelta align mode (difflib.SequenceMatcher).

Align mode is inherently near-quadratic: difflib's SequenceMatcher is O(n^2) in
the worst case, by design and on purpose (it is why bindelta caps it behind
--max-align). So the guard here is quadratic-aware (exponent=2): it lets the
known quadratic cost through and trips only on a jump to the *next* complexity
class (e.g. a regression to cubic, or the --max-align safety cap being removed so
huge inputs reach difflib). The uniform hang ceiling backs this up.

The big size is clamped well below DEFAULT_MAX_ALIGN so align mode stays engaged
(bindelta silently falls back to offset mode above --max-align) and difflib does
not run on a pathologically large input even at the large tier.
"""

import pytest

import _perf_helpers as h
from bintools import bindelta

pytestmark = pytest.mark.performance

# Keep the big size well under DEFAULT_MAX_ALIGN so align mode runs at both sizes
# (above --max-align bindelta silently falls back to offset mode, measuring the
# wrong path). The 160 KiB ceiling also keeps difflib's near-quadratic cost clear
# of the hang ceiling at the large tier: ~80 KiB already takes a few seconds, and
# quadratic growth past this would approach the 120 s limit.
_ALIGN_CAP = min(bindelta.DEFAULT_MAX_ALIGN - 100_000, 160 * 1024)


def _elapsed_for(out_dir, n):
    bpath, opath = h.make_unequal_pair(out_dir, n)
    argv = ["--mode", "align", "--quiet", str(bpath), str(opath)]
    codes = []
    t = h.time_best(lambda: codes.append(h.run_main(bindelta.main, argv)))
    # cmp-style contract: unequal inputs differ -> exit code 1, confirming the
    # run actually produced a diff rather than erroring out.
    assert codes and all(c == 1 for c in codes), codes
    return t


def test_bindelta_align_scales_subquadratically(tmp_path):
    sc = h.scale()
    big = min(sc.L_big, _ALIGN_CAP)
    base = max(4096, big // 10)
    assert big < bindelta.DEFAULT_MAX_ALIGN  # align mode must engage
    size_ratio = big / base

    t_base = _elapsed_for(tmp_path / "base", base)
    t_big = _elapsed_for(tmp_path / "big", big)

    # exponent=2: difflib is near-quadratic by design; flag only a class jump.
    ratio, budget = h.assert_scale_relative(
        t_base, t_big, size_ratio, k=2, exponent=2, tool="bindelta")
    h.record("bindelta", sc, t_base, t_big, ratio, budget,
             "align %d->%d" % (base, big))
