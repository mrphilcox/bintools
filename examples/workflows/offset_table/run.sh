#!/usr/bin/env bash
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
# Workflow: make_offset_table.py -- emit an OTBL header with an offset table.
#
# Record layout (a property of THIS generator): "OTBL" magic, u32 record_count,
# u32 header_size, then record_count (offset:u32, length:u32) table entries,
# then the record bytes (the input split into 16-byte chunks). Demonstrates:
#   - layoutcheck modeling the header + offset table (records left as trailing),
#   - fieldscan exact-matching record_count to a manifest column,
#   - payloadscan finding the record bytes verbatim after the header+table.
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

# 40-byte input -> 3 records (16, 16, 8). header_size = 12 + 3*8 = 36 (0x24).
IN="$WORKDIR/in.bin"
python3 -c "import sys;sys.stdout.buffer.write(bytes(range(40)))" > "$IN"
run_generator make_offset_table.py "$WORKDIR/otbl.bin" "$IN"
assert_file_nonempty "$WORKDIR/otbl.bin" "generator wrote an OTBL document"

explain "layoutcheck models the OTBL header and the offset/length table; the"
explain "record bytes are left as allowed trailing data (see the README)."
LCJ="$WORKDIR/good.json"
assert_exit 0 "known-good header+table layout validates" -- \
    $LC --layout "$HERE/layout.json" "$WORKDIR/otbl.bin" --no-text --json "$LCJ"
assert_eq "$(json_check "$LCJ" 'd["files"][0]["ok"] is True and d["files"][0]["records_parsed"] == 3')" 1 \
    "exactly three table entries are parsed"

explain "A known-bad layout (wrong magic) is rejected -- layoutcheck exits 1."
assert_exit 1 "known-bad layout (wrong magic) fails" -- \
    $LC --layout "$HERE/layout-bad.json" "$WORKDIR/otbl.bin" --no-text

explain "fieldscan: record_count (offset 4) matches the manifest's rec_count"
explain "column across inputs that produce 1, 2 and 3 records."
python3 - "$WORKDIR" "$EXAMPLE_GENERATORS" <<'PY'
import csv, math, subprocess, sys
from pathlib import Path
work, gens = Path(sys.argv[1]), Path(sys.argv[2])
rows = []
for n in (16, 32, 48):
    out = work / f"otbl_{n}.bin"
    subprocess.run([sys.executable, str(gens / "make_offset_table.py"), str(out)],
                   input=bytes((v % 251) for v in range(n)), check=True)
    rows.append({"output_path": f"otbl_{n}.bin", "rec_count": str(math.ceil(n / 16))})
with (work / "manifest.csv").open("w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=["output_path", "rec_count"], lineterminator="\n")
    w.writeheader(); w.writerows(rows)
PY
FSJ="$WORKDIR/fieldscan.json"
$FS "$WORKDIR"/otbl_*.bin --manifest "$WORKDIR/manifest.csv" \
    --path-column output_path --expect rec_count=rec_count --json "$FSJ" >/dev/null 2>&1
assert_eq "$(json_check "$FSJ" 'any(c["offset"] == 4 and c["candidate_type"] == "expected:rec_count" and c["match_ratio"] == 1.0 for c in d)')" 1 \
    "offset 4 exactly matches the record-count column across all files"

explain "payloadscan: the record bytes are stored verbatim after the header+table"
explain "(here at offset 0x24, header_size = 12 + 3*8)."
PSJ="$WORKDIR/payloadscan.json"
$PS --pair "$IN:$WORKDIR/otbl.bin" --json "$PSJ" >/dev/null
assert_eq "$(json_check "$PSJ" 'd["pairs"][0]["matches"][0]["output_offset"] == "0x0024" and d["pairs"][0]["matches"][0]["length"] == 40')" 1 \
    "all 40 record bytes appear verbatim at offset 0x24"

# Intentionally generator-specific: the OTBL magic and the table layout are this
# generator's design. The records are left as allowed trailing bytes because each
# record's length lives in the TABLE (a separate repeat scope) rather than next to
# the record, which layoutcheck's references cannot reach across -- a property of
# the tool's reference scoping, not a hidden assumption.

finish
