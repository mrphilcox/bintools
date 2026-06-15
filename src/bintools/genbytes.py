#!/usr/bin/env python3
# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""genbytes -- deterministic input generator and manifested corpus builder.

Two modes:

  Single (ad hoc): emit one input to stdout or a file.
      genbytes --length 16 --pattern fill --fill 0x41 > probe.bin

  Corpus (the real job): generate a planned sweep of inputs AND a manifest
      that records every experiment, so the downstream tools have ground
      truth to correlate against.
      genbytes --lengths 0-256:16 --pattern zeros,increment,random \\
               --seeds 1,2 --out-dir corpus/

WHY A MANIFEST, NOT JUST BYTES
  fieldscan can only confirm "this u32 == output length" if the corpus
  contains many DISTINCT lengths; a length that never varies is
  indistinguishable from a constant. So genbytes is built around designed
  variance: sweep length (and other axes) on purpose, and write down what
  each sample is. bindiffmap/offsetstats likewise need to separate
  executable jitter (timestamps, salts) from input-driven variance -- that
  is what replicate groups are for.

MANIFEST (corpus/manifest.csv) -- a record of experiments, not just inputs:
  sample_id        stable join key; downstream tools join outputs on this
  input_path       path to the input, relative to the manifest
  output_path      where the runner should write this sample's output
  replicate_group  samples sharing identical input bytes (jitter probes)
  pattern, seed, fill, length    generation parameters
  zero_count, nonzero_count, distinct_bytes    input scalars that vary and
                   are always well-defined (text-shaped scalars like word
                   count are deliberately omitted from v1)
  sha256           input fingerprint for verification/dedup
  exit_code, status   LEFT BLANK -- the runner fills these after running the
                   target, so a crashed/rejected run is recorded as invalid
                   rather than mistaken for a zero-length sample

RUNNER CONTRACT
  For each manifest row: run the target on input_path, write its output to
  output_path, and record exit_code/status. Replicate rows share input bytes
  (one input file) but get distinct output_paths, so diffing their outputs
  exposes non-input variance before any field is attributed to the input.

DETERMINISM
  Every pattern is a pure function of its parameters. The `random`/`ascii`
  patterns use a SHA-256 counter-mode keystream seeded by --seed, so a corpus
  is byte-reproducible on any machine and any Python version, independent of
  global RNG state.

This is an input-side tool only: it never runs the target.
genbytes creates inputs/ and manifest.csv inside --out-dir. It also creates
the static parent of output_path if that directory does not contain
per-sample placeholders (e.g. "outputs/" for the default template). If
output_path contains per-sample dynamic directories (e.g.
"outputs/run-{sample_id}/out.bin"), the runner must create those
subdirectories before writing. The runner is responsible for executing the
target once per manifest row, writing each sample's result to output_path,
and filling in the exit_code and status columns. All paths in the manifest
are relative to the manifest's own directory."""

import argparse
import csv
import hashlib
import os
import sys

PATTERNS = ("zeros", "fill", "increment", "random", "ascii")
DETERMINISTIC = {"zeros", "fill", "increment"}  # seed-independent
MANIFEST_FIELDS = [
    "sample_id", "input_path", "output_path", "replicate_group",
    "pattern", "seed", "fill", "length",
    "zero_count", "nonzero_count", "distinct_bytes", "sha256",
    "exit_code", "status",
]


def warn(msg):
    print("genbytes: warning: " + msg, file=sys.stderr)


def die(msg):
    print("genbytes: error: " + msg, file=sys.stderr)
    sys.exit(2)


def keystream(seed, n):
    """Deterministic, portable keystream: SHA-256(seed || counter)."""
    out = bytearray()
    ctr = 0
    s = int(seed).to_bytes(8, "little", signed=True)
    while len(out) < n:
        out += hashlib.sha256(s + ctr.to_bytes(8, "little")).digest()
        ctr += 1
    return bytes(out[:n])


def gen_bytes(pattern, length, seed, fill, inc_start):
    if pattern == "zeros":
        return bytes(length)
    if pattern == "fill":
        return bytes([fill]) * length
    if pattern == "increment":
        return bytes((inc_start + i) & 0xFF for i in range(length))
    if pattern == "random":
        return keystream(seed, length)
    if pattern == "ascii":
        return bytes(0x20 + (b % 95) for b in keystream(seed, length))
    die("unknown pattern %r" % pattern)


