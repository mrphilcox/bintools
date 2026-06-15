#!/usr/bin/env bash
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
# Integration test: layoutcheck validates samples against a hypothesized layout.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

require_tool_or_skip layoutcheck
LC="$(tool_cmd layoutcheck)"

setup_workdir
FMT1="$WORKDIR/fmt1"; ODD="$WORKDIR/odd"
gen make_fmt1_corpus.py "$FMT1" >/dev/null
gen make_odd_corpus.py "$ODD" >/dev/null

LAYOUT="$FMT1/layout.json"

# --- Good FMT1 files all pass, exit 0 --------------------------------------- #
json="$WORKDIR/good.json"; csv="$WORKDIR/good.csv"
code=0
$LC --layout "$LAYOUT" "$FMT1"/good_*.bin --no-text \
    --json "$json" --csv "$csv" || code=$?
assert_eq "$code" 0 "good FMT1 files exit 0"
assert_json_valid "$json" "good run emits parseable JSON"
assert_file_nonempty "$csv" "good run emits a CSV"
assert_eq "$(json_check "$json" 'd["summary"]["ok"] == d["summary"]["file_count"]')" 1 \
    "every good file reported ok"

# Dumped fields should include repeat metadata and parsed records for the FMT1
# variable-length record area.
dump="$WORKDIR/dump.json"
$LC --layout "$LAYOUT" "$FMT1/good_1.bin" --dump-fields --no-text \
    --json "$dump"
assert_eq "$(json_check "$dump" 'd["files"][0]["records_parsed"] == 2 and any(f["name"]=="records" and f["count"]==2 and len(f["records"])==2 for f in d["files"][0]["fields"])')" 1 \
    "--dump-fields includes parsed repeat records"

# Decimal offset output should affect CSV summary fields.
dec_csv="$WORKDIR/dec.csv"
$LC --layout "$LAYOUT" "$FMT1/good_0.bin" --no-text \
    --csv "$dec_csv" --offset-base dec
assert_eq "$(csv_check "$dec_csv" 'len(rows) == 1 and rows[0]["final_offset"].isdigit() and not rows[0]["final_offset"].startswith("0x")')" 1 \
    "--offset-base dec writes decimal CSV offsets"

# --- Overlay export (layout-overlay-v1 for multihex) ------------------------ #
ov="$WORKDIR/good_1.overlay.json"
$LC --layout "$LAYOUT" "$FMT1/good_1.bin" --no-text --overlay-out "$ov"
assert_json_valid "$ov" "overlay export emits parseable JSON"
assert_eq "$(json_check "$ov" 'd["schema"] == {"name": "bintools.layout-overlay", "version": 1}')" 1 \
    "overlay declares the layout-overlay-v1 schema"
assert_eq "$(json_check "$ov" 'any(r["path"]=="magic" and r["status"]=="ok" for r in d["ranges"])')" 1 \
    "overlay marks the checked magic range ok"
assert_eq "$(json_check "$ov" 'any(r["path"].startswith("records[0].") for r in d["ranges"])')" 1 \
    "overlay expands repeat records into indexed paths"
assert_overlay_valid "$ov" "$FMT1/good_1.bin" \
    "good overlay file-aware validates against its binary"

# Overlay export is per-binary: more than one input file is a usage error.
assert_exit 2 "--overlay-out rejects multiple input files" -- \
    $LC --layout "$LAYOUT" "$FMT1"/good_0.bin "$FMT1"/good_1.bin --no-text \
        --overlay-out "$WORKDIR/multi.overlay.json"

# A failing layout still yields a useful, loadable overlay with error ranges.
bad_ov="$WORKDIR/bad_magic.overlay.json"; rc=0
$LC --layout "$LAYOUT" "$FMT1/bad_magic.bin" --no-text --overlay-out "$bad_ov" || rc=$?
assert_eq "$rc" 1 "overlay export on bad magic still exits 1"
assert_eq "$(json_check "$bad_ov" 'any(r["path"]=="magic" and r["status"]=="error" for r in d["ranges"])')" 1 \
    "failing overlay marks the magic range as error"
assert_eq "$(json_check "$bad_ov" 'any(diag["code"]=="value-mismatch" and diag.get("path")=="magic" for diag in d["diagnostics"])')" 1 \
    "failing overlay records a value-mismatch diagnostic for magic"
assert_overlay_valid "$bad_ov" "$FMT1/bad_magic.bin" \
    "failing overlay is still structurally + file-aware loadable"

