# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Stress bindelta align mode (difflib.SequenceMatcher, near-quadratic).

A near-cap, unequal-length pair with an inserted gap forces real alignment
work. Confirms align mode survives just below DEFAULT_MAX_ALIGN, returns the
cmp-style exit code, produces a deterministic report, and stays within a memory
bound. A separate subprocess check pins the documented exit-code contract.
"""

import pytest

import _helpers as h
from bintools import bindelta

pytestmark = pytest.mark.stress


def _make_unequal_pair(tmp_path, n):
    base = h.blob(7, n)
    k = n // 2
    # Insert a foreign gap and truncate the tail so lengths differ and the
    # aligner has to find anchors around an indel rather than a clean offset.
    other = base[:k] + h.blob(99, 4096) + base[k:n - 2048]
    bpath = tmp_path / "base.bin"
    opath = tmp_path / "other.bin"
    bpath.write_bytes(base)
    opath.write_bytes(other)
    return bpath, opath


def test_bindelta_align_survives_near_cap(tmp_path, capsys):
    sc = h.scale()
    assert sc.align < bindelta.DEFAULT_MAX_ALIGN  # must actually run align mode
    bpath, opath = _make_unequal_pair(tmp_path, sc.align)
    argv = ["--mode", "align", str(bpath), str(opath)]

    codes = []
    sample = h.measure(lambda: codes.append(
        h.run_main(bindelta.main, argv + ["--quiet"])))
    assert codes and all(c == 1 for c in codes)  # files differ -> cmp-style 1

    # Determinism: identical inputs -> identical full report.
    capsys.readouterr()
    assert h.run_main(bindelta.main, argv) == 1
    first = capsys.readouterr().out
    assert h.run_main(bindelta.main, argv) == 1
    second = capsys.readouterr().out
    assert first == second and first

    assert sample.peak < 128 * sc.align + 4096

    h.record("bindelta", sc, sample, "align=%d" % sc.align)


def test_bindelta_exit_codes_cli(tmp_path):
    """cmp-style contract via the real CLI: 0 when identical, 1 when different."""
    a = tmp_path / "a.bin"
    b = tmp_path / "b.bin"
    c = tmp_path / "c.bin"
    a.write_bytes(h.blob(1, 8192))
    b.write_bytes(h.blob(1, 8192))   # identical to a
    c.write_bytes(h.blob(2, 8192))   # different

    same = h.run_tool_subprocess("bindelta", ["--quiet", a, b])
    diff = h.run_tool_subprocess("bindelta", ["--quiet", a, c])
    assert same.returncode == 0, same.stderr
    assert diff.returncode == 1, diff.stderr
