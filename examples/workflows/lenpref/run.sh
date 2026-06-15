#!/usr/bin/env bash
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
# Workflow: make_lenpref.py -- emit a length-prefixed payload record.
#
# Record layout (a property of THIS generator): "LPF1" magic, a u32 little-endian
# length, then that many payload bytes. Demonstrates:
#   - layoutcheck accepting a known-good layout and rejecting a known-bad one,
#   - fieldscan exact-matching the length field against a manifest column,
#   - payloadscan finding the payload verbatim after the 8-byte header,
#   - exporting a layout-overlay-v1 JSON and validating it.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$HERE/../lib.sh"

require_tool_or_skip layoutcheck
require_tool_or_skip fieldscan
require_tool_or_skip payloadscan
LC="$(tool_cmd layoutcheck)"
FS="$(tool_cmd fieldscan)"
PS="$(tool_cmd payloadscan)"

setup_workdir

# A representative single record, plus a varying-length corpus + manifest.
IN="$WORKDIR/payload.bin"
printf 'ABCDEFGHIJ' > "$IN"
run_generator make_lenpref.py "$WORKDIR/rec.bin" "$IN"
assert_file_nonempty "$WORKDIR/rec.bin" "generator wrote a length-prefixed record"

python3 - "$WORKDIR" "$EXAMPLE_GENERATORS" <<'PY'
import csv, subprocess, sys
from pathlib import Path
work, gens = Path(sys.argv[1]), Path(sys.argv[2])
rows = []
for n in (4, 10, 16, 40):
    out = work / f"rec_{n}.bin"
    subprocess.run([sys.executable, str(gens / "make_lenpref.py"), str(out)],
                   input=b"A" * n, check=True)
    rows.append({"output_path": f"rec_{n}.bin", "payload_len": str(n)})
with (work / "manifest.csv").open("w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=["output_path", "payload_len"], lineterminator="\n")
    w.writeheader(); w.writerows(rows)
PY

explain "layoutcheck accepts the known-good 'LPF1' layout (parses to EOF, exit 0)."
LCJ="$WORKDIR/good.json"
assert_exit 0 "known-good layout validates" -- \
    $LC --layout "$HERE/layout.json" "$WORKDIR/rec.bin" --no-text --json "$LCJ"
assert_eq "$(json_check "$LCJ" 'd["files"][0]["ok"] is True and d["files"][0]["trailing_bytes"] == 0')" 1 \
    "the record parses cleanly with no trailing bytes"

explain "A known-bad layout (wrong magic) is rejected -- layoutcheck exits 1."
assert_exit 1 "known-bad layout (wrong magic) fails" -- \
    $LC --layout "$HERE/layout-bad.json" "$WORKDIR/rec.bin" --no-text

explain "fieldscan: across the corpus, offset 4 EXACTLY matches the manifest's"
explain "payload_len column -- strong evidence it is the length field."
FSJ="$WORKDIR/fieldscan.json"
$FS "$WORKDIR"/rec_*.bin --manifest "$WORKDIR/manifest.csv" \
    --path-column output_path --expect payload_len=payload_len --json "$FSJ" >/dev/null 2>&1
assert_eq "$(json_check "$FSJ" 'any(c["offset"] == 4 and c["candidate_type"] == "expected:payload_len" and c["match_ratio"] == 1.0 for c in d)')" 1 \
    "offset 4 exactly matches the payload_len column across all files"

explain "payloadscan: the payload is copied verbatim after the 8-byte header."
PSJ="$WORKDIR/payloadscan.json"
$PS --pair "$IN:$WORKDIR/rec.bin" --json "$PSJ" >/dev/null
assert_eq "$(json_check "$PSJ" 'd["pairs"][0]["matches"][0]["output_offset"] == "0x0008" and d["pairs"][0]["matches"][0]["length"] == 10')" 1 \
    "the 10-byte payload appears verbatim at offset 0x08"

explain "Export a layout-overlay-v1 document (what the multihex viewer loads)."
OV="$WORKDIR/rec.overlay.json"
$LC --layout "$HERE/layout.json" "$WORKDIR/rec.bin" --no-text --overlay-out "$OV"
assert_overlay_valid "$OV" "$WORKDIR/rec.bin" "exported overlay validates against the record"

# Intentionally generator-specific: "LPF1" and the u32 length are facts about
# this generator, demonstrated by layoutcheck -- bintools assumes neither.

finish
