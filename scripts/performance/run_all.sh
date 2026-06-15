#!/usr/bin/env bash
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
# Run the opt-in performance lane: scale-relative complexity guards for bintools.
#
# Performance tests catch complexity-class regressions (an O(n) path silently
# becoming O(n^2)) and catastrophic slowdowns. They are NOT micro-benchmarks and
# make no absolute wall-clock assertions: every guard is scale-relative (e.g. a
# 10x larger input must not cost more than ~50x the runtime). They are the
# complement of the stress lane (survival at scale) and the future fuzz lane.
#
# Scale is env-driven (see tests/performance/_perf_helpers.py):
#   BINTOOLS_PERF_SCALE=small|large   default small (a few seconds, laptop-safe)
#                                      use 'large' for a deliberate local soak
#
# The "-m performance" below overrides the default "-m 'not stress and not
# performance'" in pyproject.toml (pytest takes the last -m), re-selecting the
# otherwise deselected lane. Fixtures are generated into pytest tmp dirs and
# cleaned up by pytest's basetemp rotation; nothing is committed.
#
# Coverage instrumentation makes timings meaningless, so this lane never enables
# it and warns if the environment would turn it on.
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "$REPO_ROOT" || exit 1

if [ -n "${COVERAGE_PROCESS_START:-}" ]; then
  echo "WARNING: COVERAGE_PROCESS_START is set; coverage instrumentation will" >&2
  echo "         distort timings. Unset it before trusting the perf summary." >&2
fi

echo "Performance scale: ${BINTOOLS_PERF_SCALE:-small}"
exec python3 -m pytest -m performance tests/performance "$@"
