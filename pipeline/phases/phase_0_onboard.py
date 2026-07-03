"""Phase 0 scaffold and onboarding verification."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn

from pipeline.manifest_runtime import read_manifest as _read_manifest_active
from pipeline.runtime.log import (
    emit_substage,
    fail,
    log_header,
    log_ok,
    log_warn,
)


@dataclass(frozen=True)
class Phase0Context:
    project_dir: Path
    manifest_path: Path
    read_manifest: Callable[[], dict[str, Any]]
    fail: Callable[[str], NoReturn]
    log_header: Callable[[str], None]
    log_ok: Callable[[str], None]
    log_warn: Callable[[str], None]
    emit_substage: Callable[..., None]


def run_phase_0(context: Phase0Context, *, dry_run: bool = False) -> dict[str, Any]:
    """Verify scaffold output and onboarding source files."""
    del dry_run
    context.log_header("PHASE 0 -- Verify Scaffold")
    context.emit_substage(phase=0, stage="0", label="Verifying project scaffold")

    if not context.manifest_path.exists():
        context.fail(f"project_manifest.json not found at {context.manifest_path}")
    try:
        manifest = context.read_manifest()
    except json.JSONDecodeError as exc:
        context.fail(f"project_manifest.json is not valid JSON: {exc}")

    p0 = manifest.get("phases", {}).get("phase_0", {})
    if p0.get("status") != "complete":
        context.fail(
            "Phase 0 is not marked complete in project_manifest.json. "
            "Run the scaffold agent first."
        )
    context.log_ok("Phase 0 already complete -- scaffold verified")

    onboarding = context.project_dir / "source_files" / "onboarding_config.json"
    if not onboarding.exists():
        context.fail(f"onboarding_config.json not found at {onboarding}")
    try:
        onboarding_cfg = json.loads(onboarding.read_text(encoding="utf-8"))
        context.log_ok(f"onboarding_config.json valid ({onboarding.stat().st_size} bytes)")
    except json.JSONDecodeError as exc:
        context.fail(f"onboarding_config.json is not valid JSON: {exc}")

    source = None
    for source_file in onboarding_cfg.get("sourceFiles", []):
        candidate = context.project_dir / source_file
        if candidate.exists() and candidate.stat().st_size > 0:
            source = candidate
            break
    if source is None:
        for name in ("story_seed.txt", "pitch.md"):
            candidate = context.project_dir / "source_files" / name
            if candidate.exists() and candidate.stat().st_size > 0:
                source = candidate
                break
    if source is None:
        context.fail("No story source found -- add source files or check onboarding_config.json sourceFiles")
    context.log_ok(f"{source.name} found ({source.stat().st_size} bytes)")

    required_dirs = [
        "cast",
        "locations",
        "props",
        "creative_output",
        "source_files",
        "assets",
        "frames",
        "audio",
        "video",
        "logs",
        "scripts",
        "reports",
    ]
    for directory in required_dirs:
        path = context.project_dir / directory
        if not path.exists():
            context.log_warn(f"Expected directory missing: {directory}/ -- scaffold may be incomplete")
        else:
            context.log_ok(f"Directory exists: {directory}/")

    return manifest


_active_project_dir: Path | None = None
_active_manifest_path: Path | None = None


def setup_phase_0(*, project_dir: Path, manifest_path: Path) -> None:
    """Bind the active project state for the no-arg phase_0_verify driver.

    Called once by ``pipeline.legacy_runner.main()`` after ``--project``
    resolves ``PROJECT_DIR``. Without this, ``phase_0_verify`` raises.
    """
    global _active_project_dir, _active_manifest_path
    _active_project_dir = project_dir
    _active_manifest_path = manifest_path


def phase_0_verify(dry_run: bool) -> dict[str, Any]:
    """Phase 0 -- Scaffold already complete. Verify structure.

    Driver entrypoint dispatched by ``pipeline.orchestrator.PHASE_DISPATCH``.
    Build the Phase0Context from the active state and delegate to
    :func:`run_phase_0`.
    """
    if _active_project_dir is None or _active_manifest_path is None:
        raise RuntimeError(
            "phase_0_onboard is not initialized — call setup_phase_0(...) "
            "before phase_0_verify."
        )
    return run_phase_0(
        Phase0Context(
            project_dir=_active_project_dir,
            manifest_path=_active_manifest_path,
            read_manifest=_read_manifest_active,
            fail=fail,
            log_header=log_header,
            log_ok=log_ok,
            log_warn=log_warn,
            emit_substage=emit_substage,
        ),
        dry_run=dry_run,
    )


__all__ = ["Phase0Context", "phase_0_verify", "run_phase_0", "setup_phase_0"]
