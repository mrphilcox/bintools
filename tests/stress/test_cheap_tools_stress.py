# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Light smoke for the cheap (linear) tools: genbytes, mapranges, maskdiff.

These have no super-linear inner loop, so the stress lane only checks they
survive a scaled input and stay deterministic; no complexity guards needed.
"""

import json

import pytest

import _helpers as h
from bintools import bindiffmap, mapranges, maskdiff

pytestmark = pytest.mark.stress


def _read_all(paths):
    return [open(p, "rb").read() for p in paths]


def test_genbytes_generates_wide_corpus_deterministically(tmp_path):
    sc = h.scale()
    sample = h.measure(lambda: h.gen_corpus(tmp_path / "c1", sc.N, sc.L))
    files = sorted((tmp_path / "c1" / "inputs").glob("*.bin"))
    assert len(files) == sc.N

    files2 = h.gen_corpus(tmp_path / "c2", sc.N, sc.L)
    assert _read_all(files) == _read_all(files2)  # deterministic keystream

    h.record("genbytes", sc, sample, "N=%d L=%d" % (sc.N, sc.L))


def test_mapranges_collapses_large_map(tmp_path, capsys):
    sc = h.scale()
    files = h.gen_corpus(tmp_path / "corpus", sc.N, sc.L)
    map_path = tmp_path / "out.eq"
    assert h.run_main(bindiffmap.main,
                      ["-o", str(map_path), "--mode", "eq"] + files) == 0

    # One dedicated run for the correctness assertions (single JSON document).
    capsys.readouterr()
    assert h.run_main(mapranges.main, [str(map_path), "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)

    assert doc["length"] == sc.L
    spans = doc["spans"]
    assert spans[0]["start"] == 0
    assert spans[-1]["end_exclusive"] == sc.L
    for prev, cur in zip(spans, spans[1:]):
        assert cur["start"] == prev["end_exclusive"]  # contiguous, no gaps

    # Separate resource sample; its (doubled) stdout is captured and discarded.
    sample = h.measure(lambda: h.run_main(mapranges.main,
                                          [str(map_path), "--json"]))
    capsys.readouterr()

    h.record("mapranges", sc, sample, "L=%d" % sc.L)


def test_maskdiff_baseline_scan_is_deterministic(tmp_path):
    sc = h.scale()
    files = h.gen_corpus(tmp_path / "corpus", sc.N, sc.L)
    baseline = files[0]

    def run(out):
        argv = ["--baseline", baseline, "--mask", "0:16", "--no-text",
                "--csv", str(out)] + files[1:]
        assert h.run_main(maskdiff.main, argv) == 0

    csv1 = tmp_path / "m1.csv"
    sample = h.measure(lambda: run(csv1))

    csv2 = tmp_path / "m2.csv"
    run(csv2)
    assert csv1.read_bytes() == csv2.read_bytes()

    h.record("maskdiff", sc, sample, "N=%d L=%d" % (sc.N, sc.L))
