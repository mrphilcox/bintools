#!/usr/bin/env bash
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
# Shared helpers for the bintools example workflows.
#
# Source this from a workflow's run.sh that has already set `set -euo pipefail`:
#
#     source "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"
#
# These workflows are runnable *examples* first and lightweight smoke checks
# second. To avoid duplicating PASS/FAIL/SKIP and assertion behaviour, this shim
# intentionally reuses the project's existing shell test harness
# (scripts/integration/lib.sh): temp-dir management (with KEEP_WORK=1 and
# retain-on-fail), tool discovery + clean SKIP when a tool is missing, the
# PASS/FAIL counters and `finish`, and every assert_* / *_check helper. The only
# thing added here is how to run an *example generator* from examples/generators.
#
# The coupling to scripts/integration/lib.sh is deliberate; do not copy that
# harness unless it becomes unsuitable. Keep any workflow-specific helpers below
# small and local.

# --------------------------------------------------------------------------- #
# Locate the repo and reuse the integration harness.

_WF_LIB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../../scripts/integration/lib.sh
source "$_WF_LIB_DIR/../../scripts/integration/lib.sh"

# Where the example target programs live. (lib.sh's $GENERATORS points at the
# integration fixtures; the example workflows use these instead.)
EXAMPLE_GENERATORS="$REPO_ROOT/examples/generators"

# --------------------------------------------------------------------------- #
# Workflow-specific helpers (kept small and local).

# Run an example generator: feed an input file (or nothing) on stdin and write
# the artifact to the given output path. The generators are plain stdlib Python
# that read stdin and write argv[1], so they always run when python3 is present.
#
#     run_generator make_lenpref.py "$WORKDIR/out.bin" "$WORKDIR/in.bin"
#     run_generator make_lenpref.py "$WORKDIR/out.bin"        # empty stdin
run_generator() {  # run_generator <script> <output> [input-file]
    local script="$1" output="$2" infile="${3:-/dev/null}"
    python3 "$EXAMPLE_GENERATORS/$script" "$output" < "$infile"
}

# Print a prominent, human-readable explanation of what the next command shows.
# (info() from lib.sh is the dim "-- ..." form used for finer narration.)
explain() {  # explain <text...>
    printf '\n%s\n' "${_C_DIM}# $*${_C_OFF}"
}
