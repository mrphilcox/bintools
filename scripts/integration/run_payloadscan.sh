#!/usr/bin/env bash
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
# Integration test: payloadscan locates input bytes inside output artifacts.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

require_tool_or_skip payloadscan
PS="$(tool_cmd payloadscan)"

setup_workdir
P="$WORKDIR/pairs"
gen make_payload_pairs.py "$P" >/dev/null

# Each scenario uses its own --min-run, so run them separately.
run_pair() {  # run_pair <name> <min-run> <out.json>
    $PS --min-run "$2" --no-text --json "$3" \
        --pair "$P/${1}_in.bin:$P/${1}_out.bin"
}

# 1. Raw payload embedded verbatim at a fixed offset.
raw="$WORKDIR/raw.json"; rawcsv="$WORKDIR/raw.csv"
$PS --no-text --json "$raw" --csv "$rawcsv" \
    --pair "$P/raw_in.bin:$P/raw_out.bin"
assert_json_valid "$raw" "payloadscan emits parseable JSON"
assert_file_nonempty "$rawcsv" "payloadscan emits a CSV"
assert_csv_has_column "$rawcsv" "pair_id" "CSV has a pair_id column"
assert_csv_has_column "$rawcsv" "encoding" "CSV has an encoding column"
assert_csv_has_column "$rawcsv" "output_offset" "CSV has an output_offset column"
assert_eq "$(csv_check "$rawcsv" 'any(r["pair_id"]=="raw_in" and r["encoding"]=="raw" and r["output_offset"]=="0x0004" and r["length"]=="12" for r in rows)')" 1 \
    "CSV row records the raw payload offset and length"
assert_eq "$(json_check "$raw" '"raw_payload_at_fixed_offset" in {c["candidate_type"] for c in d["aggregate"]["candidates"]}')" 1 \
    "raw payload match found"
# The whole 12-byte input lands at a nonzero offset, just past the 4-byte HEAD.
assert_eq "$(json_check "$raw" 'any(m["encoding"]=="raw" and int(m["output_offset"],16)==4 and m["length"]==12 for m in d["pairs"][0]["matches"])')" 1 \
    "raw payload located at nonzero output offset 0x04"

# 2. Long input kept only as a 255-byte prefix -> truncation candidate.
trunc="$WORKDIR/trunc.json"
run_pair trunc 4 "$trunc"
assert_eq "$(json_check "$trunc" '"input_prefix_truncated" in {c["candidate_type"] for c in d["aggregate"]["candidates"]}')" 1 \
    "prefix truncation candidate found"
# The repeated-byte input ("A" * 300) must not explode into many raw matches;
# overlapping runs collapse to a small, deduplicated set.
assert_eq "$(json_check "$trunc" 'sum(1 for m in d["pairs"][0]["matches"] if m["encoding"]=="raw") <= 4')" 1 \
    "repeated-byte input yields a deduplicated, bounded match count"

# 3. Split tokens with the delimiter omitted in the output.
split="$WORKDIR/split.json"
run_pair split 4 "$split"
assert_eq "$(json_check "$split" 'bool({"delimiter_omitted","input_split_by_delimiter"} & {c["candidate_type"] for c in d["aggregate"]["candidates"]})')" 1 \
    "split-payload / omitted-delimiter evidence found"

# 4. Binary payload with NUL and high bytes copied verbatim after a 2-byte
# (non-4-byte) header -> match starts at output offset 0x02.
binj="$WORKDIR/bin.json"
run_pair bin 3 "$binj"
assert_eq "$(json_check "$binj" 'any(m["encoding"]=="raw" and m["length"]>=3 and int(m["output_offset"],16)==2 for m in d["pairs"][0]["matches"])')" 1 \
    "binary payload with NUL/high bytes matched after a non-4-byte header"

# 5. Encoded payloads exercise non-raw scanners through the real CLI.
hexj="$WORKDIR/hex.json"
$PS --no-scan-raw --no-text --json "$hexj" \
    --pair "$P/hex_in.bin:$P/hex_out.bin"
assert_eq "$(json_check "$hexj" '"hex-lower" in {m["encoding"] for m in d["pairs"][0]["matches"]} and "hex_encoded_payload" in {c["candidate_type"] for c in d["aggregate"]["candidates"]}')" 1 \
    "lowercase hex-encoded payload detected"

b64j="$WORKDIR/b64.json"
$PS --no-scan-raw --no-text --json "$b64j" \
    --pair "$P/b64_in.bin:$P/b64_out.bin"
assert_eq "$(json_check "$b64j" '"base64" in {m["encoding"] for m in d["pairs"][0]["matches"]} and "base64_encoded_payload" in {c["candidate_type"] for c in d["aggregate"]["candidates"]}')" 1 \
    "base64-encoded payload detected"

# 6. Repeated and missing payload evidence should be surfaced as candidates.
repeatj="$WORKDIR/repeat.json"
run_pair repeat 4 "$repeatj"
assert_eq "$(json_check "$repeatj" 'sum(1 for m in d["pairs"][0]["matches"] if m["encoding"]=="raw") == 2 and "payload_repeated" in {c["candidate_type"] for c in d["aggregate"]["candidates"]}')" 1 \
    "repeated payload candidate found"

nomatchj="$WORKDIR/nomatch.json"
run_pair nomatch 4 "$nomatchj"
assert_eq "$(json_check "$nomatchj" 'd["pairs"][0]["matches"] == [] and "no_payload_found" in {c["candidate_type"] for c in d["aggregate"]["candidates"]}')" 1 \
    "no-match pair reports no_payload_found"

empty_in="$WORKDIR/empty_in.bin"; empty_out="$WORKDIR/empty_out.bin"
: > "$empty_in"; : > "$empty_out"
emptyj="$WORKDIR/empty.json"
$PS --no-text --json "$emptyj" --pair "$empty_in:$empty_out"
assert_eq "$(json_check "$emptyj" 'd["pairs"][0]["input_size"] == 0 and d["pairs"][0]["output_size"] == 0 and d["pairs"][0]["matches"] == []')" 1 \
    "empty input/output pair is reported cleanly"

# 7. Manifest and custom-column modes resolve relative paths end-to-end.
manifestj="$WORKDIR/manifest.json"
$PS --min-run 3 --no-text --json "$manifestj" --manifest "$P/manifest.csv"
assert_eq "$(json_check "$manifestj" 'd["aggregate"]["total_pairs"] == 8 and len(d["pairs"]) == 8')" 1 \
    "manifest mode loads every generated payload pair"

customj="$WORKDIR/custom_manifest.json"
$PS --min-run 3 --no-text --json "$customj" --manifest "$P/custom_manifest.csv" \
    --input-column src --output-column dst
assert_eq "$(json_check "$customj" 'd["aggregate"]["total_pairs"] == 8 and {p["pair_id"] for p in d["pairs"]} >= {"raw_in", "nomatch_in"}')" 1 \
    "custom manifest columns load relative payload pairs"

finish
