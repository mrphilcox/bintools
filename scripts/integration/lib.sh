#!/usr/bin/env bash
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
# Shared helpers for the bintools integration scripts.
#
# Source this from a script that has already set `set -euo pipefail`:
#
#     source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
#
# It provides repo/tool discovery, temp-dir management, and small PASS/FAIL
# assertion helpers. Keep it simple.

# --------------------------------------------------------------------------- #
# Repo discovery + import path

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
if command -v git >/dev/null 2>&1; then
    _git_root="$(git -C "$REPO_ROOT" rev-parse --show-toplevel 2>/dev/null || true)"
    [ -n "$_git_root" ] && REPO_ROOT="$_git_root"
fi
export REPO_ROOT
# Let `python3 -m bintools.<tool>` work from a plain checkout.
export PYTHONPATH="$REPO_ROOT/src${PYTHONPATH:+:$PYTHONPATH}"

GENERATORS="$REPO_ROOT/tests/integration/generators"

# --------------------------------------------------------------------------- #
# Pretty output + counters

if [ -t 1 ]; then
    _C_GREEN=$'\033[32m'; _C_RED=$'\033[31m'; _C_DIM=$'\033[2m'; _C_OFF=$'\033[0m'
else
    _C_GREEN=""; _C_RED=""; _C_DIM=""; _C_OFF=""
fi

PASS_COUNT=0
FAIL_COUNT=0

info() { printf '%s\n' "${_C_DIM}-- $*${_C_OFF}"; }

pass() {
    PASS_COUNT=$((PASS_COUNT + 1))
    printf '%s\n' "${_C_GREEN}PASS${_C_OFF} $*"
}

fail() {
    FAIL_COUNT=$((FAIL_COUNT + 1))
    printf '%s\n' "${_C_RED}FAIL${_C_OFF} $*" >&2
}

# Print the per-script summary and exit nonzero if anything failed.
finish() {
    printf '%s\n' "${_C_DIM}---------------------------------------------${_C_OFF}"
    printf '%d passed, %d failed\n' "$PASS_COUNT" "$FAIL_COUNT"
    [ "$FAIL_COUNT" -eq 0 ]
}

# --------------------------------------------------------------------------- #
# Tool discovery: prefer an installed console script, fall back to the module.

# Echo a runnable command for a tool, or nothing if it cannot be resolved.
tool_cmd() {
    local name="$1"
    if command -v "$name" >/dev/null 2>&1; then
        printf '%s' "$name"
    elif python3 -c "import importlib.util,sys; sys.exit(0 if importlib.util.find_spec('bintools.$name') else 1)" 2>/dev/null; then
        printf 'python3 -m bintools.%s' "$name"
    fi
}

have_tool() {
    [ -n "$(tool_cmd "$1")" ]
}

# Print a clean SKIP message and exit if the tool is unavailable.
#
# A standalone run exits 0 (a missing tool is not a failure). Under run_all.sh
# the orchestrator exports INTEG_SKIP_CODE so the skip can be told apart from a
# real pass in the summary; we honor it here.
require_tool_or_skip() {
    local name="$1"
    if ! have_tool "$name"; then
        echo "SKIP: $name is not installed"
        exit "${INTEG_SKIP_CODE:-0}"
    fi
}

# --------------------------------------------------------------------------- #
# Work directory: a fresh temp dir. It is removed on a clean pass, but kept --
# with its path printed -- when KEEP_WORK=1 or when any assertion failed, so a
# failure always leaves its corpus behind to inspect.

setup_workdir() {
    WORKDIR="$(mktemp -d)"
    export WORKDIR
    if [ "${KEEP_WORK:-0}" = "1" ]; then
        info "KEEP_WORK=1: keeping work dir $WORKDIR"
    fi
    trap _cleanup_workdir EXIT
}

_cleanup_workdir() {
    [ -n "${WORKDIR:-}" ] || return 0
    if [ "${KEEP_WORK:-0}" = "1" ]; then
        return 0   # already announced at setup; leave it in place
    fi
    if [ "${FAIL_COUNT:-0}" -gt 0 ]; then
        printf '%s\n' "${_C_RED}-- work dir retained for debugging: $WORKDIR${_C_OFF}" >&2
        return 0
    fi
    rm -rf "$WORKDIR"
}

