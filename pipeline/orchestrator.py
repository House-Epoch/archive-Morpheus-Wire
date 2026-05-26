"""Pipeline orchestration entrypoint.

This shell is the stable package entrypoint for the pipeline while the legacy
runner is split into phase modules. It owns the phase dispatch table, while the
legacy runner still owns CLI lifecycle and phase context construction.
"""

from __future__ import annotations

import importlib
import sys
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
ORCHESTRATOR_PATH = Path(__file__).resolve()
LEGACY_RUNNER_MODULE = "pipeline.legacy_runner"
LEGACY_RUNNER_PATH = REPO_ROOT / "pipeline" / "legacy_runner.py"

# Spawned as a child subprocess by workers/supabase_pipeline_worker.py.
# Apply the env-var compat layer FIRST so any downstream SCREENWIRE_* read
# during module import (e.g. core.project_paths.default_projects_root) sees
# the canonical value too. Idempotent — safe even when the parent set the
# flag.
_repo_root_str = str(REPO_ROOT)
if _repo_root_str not in sys.path:
    sys.path.insert(0, _repo_root_str)
from core.env_compat import apply_env_compat_layer  # noqa: E402
apply_env_compat_layer()
PHASE_DISPATCH: dict[int, str] = {
    0: "phase_0_verify",
    1: "phase_1_creative_outline",
    2: "phase_2_creative_writer_rep",
    3: "phase_3_graphing",
    4: "phase_4_reference_image_populate",
    5: "phase_5_frame_generation",
    6: "phase_6_video_generation",
    7: "phase_7_video_export",
}


def _load_legacy_runner() -> ModuleType:
    """Import the legacy runner with the repository root on sys.path."""
    repo_root = str(REPO_ROOT)
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)
    return importlib.import_module(LEGACY_RUNNER_MODULE)


def dispatch_phase(
    runner: Any,
    phase_number: int,
    *,
    dry_run: bool,
    phase_timers: dict[str, Any],
) -> str | None:
    """Dispatch one pipeline phase through the current runner dependency provider."""
    function_name = PHASE_DISPATCH.get(phase_number)
    if function_name is None:
        raise ValueError(f"Unsupported pipeline phase: {phase_number}")
    phase_fn = getattr(runner, function_name)
    if phase_number == 0:
        phase_fn(dry_run)
        return None
    return phase_fn(dry_run, phase_timers)


def main(argv: Sequence[str] | None = None) -> None:
    """Run the pipeline through the legacy runner.

    `legacy_runner.parse_args()` reads `sys.argv` directly, so explicit argv
    values are temporarily projected into the orchestrator shape.
    """
    runner = _load_legacy_runner()
    if argv is None:
        runner.main()
        return

    original_argv = sys.argv[:]
    sys.argv = [str(ORCHESTRATOR_PATH), *argv]
    try:
        runner.main()
    finally:
        sys.argv = original_argv


__all__ = [
    "LEGACY_RUNNER_MODULE",
    "LEGACY_RUNNER_PATH",
    "ORCHESTRATOR_PATH",
    "PHASE_DISPATCH",
    "REPO_ROOT",
    "dispatch_phase",
    "main",
]


if __name__ == "__main__":
    main()
