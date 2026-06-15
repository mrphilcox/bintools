#!/usr/bin/env bash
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
assert_eq "$(json_check "$raw" '"raw_payload_at_fixed_offset" in {c["candidate_type"] for c in d["aggregate"]["candidates"]}')" 1 \
    "raw payload match found"

# 2. Long input kept only as a 255-byte prefix -> truncation candidate.
trunc="$WORKDIR/trunc.json"
run_pair trunc 4 "$trunc"
assert_eq "$(json_check "$trunc" '"input_prefix_truncated" in {c["candidate_type"] for c in d["aggregate"]["candidates"]}')" 1 \
    "prefix truncation candidate found"

# 3. Split tokens with the delimiter omitted in the output.
split="$WORKDIR/split.json"
run_pair split 4 "$split"
assert_eq "$(json_check "$split" 'bool({"delimiter_omitted","input_split_by_delimiter"} & {c["candidate_type"] for c in d["aggregate"]["candidates"]})')" 1 \
    "split-payload / omitted-delimiter evidence found"

# 4. Binary payload with NUL and high bytes copied verbatim.
binj="$WORKDIR/bin.json"
run_pair bin 3 "$binj"
assert_eq "$(json_check "$binj" 'any(m["encoding"]=="raw" and m["length"]>=3 for m in d["pairs"][0]["matches"])')" 1 \
    "binary payload with NUL/high bytes matched"

finish
