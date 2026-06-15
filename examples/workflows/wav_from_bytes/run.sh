#!/usr/bin/env bash
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
# Workflow: make_wav_from_bytes.py -- wrap input bytes as 8-bit PCM WAV audio.
#
# WAV genuinely defines a canonical 44-byte header (RIFF/WAVE + "fmt " chunk +
# "data" chunk), then the raw sample bytes. This generator copies the input bytes
# straight into the data chunk. Demonstrates:
#   - layoutcheck fully modeling the 44-byte header + samples and rejecting a bad
#     layout,
#   - payloadscan finding the samples copied verbatim at offset 0x2c,
#   - exporting and validating a layout-overlay-v1 document.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$HERE/../lib.sh"

require_tool_or_skip layoutcheck
require_tool_or_skip payloadscan
LC="$(tool_cmd layoutcheck)"
PS="$(tool_cmd payloadscan)"

setup_workdir

IN="$WORKDIR/in.bin"
python3 -c "import sys;sys.stdout.buffer.write(bytes(range(50)))" > "$IN"
run_generator make_wav_from_bytes.py "$WORKDIR/out.wav" "$IN"
assert_file_nonempty "$WORKDIR/out.wav" "generator wrote a WAV file"

explain "layoutcheck fully models the canonical 44-byte WAV header plus the"
explain "length-prefixed sample data, and the file parses to EOF (exit 0)."
LCJ="$WORKDIR/good.json"
assert_exit 0 "known-good WAV layout validates" -- \
    $LC --layout "$HERE/layout.json" "$WORKDIR/out.wav" --no-text --json "$LCJ"
assert_eq "$(json_check "$LCJ" 'd["files"][0]["ok"] is True and d["files"][0]["trailing_bytes"] == 0')" 1 \
    "the WAV header + samples consume the whole file"

explain "A known-bad layout (wrong RIFF magic) is rejected -- layoutcheck exits 1."
assert_exit 1 "known-bad layout (wrong magic) fails" -- \
    $LC --layout "$HERE/layout-bad.json" "$WORKDIR/out.wav" --no-text

explain "payloadscan: the samples are copied verbatim into the data chunk,"
explain "right after the 44-byte header (offset 0x2c)."
PSJ="$WORKDIR/payloadscan.json"
$PS --pair "$IN:$WORKDIR/out.wav" --json "$PSJ" >/dev/null
assert_eq "$(json_check "$PSJ" 'd["pairs"][0]["matches"][0]["output_offset"] == "0x002c" and d["pairs"][0]["matches"][0]["length"] == 50')" 1 \
    "all 50 input bytes appear verbatim at offset 0x2c"

explain "Export a layout-overlay-v1 document and validate it."
OV="$WORKDIR/out.overlay.json"
$LC --layout "$HERE/layout.json" "$WORKDIR/out.wav" --no-text --overlay-out "$OV"
assert_overlay_valid "$OV" "$WORKDIR/out.wav" "exported overlay validates against the WAV file"

# Intentionally: the WAV header IS genuinely fixed-layout (that is a property of
# the WAV/RIFF format), which is why layoutcheck models it fully here -- unlike
# the PPM image, whose ASCII header is variable-width.

finish
