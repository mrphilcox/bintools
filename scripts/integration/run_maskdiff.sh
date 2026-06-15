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

# Baseline mode compares each sample against a reference and preserves both
# masked-equal and unmasked-different outcomes.
baseline="$WORKDIR/baseline.json"
$MD --baseline "$A" "$B" "$C" --mask 0x08:+4 --no-text --json "$baseline"
assert_eq "$(json_check "$baseline" 'len(d["comparisons"]) == 2 and d["comparisons"][0]["equal_after_mask"] is True and d["comparisons"][1]["equal_after_mask"] is False')" 1 \
    "baseline mode compares every file against the reference"

# Pairwise mode should expand three files into all three pair comparisons.
pairwise="$WORKDIR/pairwise.json"
$MD --pairwise "$A" "$B" "$C" --mask 0x08:+4 --no-text --json "$pairwise"
assert_eq "$(json_check "$pairwise" 'len(d["comparisons"]) == 3')" 1 \
    "pairwise mode compares all three file pairs"

# Normalize mode is a distinct CLI mode and should be reflected in JSON output.
normalize="$WORKDIR/normalize.json"
$MD "$A" "$B" --mask 0x08:+4 --mode normalize --no-text --json "$normalize"
assert_eq "$(json_check "$normalize" 'd["mode"] == "normalize" and d["comparisons"][0]["equal_after_mask"] is True')" 1 \
    "normalize mode is recorded and honors masks"

# Extra tail bytes are visible unless the tail range is explicitly masked.
tail="$WORKDIR/tail.bin"
python3 - "$A" "$tail" <<'PY'
import sys
from pathlib import Path
Path(sys.argv[2]).write_bytes(Path(sys.argv[1]).read_bytes() + b"ZZ")
PY
tail_start="$(python3 - "$A" <<'PY'
import sys
from pathlib import Path
print(len(Path(sys.argv[1]).read_bytes()))
PY
)"
tail_unmasked="$WORKDIR/tail_unmasked.json"
$MD "$A" "$tail" --no-text --json "$tail_unmasked"
assert_eq "$(json_check "$tail_unmasked" 'd["comparisons"][0]["equal_after_mask"] is False and d["comparisons"][0]["size_difference"] == 2')" 1 \
    "unmasked tail bytes remain visible"

tail_masked="$WORKDIR/tail_masked.json"
$MD "$A" "$tail" --mask "$tail_start:+2" --no-text --json "$tail_masked"
assert_eq "$(json_check "$tail_masked" 'd["comparisons"][0]["equal_after_mask"] is True and d["comparisons"][0]["masked_diff_count"] == 2')" 1 \
    "tail bytes can be ignored only when explicitly masked"

finish
