# Tools

For the project overview, installation, development commands, and a full
analysis workflow, see `README.md`. This file is the detailed command guide.

Install locally with `python3 -m pip install -e .` to expose the `bindiffmap`,
`bindelta`, `genbytes`, and `mapranges` commands.

During local development before installation, use the module form with the
source path, for example `PYTHONPATH=src python3 -m bintools.bindiffmap ...`.

## genbytes

Deterministic input generator and manifested corpus builder. Use it to create
controlled binary inputs before running an unknown target program, especially
when you need planned variation in length, byte pattern, seed, or replicate
groups.

Emit one ad hoc input:

```
genbytes --length 16 --pattern fill --fill 0x41 --out probe.bin
```

Build a corpus and manifest:

```
genbytes --lengths 0-256:16 --pattern zeros,increment,random \
         --seeds 1,2 --out-dir corpus/
```

Corpus mode writes inputs under `corpus/inputs/` and records experiments in
`corpus/manifest.csv`. The manifest includes `input_path`, intended
`output_path`, generation parameters, scalar counts, and a SHA-256 fingerprint.
It does not run the target; a runner should execute the target once per manifest
row, write each result to `output_path`, and fill in `exit_code` and `status`.

## bindelta

Concrete byte-level diff between one base binary and one or more comparison
files. Use it after `bindiffmap` points at a variable region, or when you need
to distinguish in-place byte changes from insertions or deletions.

Compare one file against a base:

```
bindelta base.bin changed.bin
```

Force fixed-offset byte reporting and include XOR hints:

```
bindelta --mode offset --bytes --xor base.bin changed.bin
```

By default, `bindelta` uses fixed-offset comparison for equal-length files and
alignment-aware comparison for unequal-length files. Alignment output is
evidence, not proof; confirm suspected fields by varying one input axis at a
time.

## bindiffmap

Black-box binary format inference. Compares many sample files produced by an
unknown generator and emits byte/bit "confidence maps" that help identify
candidate fixed structure, input-derived data, padding, counters, checksums,
hashes, timestamps, salts, or encoded/compressed regions. Pure stdlib, no
dependencies.

### Recommended commands

First, test determinism: run the generator several times with IDENTICAL input
and compare the outputs.

```
bindiffmap --mode eq     same_input_*.bin -o deterministic.eq
bindiffmap --mode values same_input_*.bin -o deterministic.values
```

If identical inputs do not produce identical outputs, expect timestamps, salts,
randomness, counters, uninitialized memory, or environment-dependent fields. This
tells you whether later variance is input-driven or caused by non-input state —
do it before anything else.

Then generate a diverse corpus: vary input length (1, 2, 100, 1000 chars),
content (all-zeros, all-0x41, incrementing bytes), and boundary sizes (powers of
2). Then compare everything at once:

```
bindiffmap --mode eq     out_*.bin -o stable.eq
bindiffmap --mode values out_*.bin -o stable.values
bindiffmap --mode zero   out_*.bin -o always-zero.map
bindiffmap --mode fixed  out_*.bin -o stable-bits.map
```

Inspect any map with `od -A x -t x1z map.bin` (or `xxd`).

### Reading the maps

- `stable.eq` — 0xFF at offsets identical across all samples (candidate format
  scaffolding); 0x00 where bytes vary (likely data, but also checksums, hashes,
  timestamps, salts, counters, compressed/encoded regions, or length-sensitive
  cascades).
- `stable.values` — the actual stable byte (magic, version, delimiters) where
  offsets agree, else 0x00. AMBIGUOUS: a 0x00 means EITHER "variable" OR "stable
  and genuinely zero" — always read it next to `stable.eq` or `always-zero.map`.
- `always-zero.map` — 0xFF only where the byte is 0x00 in every sample (padding,
  reserved fields, high bytes of small ints).
- `stable-bits.map` — bit-level: each 1 bit is stable across all samples. Catches
  small-integer fields, e.g. a length byte whose top bits never change while the
  low bits track input size.

`--mode and` / `--mode or` bracket each bit (AND = bits set in every file, OR =
bits set in any); where they agree, the bit is fixed (`fixed` = `~(AND ^ OR)`).

### Length handling

Compares up to the SHORTEST file by default (safe). `--pad` extends to the
longest with `--pad-byte`; do NOT combine `--pad` with `--mode zero` or
`--mode values` (synthetic pad bytes get reported as real zeros).

### Filtering vs. accumulation

`--mask PRIORMAP` applies `result &= mask` bitwise. It is a FILTER for focusing
attention, NOT a statistical accumulator: a byte stable within two separate
batches can still differ between them, so `eq_old & eq_new` over-reports
stability. For corpus-wide-correct results across batches, either compare all
files in one invocation (above) or use `--accumulate`:

```
bindiffmap --mode eq batch1_*.bin -o run.eq --accumulate state
bindiffmap --mode eq batch2_*.bin -o run.eq --accumulate state
# ...repeat per batch; run.eq reflects the full corpus each time
```

`--accumulate` persists `state.{and,or,ref,eq}`, judging byte stability against a
saved reference snapshot (not by ANDing eq maps). One file per batch is allowed.
Partial state (some but not all four files) is a hard error. State tracks only
the common length across all batches — a shorter later batch truncates it.

Do NOT run multiple `--accumulate` processes against the same prefix
concurrently. `--mask` and `--accumulate` are mutually exclusive.

### Typical inference loop

1. Run the generator with varied inputs; collect outputs. Generate paired
   corpora that change one input property at a time: same length / different
   bytes, different length / same byte pattern, repeated identical input,
   boundary lengths, and high-entropy/random input. Isolating one axis at a time
   is what lets you attribute each variable region to a cause.
2. Build the four maps; read `stable.values` for candidate magic/version,
   `stable.eq` for the candidate structure skeleton, `always-zero.map` for
   candidate padding. Invariance across the corpus is evidence, not proof —
   a wider/more diverse corpus can still flip a "stable" byte.
3. For each variable region, vary one input axis at a time and diff to learn what
   drives it (length field? checksum? raw copy?). A region that changes on EVERY
   run even when structure is stable is a checksum/hash candidate — flag it.
4. Write up offsets as `[offset, length, role]` and validate by writing a parser.