# --------------------------------------------------------------------------- #
# Assertions

assert_eq() {  # assert_eq <actual> <expected> <description>
    if [ "$1" = "$2" ]; then
        pass "$3"
    else
        fail "$3 (got '$1', expected '$2')"
    fi
}

assert_file_nonempty() {  # assert_file_nonempty <path> <description>
    if [ -s "$1" ]; then
        pass "$2"
    else
        fail "$2 (missing or empty: $1)"
    fi
}

assert_file_hex() {  # assert_file_hex <path> <expected-hex> <description>
    local actual
    actual="$(python3 - "$1" <<'PY'
import sys
from pathlib import Path
print(Path(sys.argv[1]).read_bytes().hex())
PY
)"
    assert_eq "$actual" "$2" "$3"
}

assert_json_valid() {  # assert_json_valid <path> <description>
    if python3 -c "import json,sys; json.load(open(sys.argv[1]))" "$1" 2>/dev/null; then
        pass "$2"
    else
        fail "$2 (invalid JSON: $1)"
    fi
}

# Validate a layout-overlay-v1 document with the package validator. With a
# binary it runs the file-aware checks too. Passes when the overlay is loadable
# (no error-severity diagnostics).
assert_overlay_valid() {  # assert_overlay_valid <overlay> [<binary>] <description>
    local overlay="$1" binary="" desc
    if [ "$#" -ge 3 ]; then binary="$2"; desc="$3"; else desc="$2"; fi
    if python3 - "$overlay" "$binary" <<'PY' 2>/dev/null
import json, sys
from bintools.layout_overlay_v1 import validate
doc = json.load(open(sys.argv[1]))
data = open(sys.argv[2], "rb").read() if sys.argv[2] else None
sys.exit(0 if validate(doc, data).ok else 1)
PY
    then
        pass "$desc"
    else
        fail "$desc (overlay failed validation: $overlay)"
    fi
}

assert_contains() {  # assert_contains <file> <substring> <description>
    if grep -qF -- "$2" "$1" 2>/dev/null; then
        pass "$3"
    else
        fail "$3 (substring '$2' not found in $1)"
    fi
}

# Assert a CSV file's header row contains a named column.
assert_csv_has_column() {  # assert_csv_has_column <path> <column> <description>
    local present
    present="$(python3 - "$1" "$2" <<'PY'
import csv
import sys
with open(sys.argv[1], newline="") as f:
    cols = next(csv.reader(f), [])
print("1" if sys.argv[2] in cols else "0")
PY
)"
    assert_eq "$present" 1 "$3"
}

# Run a command and assert its exit code. Usage:
#     assert_exit <expected_code> <description> -- cmd args...
assert_exit() {
    local expected="$1" desc="$2"
    shift 2
    [ "$1" = "--" ] && shift
    local code=0
    "$@" >/dev/null 2>&1 || code=$?
    assert_eq "$code" "$expected" "$desc"
}

# Evaluate a Python expression against a parsed JSON document. `d` is the
# decoded object. Prints the truthiness result ("1"/"0"); use with assert_eq.
#     assert_eq "$(json_check r.json 'd["summary"]["ok"] == 1')" 1 "..."
json_check() {  # json_check <path> <python-bool-expr>
    python3 - "$1" "$2" <<'PY'
import json
import sys
d = json.load(open(sys.argv[1]))
print("1" if eval(sys.argv[2]) else "0")
PY
}

csv_check() {  # csv_check <path> <python-bool-expr>
    python3 - "$1" "$2" <<'PY'
import csv
import sys
with open(sys.argv[1], newline="") as f:
    rows = list(csv.DictReader(f))
print("1" if eval(sys.argv[2]) else "0")
PY
}

# Run a fixture generator from tests/integration/generators.
gen() {  # gen <script-name> <args...>
    python3 "$GENERATORS/$1" "${@:2}"
}
