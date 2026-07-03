"""Manifest state mutations used by the legacy pipeline runner.

This module owns the on-disk ``project_manifest.json`` lifecycle:
read/write, ``block_phase`` / ``advance_phase`` transitions, and the
``mark_project_complete`` finalizer that mirrors the export metadata
onto the manifest and into Supabase asset sync.

There are two ways to call the public functions:

1. **Active-context mode** (used by ``pipeline.legacy_runner``): the
   runner calls :func:`setup_manifest_runtime` once at boot with the
   project's manifest path + logging callables, after which the public
   functions can be called with no arguments — they resolve everything
   off the module-level active context. This eliminates the per-call
   ``context=`` boilerplate the legacy runner used to repeat 38 times.

2. **Explicit-context mode** (used by ``tests/test_manifest_runtime.py``
   and any caller that needs to address multiple projects from the same
   process): pass ``context=ManifestRuntimeContext(...)`` and
   ``manifest_path=`` explicitly. The active context is ignored.

Both modes coexist — the explicit ``context=`` kwarg always wins when
present, so the test suite can hold a per-test context without touching
the module state.
"""

from __future__ import annotations

import asyncio
import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable


@dataclass(frozen=True)
class ManifestRuntimeContext:
    manifest_path: Path
    project_dir: Path
    log_warn: Callable[[str], None]
    log_ok: Callable[[str], None]
    debug: Callable[..., None] | None = None


_active_context: ManifestRuntimeContext | None = None


def setup_manifest_runtime(
    *,
    manifest_path: Path,
    project_dir: Path,
    log_warn: Callable[[str], None],
    log_ok: Callable[[str], None],
    debug: Callable[..., None] | None = None,
) -> None:
    """Initialize the module-level active context.

    Called once by ``pipeline.legacy_runner.main()`` after the
    ``--project`` argument has resolved ``PROJECT_DIR``. After this,
    the public functions below can be called with no arguments.
    """
    global _active_context
    _active_context = ManifestRuntimeContext(
        manifest_path=manifest_path,
        project_dir=project_dir,
        log_warn=log_warn,
        log_ok=log_ok,
        debug=debug,
    )


def teardown_manifest_runtime() -> None:
    """Clear the active context. Tests use this to keep state isolated."""
    global _active_context
    _active_context = None


def _require_active_context() -> ManifestRuntimeContext:
    if _active_context is None:
        raise RuntimeError(
            "manifest_runtime active context is not initialized — call "
            "setup_manifest_runtime() before invoking the no-arg public API, "
            "or pass an explicit context= kwarg."
        )
    return _active_context


def read_manifest(manifest_path: Path | None = None) -> dict[str, Any]:
    if manifest_path is None:
        manifest_path = _require_active_context().manifest_path
    return json.loads(manifest_path.read_text())


def write_manifest(
    manifest_path_or_dict: Path | dict[str, Any],
    manifest: dict[str, Any] | None = None,
) -> None:
    """Write the manifest atomically (tmp + os.replace).

    Two calling forms (positional, no kwargs):
    - ``write_manifest(manifest_dict)`` — uses the active context's path.
    - ``write_manifest(manifest_path, manifest_dict)`` — explicit path.

    The dual form preserves the historical ``write_manifest(MANIFEST_PATH,
    m)`` callsites while letting the new no-path callsites read the active
    context.
    """
    if isinstance(manifest_path_or_dict, dict):
        if manifest is not None:
            raise TypeError(
                "write_manifest received both a dict in the first positional "
                "slot and a non-None second argument"
            )
        manifest_path = _require_active_context().manifest_path
        manifest_dict = manifest_path_or_dict
    else:
        if manifest is None:
            raise TypeError(
                "write_manifest(manifest_path, manifest) requires a non-None "
                "manifest dict"
            )
        manifest_path = manifest_path_or_dict
        manifest_dict = manifest

    tmp_path = manifest_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(manifest_dict, indent=2))
    os.replace(tmp_path, manifest_path)


def _debug(context: ManifestRuntimeContext, message: str, *args: Any, **kwargs: Any) -> None:
    if context.debug is not None:
        context.debug(message, *args, **kwargs)


def _schedule_manifest_sync(context: ManifestRuntimeContext, *, reason: str, debug_message: str) -> None:
    try:
        from persistence.runtime import schedule_manifest_sync

        schedule_manifest_sync(context.project_dir, reason=reason)
    except Exception as exc:
        _debug(context, debug_message, exc, exc_info=True)


