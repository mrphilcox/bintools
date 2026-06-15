#!/usr/bin/env bash
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
# Workflow: make_csv_vowels.py -- split UTF-8 text on vowels into a CSV table.
#
# Demonstrates that the consonant fragments left after splitting survive
# verbatim in the output (payloadscan), while the output is still well-formed
# CSV. CSV is plain text: there is no magic, no header row, and no fixed-width
# fields to infer here.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

require_tool_or_skip payloadscan
PS="$(tool_cmd payloadscan)"

setup_workdir
IN="$WORKDIR/in.txt"
CSV="$WORKDIR/out.csv"

# Deterministic input. Splitting on vowels [aeiou] keeps the consonant-only
# tokens intact, so they remain as verbatim CSV cells.
printf 'BCDFG and XYZWVT rhythms' > "$IN"

run_generator make_csv_vowels.py "$CSV" "$IN"
assert_file_nonempty "$CSV" "generator wrote a non-empty CSV"

explain "The CSV is well-formed: csv.reader parses it back into rows/columns."
info "$(sed -n '1p' "$CSV")"
parsed="$(python3 - "$CSV" <<'PY'
import csv, sys
rows = list(csv.reader(open(sys.argv[1], newline="")))
# "BCDFG and XYZWVT rhythms" splits on the single vowel 'a' -> two cells, one row.
print("1" if len(rows) == 1 and len(rows[0]) == 2 else "0")
PY
)"
assert_eq "$parsed" 1 "output parses as one CSV row of two cells"

explain "A vowel-free token is copied through unchanged (no encoding, no magic)."
assert_contains "$CSV" "XYZWVT" "vowel-free token survives verbatim in the CSV"

explain "payloadscan confirms a consonant fragment from the input appears verbatim"
explain "in the CSV -- the transform removed vowels but copied the rest."
JS="$WORKDIR/payloadscan.json"
$PS --pair "$IN:$CSV" --json "$JS" >/dev/null
assert_json_valid "$JS" "payloadscan emits parseable JSON"
assert_eq "$(json_check "$JS" 'd["pairs"][0]["flags"]["has_raw_match"] is True')" 1 \
    "payloadscan finds a verbatim run from the input in the CSV"

# Intentionally NOT inferred: the full input is NOT copied (vowels are dropped),
# and CSV has no magic/length/checksum fields to look for.

finish
