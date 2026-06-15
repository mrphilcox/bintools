#!/usr/bin/env bash
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
# Workflow: make_bmp_from_bytes.py -- render input bytes as a 24-bit BMP image.
#
# BMP genuinely defines a 14-byte file header + 40-byte DIB header (a property of
# the BMP format). This generator then writes the pixel data with the channels
# reordered to BGR, rows bottom-up, and each row padded to a 4-byte boundary --
# so the payload is TRANSFORMED, not copied. Demonstrates:
#   - layoutcheck accepting the fixed header and rejecting a bad layout,
#   - offsetstats showing the header stable while pixels vary,
#   - payloadscan correctly finding NO verbatim copy of the input.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$HERE/../lib.sh"

require_tool_or_skip layoutcheck
require_tool_or_skip offsetstats
require_tool_or_skip payloadscan
LC="$(tool_cmd layoutcheck)"
OS="$(tool_cmd offsetstats)"
PS="$(tool_cmd payloadscan)"

setup_workdir

# Three same-length inputs -> identical header, differing pixel data.
python3 - "$WORKDIR" <<'PY'
from pathlib import Path
import sys
w = Path(sys.argv[1])
payloads = {
    "a": bytes(range(60)),
    "b": bytes((v + 11) % 256 for v in range(60)),
    "c": bytes((v * 5) % 256 for v in range(60)),
}
for name, data in payloads.items():
    (w / f"in_{name}.bin").write_bytes(data)
PY
for n in a b c; do
    run_generator make_bmp_from_bytes.py "$WORKDIR/img_$n.bmp" "$WORKDIR/in_$n.bin"
    assert_file_nonempty "$WORKDIR/img_$n.bmp" "generated BMP img_$n.bmp"
done

explain "BMP defines a fixed 54-byte header; layoutcheck accepts a layout for it"
explain "(pixel data left as allowed trailing bytes), exit 0."
LCJ="$WORKDIR/good.json"
assert_exit 0 "known-good BMP header layout validates" -- \
    $LC --layout "$HERE/layout.json" "$WORKDIR/img_a.bmp" --no-text --json "$LCJ"
assert_eq "$(json_check "$LCJ" 'd["files"][0]["ok"] is True')" 1 \
    "the 54-byte BMP header parses cleanly"
assert_eq "$(json_check "$LCJ" 'd["files"][0]["final_offset"] == 54 and d["files"][0]["trailing_bytes"] > 0')" 1 \
    "layoutcheck allows trailing bytes only after the complete 54-byte header"

python3 - "$WORKDIR/img_a.bmp" "$WORKDIR/img_a_bad_dib.bmp" <<'PY'
from pathlib import Path
import sys

data = bytearray(Path(sys.argv[1]).read_bytes())
data[50] = 1  # important_colors is inside the DIB header, not trailing pixels.
Path(sys.argv[2]).write_bytes(data)
PY
assert_exit 1 "corrupted late DIB header field is rejected" -- \
    $LC --layout "$HERE/layout.json" "$WORKDIR/img_a_bad_dib.bmp" --no-text

explain "A known-bad layout (wrong magic) is rejected -- layoutcheck exits 1."
assert_exit 1 "known-bad layout (wrong magic) fails" -- \
    $LC --layout "$HERE/layout-bad.json" "$WORKDIR/img_a.bmp" --no-text

explain "offsetstats over the three images: the header is stable, the pixel"
explain "region (offset 54+) varies because the inputs differ."
OSJ="$WORKDIR/offsetstats.json"
$OS "$WORKDIR"/img_*.bmp --json "$OSJ" >/dev/null 2>&1
assert_eq "$(json_check "$OSJ" 'd["offsets"][0]["classification"] == "stable"')" 1 \
    "the leading header byte ('B') is stable across the corpus"
assert_eq "$(json_check "$OSJ" 'next(o for o in d["offsets"] if o["offset"] == 54)["classification"] != "stable"')" 1 \
    "the pixel region (offset 54) is not stable -- payload varies"

explain "payloadscan finds NO verbatim copy: the pixels are reordered (RGB->BGR),"
explain "row-flipped and padded, so the input does not survive intact."
PSJ="$WORKDIR/payloadscan.json"
$PS --pair "$WORKDIR/in_a.bin:$WORKDIR/img_a.bmp" --json "$PSJ" >/dev/null
assert_eq "$(json_check "$PSJ" 'd["pairs"][0]["flags"]["full_input_match"] is False')" 1 \
    "the full input is NOT present verbatim (the payload is transformed)"

# Intentionally: the BMP header IS genuinely fixed-layout, hence layoutcheck.
# The contrast with PPM/WAV (verbatim payloads) is the lesson here.

finish
