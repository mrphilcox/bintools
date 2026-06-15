#!/usr/bin/env bash
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
# Workflow: make_rle.py -- run-length-encode the input with an RLE1 header.
#
# Record layout (a property of THIS generator): "RLE1" magic, u32 original_length,
# u32 run_count, then run_count (count:u8, value:u8) pairs. Demonstrates:
#   - the payload is TRANSFORMED, not copied: highly repetitive input shrinks to
#     a few runs (output much smaller than input),
#   - layoutcheck modeling the repeated run records and rejecting a bad layout,
#   - fieldscan exact-matching original_length to the (uncompressed) input size,
#   - exporting and validating a layout-overlay-v1 document.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$HERE/../lib.sh"

require_tool_or_skip layoutcheck
require_tool_or_skip fieldscan
LC="$(tool_cmd layoutcheck)"
FS="$(tool_cmd fieldscan)"

setup_workdir

# Highly repetitive input: 200 'A' then 40 'B' -> two runs.
IN="$WORKDIR/in.bin"
python3 -c "import sys;sys.stdout.buffer.write(b'A'*200 + b'B'*40)" > "$IN"
run_generator make_rle.py "$WORKDIR/rle.bin" "$IN"
assert_file_nonempty "$WORKDIR/rle.bin" "generator wrote an RLE record"

explain "RLE TRANSFORMS the payload: 240 repetitive bytes shrink to two runs."
in_size="$(wc -c < "$IN")"
out_size="$(wc -c < "$WORKDIR/rle.bin")"
info "input $in_size bytes -> output $out_size bytes"
assert_eq "$(python3 -c "print('1' if $out_size < $in_size else '0')")" 1 \
    "compressed output is smaller than the uncompressed input"

explain "layoutcheck models the header plus the repeated (count,value) runs."
LCJ="$WORKDIR/good.json"
assert_exit 0 "known-good layout validates" -- \
    $LC --layout "$HERE/layout.json" "$WORKDIR/rle.bin" --no-text --json "$LCJ"
assert_eq "$(json_check "$LCJ" 'd["files"][0]["ok"] is True and d["files"][0]["records_parsed"] == 2')" 1 \
    "exactly two runs are parsed and the record ends at EOF"

explain "A known-bad layout (wrong magic) is rejected -- layoutcheck exits 1."
assert_exit 1 "known-bad layout (wrong magic) fails" -- \
    $LC --layout "$HERE/layout-bad.json" "$WORKDIR/rle.bin" --no-text

explain "fieldscan: original_length (offset 4) matches the UNCOMPRESSED input"
explain "size, not the file size -- evidence of a stored original-length field."
python3 - "$WORKDIR" "$EXAMPLE_GENERATORS" <<'PY'
import csv, subprocess, sys
from pathlib import Path
work, gens = Path(sys.argv[1]), Path(sys.argv[2])
rows = []
for n in (50, 120, 240):
    out = work / f"rle_{n}.bin"
    subprocess.run([sys.executable, str(gens / "make_rle.py"), str(out)],
                   input=b"Z" * n, check=True)
    rows.append({"output_path": f"rle_{n}.bin", "orig_len": str(n)})
with (work / "manifest.csv").open("w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=["output_path", "orig_len"], lineterminator="\n")
    w.writeheader(); w.writerows(rows)
PY
FSJ="$WORKDIR/fieldscan.json"
$FS "$WORKDIR"/rle_*.bin --manifest "$WORKDIR/manifest.csv" \
    --path-column output_path --expect orig_len=orig_len --json "$FSJ" >/dev/null 2>&1
assert_eq "$(json_check "$FSJ" 'any(c["offset"] == 4 and c["candidate_type"] == "expected:orig_len" and c["match_ratio"] == 1.0 for c in d)')" 1 \
    "offset 4 exactly matches the uncompressed-length column across all files"

explain "Export a layout-overlay-v1 document (runs expand into indexed paths)."
OV="$WORKDIR/rle.overlay.json"
$LC --layout "$HERE/layout.json" "$WORKDIR/rle.bin" --no-text --overlay-out "$OV"
assert_overlay_valid "$OV" "$WORKDIR/rle.bin" "exported overlay validates against the record"

# Intentionally generator-specific: this is one RLE scheme. The teaching point is
# that the input is transformed, so payloadscan would NOT find it verbatim here.

finish