# --- Each malformed file fails (exit 1) with a useful diagnostic ------------ #
check_bad() {  # check_bad <file> <expected-field> <description>
    local f="$1" field="$2" desc="$3"
    local out="$WORKDIR/bad.json" rc=0
    $LC --layout "$LAYOUT" "$FMT1/$f" --no-text --json "$out" || rc=$?
    assert_eq "$rc" 1 "$desc: exits 1"
    assert_eq "$(json_check "$out" "\"$field\" in d[\"files\"][0][\"errors\"][0][\"field\"]")" 1 \
        "$desc: first error on field '$field'"
}

check_bad bad_magic.bin    magic    "wrong magic"
check_bad bad_reserved.bin reserved "bad reserved byte"
check_bad bad_padding.bin  padding  "bad record padding"

badcsv="$WORKDIR/bad_magic.csv"
$LC --layout "$LAYOUT" "$FMT1/bad_magic.bin" --no-text --csv "$badcsv" || true
assert_eq "$(csv_check "$badcsv" 'len(rows) == 1 and rows[0]["ok"]=="no" and rows[0]["first_error"].startswith("0x00000000 magic:")')" 1 \
    "failure CSV includes useful bad-magic diagnostic"

# bad_count claims more records than exist -> read past EOF inside a repeat.
out="$WORKDIR/badcount.json"; rc=0
$LC --layout "$LAYOUT" "$FMT1/bad_count.bin" --no-text --json "$out" || rc=$?
assert_eq "$rc" 1 "bad record count: exits 1"
assert_eq "$(json_check "$out" 'any("EOF" in e["message"] for e in d["files"][0]["errors"])')" 1 \
    "bad record count: reports a read-past-EOF error"

out="$WORKDIR/badlength.json"; rc=0
$LC --layout "$LAYOUT" "$FMT1/bad_length.bin" --no-text --json "$out" || rc=$?
assert_eq "$rc" 1 "bad record length: exits 1"
assert_eq "$(json_check "$out" 'any(e["field"].endswith(".payload") and "EOF" in e["message"] for e in d["files"][0]["errors"])')" 1 \
    "bad record length: reports length_from payload EOF"

empty="$WORKDIR/empty.bin"; : > "$empty"
out="$WORKDIR/empty.json"; rc=0
$LC --layout "$LAYOUT" "$empty" --no-text --json "$out" || rc=$?
assert_eq "$rc" 1 "empty file fails against nonempty layout"
assert_eq "$(json_check "$out" 'd["files"][0]["errors"][0]["field"]=="magic" and "EOF" in d["files"][0]["errors"][0]["message"]')" 1 \
    "empty file failure points at the first required field"

# --- Strict EOF behavior ---------------------------------------------------- #
# A good file plus trailing bytes passes by default-ish only when allowed.
trailing="$WORKDIR/trailing.bin"
cat "$FMT1/base.bin" > "$trailing"
printf 'XYZ' >> "$trailing"
rc=0
$LC --layout "$LAYOUT" "$trailing" --no-text --json "$WORKDIR/strict.json" --strict || rc=$?
assert_eq "$rc" 1 "trailing bytes fail under --strict (eof)"
assert_eq "$(json_check "$WORKDIR/strict.json" 'd["files"][0]["trailing_bytes"] == 3')" 1 \
    "--strict reports 3 trailing bytes"
rc=0
$LC --layout "$LAYOUT" "$trailing" --no-text \
    --json "$WORKDIR/trail.json" --allow-trailing || rc=$?
assert_eq "$rc" 0 "trailing bytes pass under --allow-trailing"

# --- Odd-shaped (3-byte magic, unaligned u32, big-endian count) ------------- #
rc=0
$LC --layout "$ODD/layout.json" "$ODD"/odd_*.bin --no-text \
    --json "$WORKDIR/odd.json" || rc=$?
assert_eq "$rc" 0 "odd-shaped good files pass (non-4-byte magic)"
assert_eq "$(json_check "$WORKDIR/odd.json" 'd["summary"]["ok"] == d["summary"]["file_count"]')" 1 \
    "every odd-shaped file reported ok"

# Prove big-endian decoding by VALUE, not just "it parsed": odd_3 has count = 4.
# A little-endian misread of the same bytes would decode to 0x0400 = 1024.
odd_dump="$WORKDIR/odd_dump.json"
$LC --layout "$ODD/layout.json" "$ODD/odd_3.bin" --dump-fields --no-text \
    --json "$odd_dump"
assert_eq "$(json_check "$odd_dump" 'any(f["name"]=="count" and f["value"]==4 for f in d["files"][0]["fields"])')" 1 \
    "big-endian u16 count decodes to its true value (4, not 1024)"

finish
