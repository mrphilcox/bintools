#!/usr/bin/env python3
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""
bindiffmap - Build confidence maps of an unknown binary format by comparing
multiple sample files byte-by-byte (and bit-by-bit).

Modes:
  --mode eq      Stability map: 0xFF where ALL inputs agree at that offset, else 0x00.
  --mode values  Same-value map: the actual byte where ALL inputs agree, else 0x00.
                 View with xxd/od to read out magic bytes, version fields, static
                 strings, and padding directly. AMBIGUOUS for real zero bytes:
                 0x00 means EITHER "variable here" OR "stable and actually 0x00",
                 so interpret it together with --mode eq or --mode zero.
  --mode and     Bitwise-AND accumulation: a bit is 1 only if set in EVERY input.
  --mode or      Bitwise-OR  accumulation: a bit is 1 if set in ANY input.
                 (AND==OR for a given bit  =>  that bit is fixed across all inputs.)
  --mode fixed   Fixed-bit map: each output bit is 1 if that bit is identical
                 across all inputs, else 0. Computed as ~(AND ^ OR).
  --mode zero    Zero-field map: 0xFF where the byte is 0x00 in EVERY input, else 0x00.

Masking / filtering:
  A previously produced map can be supplied with --mask, applied bitwise:
  result[i] &= mask[i]. Offsets past the end of the mask are zeroed.

  --mask is a FILTER, not a full statistical accumulator. It suppresses offsets
  or bits already known to vary, but it cannot prove corpus-wide stability: a
  byte (or bit) that is stable WITHIN two separate batches may still differ
  BETWEEN them. For example eq(A,B)=0xFF and eq(C,D)=0xFF can both hold while
  A,B,C,D together are not stable -- so eq_old & eq_new wrongly stays 0xFF.
  Mask-style chaining is safe for mask-like outputs (eq, zero, fixed). For
  --mode values, only use an eq-style (0x00/0xFF) mask to suppress variable
  offsets; a partial bit mask would silently clear bits of the displayed values.

  For exact corpus-wide results, either compare ALL files in one invocation
  (simplest -- see below), or use --accumulate to maintain proper incremental
  state across batches.

Recommended workflow (no accumulation pitfalls -- compare everything at once):
  bindiffmap --mode eq     out_*.bin -o stable.eq
  bindiffmap --mode values out_*.bin -o stable.values
  bindiffmap --mode zero   out_*.bin -o always-zero.map
  bindiffmap --mode fixed  out_*.bin -o stable-bits.map

True incremental accumulation:
  --accumulate STATE_PREFIX maintains correct cross-batch state so you need not
  keep every file. It persists an AND map, an OR map, a reference-value snapshot,
  and an eq map, updating them as:
      and_acc &= and_new ;  or_acc |= or_new ;  fixed = ~(and_acc ^ or_acc)
      eq_acc[i] stays set only while every new file matches the saved reference[i]
  On the first batch the state is seeded; on later batches it is loaded, updated,
  and rewritten. The chosen --mode map is still written to -o, now reflecting the
  full accumulated corpus rather than just the current batch. A single file per
  batch is allowed in this mode. Partial/corrupt state (some but not all four
  files present) is an error rather than a silent reseed.

  Accumulator state is kept only for the common length shared by ALL processed
  batches. If a later batch is shorter, state is truncated to that length and
  trailing information is lost permanently -- relevant for variable-length tails.

  Caveats: each state file is written atomically (temp + rename), but the four
  files are NOT updated atomically as a group; an interruption mid-update could
  leave them at mixed generations. Acceptable for interactive use. Also, do NOT
  run multiple --accumulate processes against the same STATE_PREFIX concurrently.

Length handling:
  Files of differing length are compared up to the SHORTEST length by default,
  which is the safe choice. --pad instead extends every file to the LONGEST
  length using --pad-byte (default 0x00).

  WARNING: padded bytes are synthetic. Do NOT use --pad with --mode zero (or
  --mode values) unless you intend missing trailing bytes to be treated as the
  pad byte -- it will otherwise report a trailing region as "always zero".
