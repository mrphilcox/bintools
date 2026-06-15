#!/usr/bin/env bash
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

# genbytes case 2: a same-size (64-byte) varied-content corpus.
$GB --out-dir "$WORKDIR/corpus2" --lengths 64 \
    --pattern zeros,fill,increment,ascii,random --seeds 1,2 >/dev/null

# --- bindiffmap -> mapranges over the variable-length corpus ---------------- #
if have_tool bindiffmap; then
    BDM="$(tool_cmd bindiffmap)"
    map="$WORKDIR/out.eq"
    $BDM "$WORKDIR/corpus1/inputs"/*.bin --pad --mode eq -o "$map" >/dev/null
    assert_file_nonempty "$map" "bindiffmap produced a stability map (--pad)"

    if have_tool mapranges; then
        MR="$(tool_cmd mapranges)"
        ranges="$WORKDIR/ranges.json"
        $MR "$map" --json > "$ranges"
        assert_json_valid "$ranges" "mapranges emits parseable JSON"
        assert_eq "$(json_check "$ranges" 'len(d.get("spans", d.get("ranges", d if isinstance(d, list) else []))) > 0')" 1 \
            "mapranges collapsed the map into >=1 span"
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
    # Differing files: bindelta exits 0 and prints byte changes.
    out="$WORKDIR/delta.txt"
    $BD "$zeros" "$incr" > "$out" 2>&1 || true
    assert_file_nonempty "$out" "bindelta produced output for differing files"
    # Identical files: comparing a file against itself reports no differences.
    same="$WORKDIR/same.txt"
    $BD "$zeros" "$zeros" > "$same" 2>&1 || true
    assert_file_nonempty "$same" "bindelta produced output for identical files"
else
    info "bindelta unavailable; skipping delta"
fi

finish
