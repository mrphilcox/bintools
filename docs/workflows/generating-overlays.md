# Generating overlays for a hex viewer

Once a layout validates (see [validating-layouts.md](validating-layouts.md)), you can
turn it into a visual annotation of a specific file. `layoutcheck --overlay-out`
writes a `layout-overlay-v1` JSON document describing each field as a byte range with
a label, type, decoded value, and status. The sibling **multihex** hex viewer loads
that JSON and paints the ranges over the same bytes.

The relationship is a short pipeline:

```
layout spec + one binary file  ->  layoutcheck --overlay-out  ->  overlay JSON  ->  multihex
```

This guide is the practical, user-level view. For the formal field-by-field schema —
every key, vocabulary, and invariant — see
[../layout-overlay-v1.md](../layout-overlay-v1.md); this page links to it rather than
restating it.

## Exporting an overlay

The overlay describes **one** file, so pass a single sample:

```sh
python3 tests/integration/generators/make_odd_corpus.py /tmp/odd
cd /tmp/odd
layoutcheck odd_0.bin --layout layout.json --overlay-out odd_0.overlay.json --no-text
```

The command prints `layoutcheck: 1 file(s), 1 ok, 0 failed` on stderr and writes
`odd_0.overlay.json`. Here is the real, complete file:

```json
{
  "schema": {
    "name": "bintools.layout-overlay",
    "version": 1
  },
  "name": "odd",
  "source_file": "odd_0.bin",
  "source_size": 18,
  "source_sha256": "6dd0b4e0b3ac3124b9e51d889722e0d529c835543ae414bb7afe080a1bde50fc",
  "ranges": [
    {
      "path": "magic",
      "offset": 0,
      "label": "magic",
      "length": 3,
      "kind": "identifier",
      "type": "bytes",
      "expected_hex": "4f4444",
      "raw_hex_preview": "4f4444",
      "status": "ok"
    },
    {
      "path": "version",
      "offset": 3,
      "label": "version",
      "length": 1,
      "kind": "integer",
      "type": "u8",
      "decoded": 1,
      "expected_hex": "01",
      "raw_hex_preview": "01",
      "status": "ok"
    },
    {
      "path": "count",
      "offset": 4,
      "label": "count",
      "length": 2,
      "kind": "count",
      "type": "u16be",
      "decoded": 1,
      "raw_hex_preview": "0001",
      "status": "unchecked"
    },
    {
      "path": "flags",
      "offset": 6,
      "label": "flags",
      "length": 1,
      "kind": "integer",
      "type": "u8",
      "decoded": 0,
      "raw_hex_preview": "00",
      "status": "unchecked"
    },
    {
      "path": "noisy",
      "offset": 7,
      "label": "noisy",
      "length": 4,
      "kind": "integer",
      "type": "u32le",
      "decoded": 1780500000,
      "raw_hex_preview": "2046206a",
      "status": "unchecked"
    },
    {
      "path": "reserved",
      "offset": 11,
      "label": "reserved",
      "length": 1,
      "kind": "padding",
      "type": "bytes",
      "expected_hex": "00",
      "raw_hex_preview": "00",
      "status": "ok"
    },
    {
      "path": "records[0].length",
      "offset": 12,
      "label": "length",
      "length": 1,
      "kind": "length",
      "type": "u8",
      "decoded": 4,
      "raw_hex_preview": "04",
      "status": "unchecked"
    },
    {
      "path": "records[0].payload",
      "offset": 13,
      "label": "payload",
      "length": 4,
      "kind": "bytes",
      "type": "bytes",
      "raw_hex_preview": "61616161",
      "status": "unchecked"
    },
    {
      "path": "records[0].padding",
      "offset": 17,
      "label": "padding",
      "length": 1,
      "kind": "padding",
      "type": "bytes",
      "expected_hex": "00",
      "raw_hex_preview": "00",
      "status": "ok"
    }
  ],
  "diagnostics": []
}
```

## How to read it

Each entry in `ranges` is one field, painted over `offset .. offset+length`:

- **`path`** — the field's name; repeat records get indexed paths like
  `records[0].length`, so every range is uniquely addressable.
- **`type`** — the concrete on-the-wire type. Note it carries endianness:
  `count` is `u16be` (our big-endian override) while `noisy` is `u32le`.
- **`decoded`** — the value the field parsed to (`count` = 1, `noisy` = 1780500000).
- **`kind`** — a semantic hint (`identifier`, `count`, `length`, `padding`, …) a
  viewer can use for coloring.
- **`status`** — `ok` when a constraint was checked and held (the magic matched its
  `value_hex`), `unchecked` when the field had no constraint to verify, `error` when a
  constraint failed.

The `source_size` and `source_sha256` pin the overlay to one exact file, so a viewer
can refuse to render it against the wrong bytes.

## Overlays are produced even on failure

`--overlay-out` writes an overlay even when validation fails — the failing range gets
`"status": "error"` and the mismatch is recorded in the top-level `diagnostics`. That
makes the overlay a debugging aid: you can open a *non-conforming* file and see
exactly which range broke, rather than just reading a console error.

## Opening it in multihex

**multihex** is a separate hex viewer that consumes this format. Point it at the same
binary and the overlay JSON, and it annotates the bytes with the labels, types, and
decoded values above. Because the overlay is a plain, versioned JSON contract, any
tool can produce or consume it — `bintools` is just one producer. The schema is
maintained byte-for-byte in step with multihex; the authoritative definition lives in
[../layout-overlay-v1.md](../layout-overlay-v1.md).

## Notes and limits

- One file per export. Passing multiple files with `--overlay-out` is an error
  (exit `2`) — overlays annotate a single concrete file.
- `--overlay-out -` writes the overlay to stdout (handy for piping).
- The overlay reflects *your* layout. It's a visualization of a hypothesis, not an
  independent discovery of structure — keep validating against more samples.
