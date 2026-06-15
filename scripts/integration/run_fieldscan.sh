#!/usr/bin/env bash
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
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

# A u8 field is surfaced too -- version is a width-1 scalar at offset 0x10, so
# scanning is not biased toward wide (u32) fields.
assert_eq "$(json_check "$json" 'any(c["offset"]==16 and c["width"]==1 for c in d)')" 1 \
    "u8 field detected at offset 0x10 (width-1 candidate)"

# CSV header matches the tool's declared field list.
head -n1 "$csv" > "$WORKDIR/fmt1.head"
assert_contains "$WORKDIR/fmt1.head" "candidate_type" "CSV header has candidate_type column"
assert_eq "$(csv_check "$csv" 'any(r["offset"]=="0x0004" and r["width"]=="2" and r["endian"]=="le" and r["candidate_type"]=="expected:record_count" and r["matches"]=="4" for r in rows)')" 1 \
    "CSV rows include the expected u16 record_count candidate"

text="$WORKDIR/fmt1.txt"
$FS "$FMT1"/good_*.bin --manifest "$FMT1/manifest.csv" \
    --expect record_count=record_count --top 5 > "$text"
assert_contains "$text" "offset" "text output includes a candidate table header"
assert_contains "$text" "expected:record_count" "text output includes expected record_count candidates"

# Windowing and width/endian filters should constrain the emitted candidates
# while still finding the intended u16 record_count field.
window="$WORKDIR/fmt1_window.json"
$FS "$FMT1"/good_*.bin --manifest "$FMT1/manifest.csv" \
    --expect record_count=record_count --widths 2 --endian le \
    --signedness unsigned --offset-start 4 --offset-end 6 \
    --no-text --json "$window"
assert_eq "$(json_check "$window" 'd and all(4 <= c["offset"] < 6 and c["width"]==2 and c["endian"]=="le" for c in d)')" 1 \
    "fieldscan offset window and filters constrain emitted candidates"
assert_eq "$(json_check "$window" 'any(c["offset"]==4 and c["candidate_type"]=="expected:record_count" for c in d)')" 1 \
    "filtered fieldscan still finds u16 record_count"

# --- Odd corpus: big-endian u16 after a 3-byte magic ------------------------ #
ojson="$WORKDIR/odd.json"
$FS "$ODD"/odd_*.bin --manifest "$ODD/manifest.csv" \
    --expect count=count --no-text --json "$ojson"
assert_eq "$(json_check "$ojson" 'any(c["offset"]==4 and c["width"]==2 and c["endian"]=="be" and c["candidate_type"]=="expected:count" for c in d)')" 1 \
    "big-endian u16 count detected at non-4-byte-magic offset 0x04"

# noisy is a u32 sitting at the UNALIGNED offset 0x07; finding it proves the
# scan does not silently assume 4-byte alignment.
assert_eq "$(json_check "$ojson" 'any(c["offset"]==7 and c["width"]==4 and c["endian"]=="le" for c in d)')" 1 \
    "u32 detected at unaligned offset 0x07 (no 4-byte-alignment assumption)"

ofilter="$WORKDIR/odd_filter.json"
$FS "$ODD"/odd_*.bin --manifest "$ODD/manifest.csv" \
    --expect count=count --widths 2 --endian be --signedness unsigned \
    --offset-start 4 --offset-end 6 --no-text --json "$ofilter"
assert_eq "$(json_check "$ofilter" 'd and all(c["width"]==2 and c["endian"]=="be" for c in d) and any(c["offset"]==4 and c["candidate_type"]=="expected:count" for c in d)')" 1 \
    "fieldscan filters isolate odd-corpus big-endian u16 count"

finish
