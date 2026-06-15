# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Pytest plumbing for the opt-in performance lane.

Two responsibilities:

* auto-apply the ``performance`` marker to every test under tests/performance as
  a safety net (each module also declares ``pytestmark`` so deselection is
  guaranteed even before this hook runs);
* print a per-tool scale-relative timing table at the end of a run, and stay
  silent when no perf test ran so the default lane is unaffected.
"""

import os
import sys

import pytest

# Make sibling helper modules importable regardless of pytest's import mode.
sys.path.insert(0, os.path.dirname(__file__))

import _perf_helpers  # noqa: E402  (import after the sys.path tweak above)

_HERE = os.path.dirname(__file__)


def pytest_collection_modifyitems(config, items):
    for item in items:
        if str(item.fspath).startswith(_HERE):
            item.add_marker(pytest.mark.performance)


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    records = _perf_helpers.RECORDS
    if not records:
        return
    tr = terminalreporter
    tr.write_sep("=", "performance timing summary")
    tr.write_line("%-14s %-6s %12s %12s %8s %8s  %s"
                  % ("tool", "scale", "t_base(s)", "t_big(s)", "ratio", "budget", "note"))
    for r in records:
        tr.write_line("%-14s %-6s %12.4f %12.4f %8.1f %8.1f  %s"
                      % (r["tool"], r["tier"], r["t_base"], r["t_big"],
                         r["ratio"], r["budget"], r["note"]))
