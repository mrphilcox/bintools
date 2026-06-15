#!/usr/bin/env bash
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
# Run every bintools integration script and summarize the results.
#
#   scripts/integration/run_all.sh                 # stop on first failure
#   CONTINUE_ON_FAIL=1 scripts/integration/run_all.sh   # run all, summarize
#   KEEP_WORK=1 scripts/integration/run_all.sh     # keep each script's work dir
#
# KEEP_WORK is inherited by every script. A script whose tool is unavailable
# reports SKIP (distinct from a pass in the summary) and never stops the run.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ -t 1 ]; then
    C_GREEN=$'\033[32m'; C_RED=$'\033[31m'; C_YELLOW=$'\033[33m'
    C_BOLD=$'\033[1m'; C_OFF=$'\033[0m'
else
    C_GREEN=""; C_RED=""; C_YELLOW=""; C_BOLD=""; C_OFF=""
fi

# Tell require_tool_or_skip (in lib.sh) to exit with this sentinel when a tool
# is missing, so a skip is distinguishable from a clean pass here. A standalone
# script run -- without this variable -- still exits 0 on skip.
export INTEG_SKIP_CODE=77

scripts=()
while IFS= read -r s; do
    scripts+=("$s")
done < <(find "$HERE" -maxdepth 1 -type f -name 'run_*.sh' \
    ! -name 'run_all.sh' -print | LC_ALL=C sort)

declare -a names results
ok_n=0; skip_n=0; fail_n=0
overall=0

for s in "${scripts[@]}"; do
    name="$(basename "$s")"
    printf '\n%s==== %s ====%s\n' "$C_BOLD" "$name" "$C_OFF"
    if [ ! -x "$s" ]; then
        printf '%s%s is not executable%s\n' "$C_RED" "$name" "$C_OFF" >&2
        names+=("$name")
        results+=("${C_RED}FAIL(not executable)${C_OFF}")
        fail_n=$((fail_n + 1))
        overall=1
        if [ "${CONTINUE_ON_FAIL:-0}" != "1" ]; then
            printf '\n%sStopping: %s is not executable (set CONTINUE_ON_FAIL=1 to run all).%s\n' \
                "$C_RED" "$name" "$C_OFF" >&2
            break
        fi
        continue
    fi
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
    printf '  %-24s %s\n' "${names[$i]}" "${results[$i]}"
done
printf '%d ok, %d skipped, %d failed\n' "$ok_n" "$skip_n" "$fail_n"

exit "$overall"
