# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Pytest plumbing for the opt-in stress lane.

Two responsibilities:

* auto-apply the ``stress`` marker to every test under tests/stress as a safety
  net (each module also declares ``pytestmark`` so deselection is guaranteed
  even before this hook runs);
* print a per-tool resource summary (elapsed, peak heap) at the end of a run,
  and stay silent when no stress test ran so the default lane is unaffected.
"""

import os
import sys

import pytest

# Make sibling helper modules importable regardless of pytest's import mode.
sys.path.insert(0, os.path.dirname(__file__))

import _helpers  # noqa: E402  (import after the sys.path tweak above)

_HERE = os.path.dirname(__file__)


def pytest_collection_modifyitems(config, items):
    for item in items:
        if str(item.fspath).startswith(_HERE):
            item.add_marker(pytest.mark.stress)


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    records = _helpers.RECORDS
    if not records:
        return
    tr = terminalreporter
    tr.write_sep("=", "stress resource summary")
    tr.write_line("%-14s %-6s %12s %12s  %s"
                  % ("tool", "tier", "elapsed(s)", "peak(KiB)", "note"))
    for r in records:
        tr.write_line("%-14s %-6s %12.3f %12d  %s"
                      % (r["tool"], r["tier"], r["elapsed"],
                         r["peak"] // 1024, r["note"]))