def parse_lengths(spec):
    """Parse 'A,B,C-D:STEP' into a sorted list of distinct lengths."""
    out = set()
    for tok in spec.split(","):
        tok = tok.strip()
        if not tok:
            continue
        if "-" in tok:
            rng, _, step = tok.partition(":")
            a_s, _, b_s = rng.partition("-")
            try:
                a, b = int(a_s, 0), int(b_s, 0)
                step = int(step, 0) if step else 1
            except ValueError:
                die("bad length token %r" % tok)
            if step <= 0:
                die("bad length token %r (step must be > 0)" % tok)
            if b < a:
                die("bad length token %r (end < start)" % tok)
            out.update(range(a, b + 1, step))
        else:
            try:
                out.add(int(tok, 0))
            except ValueError:
                die("bad length token %r" % tok)
    lengths = sorted(out)
    if any(L < 0 for L in lengths):
        die("lengths must be >= 0")
    return lengths


def parse_int_list(spec):
    vals = []
    for tok in spec.split(","):
        tok = tok.strip()
        if not tok:
            continue
        try:
            vals.append(int(tok, 0))
        except ValueError:
            die("bad integer %r" % tok)
    return vals


def parse_fill(s):
    try:
        v = int(s, 0)
    except ValueError:
        die("bad --fill %r (expected a byte, e.g. 0x41 or 65)" % s)
    if not 0 <= v <= 255:
        die("--fill must be 0..255")
    return v


def scalars(data):
    zero = data.count(0)
    return {
        "zero_count": zero,
        "nonzero_count": len(data) - zero,
        "distinct_bytes": len(set(data)),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def token_for(pattern, fill):
    return ("fill%02x" % fill) if pattern == "fill" else pattern


def make_base_id(pattern, length, seed, fill, padw):
    parts = [token_for(pattern, fill), "len%0*d" % (padw, length)]
    if seed is not None:
        parts.append("s%d" % seed)
    return "_".join(parts)


def build_plan(patterns, lengths, seeds, fill, inc_start, replicates, padw,
               output_template):
    """Cross product of pattern x length x seed, expanded by replicates."""
    plan = []
    for pattern in patterns:
        seed_list = [None] if pattern in DETERMINISTIC else seeds
        for length in lengths:
            for seed in seed_list:
                base_id = make_base_id(pattern, length, seed, fill, padw)
                for r in range(replicates):
                    sid = base_id if replicates == 1 else "%s_r%d" % (base_id, r)
                    plan.append({
                        "base_id": base_id,
                        "sample_id": sid,
                        "replicate_group": base_id,
                        "pattern": pattern,
                        "length": length,
                        "seed": seed,
                        "fill": fill if pattern == "fill" else None,
                        "inc_start": inc_start,
                        "output_path": output_template.format(sample_id=sid),
                    })
    return plan


def write_single(data, out_path):
    if out_path:
        tmp = out_path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, out_path)
    else:
        sys.stdout.buffer.write(data)
        sys.stdout.buffer.flush()


