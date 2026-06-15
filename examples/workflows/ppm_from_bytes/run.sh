#!/usr/bin/env bash
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
# Workflow: make_ppm_from_bytes.py -- render input bytes as a binary PPM image.
#
# Demonstrates that the raw bytes are copied VERBATIM after an ASCII PPM header
# (payloadscan), and that across same-size inputs the header region is stable
# while the pixel region varies (offsetstats).
#
# The "P6" signature is a property of the PPM format. The header is ASCII text of
# variable width (it spells out the dimensions), so it is deliberately NOT
# modeled with layoutcheck here.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

require_tool_or_skip payloadscan
require_tool_or_skip offsetstats
PS="$(tool_cmd payloadscan)"
OS="$(tool_cmd offsetstats)"

setup_workdir

# Three same-length inputs -> identical ASCII header, differing pixel data.
python3 - "$WORKDIR" <<'PY'
from pathlib import Path
import sys
w = Path(sys.argv[1])
payloads = {
    "a": bytes(range(60)),
    "b": bytes((v + 7) % 256 for v in range(60)),
    "c": bytes((v * 3) % 256 for v in range(60)),
}
for name, data in payloads.items():
    (w / f"in_{name}.bin").write_bytes(data)
PY

for n in a b c; do
    run_generator make_ppm_from_bytes.py "$WORKDIR/img_$n.ppm" "$WORKDIR/in_$n.bin"
    assert_file_nonempty "$WORKDIR/img_$n.ppm" "generated PPM img_$n.ppm"
done

explain "Every PPM starts with the binary 'P6' signature (a PPM property)."
magic="$(python3 -c "import sys;print(open(sys.argv[1],'rb').read(2)==b'P6')" "$WORKDIR/img_a.ppm")"
assert_eq "$magic" True "PPM begins with the P6 signature"

explain "payloadscan shows the input bytes are copied VERBATIM into the image,"
explain "after the ASCII header (a raw payload at a fixed offset)."
JS="$WORKDIR/payloadscan.json"
$PS --pair "$WORKDIR/in_a.bin:$WORKDIR/img_a.ppm" --json "$JS" >/dev/null
assert_eq "$(json_check "$JS" 'd["pairs"][0]["matches"][0]["length"] == 60')" 1 \
    "all 60 input bytes appear as one verbatim run in the PPM"
assert_eq "$(json_check "$JS" 'any(c["candidate_type"] == "raw_payload_at_fixed_offset" for c in d["aggregate"]["candidates"])')" 1 \
    "payloadscan classifies it as a raw payload at a fixed offset"

explain "offsetstats over the three images: the header bytes are stable, the"
explain "pixel region (offset 12+) varies because the payloads differ."
OSJ="$WORKDIR/offsetstats.json"
$OS "$WORKDIR"/img_*.ppm --json "$OSJ" >/dev/null 2>&1
assert_json_valid "$OSJ" "offsetstats emits parseable JSON"
assert_eq "$(json_check "$OSJ" 'd["offsets"][0]["classification"] == "stable"')" 1 \
    "the leading header byte is stable across the corpus"
assert_eq "$(json_check "$OSJ" 'next(o for o in d["offsets"] if o["offset"] == 12)["classification"] != "stable"')" 1 \
    "the pixel region (offset 12) is not stable -- payload varies"

# Intentionally NOT inferred: the ASCII header is variable-width (it encodes the
# dimensions as text), so it is not a fixed-offset binary header to layoutcheck;
# there is no checksum or length field beyond the textual dimensions.

finish
