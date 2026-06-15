#!/usr/bin/env bash
# Integration test: fieldscan finds candidate scalar fields across a corpus.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

require_tool_or_skip fieldscan
FS="$(tool_cmd fieldscan)"

setup_workdir
FMT1="$WORKDIR/fmt1"; ODD="$WORKDIR/odd"
gen make_fmt1_corpus.py "$FMT1" >/dev/null
gen make_odd_corpus.py "$ODD" >/dev/null

# --- FMT1 corpus: u16 count, u32 file_size, u32 timestamp ------------------- #
json="$WORKDIR/fmt1.json"; csv="$WORKDIR/fmt1.csv"
$FS "$FMT1"/good_*.bin --manifest "$FMT1/manifest.csv" \
    --expect record_count=record_count \
    --no-text --json "$json" --csv "$csv"

assert_json_valid "$json" "fieldscan emits parseable JSON"
assert_file_nonempty "$csv" "fieldscan emits a CSV"

# record_count is a u16 (width 2) at offset 4 -- a non-u32 field that must not
# be missed -- and it matches the manifest across all files.
assert_eq "$(json_check "$json" 'any(c["offset"]==4 and c["width"]==2 and c["endian"]=="le" and c["candidate_type"]=="expected:record_count" for c in d)')" 1 \
    "u16 record_count detected at offset 0x04 (non-u32 field)"

# file_size is auto-detected where a u32 equals each file's length.
assert_eq "$(json_check "$json" 'any(c["offset"]==12 and c["candidate_type"]=="file_size" for c in d)')" 1 \
    "u32 file_size auto-detected at offset 0x0c"

# noisy holds a plausible Unix timestamp at offset 8.
assert_eq "$(json_check "$json" 'any(c["offset"]==8 and c["candidate_type"]=="unix_time" for c in d)')" 1 \
    "timestamp-like field detected at offset 0x08"

# CSV header matches the tool's declared field list.
head -n1 "$csv" > "$WORKDIR/fmt1.head"
assert_contains "$WORKDIR/fmt1.head" "candidate_type" "CSV header has candidate_type column"

# --- Odd corpus: big-endian u16 after a 3-byte magic ------------------------ #
ojson="$WORKDIR/odd.json"
$FS "$ODD"/odd_*.bin --manifest "$ODD/manifest.csv" \
    --expect count=count --no-text --json "$ojson"
assert_eq "$(json_check "$ojson" 'any(c["offset"]==4 and c["width"]==2 and c["endian"]=="be" and c["candidate_type"]=="expected:count" for c in d)')" 1 \
    "big-endian u16 count detected at non-4-byte-magic offset 0x04"

finish
