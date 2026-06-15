#!/usr/bin/env bash
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
# Run every bintools example workflow and summarize the results.
#
#   examples/workflows/run_all.sh                      # stop on first failure
#   CONTINUE_ON_FAIL=1 examples/workflows/run_all.sh   # run all, then summarize
#   KEEP_WORK=1 examples/workflows/run_all.sh          # keep each workflow's work dir
#
# Each workflow lives in its own subdirectory as `run.sh`. A workflow whose
# required tool is unavailable reports SKIP (distinct from a pass in the summary)
# and never stops the run.
#
# This mirrors scripts/integration/run_all.sh but discovers per-generator
# workflows (*/run.sh). It is NOT wired into pytest or the integration runner;
# invoke it explicitly.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ -t 1 ]; then
    C_GREEN=$'\033[32m'; C_RED=$'\033[31m'; C_YELLOW=$'\033[33m'
    C_BOLD=$'\033[1m'; C_OFF=$'\033[0m'
else
    C_GREEN=""; C_RED=""; C_YELLOW=""; C_BOLD=""; C_OFF=""
fi

# Tell require_tool_or_skip (in lib.sh) to exit with this sentinel when a tool is
# missing, so a skip is distinguishable from a clean pass here. A standalone
# workflow run -- without this variable -- still exits 0 on skip.
export INTEG_SKIP_CODE=77

scripts=()
while IFS= read -r s; do
    scripts+=("$s")
done < <(find "$HERE" -mindepth 2 -maxdepth 2 -type f -name 'run.sh' -print \
    | LC_ALL=C sort)

declare -a names results
ok_n=0; skip_n=0; fail_n=0
overall=0

for s in "${scripts[@]}"; do
    name="$(basename "$(dirname "$s")")"
    printf '\n%s==== %s ====%s\n' "$C_BOLD" "$name" "$C_OFF"
    code=0
    bash "$s" || code=$?
    names+=("$name")
    if [ "$code" -eq 0 ]; then
        results+=("${C_GREEN}ok${C_OFF}")
        ok_n=$((ok_n + 1))
    elif [ "$code" -eq "$INTEG_SKIP_CODE" ]; then
        results+=("${C_YELLOW}skip${C_OFF}")
        skip_n=$((skip_n + 1))
    else
        results+=("${C_RED}FAIL($code)${C_OFF}")
        fail_n=$((fail_n + 1))
        overall=1
        if [ "${CONTINUE_ON_FAIL:-0}" != "1" ]; then
            printf '\n%sStopping: %s failed (set CONTINUE_ON_FAIL=1 to run all).%s\n' \
                "$C_RED" "$name" "$C_OFF" >&2
            break
        fi
    fi
done

printf '\n%s==== summary ====%s\n' "$C_BOLD" "$C_OFF"
for i in "${!names[@]}"; do
    printf '  %-20s %s\n' "${names[$i]}" "${results[$i]}"
done
printf '%d ok, %d skipped, %d failed\n' "$ok_n" "$skip_n" "$fail_n"

exit "$overall"
