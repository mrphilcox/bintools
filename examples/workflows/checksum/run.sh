#!/usr/bin/env bash
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
# Workflow: make_checksum.py -- emit a CHK1 magic + length + payload + checksum.
#
# Record layout (a property of THIS generator): "CHK1" magic, u32 length, the
# payload, then a u32 little-endian checksum (sum of payload bytes mod 2^32).
# Demonstrates:
#   - layoutcheck accepting the known-good layout and rejecting a bad one,
#   - maskdiff isolating the derived checksum trailer from the real content diff,
#   - exporting and validating a layout-overlay-v1 document.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$HERE/../lib.sh"

require_tool_or_skip layoutcheck
require_tool_or_skip maskdiff
LC="$(tool_cmd layoutcheck)"
MD="$(tool_cmd maskdiff)"

setup_workdir

# Two 9-byte payloads differing in exactly ONE byte (payload index 7). Both the
# changed payload byte AND the derived checksum trailer differ as a result.
#   file layout: magic(4) length(4) payload(9) checksum(4)  -> 21 bytes
#   payload byte index 7  -> file offset 0x0f
#   checksum (u32)        -> file offset 0x11 .. 0x14
printf 'PAYLOADAA' > "$WORKDIR/in_a.bin"
printf 'PAYLOADBA' > "$WORKDIR/in_b.bin"
run_generator make_checksum.py "$WORKDIR/a.bin" "$WORKDIR/in_a.bin"
run_generator make_checksum.py "$WORKDIR/b.bin" "$WORKDIR/in_b.bin"
assert_file_nonempty "$WORKDIR/a.bin" "generator wrote a checksum record"

explain "layoutcheck accepts the known-good 'CHK1' layout (parses to EOF)."
LCJ="$WORKDIR/good.json"
assert_exit 0 "known-good layout validates" -- \
    $LC --layout "$HERE/layout.json" "$WORKDIR/a.bin" --no-text --json "$LCJ"
assert_eq "$(json_check "$LCJ" 'd["files"][0]["ok"] is True and d["files"][0]["fields_parsed"] == 4')" 1 \
    "all four fields (magic/length/payload/checksum) parse"

explain "A known-bad layout (wrong magic) is rejected -- layoutcheck exits 1."
assert_exit 1 "known-bad layout (wrong magic) fails" -- \
    $LC --layout "$HERE/layout-bad.json" "$WORKDIR/a.bin" --no-text

explain "maskdiff: masking ONLY the checksum trailer (0x11:+4) is not enough --"
explain "the one differing payload byte remains as a real, unmasked difference."
MD1="$WORKDIR/mask_checksum_only.json"
$MD "$WORKDIR/a.bin" "$WORKDIR/b.bin" --mask 0x11:+4 --no-text --json "$MD1"
assert_eq "$(json_check "$MD1" 'd["comparisons"][0]["equal_after_mask"] is False and d["comparisons"][0]["unmasked_diff_count"] == 1')" 1 \
    "masking only the checksum leaves the real payload diff visible"

explain "maskdiff: masking the payload byte (0x0f) AND the checksum trailer makes"
explain "the two records compare equal -- proving the trailer is fully derived."
MD2="$WORKDIR/mask_both.json"
$MD "$WORKDIR/a.bin" "$WORKDIR/b.bin" --mask 0x0f --mask 0x11:+4 --no-text --json "$MD2"
assert_eq "$(json_check "$MD2" 'd["comparisons"][0]["equal_after_mask"] is True')" 1 \
    "masking the changed byte and the checksum equalizes the records"

explain "Export a layout-overlay-v1 document and validate it."
OV="$WORKDIR/a.overlay.json"
$LC --layout "$HERE/layout.json" "$WORKDIR/a.bin" --no-text --overlay-out "$OV"
assert_overlay_valid "$OV" "$WORKDIR/a.bin" "exported overlay validates against the record"

# Intentionally generator-specific: not all formats have a checksum. This one
# does; maskdiff proves only that the SELECTED ranges explain the SELECTED
# difference -- it does not, by itself, prove what the trailer means.

finish
