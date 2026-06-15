#!/usr/bin/env bash
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0

# Run the full local validation suite for bintools.
#
# Correctness-oriented layers run by default:
#   lint, default pytest, coverage, and integration.
#
# Coverage (scripts/coverage/run_coverage.sh) runs the in-process pytest suite
# under coverage.py and enforces the fail_under floor in pyproject.toml. It
# requires the dev extra (pip install -e .[dev]); when coverage.py is not
# installed the lane reports SKIP rather than failing the run.
#
# Stress (scripts/stress/run_all.sh) exercises the tools at scale to catch
# algorithmic blowups, memory pathologies, and hangs. It is environment-
# sensitive and opt-in: pass --include-stress to run it at the CI-default tier
# (scale up with BINTOOLS_STRESS_TIER=local or the BINTOOLS_STRESS_* overrides).
#
# Performance tests are environment-sensitive timing/resource measurements and
# run only when explicitly requested with --include-performance. They report
# SKIP until scripts/performance/run_all.sh exists.
#
# Mutation testing is a targeted, manual quality audit (mutmut); it is slow
# (it would rerun the whole pytest suite once per mutant) and is not a gate,
# so it runs only when explicitly requested with --include-mutation. It
# reports SKIP until scripts/run_mutation.sh exists.
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

include_stress=0
include_performance=0
include_mutation=0
keep_going=0

usage() {
  cat <<EOF
Usage: scripts/run-full-test-suite.sh [--include-stress] [--include-performance] [--include-mutation] [--keep-going] [--all]

Runs lint, default pytest tests, coverage, and integration tests by default.

Coverage (scripts/coverage/run_coverage.sh) runs pytest under coverage.py and
enforces the fail_under floor; it reports SKIP when coverage.py is not
installed.

Stress tests (scripts/stress/run_all.sh) exercise the tools at scale to catch
algorithmic blowups, memory pathologies, and hangs. They are environment-
sensitive and skipped by default; pass --include-stress to run them at the
CI-default tier (scale up with BINTOOLS_STRESS_TIER=local).

Performance tests measure timing, throughput, and resource behavior. They are
environment-sensitive and skipped by default; pass --include-performance to
run scripts/performance/run_all.sh (reports SKIP until that script exists).

Mutation testing is a targeted, manual quality audit and is slow (it reruns
the whole pytest suite once per mutant). It is skipped by default; pass
--include-mutation to run scripts/run_mutation.sh (reports SKIP until that
script exists).

--all runs every layer, including the opt-in performance and mutation lanes,
and implies --keep-going so the run does not stop on the first failure.
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --include-stress)
      include_stress=1
      ;;
    --include-performance)
      include_performance=1
      ;;
    --include-mutation)
      include_mutation=1
      ;;
    --keep-going)
      keep_going=1
      ;;
    --all)
      include_stress=1
      include_performance=1
      include_mutation=1
      keep_going=1
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
  shift
done

cd "$REPO_ROOT" || exit 1

names=()
statuses=()
details=()
failed=0

record_result() {
  names+=("$1")
  statuses+=("$2")
  details+=("$3")
}

run_layer() {
  local name="$1"
  shift

  if [ "$failed" -ne 0 ] && [ "$keep_going" -eq 0 ]; then
    printf '\n==== %s ====\n' "$name"
    echo "SKIP $name; previous required layer failed (use --keep-going to continue)"
    record_result "$name" "SKIP" "previous required layer failed"
    return
  fi

  printf '\n==== %s ====\n' "$name"
  printf 'Command:'
  printf ' %q' "$@"
  printf '\n\n'

  if "$@"; then
    echo "PASS $name"
    record_result "$name" "PASS" ""
  else
    local rc=$?
    echo "FAIL $name (exit $rc)"
    record_result "$name" "FAIL" "exit $rc"
    failed=1
  fi
}

# Run a layer if its script exists, otherwise report SKIP noting that the
# script is not yet implemented in this repo.
run_layer_or_skip() {
  local name="$1"
  local script="$2"

  if [ -e "$script" ]; then
    run_layer "$name" "$script"
  else
    printf '\n==== %s ====\n' "$name"
    echo "SKIP $name; $script does not exist yet in this repo"
    record_result "$name" "SKIP" "$script not yet implemented"
  fi
}

echo "Full test suite for bintools"
echo "Stress, performance, and mutation lanes are opt-in (see --help)."

run_layer "lint" ruff check .
run_layer "default pytest tests" python3 -m pytest
if python3 -c "import coverage" >/dev/null 2>&1; then
  run_layer "coverage" scripts/coverage/run_coverage.sh
else
  printf '\n==== coverage ====\n'
  echo "SKIP coverage; coverage.py not installed (pip install -e .[dev])"
  record_result "coverage" "SKIP" "coverage.py not installed"
fi
run_layer "integration tests" scripts/integration/run_all.sh

if [ "$include_stress" -eq 1 ]; then
  run_layer_or_skip "stress tests" scripts/stress/run_all.sh
else
  printf '\n==== stress tests ====\n'
  echo "SKIP stress tests; use --include-stress to run them"
  record_result "stress tests" "SKIP" "use --include-stress to run them"
fi

if [ "$include_performance" -eq 1 ]; then
  run_layer_or_skip "performance tests" scripts/performance/run_all.sh
else
  printf '\n==== performance tests ====\n'
  echo "SKIP performance tests; use --include-performance to run them"
  record_result "performance tests" "SKIP" "use --include-performance to run them"
fi

# Mutation testing is intentionally last: it is slow (a full mutmut run reruns
# the whole pytest suite per mutant) and is a manual audit, not a gate.
if [ "$include_mutation" -eq 1 ]; then
  run_layer_or_skip "mutation tests" scripts/run_mutation.sh
else
  printf '\n==== mutation tests ====\n'
  echo "SKIP mutation tests; use --include-mutation to run them"
  record_result "mutation tests" "SKIP" "use --include-mutation to run them"
fi

printf '\n========================\n'
printf 'Full suite summary\n'
printf '========================\n'

for i in "${!names[@]}"; do
  if [ -n "${details[$i]}" ]; then
    printf '%-24s %s (%s)\n' "${names[$i]}" "${statuses[$i]}" "${details[$i]}"
  else
    printf '%-24s %s\n' "${names[$i]}" "${statuses[$i]}"
  fi
done

if [ "$failed" -eq 0 ]; then
  echo
  echo "Full suite passed."
  exit 0
fi

echo
echo "Full suite failed."
exit 1
