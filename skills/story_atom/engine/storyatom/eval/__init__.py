"""Per-wave accuracy and drift.

Diagnose observes a finished sandbox. This package scores **one wave at a time**
so a run can be measured as it happens, and so a test can fail when a wave's
output drifts from its contract.

Accuracy here is protocol accuracy — parse rate, first-cause findings against
emitted rows, and the rows-per-event slope an index writes. Content is out of
scope for the same reason it is out of scope in `diagnose.checks`.
"""

from __future__ import annotations

from storyatom.eval.wave import (
    Drift,
    GrainProfile,
    WaveScore,
    compare_scores,
    render_drift,
    render_scores,
    save_scores,
    score_artifacts,
    score_run,
    score_sandbox,
    score_wave,
)

__all__ = [
    "Drift",
    "GrainProfile",
    "WaveScore",
    "compare_scores",
    "render_drift",
    "render_scores",
    "save_scores",
    "score_artifacts",
    "score_run",
    "score_sandbox",
    "score_wave",
]
