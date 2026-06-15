#!/usr/bin/env bash
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
# Workflow: make_svg_text.py -- embed input text in an SVG document.
#
# Demonstrates payloadscan finding the input text embedded AFTER a fixed SVG
# preamble. The offset is simply where the literal template ends -- it is not a
# declared header field, and SVG has no magic/fixed-width binary structure.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

require_tool_or_skip payloadscan
PS="$(tool_cmd payloadscan)"

setup_workdir
IN="$WORKDIR/in.txt"
SVG="$WORKDIR/out.svg"

printf 'hello world\nsecond line' > "$IN"

run_generator make_svg_text.py "$SVG" "$IN"
assert_file_nonempty "$SVG" "generator wrote a non-empty SVG file"

explain "The output is an SVG document (XML text) containing the input lines."
assert_contains "$SVG" "<svg" "output contains an <svg> element"
assert_contains "$SVG" "hello world" "input text is embedded in the SVG"

explain "payloadscan shows the input text appears AFTER the fixed SVG preamble,"
explain "i.e. at a nonzero output offset -- output-only framing precedes it."
JS="$WORKDIR/payloadscan.json"
$PS --pair "$IN:$SVG" --json "$JS" >/dev/null
assert_eq "$(json_check "$JS" 'd["pairs"][0]["flags"]["has_raw_match"] is True')" 1 \
    "input text appears as a verbatim run inside the SVG"
assert_eq "$(json_check "$JS" 'int(d["pairs"][0]["matches"][0]["output_offset"], 16) > 0')" 1 \
    "the text lands after the SVG preamble (output offset > 0)"

# Intentionally NOT inferred: the leading offset is where the template literal
# ends, not a parsed header field; SVG is text with no magic/length/checksum.

finish
