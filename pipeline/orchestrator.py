"""Pipeline orchestration entrypoint.

This shell is the stable package entrypoint for the pipeline while the legacy
runner is split into phase modules. Until those phase modules own dispatch
directly, the shell delegates to `pipeline.legacy_runner`.
"""

from __future__ import annotations

import importlib
import sys
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
ORCHESTRATOR_PATH = Path(__file__).resolve()
LEGACY_RUNNER_MODULE = "pipeline.legacy_runner"
LEGACY_RUNNER_PATH = REPO_ROOT / "pipeline" / "legacy_runner.py"


def _load_legacy_runner() -> ModuleType:
    """Import the legacy runner with the repository root on sys.path."""
    repo_root = str(REPO_ROOT)
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)
    return importlib.import_module(LEGACY_RUNNER_MODULE)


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


__all__ = ["LEGACY_RUNNER_MODULE", "LEGACY_RUNNER_PATH", "ORCHESTRATOR_PATH", "REPO_ROOT", "main"]


if __name__ == "__main__":
    main()
