# Black-Box Binary Format Inference Toolkit Roadmap

> **Historical design notes.** This captures the original tool set and planned
> implementation order. It is kept for context and is **not** authoritative for
> the current state — see [`TOOLS.md`](TOOLS.md) for the tools that ship today
> and [`TODO.md`](TODO.md) for the current backlog. Tools listed here as
> "planned" may already be implemented (e.g. `offsetstats`, `layoutcheck`) or may
> remain future ideas.

This document captures the originally agreed set of tools, their purpose, and the planned implementation order.

## Design Philosophy

The toolkit is divided into two categories:

### Exact tools
These report facts directly observable from the corpus.

- bindiffmap
- mapranges
- offsetstats
- bytehist
- hexsummary

### Inferential tools
These generate hypotheses and must expose enough evidence for the user to validate or reject the conclusion.

- bindelta
- fieldprobe
- scalarmap
- structscan

General rule:

> Exact tools report facts.
>
> Inferential tools report candidates, confidence, and contrary evidence.

---

# Existing Tool

## 1. bindiffmap

Status: Implemented

Purpose:

Compare many binary files and generate byte-level and bit-level stability maps.

Outputs:

- eq map
- values map
- zero map
- and map
- or map
- fixed-bit map

Primary questions answered:

- What bytes are stable?
- What bytes vary?
- Which bits remain fixed?
- Which regions are always zero?

---

# Planned Implementation Order

## 2. mapranges

Status: Implemented

Purpose:

Convert a bindiffmap output map into contiguous labeled spans.

Example:

```text
0x00000000..0x00000008  STABLE    len=8
0x00000008..0x00000010  VARIABLE  len=8
```

Questions answered:

- Where are the stable regions?
- Where are the variable regions?
- How large is each structural region?

Notes:

- Exact tool.
- Produces format-spec skeletons.
- Supports relabeling for non-eq maps.
- Supports displaying invariant bytes via --ref.

---

## 3. genbytes.py

Purpose:

Generate controlled binary input samples for experiments.

Examples:

- all zeros
- repeated byte patterns
- incrementing bytes
- random data with reproducible seeds
- length sweeps

Questions answered:

- How do we systematically generate test corpora?
- How do we ensure experiments are repeatable?

Future:

May generate manifests describing sample metadata for use by scalarmap.

---

## 4. bindelta.py

Purpose:

Compare two files and identify changes.

Primary feature:

Alignment-aware diffing capable of identifying:

- insertions
- deletions
- substitutions

Questions answered:

- What changed?
- Did the structure shift?
- Was data inserted or removed?

Important design notes:

- Default mode should be auto.
- Equal-length files use exact offset comparison.
- Alignment algorithms are only used when needed.
- Alignment output should expose uncertainty when noisy.

Category:

Inferential tool.

---

## 5. offsetstats.py

Purpose:

Compute per-offset statistics across a corpus.

Metrics:

- distinct value count
- entropy
- value frequency
- stable-bit counts
- renderable maps

Questions answered:

- How variable is each offset?
- Is this region low-entropy or high-entropy?
- Does an offset behave like a flag, counter, or random data?

May also provide:

```text
--render entropy
--render distinct
```

instead of separate visualization tools.

---

## 6. Shared runscan primitive

Purpose:

Internal helper used by multiple tools.

Detects:

- zero runs
- repeated-byte runs
- printable ASCII runs
- low/high entropy windows
- repeated blocks

Not necessarily a standalone command.

---

## 7. hexsummary.py

Purpose:

Provide a concise first-look summary of a single file.

Questions answered:

- What does this file look like at a glance?
- Are there obvious strings, padding, or structured regions?

Built on top of runscan.

Category:

Exact tool.

---

## 8. structscan.py

Purpose:

Search a binary file for likely structural clues.

Potential detections:

- length-like integers
- offset-like integers
- repeated records
- ASCII regions
- padding
- alignment patterns

Questions answered:

- What structures might exist in this file?

Important:

Should remain intentionally narrow to avoid becoming a grab-bag scanner.

Category:

Inferential tool.

---

## 9. fieldprobe.py

Purpose:

Actively discover causal relationships between inputs and outputs.

Method:

- mutate one input field
- generate output
- compare against baseline
- summarize affected output regions

Questions answered:

- Which output bytes depend on which input bytes?
- Is a region a checksum?
- Is a region copied directly from input?
- Does a mutation trigger widespread changes?

Depends heavily on bindelta machinery.

Category:

Inferential tool.

---

## 10. scalarmap.py

Purpose:

Correlate candidate integer fields against known corpus properties.

Candidate scalars:

- input length
- output length
- metadata-provided values

Questions answered:

- Is this field a length?
- Is this field a count?
- Is this field an offset?
- Is this field derived from another scalar?

Important design requirements:

- Report support counts.
- Report scalar variance.
- Avoid overconfidence from coincidental matches.
- Treat findings as hypotheses rather than proof.

Category:

Inferential tool.

---

# Conceptual Coverage

| Question | Tool |
|----------|------|
| What can I generate? | genbytes |
| What is stable? | bindiffmap, mapranges |
| What changed? | bindelta |
| Did the structure shift? | bindelta |
| What kind of data is this? | bytehist, hexsummary, offsetstats |
| What structural clues exist? | structscan |
| Which input affects which output? | fieldprobe |
| What do scalar fields mean? | scalarmap |

---

# Future / Optional

## bytehist.py

Useful but lower priority.

Purpose:

Compute file-wide byte frequency histograms.

Questions answered:

- Does the file resemble text?
- Does it resemble compressed data?
- Does it resemble encrypted data?
- Is it dominated by padding?

May be implemented whenever first-look classification becomes valuable.
