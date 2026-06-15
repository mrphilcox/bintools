#!/usr/bin/env bash
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
# Integration test: the core pipeline -- genbytes feeds bindiffmap -> mapranges,
# and bindelta compares same-size samples.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

require_tool_or_skip genbytes
GB="$(tool_cmd genbytes)"

setup_workdir

# genbytes case 1: a variable-length stability/variation corpus.
$GB --out-dir "$WORKDIR/corpus1" --lengths 0,1,4,5,15,16,17,31,32,33 \
    --pattern zeros,increment,ascii,random --seeds 0 >/dev/null
assert_file_nonempty "$WORKDIR/corpus1/manifest.csv" "genbytes wrote a corpus manifest"
assert_eq "$(csv_check "$WORKDIR/corpus1/manifest.csv" 'len(rows) == 40')" 1 \
    "genbytes manifest has one row per pattern/length case"
assert_file_hex "$WORKDIR/corpus1/inputs/increment_len000004.bin" "00010203" \
    "genbytes increment fixture bytes are deterministic"

# genbytes case 2: a same-size (64-byte) varied-content corpus.
$GB --out-dir "$WORKDIR/corpus2" --lengths 64 \
    --pattern zeros,fill,increment,ascii,random --seeds 1,2 >/dev/null

# --- bindiffmap -> mapranges over the variable-length corpus ---------------- #
if have_tool bindiffmap; then
    BDM="$(tool_cmd bindiffmap)"
    map="$WORKDIR/out.eq"
    $BDM "$WORKDIR/corpus1/inputs"/*.bin --pad --mode eq -o "$map" >/dev/null
    assert_file_nonempty "$map" "bindiffmap produced a stability map (--pad)"

    # Exact map contracts over tiny handcrafted files.
    mkdir -p "$WORKDIR/maps"
    python3 - "$WORKDIR/maps" <<'PY'
import sys
from pathlib import Path
d = Path(sys.argv[1])
(d / "a.bin").write_bytes(bytes([0x41, 0x00, 0xf0, 0x00]))
(d / "b.bin").write_bytes(bytes([0x41, 0x00, 0xf1, 0x0f]))
(d / "mask.bin").write_bytes(bytes([0xff, 0x00]))
PY
    $BDM --mode eq -o "$WORKDIR/maps/out.eq" \
        "$WORKDIR/maps/a.bin" "$WORKDIR/maps/b.bin" >/dev/null
    assert_file_hex "$WORKDIR/maps/out.eq" "ffff0000" \
        "bindiffmap eq mode writes exact stability bytes"
    $BDM --mode values -o "$WORKDIR/maps/out.values" \
        "$WORKDIR/maps/a.bin" "$WORKDIR/maps/b.bin" >/dev/null
    assert_file_hex "$WORKDIR/maps/out.values" "41000000" \
        "bindiffmap values mode writes exact invariant values"
    $BDM --mode zero -o "$WORKDIR/maps/out.zero" \
        "$WORKDIR/maps/a.bin" "$WORKDIR/maps/b.bin" >/dev/null
    assert_file_hex "$WORKDIR/maps/out.zero" "00ff0000" \
        "bindiffmap zero mode marks only all-zero offsets"
    $BDM --mode fixed -o "$WORKDIR/maps/out.fixed" \
        "$WORKDIR/maps/a.bin" "$WORKDIR/maps/b.bin" >/dev/null
    assert_file_hex "$WORKDIR/maps/out.fixed" "fffffef0" \
        "bindiffmap fixed mode writes exact stable-bit map"
    $BDM --mode eq --mask "$WORKDIR/maps/mask.bin" -o "$WORKDIR/maps/out.masked" \
        "$WORKDIR/maps/a.bin" "$WORKDIR/maps/b.bin" >/dev/null
    assert_file_hex "$WORKDIR/maps/out.masked" "ff000000" \
        "bindiffmap mask filters and zeroes offsets beyond mask length"

    # Accumulation should match a full-corpus eq map over both batches.
    python3 - "$WORKDIR/maps" <<'PY'
import sys
from pathlib import Path
d = Path(sys.argv[1])
(d / "acc1a.bin").write_bytes(b"ABCD")
(d / "acc1b.bin").write_bytes(b"ABXD")
(d / "acc2a.bin").write_bytes(b"ABCE")
(d / "acc2b.bin").write_bytes(b"ABCE")
PY
    $BDM --mode eq --accumulate "$WORKDIR/maps/state" \
        -o "$WORKDIR/maps/acc1.eq" \
        "$WORKDIR/maps/acc1a.bin" "$WORKDIR/maps/acc1b.bin" >/dev/null
    $BDM --mode eq --accumulate "$WORKDIR/maps/state" \
        -o "$WORKDIR/maps/acc2.eq" \
        "$WORKDIR/maps/acc2a.bin" "$WORKDIR/maps/acc2b.bin" >/dev/null
    $BDM --mode eq -o "$WORKDIR/maps/full.eq" \
        "$WORKDIR/maps/acc1a.bin" "$WORKDIR/maps/acc1b.bin" \
        "$WORKDIR/maps/acc2a.bin" "$WORKDIR/maps/acc2b.bin" >/dev/null
    assert_eq "$(python3 - "$WORKDIR/maps/acc2.eq" "$WORKDIR/maps/full.eq" <<'PY'
import sys
from pathlib import Path
print("1" if Path(sys.argv[1]).read_bytes() == Path(sys.argv[2]).read_bytes() else "0")
PY
)" 1 "bindiffmap accumulated eq map matches full-corpus run"

    if have_tool mapranges; then
        MR="$(tool_cmd mapranges)"
        ranges="$WORKDIR/ranges.json"
        $MR "$map" --json > "$ranges"
        assert_json_valid "$ranges" "mapranges emits parseable JSON"
        assert_eq "$(json_check "$ranges" 'len(d.get("spans", d.get("ranges", d if isinstance(d, list) else []))) > 0')" 1 \
            "mapranges collapsed the map into >=1 span"

        exact_ranges="$WORKDIR/maps/exact_ranges.json"
        $MR "$WORKDIR/maps/out.eq" --ref "$WORKDIR/maps/out.values" --json \
            > "$exact_ranges"
        assert_eq "$(json_check "$exact_ranges" 'd["labels"]["STABLE"]["bytes"] == 2 and d["spans"][0]["content_hex"] == "41 00"')" 1 \
            "mapranges attaches invariant bytes from a reference map"

        zero_ranges="$WORKDIR/maps/zero_ranges.json"
        $MR "$WORKDIR/maps/out.zero" --label 0xff=ZERO --default-label NONZERO \
            --json > "$zero_ranges"
        assert_eq "$(json_check "$zero_ranges" 'set(d["labels"]) == {"ZERO", "NONZERO"} and d["labels"]["ZERO"]["bytes"] == 1')" 1 \
            "mapranges custom labels replace eq defaults"
    else
        info "mapranges unavailable; skipping range collapse"
    fi
else
    info "bindiffmap unavailable; skipping map build"
fi

# --- bindelta over the same-size corpus ------------------------------------- #
if have_tool bindelta; then
    BD="$(tool_cmd bindelta)"
    zeros="$WORKDIR/corpus2/inputs/zeros_len000064.bin"
    incr="$WORKDIR/corpus2/inputs/increment_len000064.bin"
    # Differing files: bindelta exits 1 and prints byte changes.
    out="$WORKDIR/delta.txt"
    code=0
    $BD --mode offset --color never "$zeros" "$incr" > "$out" 2>&1 || code=$?
    assert_eq "$code" 1 "bindelta exits 1 for differing files"
    assert_file_nonempty "$out" "bindelta produced output for differing files"
    # Identical files: comparing a file against itself reports no differences.
    same="$WORKDIR/same.txt"
    code=0
    $BD --color never "$zeros" "$zeros" > "$same" 2>&1 || code=$?
    assert_eq "$code" 0 "bindelta exits 0 for identical files"
    assert_file_nonempty "$same" "bindelta produced output for identical files"

    python3 - "$WORKDIR" <<'PY'
import sys
from pathlib import Path
d = Path(sys.argv[1])
(d / "base.bin").write_bytes(b"HEADTAIL")
(d / "insert.bin").write_bytes(b"HEADXYZTAIL")
PY
    align="$WORKDIR/align.txt"
    code=0
    $BD --color never "$WORKDIR/base.bin" "$WORKDIR/insert.bin" \
        > "$align" 2>&1 || code=$?
    assert_eq "$code" 1 "bindelta exits 1 for aligned insertion"
    assert_contains "$align" "3 byte(s) inserted at base 0x4" \
        "bindelta reports insertion narrative in align mode"
else
    info "bindelta unavailable; skipping delta"
fi

finish
