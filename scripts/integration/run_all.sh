#!/usr/bin/env bash
# Run every bintools integration script and summarize the results.
#
#   scripts/integration/run_all.sh                 # stop on first failure
#   CONTINUE_ON_FAIL=1 scripts/integration/run_all.sh   # run all, summarize
#   KEEP_WORK=1 scripts/integration/run_all.sh     # keep each script's work dir
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ -t 1 ]; then
    C_GREEN=$'\033[32m'; C_RED=$'\033[31m'; C_BOLD=$'\033[1m'; C_OFF=$'\033[0m'
else
    C_GREEN=""; C_RED=""; C_BOLD=""; C_OFF=""
fi

scripts=()
for s in "$HERE"/run_*.sh; do
    [ "$(basename "$s")" = "run_all.sh" ] && continue
    scripts+=("$s")
done

declare -a names results
overall=0

for s in "${scripts[@]}"; do
    name="$(basename "$s")"
    printf '\n%s==== %s ====%s\n' "$C_BOLD" "$name" "$C_OFF"
    code=0
    bash "$s" || code=$?
    names+=("$name")
    if [ "$code" -eq 0 ]; then
        results+=("${C_GREEN}ok${C_OFF}")
    else
        results+=("${C_RED}FAIL($code)${C_OFF}")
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

exit "$overall"