"""

import argparse
import os
import sys
from functools import reduce


def read_file(path):
    with open(path, "rb") as f:
        return f.read()


def write_file_atomic(path, data):
    """Write via temp file + rename so an interrupted run can't corrupt state."""
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def byte_arg(x):
    """Parse and validate a byte value (accepts 0x.., 0o.., decimal)."""
    v = int(x, 0)
    if not 0 <= v <= 0xFF:
        raise argparse.ArgumentTypeError("must be in range 0x00..0xff")
    return v


def align(buffers, pad, pad_byte):
    if not buffers:
        return buffers, 0
    if pad:
        n = max(len(b) for b in buffers)
        return [b + bytes([pad_byte]) * (n - len(b)) for b in buffers], n
    n = min(len(b) for b in buffers)
    return [b[:n] for b in buffers], n


def map_eq(buffers, n):
    """0xFF where every buffer agrees at offset i, else 0x00."""
    out = bytearray(n)
    for i in range(n):
        ref = buffers[0][i]
        out[i] = 0xFF if all(b[i] == ref for b in buffers) else 0x00
    return out


def map_values(buffers, n):
    """The agreed byte value where every buffer agrees at offset i, else 0x00."""
    out = bytearray(n)
    for i in range(n):
        ref = buffers[0][i]
        out[i] = ref if all(b[i] == ref for b in buffers) else 0x00
    return out


def map_and(buffers, n):
    """Bitwise AND across all buffers (bit set only if set in every file)."""
    return bytearray(reduce(lambda a, b: a & b, (buf[i] for buf in buffers)) for i in range(n))


def map_or(buffers, n):
    """Bitwise OR across all buffers (bit set if set in any file)."""
    return bytearray(reduce(lambda a, b: a | b, (buf[i] for buf in buffers)) for i in range(n))


def map_fixed(buffers, n):
    """Each output bit is 1 if that bit is identical across all buffers.
    A bit is fixed iff AND and OR agree on it: ~(AND ^ OR)."""
    a = map_and(buffers, n)
    o = map_or(buffers, n)
    return bytearray((~(a[i] ^ o[i])) & 0xFF for i in range(n))


def map_zero(buffers, n):
    """0xFF where the byte is 0x00 in every buffer, else 0x00."""
    out = bytearray(n)
    for i in range(n):
        out[i] = 0xFF if all(b[i] == 0x00 for b in buffers) else 0x00
    return out


def apply_mask(result, mask, n):
    """Apply mask bitwise. Offsets beyond the mask are zeroed.
    Works for whole-byte maps (0x00/0xFF) and bit-level maps alike."""
    m = min(n, len(mask))
    for i in range(m):
        result[i] &= mask[i]
    for i in range(m, n):
        result[i] = 0x00
    return result


def _acc_paths(prefix):
    return {
        "and": prefix + ".and",
        "or": prefix + ".or",
        "ref": prefix + ".ref",      # reference-value snapshot (first byte ever seen)
        "eq": prefix + ".eq",        # byte-level stability vs. that reference
    }


def update_accumulator(prefix, buffers, n):
    """Maintain correct cross-batch state. Returns (dict of accumulator maps, n),
    each truncated to the common length shared by all processed batches.

    Byte stability is judged against a persisted reference snapshot, NOT by
    ANDing per-batch eq maps -- that is what makes this corpus-wide-correct.
    """
    paths = _acc_paths(prefix)
    and_new = map_and(buffers, n)
    or_new = map_or(buffers, n)

    exists = {k: os.path.exists(paths[k]) for k in ("and", "or", "ref", "eq")}
    if any(exists.values()) and not all(exists.values()):
        missing = [paths[k] for k, v in exists.items() if not v]
        raise RuntimeError(
            f"incomplete accumulator state for prefix '{prefix}'; missing: {missing}. "
            f"Remove the partial state files to start fresh.")
    seeded = all(exists.values())

    if not seeded:
        and_acc = bytearray(and_new)
        or_acc = bytearray(or_new)
        ref = bytearray(buffers[0][:n])
        eq_acc = map_eq(buffers, n)        # stability within this first batch
    else:
        prev_and = read_file(paths["and"])
        prev_or = read_file(paths["or"])
        ref = bytearray(read_file(paths["ref"]))
        prev_eq = read_file(paths["eq"])
        m = min(n, len(prev_and), len(prev_or), len(ref), len(prev_eq))
        # truncate everything to the common length so far
        n = m
        and_acc = bytearray(prev_and[i] & and_new[i] for i in range(n))
        or_acc = bytearray(prev_or[i] | or_new[i] for i in range(n))
        ref = ref[:n]
        eq_acc = bytearray(n)
        for i in range(n):
            still = prev_eq[i] == 0xFF and all(b[i] == ref[i] for b in buffers)
            eq_acc[i] = 0xFF if still else 0x00

    fixed_acc = bytearray((~(and_acc[i] ^ or_acc[i])) & 0xFF for i in range(n))

    write_file_atomic(paths["and"], and_acc)
    write_file_atomic(paths["or"], or_acc)
    write_file_atomic(paths["ref"], ref)
    write_file_atomic(paths["eq"], eq_acc)

    return {"and": and_acc, "or": or_acc, "eq": eq_acc, "fixed": fixed_acc,
            "values": bytearray(ref[i] if eq_acc[i] else 0x00 for i in range(n)),
            "zero": bytearray(0xFF if (eq_acc[i] and ref[i] == 0x00) else 0x00 for i in range(n))}, n