def write_corpus(plan, out_dir, force, dry_run, output_template):
    manifest_path = os.path.join(out_dir, "manifest.csv")
    n_files = len({s["base_id"] for s in plan})

    if dry_run:
        print("# dry run: %d manifest rows, %d unique input files"
              % (len(plan), n_files))
        lengths = sorted({s["length"] for s in plan})
        pats = sorted({s["pattern"] for s in plan})
        print("# patterns: %s" % ", ".join(pats))
        print("# lengths: %s%s" % (lengths[:12], " ..." if len(lengths) > 12 else ""))
        for s in plan[:10]:
            print("  %s -> %s" % (s["sample_id"], s["output_path"]))
        if len(plan) > 10:
            print("  ... (%d more)" % (len(plan) - 10))
        return

    if os.path.exists(manifest_path) and not force:
        die("%s already exists (use --force to overwrite; this protects a "
            "runner-augmented manifest)" % manifest_path)

    inputs_dir = os.path.join(out_dir, "inputs")
    os.makedirs(inputs_dir, exist_ok=True)

    # Pre-create the output directory recorded in the manifest if it is
    # static (i.e. not per-sample).  We split on {sample_id} to find the
    # fixed prefix: for "outputs/{sample_id}.out" this creates out_dir/outputs/;
    # for "outputs/run-{sample_id}/out.bin" this still creates out_dir/outputs/
    # but not the per-sample subdirs -- the runner must create those.
    prefix = output_template.split("{sample_id}", 1)[0]
    template_dir = os.path.dirname(prefix)
    if template_dir:
        os.makedirs(os.path.join(out_dir, template_dir), exist_ok=True)

    cache = {}  # base_id -> (input_path_rel, scalars dict)
    rows = []
    for s in plan:
        bid = s["base_id"]
        if bid not in cache:
            data = gen_bytes(s["pattern"], s["length"], s["seed"],
                             s["fill"] if s["fill"] is not None else 0,
                             s["inc_start"])
            ip_rel = "inputs/%s.bin" % bid
            tmp = os.path.join(out_dir, ip_rel) + ".tmp"
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, os.path.join(out_dir, ip_rel))
            cache[bid] = (ip_rel, scalars(data))
        ip_rel, sc = cache[bid]
        rows.append({
            "sample_id": s["sample_id"],
            "input_path": ip_rel,
            "output_path": s["output_path"],
            "replicate_group": s["replicate_group"],
            "pattern": s["pattern"],
            "seed": "" if s["seed"] is None else s["seed"],
            "fill": "" if s["fill"] is None else "0x%02x" % s["fill"],
            "length": s["length"],
            "zero_count": sc["zero_count"],
            "nonzero_count": sc["nonzero_count"],
            "distinct_bytes": sc["distinct_bytes"],
            "sha256": sc["sha256"],
            "exit_code": "",
            "status": "",
        })

    tmp = manifest_path + ".tmp"
    with open(tmp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=MANIFEST_FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, manifest_path)
    print("wrote %d input files and %d manifest rows to %s"
          % (n_files, len(rows), out_dir))


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="genbytes",
        description="Deterministic input generator and manifested corpus "
                    "builder for examining binary files and byte streams.")
    p.add_argument("--pattern", default="zeros",
                   help="comma list of: %s (default: zeros)" % ", ".join(PATTERNS))
    p.add_argument("--length", type=int, help="single-mode length in bytes")
    p.add_argument("--lengths", help="corpus length spec, e.g. 0-256:16,512,1024")
    p.add_argument("--seeds", default="0",
                   help="comma list of seeds for random/ascii (default: 0)")
    p.add_argument("--fill", default="0xff",
                   help="byte for the fill pattern (default: 0xff)")
    p.add_argument("--increment-start", type=int, default=0,
                   help="starting value for the increment pattern (default: 0)")
    p.add_argument("--replicates", type=int, default=1,
                   help="emit N rows per sample sharing identical input bytes, "
                        "for jitter probing (default: 1)")
    p.add_argument("--out", metavar="FILE", help="single-mode output file "
                   "(default: stdout)")
    p.add_argument("--out-dir", metavar="DIR", help="corpus mode: write inputs "
                   "and manifest.csv here")
    p.add_argument("--output-template", default="outputs/{sample_id}.out",
                   help="manifest output_path template (default: "
                        "outputs/{sample_id}.out)")
    p.add_argument("--force", action="store_true",
                   help="overwrite an existing manifest")
    p.add_argument("--dry-run", action="store_true",
                   help="corpus mode: print the plan without writing")
    args = p.parse_args(argv)

    patterns = [x.strip() for x in args.pattern.split(",") if x.strip()]
    for pat in patterns:
        if pat not in PATTERNS:
            die("unknown pattern %r (choose from %s)" % (pat, ", ".join(PATTERNS)))
    fill = parse_fill(args.fill)
    seeds = parse_int_list(args.seeds) or [0]
    if args.replicates < 1:
        die("--replicates must be >= 1")
    if "{sample_id}" not in args.output_template:
        die("--output-template must contain {sample_id}")

    corpus_mode = args.out_dir is not None
    if corpus_mode and args.out:
        die("--out is for single mode; corpus mode writes into --out-dir")

    if corpus_mode:
        if args.lengths is None and args.length is None:
            die("corpus mode needs --lengths (or --length)")
        lengths = (parse_lengths(args.lengths) if args.lengths is not None
                   else [args.length])
        if not lengths:
            die("no lengths to generate")
        padw = max(6, len(str(max(lengths))))
        plan = build_plan(patterns, lengths, seeds, fill,
                          args.increment_start, args.replicates, padw,
                          args.output_template)
        write_corpus(plan, args.out_dir, args.force, args.dry_run,
                     args.output_template)
    else:
        # single mode: exactly one sample
        if args.lengths is not None:
            lengths = parse_lengths(args.lengths)
            if len(lengths) != 1:
                die("single mode needs one length; use --out-dir for a sweep")
            length = lengths[0]
        elif args.length is not None:
            length = args.length
        else:
            die("provide --length (single mode) or --lengths + --out-dir (corpus)")
        if length < 0:
            die("--length must be >= 0")
        if len(patterns) != 1:
            die("single mode needs one pattern; use --out-dir for multiple")
        if len(seeds) != 1:
            die("single mode needs one seed; use --out-dir for multiple")
        if args.replicates != 1:
            die("--replicates only applies in corpus mode (--out-dir)")
        data = gen_bytes(patterns[0], length, seeds[0], fill,
                         args.increment_start)
        write_single(data, args.out)


if __name__ == "__main__":
    try:
        main()
    except BrokenPipeError:
        # Downstream (e.g. the target executable, or `head`) closed the pipe.
        # Redirect stdout to devnull so the interpreter's exit-flush is silent.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.exit(0)
