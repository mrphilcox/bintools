#!/usr/bin/env bash
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
# Workflow: make_json_text.py -- wrap input text in a small JSON envelope.
#
# Demonstrates structured (JSON) output validation plus payloadscan showing raw
# line fragments inside the envelope. The "format" key and the envelope shape
# are properties of THIS generator, not of bintools.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

require_tool_or_skip payloadscan
PS="$(tool_cmd payloadscan)"

setup_workdir
IN="$WORKDIR/in.txt"
JSON="$WORKDIR/out.json"

printf 'hello world\nsecond line' > "$IN"

run_generator make_json_text.py "$JSON" "$IN"
assert_file_nonempty "$JSON" "generator wrote a non-empty JSON file"

explain "The output is valid JSON and carries this generator's envelope fields."
assert_json_valid "$JSON" "output parses as JSON"
assert_eq "$(json_check "$JSON" 'd["format"] == "sample-json-v1"')" 1 \
    "envelope declares this generator's format tag"
assert_eq "$(json_check "$JSON" 'd["length"] == len(d["text"])')" 1 \
    "length field equals the embedded text length"
assert_eq "$(json_check "$JSON" 'd["lines"] == d["text"].splitlines() and len(d["lines"]) == 2')" 1 \
    "lines field is the text split on newlines"
assert_eq "$(python3 - "$JSON" "$IN" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as f:
    doc = json.load(f)
with open(sys.argv[2], encoding="utf-8") as f:
    original = f.read()

print("1" if doc["text"] == original else "0")
PY
)" 1 "decoded text field equals the original input"

explain "payloadscan shows exact raw line fragments inside the JSON."
explain "The full two-line input is JSON-escaped, so it is not one raw match."
JS="$WORKDIR/payloadscan.json"
$PS --pair "$IN:$JSON" --json "$JS" >/dev/null
assert_eq "$(json_check "$JS" 'd["pairs"][0]["flags"]["has_raw_match"] is True and d["pairs"][0]["flags"]["full_input_match"] is False')" 1 \
    "payloadscan reports raw fragments but not a full-input raw match"
assert_eq "$(json_check "$JS" '{m["input_ascii_preview"] for m in d["pairs"][0]["matches"] if m["encoding"] == "raw"} >= {"hello world", "second line"}')" 1 \
    "both input lines appear as exact raw byte runs inside the JSON"

# Intentionally NOT inferred: "sample-json-v1" and the key set are conventions of
# this generator; JSON is text with no magic/length/checksum byte fields.

finish
