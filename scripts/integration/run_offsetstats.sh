#!/usr/bin/env bash
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
# Integration test: offsetstats computes per-offset/per-range corpus statistics.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

require_tool_or_skip offsetstats
OS="$(tool_cmd offsetstats)"

setup_workdir
FMT1="$WORKDIR/fmt1"; ODD="$WORKDIR/odd"
gen make_fmt1_corpus.py "$FMT1" >/dev/null
gen make_odd_corpus.py "$ODD" >/dev/null

# --- Handcrafted same-layout FMT1 files ------------------------------------- #
json="$WORKDIR/fmt1.json"; csv="$WORKDIR/fmt1.csv"
$OS "$FMT1"/good_*.bin --ranges --no-text --json "$json" --csv "$csv"
assert_json_valid "$json" "offsetstats emits parseable JSON"
assert_file_nonempty "$csv" "offsetstats emits a CSV"
assert_csv_has_column "$csv" "offset_hex" "offsetstats CSV has offset_hex column"
assert_csv_has_column "$csv" "classification" "offsetstats CSV has classification column"
assert_eq "$(csv_check "$csv" 'any(r["offset_hex"]=="0x0011" and r["classification"]=="stable_zero" and r["zero_ratio"]=="1.0" for r in rows)')" 1 \
    "offsetstats CSV records stable-zero reserved byte"
assert_eq "$(csv_check "$csv" 'any(r["offset_hex"]=="0x0000" and r["most_common_value_hex"]=="0x46" and r["classification"]=="stable" for r in rows)')" 1 \
    "offsetstats CSV records stable printable magic byte"

# Look an offset up by its numeric position in the offsets list.
at='lambda n: next(o for o in d["offsets"] if o["offset"]==n)'
assert_eq "$(json_check "$json" "($at)(0)[\"classification\"]==\"stable\" and ($at)(0)[\"printable_ratio\"]==1.0")" 1 \
    "magic byte 0x00 is stable + printable"
assert_eq "$(json_check "$json" "($at)(17)[\"classification\"]==\"stable_zero\"")" 1 \
    "reserved byte 0x11 is stable zero"
assert_eq "$(json_check "$json" "($at)(21)[\"printable_ratio\"]==1.0 and ($at)(21)[\"unique_count\"]>1")" 1 \
    "payload byte 0x15 is printable and varies"
assert_eq "$(json_check "$json" "($at)(4)[\"unique_count\"]>1")" 1 \
    "record_count byte 0x04 varies"
assert_eq "$(json_check "$json" 'd["summary"]["file_count"]==4')" 1 \
    "summary reports 4 files"

# Range summary collapses the magic into one stable_printable span "FMT1".
assert_eq "$(json_check "$json" 'any(r["start"]==0 and r["classification"]=="stable_printable" and r["stable_preview_ascii"]=="FMT1" for r in d["ranges"])')" 1 \
    "range summary previews the FMT1 magic"

# Offset windowing should constrain both summary metadata and emitted rows.
window="$WORKDIR/window.json"
$OS "$FMT1"/good_*.bin --offset-start 4 --offset-end 8 \
    --no-text --json "$window"
assert_eq "$(json_check "$window" '[o["offset"] for o in d["offsets"]] == [4, 5, 6, 7] and d["summary"]["offset_start"] == 4 and d["summary"]["offset_end"] == 8')" 1 \
    "offsetstats offset window limits reported offsets"

# Non-default range grouping should survive the end-to-end CLI path.
print_ranges="$WORKDIR/print_ranges.json"
$OS "$FMT1"/good_*.bin --ranges --range-key printable --min-range-len 2 \
    --no-text --json "$print_ranges"
assert_eq "$(json_check "$print_ranges" 'd["ranges"] and all(r["length"] >= 2 for r in d["ranges"]) and len(d["ranges"]) < len(d["offsets"])')" 1 \
    "offsetstats range-key/min-range options shape range output"

# --- Odd-shaped corpus: 3-byte magic, no 4-byte assumptions ----------------- #
# offsetstats works purely per offset, so a non-4-byte header is fine: the
# "ODD" magic shows up as a stable, printable run starting at offset 0.
ojson="$WORKDIR/odd.json"
$OS "$ODD"/odd_*.bin --ranges --no-text --json "$ojson"
oat='lambda n: next(o for o in d["offsets"] if o["offset"]==n)'
assert_eq "$(json_check "$ojson" "($oat)(0)[\"classification\"]==\"stable\" and ($oat)(0)[\"printable_ratio\"]==1.0")" 1 \
    "odd-corpus magic byte 0x00 is stable + printable (non-4-byte header)"
assert_eq "$(json_check "$ojson" 'any(r["start"]==0 and "ODD" in r["stable_preview_ascii"] for r in d["ranges"])')" 1 \
    "odd-corpus range summary previews the 3-byte ODD magic"

# --- genbytes corpora (skipped cleanly if genbytes is absent) --------------- #
if have_tool genbytes; then
    GB="$(tool_cmd genbytes)"

    # Same-size varied-content corpus: every file is 64 bytes -> 64 offsets.
    $GB --out-dir "$WORKDIR/corpus2" --lengths 64 \
        --pattern zeros,fill,increment,ascii,random --seeds 1,2 >/dev/null
    c2="$WORKDIR/c2.json"
    $OS "$WORKDIR/corpus2/inputs"/*.bin --mode common --no-text --json "$c2"
    assert_eq "$(json_check "$c2" 'len(d["offsets"])==64')" 1 \
        "common mode over 64-byte corpus yields 64 offsets"

    # Variable-length corpus exercised in union mode.
    $GB --out-dir "$WORKDIR/corpus1" --lengths 0,1,4,5,15,16,17,31,32,33 \
        --pattern zeros,increment,ascii,random --seeds 0 >/dev/null
    c1="$WORKDIR/c1.json"
    $OS "$WORKDIR/corpus1/inputs"/*.bin --mode union --no-text --json "$c1"
    assert_eq "$(json_check "$c1" 'd["summary"]["mode"]=="union" and len(d["offsets"])>0')" 1 \
        "union mode over a variable-length corpus reports offsets"
    # The random pattern guarantees at least one genuinely variable offset.
    assert_eq "$(json_check "$c1" 'any(o["classification"]=="high_variance" for o in d["offsets"])')" 1 \
        "high-entropy payload bytes classified high_variance"
else
    info "genbytes unavailable; skipping generated-corpus cases"
fi

finish
