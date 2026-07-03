"""Phase-driver Timer.

Extracted from ``pipeline.legacy_runner`` per B.2 slice 4 of
``docs/archive/B2_LEGACY_RUNNER_DRAIN_PLAN.md``.

Every phase driver wraps its body in ``t = Timer(); ...; log_ok(f"done in
{t.elapsed_str()}")`` so the operator gets a per-phase wall-clock readout
in the console. The class is tiny but ubiquitous (~10 callsites today),
which is why it gets its own module — moving it out of legacy_runner.py
frees the phase-driver slices (12–18) to be moved without dragging the
timer definition along.
"""

from __future__ import annotations

import time


class Timer:
    def __init__(self) -> None:
        self.start = time.time()

    def elapsed(self) -> float:
        return time.time() - self.start

    def elapsed_str(self) -> str:
        s = self.elapsed()
        if s < 60:
            return f"{s:.1f}s"
        # Round to whole seconds BEFORE splitting so 119.7s renders as
        # "2m 0s" instead of the impossible "1m 60s".
        total_seconds = int(round(s))
        m, sec = divmod(total_seconds, 60)
        return f"{m}m {sec}s"


__all__ = ["Timer"]
