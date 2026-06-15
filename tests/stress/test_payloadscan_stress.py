# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Stress the payloadscan substring search (O(P x I x O) worst case).

Wide corpus of input/output pairs, each with a planted payload, to confirm the
index + extend loop survives at scale, stays within a memory bound relative to
the corpus size, and is deterministic.
"""

import pytest

import _helpers as h
from bintools import payloadscan

pytestmark = pytest.mark.stress

PLANT_LEN = 256


def _argv(pairs, csv_out):
    argv = ["--no-text", "--min-run", "16", "--csv", str(csv_out)]
    for ip, op in pairs:
        argv += ["--pair", "%s:%s" % (ip, op)]
    return argv


def test_payloadscan_survives_wide_pairs(tmp_path):
    sc = h.scale()
    pairs = []
    for i in range(sc.P):
        ip = tmp_path / ("in_%d.bin" % i)
        op = tmp_path / ("out_%d.bin" % i)
        h.make_payload_pair(ip, op, seed=i, in_len=sc.L, out_len=sc.L,
                            plant_len=PLANT_LEN)
        pairs.append((ip, op))

    csv_out = tmp_path / "matches.csv"
    argv = _argv(pairs, csv_out)

    def run():
        assert h.run_main(payloadscan.main, argv) == 0

    sample = h.measure(run)

    # Each pair has a planted >=PLANT_LEN run, so every pair yields a match row.
    rows = csv_out.read_text().splitlines()
    assert len(rows) - 1 >= sc.P

    # Determinism: identical inputs -> byte-identical CSV.
    csv2 = tmp_path / "matches2.csv"
    assert h.run_main(payloadscan.main, _argv(pairs, csv2)) == 0
    assert csv_out.read_bytes() == csv2.read_bytes()

    # Memory stays linear-ish: corpus bytes plus one O(L) match index per pair.
    total_in = sc.P * sc.L * 2
    assert sample.peak < 16 * total_in + 1024 * sc.L

    h.record("payloadscan", sc, sample, "P=%d L=%d" % (sc.P, sc.L))
