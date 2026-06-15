# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Stress layoutcheck (O(F x R): repeat-block parsing across many files).

Reuses the FMT1 corpus generator for a valid layout + samples, replicates the
valid samples to scale the file count, and confirms layoutcheck parses every
record, returns the all-valid exit code, and stays within a memory bound.
"""

import shutil

import pytest

import _helpers as h
from bintools import layoutcheck

pytestmark = pytest.mark.stress


def _build_corpus(tmp_path, count):
    src = h.run_generator("make_fmt1_corpus.py", tmp_path / "fmt1")
    good = sorted(src.glob("good_*.bin"))
    assert good, "fmt1 generator produced no good_*.bin samples"
    files = []
    for i in range(count):
        dst = tmp_path / ("sample_%04d.bin" % i)
        shutil.copyfile(good[i % len(good)], dst)
        files.append(str(dst))
    return src / "layout.json", files


def test_layoutcheck_survives_many_records(tmp_path):
    sc = h.scale()
    layout, files = _build_corpus(tmp_path, sc.N)
    argv = ["--layout", str(layout), "--no-text"] + files

    codes = []
    sample = h.measure(lambda: codes.append(h.run_main(layoutcheck.main, argv)))
    assert codes and all(c == 0 for c in codes)  # all samples are valid

    total_bytes = sum(len(open(f, "rb").read()) for f in files)
    assert sample.peak < 32 * total_bytes + 2_000_000

    h.record("layoutcheck", sc, sample, "files=%d" % sc.N)
