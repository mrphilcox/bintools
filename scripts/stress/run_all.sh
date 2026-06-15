#!/usr/bin/env bash
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
# Run the opt-in stress lane: scale/resource survival tests for bintools.
#
# Stress tests confirm the tools survive large files, wide corpora, and
# pathological structure within scale-relative time and memory budgets. They
# are NOT performance-regression benchmarks (separate performance lane) and NOT
# malformed-input fuzzing/property tests (separate future lane).
#
# Scale is env-driven (see tests/stress/_helpers.py):
#   BINTOOLS_STRESS_TIER=ci|local        default ci (a few seconds)
#   BINTOOLS_STRESS_L / _N / _P / _ALIGN  per-dimension overrides
#
# The "-m stress" below overrides the default "-m 'not stress'" in
# pyproject.toml (pytest takes the last -m), re-selecting the otherwise
# deselected lane. Fixtures are generated into pytest tmp dirs and cleaned up
# by pytest's basetemp rotation; nothing is committed.
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "$REPO_ROOT" || exit 1

echo "Stress tier: ${BINTOOLS_STRESS_TIER:-ci}"
exec python3 -m pytest -m stress tests/stress "$@"
