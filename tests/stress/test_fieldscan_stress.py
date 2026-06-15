# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Stress fieldscan (O(F^2 x O) classifier phase over the offset/width grid).

Deep corpus over a bounded offset window: many files multiply the classifier
cost while the window keeps the grid tractable. Confirms completion, a memory
bound relative to the corpus, and determinism of the JSON output.
"""

import pytest

import _helpers as h
from bintools import fieldscan

pytestmark = pytest.mark.stress

# Bound the offset window so the F^2 classifier work, not a huge O, dominates.
OFFSET_END = 256


def _run_to_json(files, json_out):
    argv = ["--no-text", "--offset-end", str(OFFSET_END),
            "--json", str(json_out)] + list(files)
    assert h.run_main(fieldscan.main, argv) == 0


def test_fieldscan_survives_deep_corpus(tmp_path):
    sc = h.scale()
    files = h.gen_corpus(tmp_path / "corpus", sc.N, max(sc.L, OFFSET_END))
    json_out = tmp_path / "cands.json"

    sample = h.measure(lambda: _run_to_json(files, json_out))

    assert json_out.read_text().strip()  # produced parseable, non-empty output

    json2 = tmp_path / "cands2.json"
    _run_to_json(files, json2)
    assert json_out.read_bytes() == json2.read_bytes()

    corpus_bytes = sc.N * max(sc.L, OFFSET_END)
    assert sample.peak < 40 * corpus_bytes + 2_000_000

    h.record("fieldscan", sc, sample, "N=%d O=%d" % (sc.N, OFFSET_END))