def block_phase(
    phase_number: int,
    reason: str,
    details: dict[str, Any] | None,
    dry_run: bool,
    *,
    context: ManifestRuntimeContext | None = None,
) -> dict[str, Any]:
    """Partial-checkpoint a phase that could not fully complete."""
    if context is None:
        context = _require_active_context()
    if dry_run:
        context.log_warn(f"[DRY-RUN] Would block phase_{phase_number}: {reason}")
        return {}

    manifest = read_manifest(context.manifest_path)

    phase_data = manifest.get("phases", {}).get(f"phase_{phase_number}", {}) or {}
    phase_data["status"] = "blocked"
    phase_data["blockedReason"] = reason
    phase_data["blockedAt"] = datetime.now(timezone.utc).isoformat()
    if details:
        phase_data["blockedDetails"] = details
    phase_data.pop("completedAt", None)
    manifest.setdefault("phases", {})[f"phase_{phase_number}"] = phase_data

    manifest["status"] = f"phase_{phase_number}_blocked"
    manifest["version"] = manifest.get("version", 1) + 1
    write_manifest(context.manifest_path, manifest)

    _schedule_manifest_sync(
        context,
        reason=f"phase_{phase_number}_blocked",
        debug_message="Manifest sync on phase block failed: %s",
    )

    context.log_warn(f"Phase {phase_number} blocked: {reason}")
    return manifest


def advance_phase(
    completed: int,
    next_phase: int,
    dry_run: bool,
    *,
    context: ManifestRuntimeContext | None = None,
) -> dict[str, Any]:
    """Mark phase N complete and phase N+1 ready in the manifest."""
    if context is None:
        context = _require_active_context()
    if dry_run:
        context.log_warn(f"[DRY-RUN] Would advance manifest: phase_{completed} complete -> phase_{next_phase} ready")
        return {}

    manifest = read_manifest(context.manifest_path)

    phase_data = manifest.get("phases", {}).get(f"phase_{completed}", {}) or {}
    phase_data["status"] = "complete"
    phase_data["completedAt"] = datetime.now(timezone.utc).isoformat()
    for stale_key in ("blockedReason", "blockedAt", "blockedDetails"):
        phase_data.pop(stale_key, None)
    manifest.setdefault("phases", {})[f"phase_{completed}"] = phase_data

    if next_phase <= 7:
        next_data = manifest.get("phases", {}).get(f"phase_{next_phase}", {})
        next_data["status"] = "ready"
        manifest["phases"][f"phase_{next_phase}"] = next_data

    manifest["status"] = f"phase_{completed}_complete"
    manifest["version"] = manifest.get("version", 1) + 1
    write_manifest(context.manifest_path, manifest)

    _schedule_manifest_sync(
        context,
        reason=f"phase_{completed}_complete",
        debug_message="Manifest sync on phase complete failed: %s",
    )

    context.log_ok(f"Manifest updated: phase_{completed} complete -> phase_{next_phase} ready")
    return manifest


def mark_project_complete(
    *,
    export_path: str,
    export_duration: float,
    export_size_bytes: int,
    export_codec: str,
    export_resolution: str,
    context: ManifestRuntimeContext | None = None,
) -> None:
    """Re-read manifest fresh, then mark project complete."""
    if context is None:
        context = _require_active_context()
    manifest = read_manifest(context.manifest_path)

    phase_data = manifest.get("phases", {}).get("phase_7", {})
    phase_data["status"] = "complete"
    phase_data["completedAt"] = datetime.now(timezone.utc).isoformat()
    manifest.setdefault("phases", {})["phase_7"] = phase_data

    manifest["project"] = {
        "status": "complete",
        "completedAt": datetime.now(timezone.utc).isoformat(),
        "exportPath": export_path,
        "exportDuration": round(export_duration, 2),
        "exportFileSize": f"{export_size_bytes // (1024 * 1024)}MB",
        "exportCodec": export_codec,
        "exportResolution": export_resolution,
    }
    manifest["exportPath"] = export_path
    manifest["status"] = "complete"
    manifest["version"] = manifest.get("version", 1) + 1
    write_manifest(context.manifest_path, manifest)

    _schedule_manifest_sync(
        context,
        reason="project_complete",
        debug_message="Manifest sync on project complete failed: %s",
    )

    try:
        from persistence import get_assets_persistence

        persistence = get_assets_persistence()
        if persistence is not None:
            export_target = context.project_dir / export_path
            if export_target.exists():
                asyncio.run(
                    persistence.ensure_asset_synced(
                        context.project_dir,
                        export_path,
                        local_path=export_target,
                        metadata={
                            "duration": round(export_duration, 2),
                            "codec": export_codec,
                            "resolution": export_resolution,
                        },
                    )
                )
    except Exception as exc:
        context.log_warn(f"Supabase export sync skipped: {exc}")