def summarize(mode, data):
    total = len(data)
    nonzero = sum(1 for b in data if b)
    pct = (100.0 * nonzero / total) if total else 0.0
    print(f"  {mode:>6}: {nonzero}/{total} bytes non-zero ({pct:.1f}%)", file=sys.stderr)
    if mode in ("and", "or", "fixed"):
        bits = sum(b.bit_count() for b in data)
        bittotal = total * 8
        bpct = (100.0 * bits / bittotal) if bittotal else 0.0
        print(f"  {'bits':>6}: {bits}/{bittotal} bits set ({bpct:.1f}%)", file=sys.stderr)


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="bindiffmap",
        description="Binary diff-map: byte/bit stability analysis across sample files.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("files", nargs="+",
                   help="Sample files to compare; normally two or more, one allowed with --accumulate.")
    p.add_argument("-o", "--output", required=True, help="Output map file path.")
    p.add_argument("--mode", choices=["eq", "values", "and", "or", "fixed", "zero"],
                   default="eq", help="Comparison mode (default: eq).")
    p.add_argument("--mask", help="Prior map; applied bitwise (result &= mask). A filter, not an accumulator.")
    p.add_argument("--accumulate", metavar="STATE_PREFIX",
                   help="Maintain correct cross-batch state files (STATE_PREFIX.and/.or/.ref/.eq). "
                        "The -o map reflects the full accumulated corpus.")
    p.add_argument("--pad", action="store_true",
                   help="Pad short files to the longest length instead of truncating.")
    p.add_argument("--pad-byte", type=byte_arg, default=0x00,
                   help="Byte value used for padding (default 0x00).")
    args = p.parse_args(argv)

    if args.mask and args.accumulate:
        p.error("--mask and --accumulate are mutually exclusive")

    if args.accumulate:
        if len(args.files) < 1:
            p.error("need at least one file with --accumulate")
    elif len(args.files) < 2:
        p.error("need at least two files to compare")

    if args.pad and args.mode in ("zero", "values"):
        print("Warning: --pad with --mode {} treats synthetic pad bytes as real data; "
              "trailing regions may be misreported.".format(args.mode), file=sys.stderr)

    buffers = [read_file(f) for f in args.files]
    buffers, n = align(buffers, args.pad, args.pad_byte)
    if n == 0:
        p.error("aligned length is zero (empty input?)")

    if args.accumulate:
        try:
            acc, n = update_accumulator(args.accumulate, buffers, n)
        except RuntimeError as e:
            p.error(str(e))
        result = acc[args.mode]
    else:
        fn = {"eq": map_eq, "values": map_values, "and": map_and,
              "or": map_or, "fixed": map_fixed, "zero": map_zero}[args.mode]
        result = fn(buffers, n)

        if args.mask:
            mask = read_file(args.mask)
            result = apply_mask(result, mask, n)

    with open(args.output, "wb") as f:
        f.write(result)

    print(f"Compared {len(args.files)} files, aligned length {n} bytes, mode={args.mode}",
          file=sys.stderr)
    summarize(args.mode, result)
    print(f"Wrote {args.output}", file=sys.stderr)


if __name__ == "__main__":
    main()
