# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Shared helpers for the opt-in performance lane.

This lane catches complexity-class regressions (an O(n) path silently becoming
O(n^2)) and catastrophic slowdowns. It is NOT a micro-benchmark suite and makes
no absolute wall-clock assertions: every guard is scale-relative (e.g. "a 10x
larger input must not cost more than ~50x the runtime").

The module provides:

* env-driven scale tiers (a small laptop-friendly default and a heavier local
  tier), selected by ``BINTOOLS_PERF_SCALE``, with hard caps so a stray override
  cannot fill a disk;
* deterministic fixture generation that reuses ``bintools.genbytes`` and its
  SHA-256 keystream rather than committing large binaries;
* a best-of-N wall-clock timer (``time.perf_counter`` only -- no third-party
  dependency, no tracemalloc, since timing is the only signal here);
* a scale-relative guard that trips on super-linear growth, plus a uniform hang
  ceiling kept separate from the ratio guard.

Only five tools get perf tests -- the high-cost-dimension / super-linear-risk
ones: bindelta (difflib align), bindiffmap and offsetstats (O(L x N)), fieldscan
(O(offsets x widths x N)), payloadscan (O(Lin x Lout) raw matching). The other
four are deliberately skipped: mapranges (single linear pass), maskdiff (linear
span scan), layoutcheck (cost is the user's layout structure, not input size),
and genbytes (I/O-bound fixture generator -- it builds these fixtures).

The leading underscore and the distinct name (``_perf_helpers`` rather than
``_helpers``) keep pytest from collecting it as a test module AND avoid a
``sys.modules`` clash with ``tests/stress/_helpers.py`` when both conftests load
during a default ``pytest`` run.
"""

import os
import time
from dataclasses import dataclass
from pathlib import Path

from bintools import genbytes

# ---------------------------------------------------------------------------
# Scale tiers
# ---------------------------------------------------------------------------

# Each tier gives a base size and a larger size for the two-point ratio probe.
# ``small`` is the default: every measured run finishes well under a second on a
# laptop. ``large`` is a deliberate local soak that puts visibly higher load on
# the same code paths. Dimensions:
#   L_base / L_big   input file length in bytes (file-size-bound tools)
#   N_base / N_big   corpus depth in files (corpus-width-bound tools)
# The big/base ratio is ~10x on each axis so a 10x input maps to ~10x linear
# work and ~100x quadratic work, straddled by the guard budget.
_TIERS = {
    "small": {
        "L_base": 8 * 1024, "L_big": 80 * 1024,
        "N_base": 8, "N_big": 80,
    },
    "large": {
        "L_base": 128 * 1024, "L_big": 1280 * 1024,
        "N_base": 32, "N_big": 320,
    },
}

# Absolute ceilings applied after tier selection, so even a hand-edited tier
# table cannot ask for a disk-filling corpus.
_CAPS = {
    "L_base": 8 * 1024 * 1024, "L_big": 32 * 1024 * 1024,
    "N_base": 256, "N_big": 1024,
}

# Backstop against a pathological corpus request: no single generated corpus may
# exceed this many bytes.
TOTAL_BYTES_CAP = 1024 * 1024 * 1024

# Ratio probes whose base timing is below this many seconds are too noisy to
# divide; the guard clamps the base up to this floor (see assert_scale_relative).
NOISE_FLOOR = 0.02

# Uniform hang-detection ceiling, applied to every measured run regardless of
# tool or tier. This is the ONLY absolute-time assertion in the lane and exists
# purely to flag catastrophic-but-finite slowdowns, not to benchmark.
HANG_CEILING = 120.0


@dataclass
class PerfScale:
    tier: str
    L_base: int
    L_big: int
    N_base: int
    N_big: int

    @property
    def size_ratio(self):
        """Multiplicative jump on the L axis (same as the N axis by design)."""
        return self.L_big / self.L_base


def tier_name():
    return os.environ.get("BINTOOLS_PERF_SCALE", "small").strip() or "small"


def scale():
    """Resolve the active tier into capped concrete sizes."""
    name = tier_name()
    base = _TIERS.get(name, _TIERS["small"])
    capped = {k: max(1, min(v, _CAPS[k])) for k, v in base.items()}
    return PerfScale(tier=name, **capped)


# ---------------------------------------------------------------------------
# Deterministic fixture generation (reuses bintools.genbytes; nothing committed)
# ---------------------------------------------------------------------------

def _guard_total_bytes(nbytes):
    if nbytes > TOTAL_BYTES_CAP:
        raise AssertionError(
            "perf corpus of %d bytes exceeds the %d-byte cap; lower the scale"
            % (nbytes, TOTAL_BYTES_CAP)
        )


def blob(seed, length):
    """Deterministic pseudo-random bytes (reuses genbytes' SHA-256 keystream)."""
    return genbytes.keystream(seed, length)


def gen_corpus(out_dir, count, length, pattern="random"):
    """Generate ``count`` deterministic input files of ``length`` bytes.

    Reuses genbytes corpus mode (one distinct random sample per seed) and
    returns the sorted list of generated input file paths.
    """
    _guard_total_bytes(count * length)
    seeds = ",".join(str(s) for s in range(count))
    genbytes.main([
        "--out-dir", str(out_dir),
        "--lengths", str(length),
        "--pattern", pattern,
        "--seeds", seeds,
        "--force",
    ])
    return sorted(str(p) for p in Path(out_dir, "inputs").glob("*.bin"))


def make_unequal_pair(out_dir, n, seed=7):
    """Write an unequal-length pair that forces bindelta into align mode.

    A foreign gap is inserted and the tail truncated so the lengths differ and
    the aligner must find anchors around an indel rather than a clean offset.
    Returns ``(base_path, other_path)``.
    """
    _guard_total_bytes(2 * n)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    base = blob(seed, n)
    k = n // 2
    other = base[:k] + blob(seed + 92, 4096) + base[k:n - 2048]
    bpath = out_dir / "base.bin"
    opath = out_dir / "other.bin"
    bpath.write_bytes(base)
    opath.write_bytes(other)
    return bpath, opath


def make_payload_pair(in_path, out_path, seed, in_len, out_len, plant_len):
    """Write an input/output pair where a slice of the input appears verbatim.

    The output is pseudo-random noise with ``input[:plant_len]`` planted at a
    deterministic offset, so payloadscan must find at least that run. Returns
    the planted output offset.
    """
    _guard_total_bytes(in_len + out_len)
    inp = blob(seed, in_len)
    out = bytearray(blob(seed + 1_000_003, out_len))
    plant_len = min(plant_len, in_len, out_len)
    at = (seed * 97) % (out_len - plant_len + 1)
    out[at:at + plant_len] = inp[:plant_len]
    Path(in_path).write_bytes(inp)
    Path(out_path).write_bytes(bytes(out))
    return at


# ---------------------------------------------------------------------------
# In-process invocation + timing
# ---------------------------------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parents[2]


def run_main(func, argv):
    """Call a tool's ``main(argv)`` in-process, returning its exit code.

    Perf tests run in-process (not via subprocess) so interpreter startup --
    tens of milliseconds that dominate and corrupt ratios at the small tier --
    stays out of the measurement. Tools either return ``None`` on success or
    raise ``SystemExit``; both are normalized to an int code.
    """
    try:
        func(argv)
        return 0
    except SystemExit as exc:
        return 0 if exc.code is None else int(exc.code)


def time_best(fn, repeats=3):
    """Return the minimum wall-clock time of ``repeats`` runs of ``fn``.

    The minimum is the most stable estimator of a function's intrinsic cost: it
    discards scheduler noise and one-off cache effects that only ever inflate a
    sample. Each individual run is asserted under the uniform hang ceiling.
    """
    best = None
    for _ in range(repeats):
        t0 = time.perf_counter()
        fn()
        elapsed = time.perf_counter() - t0
        assert elapsed < HANG_CEILING, (
            "single run took %.1fs, over the %.0fs hang ceiling" % (elapsed, HANG_CEILING)
        )
        if best is None or elapsed < best:
            best = elapsed
    return best


def assert_scale_relative(t_base, t_big, size_ratio, k=5, exponent=1, tool=""):
    """Assert runtime grew no faster than ``k * size_ratio**exponent``.

    ``exponent`` encodes the path's *expected* complexity class so the guard
    catches a jump to the next class, not the intrinsic cost:

    * ``exponent=1`` (linear/log-linear tools): for a ``size_ratio`` of ~10,
      linear work scales ~10x and a quadratic regression ~100x; the budget
      ``k*ratio`` (=50x with k=5) sits between them.
    * ``exponent=2`` (an inherently near-quadratic path such as bindelta's
      difflib aligner): quadratic work scales ~100x and a cubic regression
      ~1000x; the budget ``k*ratio**2`` (=200x with k=2) sits between them, so
      the known quadratic cost passes while a class jump trips.

    ``t_base`` is clamped UP to ``NOISE_FLOOR`` before dividing. Clamping up can
    only shrink the observed ratio, so it removes division-by-a-tiny-number
    flakiness without ever manufacturing a false failure.
    """
    eff_base = max(t_base, NOISE_FLOOR)
    ratio = t_big / eff_base
    budget = k * (size_ratio ** exponent)
    assert ratio <= budget, (
        "%s runtime grew faster than allowed for a %.1fx input: %.4fs -> %.4fs "
        "(ratio %.1f > budget %.1f); possible complexity-class regression"
        % (tool or "tool", size_ratio, t_base, t_big, ratio, budget)
    )
    return ratio, budget


# ---------------------------------------------------------------------------
# Per-tool timing summary (consumed by conftest's terminal-summary hook)
# ---------------------------------------------------------------------------

RECORDS = []


def record(tool, sc, t_base, t_big, ratio, budget, note=""):
    """Record one tool's two-point timing for the end-of-run summary table."""
    RECORDS.append({
        "tool": tool,
        "tier": sc.tier,
        "t_base": t_base,
        "t_big": t_big,
        "ratio": ratio,
        "budget": budget,
        "note": note,
    })
