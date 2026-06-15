#!/usr/bin/env bash
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
# Measure test coverage for bintools with coverage.py.
#
# This runs the in-process pytest suite under coverage, prints a terminal
# report, and writes XML and HTML artifacts. The configured fail_under floor
# in pyproject.toml is enforced by `coverage report`, so this script exits
# non-zero if the suite fails or coverage drops below the floor.
#
# Coverage is scoped to the in-process pytest lane. The subprocess-based
# integration checks under scripts/integration/ are validated separately by
# their own lane and are not measured here, so no subprocess-coverage plumbing
# leaks into the installed package.
#
# Requires the dev extra (pip install -e .[dev]); the wrapper that calls this
# script only invokes it when coverage.py is importable.
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "$REPO_ROOT" || exit 1

python3 -m coverage erase
python3 -m coverage run -m pytest || exit $?
python3 -m coverage report || exit $?
python3 -m coverage xml -o coverage.xml
python3 -m coverage html -d htmlcov
