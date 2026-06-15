# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Shared helpers for the opt-in stress lane.

This module provides:

* env-driven scale tiers (a small ``ci`` default and a heavier ``local`` tier),
  with per-dimension overrides and hard caps so the lane cannot fill a disk;
* deterministic scaled-corpus generation that reuses ``bintools.genbytes`` and
  its SHA-256 keystream rather than committing large fixtures;
* a timing + peak-memory measurement helper (``perf_counter`` and
  ``tracemalloc``, measured in separate passes so they do not perturb each
  other);
* a loose, scale-relative complexity guard that trips on super-linear growth.

It is imported by the per-tool stress modules. The leading underscore keeps
pytest from collecting it as a test module.
"""

import time
import tracemalloc
from dataclasses import dataclass
from pathlib import Path

from bintools import genbytes

# ---------------------------------------------------------------------------
# Scale tiers
# ---------------------------------------------------------------------------

# Concrete per-dimension sizes for each tier. ``ci`` finishes in seconds and is
# the default; ``local`` is a heavier soak for a workstation. Dimensions:
#   L      input file length in bytes
#   N      corpus depth (number of files)
#   P      number of input/output pairs (payloadscan)
#   align  per-file length for bindelta align-mode stress
_TIERS = {
    "ci": {"L": 32 * 1024, "N": 16, "P": 4, "align": 48 * 1024},
    "local": {"L": 1024 * 1024, "N": 200, "P": 40, "align": 1536 * 1024},
}

# Absolute ceilings applied after any env override. ``align`` stays strictly
# below bindelta's DEFAULT_MAX_ALIGN (2_000_000) so align mode is actually
# exercised rather than silently falling back to offset mode.
_CAPS = {"L": 8 * 1024 * 1024, "N": 1024, "P": 256, "align": 1_900_000}

# Per-dimension env overrides, for scaling one axis without switching tiers.
_ENV = {
    "L": "BINTOOLS_STRESS_L",
    "N": "BINTOOLS_STRESS_N",
    "P": "BINTOOLS_STRESS_P",
    "align": "BINTOOLS_STRESS_ALIGN",
}

# Backstop against a pathological override combination filling the disk: no
# single generated corpus may exceed this many bytes.
TOTAL_BYTES_CAP = 512 * 1024 * 1024

# Complexity-guard baselines below this many seconds are too noisy to compare.
NOISE_FLOOR = 0.02


@dataclass
class Scale:
    tier: str
    L: int
    N: int
    P: int
    align: int


def tier_name():
    import os

    return os.environ.get("BINTOOLS_STRESS_TIER", "ci").strip() or "ci"


def _resolve(dim):
    import os

    name = tier_name()
    base = _TIERS.get(name, _TIERS["ci"])[dim]
    raw = os.environ.get(_ENV[dim])
    if raw is not None:
        base = int(raw)
    return max(1, min(base, _CAPS[dim]))


def scale():
    """Resolve every scale dimension for the active tier (override + cap)."""
    return Scale(
        tier=tier_name(),
        L=_resolve("L"),
        N=_resolve("N"),
        P=_resolve("P"),
        align=_resolve("align"),
    )


# ---------------------------------------------------------------------------
# Deterministic corpus generation
# ---------------------------------------------------------------------------

def _guard_total_bytes(nbytes):
    if nbytes > TOTAL_BYTES_CAP:
        raise AssertionError(
            "stress corpus of %d bytes exceeds the %d-byte cap; lower the scale"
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
# In-process invocation + measurement
# ---------------------------------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parents[2]


def run_main(func, argv):
    """Call a tool's ``main(argv)`` in-process, returning its exit code.

    Tools either return ``None`` on success or raise ``SystemExit`` (cmp-style
    tools such as bindelta always do); both are normalized to an int code.
    """
    try:
        func(argv)
        return 0
    except SystemExit as exc:
        return 0 if exc.code is None else int(exc.code)


def run_tool_subprocess(module, args):
    """Run a tool as a real CLI (``python -m bintools.<module>``).

    Used where exit-code/CLI realism matters; ``src`` is forced onto PYTHONPATH
    so the lane works from a checkout without an editable install.
    """
    import os
    import subprocess
    import sys

    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [str(REPO_ROOT / "src"), env.get("PYTHONPATH", "")]
    )
    return subprocess.run(
        [sys.executable, "-m", "bintools.%s" % module, *[str(a) for a in args]],
        cwd=str(REPO_ROOT), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )


def run_generator(name, out_dir):
    """Run a tests/integration/generators/<name> corpus script into out_dir."""
    import subprocess
    import sys

    gen = REPO_ROOT / "tests" / "integration" / "generators" / name
    subprocess.run([sys.executable, str(gen), str(out_dir)], check=True)
    return Path(out_dir)


@dataclass
class Sample:
    elapsed: float
    peak: int


def measure(fn):
    """Run ``fn`` once for wall-clock time and once under tracemalloc for peak.

    The two are measured in separate passes because tracemalloc roughly doubles
    runtime and would distort the timing sample. tracemalloc is used (not
    resource.ru_maxrss) because it gives a resettable, per-call Python-heap peak
    suitable for in-process measurement; ru_maxrss is a process-global
    high-water mark that cannot be reset between tests.
    """
    t0 = time.perf_counter()
    fn()
    elapsed = time.perf_counter() - t0

    tracemalloc.start()
    tracemalloc.reset_peak()
    fn()
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return Sample(elapsed=elapsed, peak=peak)


def assert_subquadratic(t_base, t_double, factor=3.2):
    """Assert a doubling of input size did not multiply runtime quadratically.

    For doubling, linear/log-linear work scales by about 2x while O(n^2) scales
    by about 4x; ``factor`` of 3.2 sits between the two so genuine quadratic
    blowups trip the guard while linear work plus jitter passes. Comparisons
    whose baseline is below the noise floor are skipped.
    """
    if t_base < NOISE_FLOOR:
        return
    assert t_double <= factor * t_base, (
        "runtime grew faster than allowed for a 2x input: %.3fs -> %.3fs "
        "(ratio %.1f > budget %.1f); possible super-linear regression"
        % (t_base, t_double, t_double / t_base, factor)
    )


# ---------------------------------------------------------------------------
# Per-tool resource summary (consumed by conftest's terminal-summary hook)
# ---------------------------------------------------------------------------

RECORDS = []


def record(tool, sc, sample, note=""):
    """Record one tool's resource sample for the end-of-run summary table."""
    RECORDS.append({
        "tool": tool,
        "tier": sc.tier,
        "elapsed": sample.elapsed,
        "peak": sample.peak,
        "note": note,
    })
