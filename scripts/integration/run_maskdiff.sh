#!/usr/bin/env bash
# Integration test: maskdiff compares files while ignoring masked byte ranges.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

require_tool_or_skip maskdiff
MD="$(tool_cmd maskdiff)"

setup_workdir
FMT1="$WORKDIR/fmt1"
gen make_fmt1_corpus.py "$FMT1" >/dev/null
A="$FMT1/mask_a.bin"; B="$FMT1/mask_b.bin"; C="$FMT1/mask_c.bin"

# maskdiff reports facts and exits 0; validate the JSON, not the exit code.

# a vs b differ ONLY in the noisy field at 0x08:+4.
nomask="$WORKDIR/nomask.json"
$MD "$A" "$B" --no-text --json "$nomask"
assert_eq "$(json_check "$nomask" 'd["comparisons"][0]["equal_after_mask"] is False')" 1 \
    "a vs b differ without a mask"

masked="$WORKDIR/masked.json"; maskedcsv="$WORKDIR/masked.csv"
$MD "$A" "$B" --mask 0x08:+4 --no-text --json "$masked" --csv "$maskedcsv"
assert_json_valid "$masked" "maskdiff emits parseable JSON"
assert_file_nonempty "$maskedcsv" "maskdiff emits a CSV"
assert_eq "$(json_check "$masked" 'd["comparisons"][0]["equal_after_mask"] is True')" 1 \
    "a vs b equal once the noisy field is masked"

# a vs c differ in the payload (outside the noisy mask) -> still not equal.
outside="$WORKDIR/outside.json"
$MD "$A" "$C" --mask 0x08:+4 --no-text --json "$outside"
assert_eq "$(json_check "$outside" 'd["comparisons"][0]["equal_after_mask"] is False')" 1 \
    "difference outside the mask remains visible"

# Mask-file input with a label.
maskfile="$WORKDIR/masks.txt"
printf '0x08:0x0c noisy\n' > "$maskfile"
mf="$WORKDIR/maskfile.json"
$MD "$A" "$B" --mask-file "$maskfile" --no-text --json "$mf"
assert_eq "$(json_check "$mf" 'd["comparisons"][0]["equal_after_mask"] is True and d["masks"][0]["label"]=="noisy"')" 1 \
    "mask-file range + label applied"

# Range-syntax variants all parse and cover the noisy field equivalently.
for spec in "0x08:+4" "8:12"; do
    rj="$WORKDIR/range.json"
    $MD "$A" "$B" --mask "$spec" --no-text --json "$rj"
    assert_eq "$(json_check "$rj" 'd["comparisons"][0]["equal_after_mask"] is True')" 1 \
        "range syntax '$spec' masks the noisy field"
done
# Single-byte offset masks just one byte -> not enough to equalize a vs b.
single="$WORKDIR/single.json"
$MD "$A" "$B" --mask 0x08 --no-text --json "$single"
assert_eq "$(json_check "$single" 'd["masks"][0]["end"]-d["masks"][0]["start"]==1')" 1 \
    "single-byte offset syntax masks exactly one byte"

finish
